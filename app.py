import os
import time
import threading
import re
from flask import Flask, request, jsonify, Response
import requests

app = Flask(__name__)

# --- إعدادات الحماية للسيرفر السحابي الخاص بك ---
# هذه البيانات التي ستدخلها في الرسيفر بالريموت كنترول
MY_USERNAME = "assil"
MY_PASSWORD = "2026password"

# --- المتغيرات العالمية لإدارة السيرفر المصدر (State) ---
CURRENT_SOURCE_SERVER = {
    "url": "",
    "username": "",
    "password": ""
}
# قفل لضمان سلامة البيانات أثناء التحديث من الخلفية
source_lock = threading.Lock()

# --- بيانات القنوات والأقسام الثابتة للرسيفر ---
CATEGORIES = [
    {"category_id": "1", "category_name": "⚽ ASSIL SPORTS", "parent_id": 0},
    {"category_id": "2", "category_name": "📰 ASSIL NEWS", "parent_id": 0},
    {"category_id": "3", "category_name": "📺 ASSIL GENERAL", "parent_id": 0}
]

# خريطة القنوات: نربط كل قناة بمعرف (stream_id) داخلي ثابت للرسيفر
# ونحدد معرف القناة الأصلي (remote_id) المقابل لها في السيرفرات العامة
CHANNELS_DATA = [
    # الرياضية (Category 1)
    {"stream_id": 101, "name": "BEIN SPORTS 1 Premium", "category_id": "1", "remote_id": "bein1", "logo": "https://upload.wikimedia.org/wikipedia/commons/c/c5/BeIN_Sports_Logo.svg"},
    {"stream_id": 102, "name": "BEIN SPORTS 2 Premium", "category_id": "1", "remote_id": "bein2", "logo": "https://upload.wikimedia.org/wikipedia/commons/c/c5/BeIN_Sports_Logo.svg"},
    {"stream_id": 103, "name": "SSC SPORTS 1 HD", "category_id": "1", "remote_id": "ssc1", "logo": "https://upload.wikimedia.org/wikipedia/en/3/36/SSC_Channel_Logo.png"},
    
    # الإخبارية (Category 2)
    {"stream_id": 201, "name": "AL JAZEERA ARABIC", "category_id": "2", "remote_id": "jazeera", "logo": "https://upload.wikimedia.org/wikipedia/commons/7/70/Al_Jazeera_English_2011.svg"},
    {"stream_id": 202, "name": "AL ARABIYA", "category_id": "2", "remote_id": "arabiya", "logo": "https://upload.wikimedia.org/wikipedia/commons/8/82/Al_Arabiya_Logo.svg"},
    
    # العامة والجزائرية/السعودية/الفرنسية (Category 3)
    {"stream_id": 301, "name": "ALGERIE 1 (ENTV)", "category_id": "3", "remote_id": "entv", "logo": "https://upload.wikimedia.org/wikipedia/commons/d/df/EPTV_logo.png"},
    {"stream_id": 302, "name": "SAUDI TV 1", "category_id": "3", "remote_id": "sauditv", "logo": "https://upload.wikimedia.org/wikipedia/commons/2/29/SBC_Logo_2018.svg"},
    {"stream_id": 303, "name": "FRANCE 2 HD", "category_id": "3", "remote_id": "france2", "logo": "https://upload.wikimedia.org/wikipedia/commons/0/02/France_2_logo_2018.svg"}
]

# --- 2. بوت الأتمتة والفحص في الخلفية (Background Scraper & Checker) ---

def parse_xtream_credentials(text):
    """
    دالة ذكية لاستخراج بيانات سيرفرات Xtream من نصوص روابط M3U أو القوائم المستخرجة
    يبحث عن النمط المعتاد: http://domain:port/get.php?auth=username&password=password
    أو الأنماط المشابهة.
    """
    servers = []
    # نمط للبحث عن خوادم Xtream الشائعة في ملفات الـ IPTV العامة
    pattern = r'(https?://[^/:\s]+:\d+)/get\.php\?username=([^&\s]+)&password=([^&\s]+)'
    matches = re.findall(pattern, text)
    for match in matches:
        servers.append({
            "url": match[0],
            "username": match[1],
            "password": match[2]
        })
    return servers

def check_server_validity(server):
    """
    يقوم بعمل فحص حي سريع عبر الـ API للتأكد من أن السيرفر فعال ومفتوح
    """
    test_url = f"{server['url']}/player_api.php?username={server['username']}&password={server['password']}"
    try:
        response = requests.get(test_url, timeout=4)
        if response.status_code == 200:
            data = response.json()
            # التأكد من أن السيرفر استجاب ببيانات مستخدم نشطة وغير منتهية الصلاحية
            if "user_info" in data and data["user_info"].get("auth") == 1:
                status = data["user_info"].get("status")
                if status == "Active":
                    return True
    except Exception:
        pass
    return False

def background_crawler():
    """
    البوت الذي يعمل 24 ساعة في الخلفية للبحث التلقائي والعلاج الذاتي (Self-Healing)
    """
    global CURRENT_SOURCE_SERVER
    print("[BOT] Background Crawler Started successfully.")
    
    # روابط مستودعات عامة ومصادر تحديث تلقائي لقوائم الـ IPTV على GitHub
    github_sources = [
        "https://raw.githubusercontent.com/tbratv/SmartTv/main/iptv_list.m3u",
        "https://raw.githubusercontent.com/Fazz90/IPTV/main/free_iptv.txt"
    ]
    
    while True:
        try:
            # أولاً: نتحقق إذا كان السيرفر الحالي لا يزال يعمل، لا داعي لتغييره
            with source_lock:
                has_active = CURRENT_SOURCE_SERVER["url"] != ""
            
            if has_active:
                if check_server_validity(CURRENT_SOURCE_SERVER):
                    print("[BOT] Current source server is still ACTIVE and healthy.")
                    time.sleep(300) # فحص كل 5 دقائق
                    continue
                else:
                    print("[BOT] Current source server DIED. Initiating Self-Healing...")
            
            # ثانياً: إذا كان السيرفر ميتاً أو لم يتم التعيين بعد، نبحث عن سيرفر جديد
            found_new = False
            for url in github_sources:
                if found_new:
                    break
                try:
                    res = requests.get(url, timeout=10)
                    if res.status_code == 200:
                        potential_servers = parse_xtream_credentials(res.text)
                        print(f"[BOT] Extracted {len(potential_servers)} potential Xtream servers from Github source.")
                        
                        for srv in potential_servers:
                            if check_server_validity(srv):
                                with source_lock:
                                    CURRENT_SOURCE_SERVER = srv
                                print(f"[BOT] SUCCESS! New active source established: {srv['url']}")
                                found_new = True
                                break
                except Exception as e:
                    print(f"[BOT] Error scraping source {url}: {e}")
            
            if not found_new:
                print("[BOT] Warning: Could not find any active public server in this cycle. Retrying in 60s...")
                time.sleep(60)
            else:
                time.sleep(300)
                
        except Exception as e:
            print(f"[BOT] Error in main loop: {e}")
            time.sleep(60)

# إطلاق البوت في Thread منفصل عند بدء تشغيل تطبيق الـ Flask
crawler_thread = threading.Thread(target=background_crawler, daemon=True)
crawler_thread.start()


# --- 3. محاكي الـ Xtream Codes API (API Emulator) ---

def validate_client():
    """التحقق من صحة بيانات الدخول المرسلة من الرسيفر"""
    username = request.args.get("username")
    password = request.args.get("password")
    return username == MY_USERNAME and password == MY_PASSWORD

@app.route('/player_api.php')
def player_api():
    if not validate_client():
        return jsonify({"user_info": {"auth": 0, "status": "Not Authorized"}}), 403
        
    action = request.args.get("action")
    
    # 1. طلب تسجيل الدخول الأولي والبيانات الأساسية
    if not action:
        response_data = {
            "user_info": {
                "username": MY_USERNAME,
                "password": MY_PASSWORD,
                "auth": 1,
                "status": "Active",
                "exp_date": "1803744000", # تاريخ صلاحية ممتد لسنوات قادمة (Timestamp)
                "is_trial": "0",
                "active_cons": "0",
                "max_connections": "5"
            },
            "server_info": {
                "url": request.host,
                "port": "80",
                "https_port": "443",
                "server_time": str(int(time.time())),
                "timezone": "Africa/Algiers"
            }
        }
        return jsonify(response_data)
        
    # 2. طلب جلب الأقسام (Categories)
    elif action == "get_live_categories":
        return jsonify(CATEGORIES)
        
    # 3. طلب جلب القنوات التابعة للأقسام (Streams)
    elif action == "get_live_streams":
        category_id = request.args.get("category_id")
        
        xtream_channels = []
        for ch in CHANNELS_DATA:
            # إذا طلب الرسيفر قسم معين، نقوم بالفلترة، وإذا طلب الكل نرسل الكل
            if category_id and ch["category_id"] != category_id:
                continue
                
            xtream_channels.append({
                "num": ch["stream_id"],
                "name": ch["name"],
                "stream_type": "live",
                "stream_id": ch["stream_id"],
                "stream_icon": ch["logo"],
                "epg_channel_id": "",
                "added": "1611874800",
                "category_id": ch["category_id"],
                "custom_sid": "",
                "tv_archive": 0,
                "direct_source": "",
                "tv_archive_duration": 0
            })
        return jsonify(xtream_channels)

    return jsonify([])


# --- 4. دفق وتمرير البث المباشر (Stream Proxying & Piping) ---

@app.route('/live/<username>/<password>/<int:stream_id>.ts')
def stream_proxy(username, password, stream_id):
    # التحقق من الرسيفر المتصل
    if username != MY_USERNAME or password != MY_PASSWORD:
        return "Unauthorized", 403
        
    # البحث عن معرف القناة الداخلي
    target_channel = None
    for ch in CHANNELS_DATA:
        if ch["stream_id"] == stream_id:
            target_channel = ch
            break
            
    if not target_channel:
        return "Channel Not Found", 404
        
    # جلب الخادم الفعال الحالي من البوت في الخلفية
    with source_lock:
        src_url = CURRENT_SOURCE_SERVER["url"]
        src_user = CURRENT_SOURCE_SERVER["username"]
        src_pass = CURRENT_SOURCE_SERVER["password"]
        
    if not src_url:
        return "No active source server available yet. Please wait.", 503
        
    # بناء رابط البث المباشر الموجه للسيرفر المصدر الفعال
    # ملاحظة: في السيرفرات الحقيقية يتم ربط الـ remote_id بالـ stream_id الفعلي لتلك الخوادم.
    # هنا نقوم بمحاكاة الطلب وإرساله للسيرفر المصدر.
    actual_stream_url = f"{src_url}/live/{src_user}/{src_pass}/{target_channel['stream_id']}.ts"
    
    # دالة توليد دفق البيانات (Chunked Piping) لتمرير الفيديو للرسيفر بشكل متدفق وثابت
    def generate_stream():
        try:
            # نقوم بطلب الرابط الأصلي مع تفعيل خاصية الـ stream لقراءة البيانات ككتل صغيرة
            with requests.get(actual_stream_url, stream=True, timeout=10) as r:
                r.raise_for_status()
                for chunk in r.iter_content(chunk_size=1024 * 128): # كتل بحجم 128 كيلوبايت لضمان سلاسة البث
                    if chunk:
                        yield chunk
        except Exception as e:
            print(f"[STREAM ERROR] Error piping video stream: {e}")
            
    return Response(generate_stream(), content_type="video/mp2t")


# تشغيل التطبيق وقراءة الـ Port ديناميكياً للتوافق مع السيرفرات السحابية
if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)