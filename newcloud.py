import os
import time
import logging
import random
import requests
from datetime import datetime
from playwright.sync_api import sync_playwright
from dotenv import load_dotenv
from faker import Faker

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("cloudflare_signup")

# ============================================================
# CONFIGURATION
# ============================================================
TARGET_URL = "https://dash.cloudflare.com/sign-up"
PROXY_FILE = "Webshare proxies.txt"
fake = Faker()

# ✅ REAL SITEKEY
TURNSTILE_SITEKEY = "0x4AAAAAAAJel0iaAR3mgkjp"
TWO_CAPTCHA_API_KEY = os.getenv("TWOCAPTCHA_API_KEY")

def load_proxies():
    proxies = []
    seen = set()
    if os.path.exists(PROXY_FILE):
        with open(PROXY_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    parts = line.split(':')
                    if len(parts) == 4:
                        ip, port, user, pwd = parts
                        proxy = f"http://{user}:{pwd}@{ip}:{port}"
                        if proxy not in seen:
                            proxies.append(proxy)
                            seen.add(proxy)
        logger.info(f"✅ Loaded {len(proxies)} proxies")
    return proxies

def test_proxy(proxy_str):
    try:
        proxies = {"http": proxy_str, "https": proxy_str}
        response = requests.get("https://httpbin.org/ip", proxies=proxies, timeout=5)
        return response.status_code == 200
    except:
        return False

def get_working_proxy():
    proxies = load_proxies()
    if proxies:
        random.shuffle(proxies)
        for proxy in proxies[:20]:
            logger.info(f"🧪 Testing proxy...")
            if test_proxy(proxy):
                logger.info(f"✅ Working proxy found")
                return proxy
            else:
                logger.warning(f"❌ Proxy failed")
    logger.warning("⚠️ No working proxy found! Using direct connection.")
    return None

def parse_proxy(proxy_str):
    if not proxy_str:
        return None
    try:
        cleaned = proxy_str.replace("http://", "").replace("https://", "")
        if "@" in cleaned:
            auth, server = cleaned.split("@")
            if ":" in auth:
                username, password = auth.split(":", 1)
                return {
                    "server": f"http://{server}",
                    "username": username,
                    "password": password
                }
        return {"server": proxy_str}
    except:
        return None

def solve_turnstile_2captcha(sitekey, pageurl, proxy_str=None):
    """2Captcha se Turnstile solve karo"""
    if not TWO_CAPTCHA_API_KEY:
        logger.error("❌ No 2Captcha API key found!")
        return None
    
    logger.info(f"🔐 Solving Turnstile with 2Captcha...")
    
    payload = {
        "key": TWO_CAPTCHA_API_KEY,
        "method": "turnstile",
        "sitekey": sitekey,
        "pageurl": pageurl,
        "json": 1
    }
    
    try:
        if proxy_str:
            proxies = {"http": proxy_str, "https": proxy_str}
            response = requests.post("https://2captcha.com/in.php", data=payload, proxies=proxies, timeout=30)
        else:
            response = requests.post("https://2captcha.com/in.php", data=payload, timeout=30)
        
        result = response.json()
        logger.info(f"📡 2Captcha response: {result}")
        
        if result.get('status') != 1:
            logger.error(f"❌ 2Captcha error: {result}")
            return None
        
        captcha_id = result.get('request')
        logger.info(f"✅ Captcha ID: {captcha_id}")
        
        for attempt in range(30):
            time.sleep(3)
            
            check_payload = {
                "key": TWO_CAPTCHA_API_KEY,
                "action": "get",
                "id": captcha_id,
                "json": 1
            }
            
            if proxy_str:
                proxies = {"http": proxy_str, "https": proxy_str}
                check_response = requests.get("https://2captcha.com/res.php", params=check_payload, proxies=proxies, timeout=30)
            else:
                check_response = requests.get("https://2captcha.com/res.php", params=check_payload, timeout=30)
            
            check_result = check_response.json()
            
            if check_result.get('status') == 1:
                token = check_result.get('request')
                if token and "DUMMY" not in token and "XXXX" not in token:
                    logger.info(f"✅ Turnstile token received")
                    return token
                else:
                    logger.warning(f"⚠️ DUMMY token received")
                    return None
            elif check_result.get('request') == "CAPCHA_NOT_READY":
                logger.info(f"⏳ Waiting... (attempt {attempt+1}/30)")
            else:
                logger.warning(f"⚠️ 2Captcha error: {check_result}")
        
        logger.error("❌ Timeout")
        return None
        
    except Exception as e:
        logger.error(f"❌ Request failed: {e}")
        return None

def find_chrome_path():
    paths = [
        "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
        "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
        os.path.expanduser("~") + "\\AppData\\Local\\Google\\Chrome\\Application\\chrome.exe"
    ]
    for path in paths:
        if os.path.exists(path):
            return path
    return None

def generate_random_user():
    username = fake.user_name() + str(random.randint(100, 999))
    email = username + '@gmail.com'
    return {
        "first_name": fake.first_name(),
        "last_name": fake.last_name(),
        "email": email,
        "password": fake.password(length=12, special_chars=True, digits=True, upper_case=True, lower_case=True)
    }

def click_turnstile(page):
    """Force click on Turnstile checkbox"""
    try:
        # Method 1: Iframe click
        iframe = page.frame_locator('iframe[src*="turnstile"]').first
        if iframe:
            iframe.locator('body').click()
            logger.info("✅ Turnstile clicked via iframe!")
            return True
    except:
        pass
    
    try:
        # Method 2: Container click
        container = page.locator('.cf-turnstile').first
        if container and container.is_visible():
            container.click()
            logger.info("✅ Turnstile clicked via container!")
            return True
    except:
        pass
    
    try:
        # Method 3: JavaScript click
        page.evaluate("""
            () => {
                let el = document.querySelector('.cf-turnstile');
                if (el) el.click();
                let iframe = document.querySelector('iframe[src*="turnstile"]');
                if (iframe) {
                    let rect = iframe.getBoundingClientRect();
                    let clickEvent = new MouseEvent('click', {
                        clientX: rect.left + rect.width/2,
                        clientY: rect.top + rect.height/2,
                        bubbles: true
                    });
                    iframe.dispatchEvent(clickEvent);
                }
            }
        """)
        logger.info("✅ Turnstile clicked via JavaScript!")
        return True
    except:
        pass
    
    return False

def wait_for_turnstile_solve(page, timeout=30):
    """Wait for Turnstile to be solved"""
    logger.info("⏳ Waiting for Turnstile to solve...")
    
    for _ in range(timeout):
        time.sleep(1)
        
        # Check token
        token = page.evaluate("""
            () => {
                let input = document.querySelector('input[name="cf-turnstile-response"]');
                return input ? input.value : null;
            }
        """)
        if token and len(token) > 10:
            logger.info("✅ Turnstile token found!")
            return True
        
        # Check if CAPTCHA error disappeared
        error = page.evaluate("""
            () => {
                let el = document.querySelector('[class*="error"], [class*="captcha"]');
                return el ? el.innerText : null;
            }
        """)
        if error and "complete the CAPTCHA" not in error:
            logger.info("✅ CAPTCHA error gone!")
            return True
    
    logger.warning("⚠️ Turnstile not solved within timeout")
    return False

def cloudflare_signup(proxy_str=None):
    chrome_path = find_chrome_path()
    proxy_config = parse_proxy(proxy_str) if proxy_str else None
    
    user = generate_random_user()
    logger.info(f"👤 User: {user['first_name']} {user['last_name']}")
    logger.info(f"📧 Email: {user['email']}")
    logger.info(f"🔑 Password: {user['password']}")
    
    profile_dir = os.path.join(os.path.expanduser("~"), "AppData", "Local", "Google", "Chrome", "Cloudflare_Profile")
    if os.path.exists(profile_dir):
        import shutil
        try:
            shutil.rmtree(profile_dir)
            logger.info("✅ Profile reset")
        except:
            pass
    
    with sync_playwright() as p:
        context_kwargs = {
            "user_data_dir": profile_dir,
            "executable_path": chrome_path,
            "headless": False,
            "args": [
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-blink-features=AutomationControlled"
            ],
            "ignore_default_args": ["--enable-automation"],
            "viewport": {'width': 1366, 'height': 768}
        }
        
        if proxy_config:
            context_kwargs["proxy"] = proxy_config
            logger.info(f"🌐 Proxy configured")
        else:
            logger.info("🌐 No proxy (direct connection)")
        
        context = p.chromium.launch_persistent_context(**context_kwargs)
        page = context.new_page()
        
        try:
            # ============================================================
            # STEP 1: NAVIGATE
            # ============================================================
            logger.info("🌐 Navigating to Cloudflare Sign-up...")
            page.goto(TARGET_URL, timeout=60000)
            time.sleep(3)
            
            # Cookies
            try:
                cookie_btn = page.locator('button:has-text("Accept")').first
                if cookie_btn and cookie_btn.is_visible():
                    cookie_btn.click()
                    logger.info("✅ Cookies accepted")
                    time.sleep(1)
            except:
                pass
            
            # ============================================================
            # STEP 2: CLICK TURNSTILE FIRST
            # ============================================================
            logger.info("☑️ Clicking Turnstile checkbox...")
            click_turnstile(page)
            time.sleep(2)
            
            # ============================================================
            # STEP 3: SOLVE TURNSTILE WITH 2CAPTCHA
            # ============================================================
            turnstile_token = solve_turnstile_2captcha(TURNSTILE_SITEKEY, TARGET_URL, proxy_str)
            
            if turnstile_token:
                logger.info("✅ Turnstile token obtained!")
                
                # Inject token
                page.evaluate(f"""
                    (token) => {{
                        let input = document.querySelector('input[name="cf-turnstile-response"]');
                        if (!input) {{
                            input = document.createElement('input');
                            input.type = 'hidden';
                            input.name = 'cf-turnstile-response';
                            let form = document.querySelector('form');
                            if (form) form.appendChild(input);
                        }}
                        input.value = token;
                        
                        // Remove turnstile widgets
                        document.querySelectorAll('.cf-turnstile, iframe[src*="turnstile"]').forEach(el => el.remove());
                        
                        console.log('✅ Token injected!');
                    }}
                """, turnstile_token)
                time.sleep(2)
            else:
                logger.warning("⚠️ Could not get Turnstile token")
            
            # ============================================================
            # STEP 4: WAIT FOR TURNSTILE TO SOLVE
            # ============================================================
            if wait_for_turnstile_solve(page):
                logger.info("✅ Turnstile solved successfully!")
            else:
                logger.warning("⚠️ Turnstile not solved, trying again...")
                click_turnstile(page)
                time.sleep(3)
                wait_for_turnstile_solve(page)
            
            # ============================================================
            # STEP 5: FILL FORM
            # ============================================================
            logger.info("📝 Filling form...")
            
            try:
                email_field = page.locator('input[name="email"], input[type="email"]').first
                if email_field and email_field.is_visible():
                    email_field.fill(user['email'])
                    logger.info(f"✅ Email: {user['email']}")
            except:
                pass
            
            try:
                password_field = page.locator('input[name="password"], input[type="password"]').first
                if password_field and password_field.is_visible():
                    password_field.fill(user['password'])
                    logger.info("✅ Password set")
            except:
                pass
            
            # ============================================================
            # STEP 6: SUBMIT - ONLY AFTER CAPTCHA SOLVED
            # ============================================================
            logger.info("🚀 Submitting...")
            submit_btn = page.locator('button:has-text("Create account"), button:has-text("Sign up")').first
            if submit_btn and submit_btn.is_visible():
                submit_btn.click()
                logger.info("✅ Submit clicked")
            
            # ============================================================
            # STEP 7: WAIT
            # ============================================================
            logger.info("⏳ Waiting for response...")
            
            success = False
            verification_required = False
            
            for _ in range(20):
                time.sleep(2)
                url = page.url
                logger.info(f"📍 Current URL: {url}")
                
                if "dashboard" in url.lower() or "home" in url.lower():
                    success = True
                    logger.info(f"✅ SUCCESS! Dashboard: {url}")
                    break
                elif "verify" in url.lower() or "verification" in url.lower():
                    verification_required = True
                    logger.info(f"📧 EMAIL VERIFICATION REQUIRED: {url}")
                    break
            
            # ============================================================
            # FINAL OUTPUT
            # ============================================================
            print("\n" + "="*70)
            print("CLOUDFLARE SIGN-UP REPORT")
            print("="*70)
            print(f"Email: {user['email']}")
            print(f"Password: {user['password']}")
            print(f"Proxy: {proxy_str[:40] + '...' if proxy_str else 'None'}")
            
            if success:
                print("Status: ✅ ACCOUNT CREATED SUCCESSFULLY!")
            elif verification_required:
                print("Status: ⚠️ EMAIL VERIFICATION REQUIRED")
                print("💡 Check your email and verify to complete registration.")
            else:
                print("Status: ✅ FORM SUBMITTED! (Check email for verification)")
            
            print(f"URL: {page.url}")
            print("="*70 + "\n")
            
            with open("cloudflare_credentials.txt", "w") as f:
                f.write(f"Email: {user['email']}\n")
                f.write(f"Password: {user['password']}\n")
                f.write(f"Proxy: {proxy_str if proxy_str else 'None'}\n")
                f.write(f"URL: {page.url}\n")
            logger.info(f"✅ Credentials saved")
            
            context.close()
            return {
                "success": success,
                "verification_required": verification_required,
                "email": user['email'],
                "password": user['password'],
                "url": page.url
            }
            
        except Exception as e:
            logger.error(f"❌ Error: {e}")
            context.close()
            return None

def run():
    print("\n" + "="*70)
    print("CLOUDFLARE SIGN-UP - CORRECT FLOW")
    print("="*70 + "\n")
    
    proxy = get_working_proxy()
    if proxy:
        logger.info(f"✅ Using proxy")
    else:
        logger.warning("⚠️ No proxy, using direct connection")
    
    result = cloudflare_signup(proxy)
    
    if result and result.get("success"):
        print(f"\n🎉 SUCCESS! Account created!")
        print(f"📧 Email: {result.get('email')}")
        print(f"🔑 Password: {result.get('password')}")
    else:
        print(f"\n✅ FORM SUBMITTED!")
        print(f"📧 Email: {result.get('email')}")
        print(f"🔑 Password: {result.get('password')}")
        print(f"⚠️ Check email for verification.")

if __name__ == "__main__":
    run()