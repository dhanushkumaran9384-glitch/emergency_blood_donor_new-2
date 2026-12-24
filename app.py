# -*- coding: utf-8 -*-
import hashlib
import hmac
import json
import os
import re
import shutil
import db_compat as sqlite3
import threading
import time
from urllib.parse import quote_plus
from datetime import datetime, timedelta

from flask import Flask, render_template, request, redirect, url_for, session, flash, Response, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

try:
    from pywebpush import webpush, WebPushException
except Exception:  # pywebpush not installed: notifications are simply switched off
    webpush = None
    WebPushException = Exception

# Render sets the RENDER environment variable automatically.
ON_RENDER = bool(os.environ.get("RENDER"))

app = Flask(__name__)

_secret = os.environ.get("SECRET_KEY")
if not _secret:
    if ON_RENDER:
        print("WARNING: SECRET_KEY is not set. Set it in Render > Environment.")
        _db = os.environ.get("DATABASE_URL", "")
        _secret = hashlib.sha256(("session:" + _db).encode()).hexdigest() if _db else os.urandom(32).hex()
    else:
        _secret = "local-dev-secret-key"
app.secret_key = _secret

# Logged-in users stay logged in for a year on the same browser
app.permanent_session_lifetime = timedelta(days=365)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=ON_RENDER,
)

# On Render use a persistent disk path (e.g. /var/data/blood_donor.db) via DB_PATH
DB_NAME = os.environ.get("DB_PATH", "blood_donor.db")

# ---------- Admin settings (owner only) ----------
# The admin page is NOT linked anywhere on the website.
# Open it by typing the URL yourself:  http://127.0.0.1:5000/mgmt-7f3k9
ADMIN_PATH = "/" + os.environ.get("ADMIN_PATH", "mgmt-7f3k9").strip("/")
# Locally (not on Render) defaults to admin / admin123 for testing.
# On Render you MUST set ADMIN_USERNAME and ADMIN_PASSWORD in Environment.
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "" if ON_RENDER else "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "" if ON_RENDER else "admin123")

# ---------- Push notifications (set these 3 in Render > Environment) ----------
VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "").strip()
VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:admin@example.com").strip()
PUSH_ENABLED = bool(webpush and VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY)

# Emergency requests can only be created / edited by logged-in users
REQUIRE_LOGIN_FOR_EMERGENCY = False

# Testing aid: lets you Accept / Reject your OWN request so you can try the whole flow alone.
# ON automatically on your own computer, OFF on Render (the live site).
# To force it: set ALLOW_SELF_ACCEPT=1 (on) or ALLOW_SELF_ACCEPT=0 (off).
ALLOW_SELF_ACCEPT = os.environ.get("ALLOW_SELF_ACCEPT", "0" if ON_RENDER else "1") == "1"

SUPPORTED_LANGUAGES = ["ta", "en", "hi", "kn", "ml", "te"]
GMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9._%+-]+@gmail\.com$")

MESSAGES = {
    "ta": {
        "too_many_requests": "அதிக ரெக்வஸ்ட்கள். ஒரு மணி நேரம் கழித்து முயற்சிக்கவும் அல்லது லாகின் செய்யவும்.",
        "login_incorrect": "ஃபர்ஸ்ட் ஈமெயில் மற்றும் பாஸ்வேர்ட் சரியாகக் கொடுங்கள். ஈமெயில் அல்லது பாஸ்வேர்ட் தவறாக இருந்தால் லாகின் ஆகாது.",
        "gmail_already_used": "இந்த ஈமெயில் ஏற்கனவே பயன்படுத்தப்பட்டுவிட்டது. ஒரு ஈமெயிலை ஒரு முறை மட்டுமே பயன்படுத்த முடியும்.",
        "login_success": "வெற்றிகரமாக லாகின் ஆகிவிட்டது! இப்போது ரெஜிஸ்டர் செய்யலாம்.",
        "logout_success": "லாக்அவுட் செய்யப்பட்டது.",
        "login_before_register": "ஃபர்ஸ்ட் லாகின் பண்ணிட்டு வாங்க, அப்புறம் ரெஜிஸ்டர் பண்ணிக்கலாம்.",
        "already_registered_go_find": "நீங்கள் ஏற்கனவே ரெஜிஸ்டர் செய்துவிட்டீர்கள்! மீண்டும் ரெஜிஸ்டர் செய்யத் தேவையில்லை; நேரடியாக Find Blood-ஐப் பயன்படுத்தலாம்.",
        "mobile_10_digits": "மொபைல் நம்பர் சரியாக 10 இலக்கங்கள் (digits) இருக்க வேண்டும்.",
        "mobile_already_registered": "மொபைல் நம்பர் ஏற்கனவே இருக்கு (Mobile number already exists). ஒரு மொபைல் நம்பரை ஒரு முறை மட்டுமே பயன்படுத்த முடியும்.",
        "gmail_already_registered_donor": "இந்த ஈமெயில் ஏற்கனவே ரெஜிஸ்டர் செய்யப்பட்டுவிட்டது. அட்மின் டெலீட் செய்தால் மட்டுமே மீண்டும் பயன்படுத்த முடியும்.",
        "fill_all_fields": "அனைத்து விவரங்களையும் நிரப்பவும்.",
        "age_range_error": "வயது 18 முதல் 65-க்குள் இருக்க வேண்டும்.",
        "agree_required": "Confirm செய்வதற்கு முன் 'Agree all conditions' என்பதை டிக் செய்யவும்.",
        "donor_registered": "ரத்த தானி வெற்றிகரமாக ரெஜிஸ்டர் செய்யப்பட்டுவிட்டார்!",
        "invalid_admin_mobile": "Admin / Attendant மொபைல் நம்பர் சரியாக 10 இலக்கங்கள் இருக்க வேண்டும்.",
        "invalid_patient_age": "சரியான Patient Age கொடுக்கவும்.",
        "invalid_units": "எத்தனை Units தேவை என்பதை சரியாக கொடுக்கவும்.",
        "emergency_confirmed": "எமர்ஜென்சி ரெக்வஸ்ட் Confirm செய்யப்பட்டது! லாகின் செய்த {count} பயனர்களுக்கு அலர்ட் அனுப்பப்பட்டுள்ளது.",
        "login_for_alerts": "உங்களுக்கு வந்த Emergency Alerts பார்க்க முதலில் Login செய்யவும்.",
        "request_not_found": "ரெக்வஸ்ட் கிடைக்கவில்லை.",
        "register_before_accept": "Accept செய்ய முதலில் டோனர் ரெஜிஸ்டர் செய்யுங்க. அப்போதான் உங்க விவரம் அனுப்ப முடியும்.",
        "already_accepted_other": "இந்த எமர்ஜென்சி ரெக்வஸ்ட்டை வேறொருவர் ஏற்கனவே Accept செய்துவிட்டார்.",
        "accepted_success": "நீங்கள் Accept செய்துவிட்டீர்கள்! ஹாஸ்பிடல் விவரங்கள் மற்றும் நம்பர் கீழே காட்டப்பட்டுள்ளது.",
        "rejected_success": "நீங்கள் Reject செய்துவிட்டீர்கள்.",
        "admin_login_success": "Admin Login வெற்றிகரமாக முடிந்தது.",
        "admin_login_failed": "தவறான Admin Username அல்லது Password.",
        "admin_logout_success": "Admin Logout செய்யப்பட்டது.",
        "admin_auth_required": "Admin அனுமதி தேவை.",
        "donor_deleted": "ரெஜிஸ்ட்ரேஷன் மற்றும் அதனுடன் இணைக்கப்பட்ட ஈமெயில் டெலீட் செய்யப்பட்டது. இப்போது மீண்டும் பயன்படுத்தலாம்.",
        "user_deleted": "ஈமெயில் / User பதிவு முழுமையாக டெலீட் செய்யப்பட்டது. இப்போது மீண்டும் இந்த ஈமெயிலைப் பயன்படுத்தலாம்.",
        "request_deleted": "Emergency Contact பதிவு டெலீட் செய்யப்பட்டது.",
        "email_incorrect": "Email தவறு (Email incorrect). இந்த ஈமெயிலில் அக்கவுண்ட் இல்லை.",
        "mobile_incorrect": "மொபைல் நம்பர் தவறு (Mobile incorrect). இந்த ஈமெயிலுக்கு வேறு மொபைல் நம்பர் பதிவாகியிருக்கு.",
        "password_incorrect": "Password தவறு (Password incorrect).",
        "email_exists": "இந்த ஈமெயில் ஏற்கனவே லாகின் / ரெஜிஸ்டர் ஆகிவிட்டது (Email already registered). லாகின் பண்ணுங்க.",
        "invalid_email_format": "சரியான Gmail முகவரி கொடுக்கவும் (example@gmail.com).",
        "password_short": "பாஸ்வேர்ட் குறைந்தது 6 எழுத்துகள் இருக்க வேண்டும்.",
        "password_mismatch": "இரண்டு பாஸ்வேர்டும் ஒரே மாதிரி இல்லை.",
        "signup_success": "அக்கவுண்ட் உருவாக்கப்பட்டது! இப்போது ரெஜிஸ்டர் செய்யலாம்.",
        "login_required_emergency": "எமர்ஜென்சி ரெக்வஸ்ட் போடவும் எடிட் பண்ணவும் முதலில் லாகின் பண்ணுங்க.",
        "edit_success": "எமர்ஜென்சி காண்டாக்ட் அப்டேட் செய்யப்பட்டது.",
        "edit_not_allowed": "இந்த ரெக்வஸ்ட்டை போட்டவர் மட்டுமே எடிட் பண்ண முடியும்.",
        "admin_locked": "அதிக தவறான முயற்சிகள். 10 நிமிடம் கழித்து முயற்சிக்கவும்.",
        "admin_disabled": "Admin password சர்வரில் செட் செய்யப்படவில்லை.",
    },
    "en": {
        "too_many_requests": "Too many requests. Try again in an hour, or login.",
        "login_incorrect": "Incorrect! Please enter a valid Gmail and matching password.",
        "gmail_already_used": "Incorrect! This email is already used. One email can be used only once.",
        "login_success": "Logged in successfully! You can register now.",
        "logout_success": "Logged out successfully.",
        "login_before_register": "First login and come back, then you can register.",
        "already_registered_go_find": "You are already registered! You can directly use Find Blood.",
        "mobile_10_digits": "Mobile number must be exactly 10 digits.",
        "mobile_already_registered": "Mobile number already exists. One mobile number can be used only once.",
        "gmail_already_registered_donor": "This email is already registered. It can be used again only after Admin deletes it.",
        "fill_all_fields": "Please fill in all required details.",
        "age_range_error": "Age must be between 18 and 65.",
        "agree_required": "Please check 'Agree all conditions' before confirming.",
        "donor_registered": "Blood donor registered successfully!",
        "invalid_admin_mobile": "Admin / Attendant mobile number must be exactly 10 digits.",
        "invalid_patient_age": "Please enter a valid patient age.",
        "invalid_units": "Please enter valid units needed.",
        "emergency_confirmed": "Emergency request confirmed! Alert sent to {count} logged-in users.",
        "login_for_alerts": "Please Login to view and respond to Emergency Alerts.",
        "request_not_found": "Emergency request not found.",
        "register_before_accept": "Please register as a donor first so your details can be shared when you accept.",
        "already_accepted_other": "This emergency request has already been accepted by someone else.",
        "accepted_success": "You accepted the request! Hospital details and contact are shown below.",
        "rejected_success": "You rejected the request.",
        "admin_login_success": "Admin login successful.",
        "admin_login_failed": "Invalid Admin Username or Password.",
        "admin_logout_success": "Admin logged out.",
        "admin_auth_required": "Admin authorization required.",
        "donor_deleted": "Registration and linked email deleted. You can use them again now.",
        "user_deleted": "Email / User record deleted completely. You can use this email again now.",
        "request_deleted": "Emergency contact request deleted.",
        "email_incorrect": "Email incorrect. No account exists with this email.",
        "mobile_incorrect": "Mobile number incorrect. A different mobile number is registered with this email.",
        "password_incorrect": "Password incorrect.",
        "email_exists": "This email is already registered. Please login instead.",
        "invalid_email_format": "Please enter a valid Gmail address (example@gmail.com).",
        "password_short": "Password must be at least 6 characters.",
        "password_mismatch": "The two passwords do not match.",
        "signup_success": "Account created! You can register as a donor now.",
        "login_required_emergency": "Please login first to create or edit an emergency request.",
        "edit_success": "Emergency contact updated.",
        "edit_not_allowed": "Only the person who created this request can edit it.",
        "admin_locked": "Too many failed attempts. Try again after 10 minutes.",
        "admin_disabled": "Admin password is not configured on the server.",
    },
    "hi": {
        "email_exists": "यह ईमेल पहले से रजिस्टर है। कृपया लॉगिन करें।",
        "invalid_email_format": "कृपया सही Gmail पता दें (example@gmail.com)।",
        "password_short": "पासवर्ड कम से कम 6 अक्षर का होना चाहिए।",
        "password_mismatch": "दोनों पासवर्ड एक जैसे नहीं हैं।",
        "signup_success": "खाता बन गया! अब आप रजिस्टर कर सकते हैं।",
        "login_incorrect": "Incorrect! ईमेल या पासवर्ड गलत है।",
        "gmail_already_used": "Incorrect! यह ईमेल पहले से उपयोग किया जा चुका है।",
        "login_success": "सफलतापूर्वक लॉगिन हो गया! अब आप रजिस्टर कर सकते हैं।",
        "logout_success": "लॉगआउट सफल रहा।",
        "login_before_register": "पहले लॉगिन करें, उसके बाद ही रजिस्टर कर सकते हैं।",
        "already_registered_go_find": "आप पहले से रजिस्टर हैं! सीधे Find Blood का उपयोग करें।",
        "mobile_10_digits": "मोबाइल नंबर ठीक 10 अंकों का होना चाहिए।",
        "mobile_already_registered": "मोबाइल नंबर पहले से मौजूद है। एक नंबर का उपयोग केवल एक बार हो सकता है।",
        "gmail_already_registered_donor": "यह ईमेल पहले से रजिस्टर है। एडमिन द्वारा हटाने के बाद ही दोबारा उपयोग किया जा सकता है।",
        "fill_all_fields": "कृपया सभी विवरण भरें।",
        "age_range_error": "उम्र 18 से 65 के बीच होनी चाहिए।",
        "agree_required": "कन्फर्म करने से पहले 'Agree all conditions' पर टिक करें।",
        "donor_registered": "रक्तदाता सफलतापूर्वक रजिस्टर हो गया!",
        "invalid_admin_mobile": "एडमिन / अटेंडेंट मोबाइल नंबर ठीक 10 अंकों का होना चाहिए।",
        "invalid_patient_age": "कृपया मरीज की सही उम्र दर्ज करें।",
        "invalid_units": "कृपया आवश्यक यूनिट्स सही से दर्ज करें।",
        "emergency_confirmed": "इमरजेंसी अनुरोध कन्फर्म हो गया! {count} लॉगिन उपयोगकर्ताओं को अलर्ट भेजा गया है।",
        "login_for_alerts": "इमरजेंसी अलर्ट देखने और जवाब देने के लिए कृपया लॉगिन करें।",
        "request_not_found": "अनुरोध नहीं मिला।",
        "register_before_accept": "स्वीकार करने से पहले दाता के रूप में रजिस्टर करें, ताकि आपका विवरण भेजा जा सके।",
        "already_accepted_other": "यह इमरजेंसी अनुरोध पहले ही किसी अन्य द्वारा स्वीकार किया जा चुका है।",
        "accepted_success": "आपने अनुरोध स्वीकार कर लिया है! अस्पताल विवरण और नंबर नीचे दिए गए हैं।",
        "rejected_success": "आपने अनुरोध अस्वीकार कर दिया है।",
        "admin_login_success": "एडमिन लॉगिन सफल रहा।",
        "admin_login_failed": "गलत एडमिन यूज़रनेम या पासवर्ड।",
        "admin_logout_success": "एडमिन लॉगआउट हो गया।",
        "admin_auth_required": "एडमिन अनुमति आवश्यक है।",
        "donor_deleted": "रजिस्ट्रेशन और जुड़ा ईमेल हटा दिया गया। अब फिर से उपयोग कर सकते हैं।",
        "user_deleted": "ईमेल रिकॉर्ड हटा दिया गया। अब इस ईमेल का फिर से उपयोग कर सकते हैं।",
        "request_deleted": "इमरजेंसी संपर्क अनुरोध हटा दिया गया।",
        "email_incorrect": "ईमेल गलत है। इस ईमेल से कोई खाता नहीं है।",
        "mobile_incorrect": "मोबाइल नंबर गलत है। इस ईमेल के साथ दूसरा मोबाइल नंबर रजिस्टर है।",
        "password_incorrect": "पासवर्ड गलत है।",
        "login_required_emergency": "इमरजेंसी अनुरोध बनाने या बदलने के लिए पहले लॉगिन करें।",
        "edit_success": "इमरजेंसी संपर्क अपडेट हो गया।",
        "edit_not_allowed": "केवल अनुरोध बनाने वाला ही इसे बदल सकता है।",
    },
    "kn": {
        "email_exists": "ಈ ಇಮೇಲ್ ಈಗಾಗಲೇ ನೋಂದಾಯಿಸಲಾಗಿದೆ. ದಯವಿಟ್ಟು ಲಾಗಿನ್ ಮಾಡಿ.",
        "invalid_email_format": "ದಯವಿಟ್ಟು ಸರಿಯಾದ Gmail ವಿಳಾಸ ನೀಡಿ (example@gmail.com).",
        "password_short": "ಪಾಸ್‌ವರ್ಡ್ ಕನಿಷ್ಠ 6 ಅಕ್ಷರಗಳಿರಬೇಕು.",
        "password_mismatch": "ಎರಡೂ ಪಾಸ್‌ವರ್ಡ್‌ಗಳು ಹೊಂದುತ್ತಿಲ್ಲ.",
        "signup_success": "ಖಾತೆ ರಚಿಸಲಾಗಿದೆ! ಈಗ ನೋಂದಾಯಿಸಬಹುದು.",
        "login_incorrect": "Incorrect! ಇಮೇಲ್ ಅಥವಾ ಪಾಸ್‌ವರ್ಡ್ ತಪ್ಪಾಗಿದೆ.",
        "gmail_already_used": "Incorrect! ಈ ಇಮೇಲ್ ಈಗಾಗಲೇ ಬಳಸಲಾಗಿದೆ.",
        "login_success": "ಯಶಸ್ವಿಯಾಗಿ ಲಾಗಿನ್ ಆಗಿದೆ! ಈಗ ನೋಂದಾಯಿಸಬಹುದು.",
        "logout_success": "ಲಾಗ್‌ಔಟ್ ಆಗಿದೆ.",
        "login_before_register": "ಮೊದಲು ಲಾಗಿನ್ ಮಾಡಿ, ನಂತರ ನೋಂದಾಯಿಸಬಹುದು.",
        "already_registered_go_find": "ನೀವು ಈಗಾಗಲೇ ನೋಂದಾಯಿಸಿದ್ದೀರಿ! ನೇರವಾಗಿ Find Blood ಬಳಸಿ.",
        "mobile_10_digits": "ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ನಿಖರವಾಗಿ 10 ಅಂಕೆಗಳಾಗಿರಬೇಕು.",
        "mobile_already_registered": "ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ಈಗಾಗಲೇ ಅಸ್ತಿತ್ವದಲ್ಲಿದೆ. ಒಂದು ಸಂಖ್ಯೆಯನ್ನು ಒಮ್ಮೆ ಮಾತ್ರ ಬಳಸಬಹುದು.",
        "gmail_already_registered_donor": "ಈ ಇಮೇಲ್ ಈಗಾಗಲೇ ನೋಂದಾಯಿಸಲಾಗಿದೆ.",
        "fill_all_fields": "ದಯವಿಟ್ಟು ಎಲ್ಲಾ ವಿವರಗಳನ್ನು ಭರ್ತಿ ಮಾಡಿ.",
        "age_range_error": "ವಯಸ್ಸು 18 ರಿಂದ 65 ರ ನಡುವೆ ಇರಬೇಕು.",
        "agree_required": "ಖಚಿತಪಡಿಸುವ ಮೊದಲು 'Agree all conditions' ಟಿಕ್ ಮಾಡಿ.",
        "donor_registered": "ರಕ್ತದಾನಿ ಯಶಸ್ವಿಯಾಗಿ ನೋಂದಾಯಿಸಲ್ಪಟ್ಟಿದ್ದಾರೆ!",
        "invalid_admin_mobile": "ಅಡ್ಮಿನ್ / ಅಟೆಂಡೆಂಟ್ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ನಿಖರವಾಗಿ 10 ಅಂಕೆಗಳಾಗಿರಬೇಕು.",
        "invalid_patient_age": "ದಯವಿಟ್ಟು ಸರಿಯಾದ ರೋಗಿಯ ವಯಸ್ಸನ್ನು ನಮೂದಿಸಿ.",
        "invalid_units": "ದಯವಿಟ್ಟು ಅಗತ್ಯವಿರುವ ಯೂನಿಟ್‌ಗಳನ್ನು ಸರಿಯಾಗಿ ನಮೂದಿಸಿ.",
        "emergency_confirmed": "ತುರ್ತು ಮನವಿ ಖಚಿತಪಡಿಸಲಾಗಿದೆ!",
        "login_for_alerts": "ತುರ್ತು ಎಚ್ಚರಿಕೆಗಳನ್ನು ನೋಡಲು ದಯವಿಟ್ಟು ಲಾಗಿನ್ ಮಾಡಿ.",
        "request_not_found": "ಮನವಿ ಕಂಡುಬಂದಿಲ್ಲ.",
        "register_before_accept": "ಒಪ್ಪಿಕೊಳ್ಳುವ ಮೊದಲು ದಾನಿಯಾಗಿ ನೋಂದಾಯಿಸಿ, ಆಗ ನಿಮ್ಮ ವಿವರಗಳನ್ನು ಕಳುಹಿಸಬಹುದು.",
        "already_accepted_other": "ಈ ತುರ್ತು ಮನವಿಯನ್ನು ಈಗಾಗಲೇ ಬೇರೊಬ್ಬರು ಒಪ್ಪಿಕೊಂಡಿದ್ದಾರೆ.",
        "accepted_success": "ನೀವು ಮನವಿಯನ್ನು ಒಪ್ಪಿಕೊಂಡಿದ್ದೀರಿ!",
        "rejected_success": "ನೀವು ಮನವಿಯನ್ನು ತಿರಸ್ಕರಿಸಿದ್ದೀರಿ.",
        "admin_login_success": "ಅಡ್ಮಿನ್ ಲಾಗಿನ್ ಯಶಸ್ವಿಯಾಗಿದೆ.",
        "admin_login_failed": "ತಪ್ಪಾದ ಅಡ್ಮಿನ್ ಬಳಕೆದಾರಹೆಸರು ಅಥವಾ ಪಾಸ್‌ವರ್ಡ್.",
        "admin_logout_success": "ಅಡ್ಮಿನ್ ಲಾಗ್‌ಔಟ್ ಆಗಿದೆ.",
        "admin_auth_required": "ಅಡ್ಮಿನ್ ಅನುಮತಿ ಅಗತ್ಯವಿದೆ.",
        "donor_deleted": "ನೋಂದಣಿ ಮತ್ತು ಸಂಬಂಧಿತ ಇಮೇಲ್ ಅಳಿಸಲಾಗಿದೆ.",
        "user_deleted": "ಇಮೇಲ್ ದಾಖಲೆಯನ್ನು ಅಳಿಸಲಾಗಿದೆ.",
        "request_deleted": "ತುರ್ತು ಸಂಪರ್ಕ ಮನವಿಯನ್ನು ಅಳಿಸಲಾಗಿದೆ.",
        "email_incorrect": "ಇಮೇಲ್ ತಪ್ಪಾಗಿದೆ. ಈ ಇಮೇಲ್‌ನೊಂದಿಗೆ ಖಾತೆ ಇಲ್ಲ.",
        "mobile_incorrect": "ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ತಪ್ಪಾಗಿದೆ. ಈ ಇಮೇಲ್‌ಗೆ ಬೇರೆ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ನೋಂದಾಯಿಸಲಾಗಿದೆ.",
        "password_incorrect": "ಪಾಸ್‌ವರ್ಡ್ ತಪ್ಪಾಗಿದೆ.",
        "login_required_emergency": "ತುರ್ತು ಮನವಿ ಸೇರಿಸಲು ಅಥವಾ ಸಂಪಾದಿಸಲು ಮೊದಲು ಲಾಗಿನ್ ಮಾಡಿ.",
        "edit_success": "ತುರ್ತು ಸಂಪರ್ಕ ನವೀಕರಿಸಲಾಗಿದೆ.",
        "edit_not_allowed": "ಮನವಿ ಸೇರಿಸಿದವರು ಮಾತ್ರ ಸಂಪಾದಿಸಬಹುದು.",
    },
    "ml": {
        "email_exists": "ഈ ഇമെയിൽ ഇതിനകം രജിസ്റ്റർ ചെയ്തിട്ടുണ്ട്. ദയവായി ലോഗിൻ ചെയ്യുക.",
        "invalid_email_format": "ദയവായി ശരിയായ Gmail വിലാസം നൽകുക (example@gmail.com).",
        "password_short": "പാസ്‌വേഡ് കുറഞ്ഞത് 6 അക്ഷരങ്ങൾ വേണം.",
        "password_mismatch": "രണ്ട് പാസ്‌വേഡുകളും ഒരുപോലെയല്ല.",
        "signup_success": "അക്കൗണ്ട് സൃഷ്ടിച്ചു! ഇനി രജിസ്റ്റർ ചെയ്യാം.",
        "login_incorrect": "Incorrect! ഇമെയിൽ അല്ലെങ്കിൽ പാസ്‌വേഡ് തെറ്റാണ്.",
        "gmail_already_used": "Incorrect! ഈ ഇമെയിൽ ഇതിനകം ഉപയോഗിച്ചു കഴിഞ്ഞു.",
        "login_success": "വിജയകരമായി ലോഗിൻ ചെയ്തു! ഇനി രജിസ്റ്റർ ചെയ്യാം.",
        "logout_success": "ലോഗ്ഔട്ട് ചെയ്തു.",
        "login_before_register": "ആദ്യം ലോഗിൻ ചെയ്യുക, അതിനുശേഷം രജിസ്റ്റർ ചെയ്യാം.",
        "already_registered_go_find": "നിങ്ങൾ ഇതിനകം രജിസ്റ്റർ ചെയ്തിട്ടുണ്ട്! നേരിട്ട് Find Blood ഉപയോഗിക്കാം.",
        "mobile_10_digits": "മൊബൈൽ നമ്പർ കൃത്യമായി 10 അക്കങ്ങളായിരിക്കണം.",
        "mobile_already_registered": "മൊബൈൽ നമ്പർ ഇതിനകം നിലവിലുണ്ട്. ഒരു നമ്പർ ഒരിക്കൽ മാത്രമേ ഉപയോഗിക്കാൻ കഴിയൂ.",
        "gmail_already_registered_donor": "ഈ ഇമെയിൽ ഇതിനകം രജിസ്റ്റർ ചെയ്തിട്ടുണ്ട്.",
        "fill_all_fields": "ദയവായി എല്ലാ വിവരങ്ങളും പൂരിപ്പിക്കുക.",
        "age_range_error": "പ്രായം 18-നും 65-നും ഇടയിലായിരിക്കണം.",
        "agree_required": "സ്ഥിരീകരിക്കുന്നതിന് മുമ്പ് 'Agree all conditions' ടിക്ക് ചെയ്യുക.",
        "donor_registered": "രക്തദാതാവ് വിജയകരമായി രജിസ്റ്റർ ചെയ്തു!",
        "invalid_admin_mobile": "അഡ്മിൻ / അറ്റൻഡന്റ് മൊബൈൽ നമ്പർ കൃത്യമായി 10 അക്കങ്ങളായിരിക്കണം.",
        "invalid_patient_age": "ദയവായി രോഗിയുടെ ശരിയായ പ്രായം നൽകുക.",
        "invalid_units": "ദയവായി ആവശ്യമായ യൂണിറ്റുകൾ ശരിയായി നൽകുക.",
        "emergency_confirmed": "എമർജൻസി അഭ്യർത്ഥന സ്ഥിരീകരിച്ചു!",
        "login_for_alerts": "എമർജൻസി അലർട്ടുകൾ കാണാൻ ദയവായി ലോഗിൻ ചെയ്യുക.",
        "request_not_found": "അഭ്യർത്ഥന കണ്ടെത്താനായില്ല.",
        "register_before_accept": "സ്വീകരിക്കുന്നതിന് മുമ്പ് ദാതാവായി രജിസ്റ്റർ ചെയ്യുക, എങ്കിലേ നിങ്ങളുടെ വിവരങ്ങൾ അയയ്ക്കാൻ കഴിയൂ.",
        "already_accepted_other": "ഈ എമർജൻസി അഭ്യർത്ഥന മറ്റൊരാൾ ഇതിനകം സ്വീകരിച്ചു.",
        "accepted_success": "നിങ്ങൾ അഭ്യർത്ഥന സ്വീകരിച്ചു!",
        "rejected_success": "നിങ്ങൾ അഭ്യർത്ഥന നിരസിച്ചു.",
        "admin_login_success": "അഡ്മിൻ ലോഗിൻ വിജയകരമായി.",
        "admin_login_failed": "തെറ്റായ അഡ്മിൻ യൂസർനെയിം അല്ലെങ്കിൽ പാസ്‌വേഡ്.",
        "admin_logout_success": "അഡ്മിൻ ലോഗ്ഔട്ട് ചെയ്തു.",
        "admin_auth_required": "അഡ്മിൻ അനുമതി ആവശ്യമാണ്.",
        "donor_deleted": "രജിസ്ട്രേഷനും ബന്ധപ്പെട്ട ഇമെയിലും ഇല്ലാതാക്കി.",
        "user_deleted": "ഇമെയിൽ വിവരം പൂർണ്ണമായി ഇല്ലാതാക്കി.",
        "request_deleted": "എമർജൻസി കോൺടാക്ട് അഭ്യർത്ഥന ഇല്ലാതാക്കി.",
        "email_incorrect": "ഇമെയിൽ തെറ്റാണ്. ഈ ഇമെയിലിൽ അക്കൗണ്ട് ഇല്ല.",
        "mobile_incorrect": "മൊബൈൽ നമ്പർ തെറ്റാണ്. ഈ ഇമെയിലിൽ മറ്റൊരു മൊബൈൽ നമ്പർ രജിസ്റ്റർ ചെയ്തിട്ടുണ്ട്.",
        "password_incorrect": "പാസ്‌വേഡ് തെറ്റാണ്.",
        "login_required_emergency": "എമർജൻസി അഭ്യർത്ഥന ചേർക്കാനോ എഡിറ്റ് ചെയ്യാനോ ആദ്യം ലോഗിൻ ചെയ്യുക.",
        "edit_success": "എമർജൻസി കോൺടാക്ട് അപ്ഡേറ്റ് ചെയ്തു.",
        "edit_not_allowed": "അഭ്യർത്ഥന ചേർത്തയാൾക്ക് മാത്രമേ എഡിറ്റ് ചെയ്യാൻ കഴിയൂ.",
    },
    "te": {
        "email_exists": "ఈ ఈమెయిల్ ఇప్పటికే రిజిస్టర్ అయింది. దయచేసి లాగిన్ చేయండి.",
        "invalid_email_format": "దయచేసి సరైన Gmail చిరునామా ఇవ్వండి (example@gmail.com).",
        "password_short": "పాస్‌వర్డ్ కనీసం 6 అక్షరాలు ఉండాలి.",
        "password_mismatch": "రెండు పాస్‌వర్డ్‌లు సరిపోలడం లేదు.",
        "signup_success": "ఖాతా సృష్టించబడింది! ఇప్పుడు రిజిస్టర్ చేసుకోవచ్చు.",
        "login_incorrect": "Incorrect! ఈమెయిల్ లేదా పాస్‌వర్డ్ తప్పు.",
        "gmail_already_used": "Incorrect! ఈ ఈమెయిల్ ఇప్పటికే ఉపయోగించబడింది.",
        "login_success": "విజయవంతంగా లాగిన్ అయ్యారు! ఇప్పుడు రిజిస్టర్ చేసుకోవచ్చు.",
        "logout_success": "లాగ్‌అవుట్ పూర్తయింది.",
        "login_before_register": "ముందుగా లాగిన్ చేయండి, ఆ తర్వాతే రిజిస్టర్ చేయగలరు.",
        "already_registered_go_find": "మీరు ఇప్పటికే రిజిస్టర్ అయ్యారు! నేరుగా Find Blood ఉపయోగించవచ్చు.",
        "mobile_10_digits": "మొబైల్ నంబర్ ఖచ్చితంగా 10 అంకెలు ఉండాలి.",
        "mobile_already_registered": "మొబైల్ నంబర్ ఇప్పటికే ఉంది. ఒక నంబర్‌ను ఒక్కసారి మాత్రమే ఉపయోగించవచ్చు.",
        "gmail_already_registered_donor": "ఈ ఈమెయిల్ ఇప్పటికే రిజిస్టర్ అయింది.",
        "fill_all_fields": "దయచేసి అన్ని వివరాలను పూరించండి.",
        "age_range_error": "వయస్సు 18 నుండి 65 మధ్య ఉండాలి.",
        "agree_required": "కన్ఫర్మ్ చేసే ముందు 'Agree all conditions' టిక్ చేయండి.",
        "donor_registered": "రక్తదాత విజయవంతంగా రిజిస్టర్ అయ్యారు!",
        "invalid_admin_mobile": "అడ్మిన్ / అటెండెంట్ మొబైల్ నంబర్ ఖచ్చితంగా 10 అంకెలు ఉండాలి.",
        "invalid_patient_age": "దయచేసి రోగి సరైన వయస్సును నమోదు చేయండి.",
        "invalid_units": "దయచేసి అవసరమైన యూనిట్లను సరిగ్గా నమోదు చేయండి.",
        "emergency_confirmed": "ఎమర్జెన్సీ అభ్యర్థన కన్ఫర్మ్ చేయబడింది!",
        "login_for_alerts": "ఎమర్జెన్సీ అలర్ట్‌లు చూడటానికి దయచేసి లాగిన్ చేయండి.",
        "request_not_found": "అభ్యర్థన కనుగొనబడలేదు.",
        "register_before_accept": "అంగీకరించే ముందు దాతగా నమోదు చేసుకోండి, అప్పుడే మీ వివరాలు పంపగలము.",
        "already_accepted_other": "ఈ ఎమర్జెన్సీ అభ్యర్థనను ఇప్పటికే మరొకరు అంగీకరించారు.",
        "accepted_success": "మీరు అభ్యర్థనను అంగీకరించారు!",
        "rejected_success": "మీరు అభ్యర్థనను తిరస్కరించారు.",
        "admin_login_success": "అడ్మిన్ లాగిన్ విజయవంతమైంది.",
        "admin_login_failed": "తప్పుడు అడ్మిన్ యూజర్‌నేమ్ లేదా పాస్‌వర్డ్.",
        "admin_logout_success": "అడ్మిన్ లాగ్‌అవుట్ అయ్యారు.",
        "admin_auth_required": "అడ్మిన్ అనుమతి అవసరం.",
        "donor_deleted": "రిజిస్ట్రేషన్ మరియు సంబంధిత ఈమెయిల్ తొలగించబడింది.",
        "user_deleted": "ఈమెయిల్ రికార్డు పూర్తిగా తొలగించబడింది.",
        "request_deleted": "ఎమర్జెన్సీ కాంటాక్ట్ అభ్యర్థన తొలగించబడింది.",
        "email_incorrect": "ఈమెయిల్ తప్పు. ఈ ఈమెయిల్‌తో ఖాతా లేదు.",
        "mobile_incorrect": "మొబైల్ నంబర్ తప్పు. ఈ ఈమెయిల్‌కు వేరే మొబైల్ నంబర్ నమోదైంది.",
        "password_incorrect": "పాస్‌వర్డ్ తప్పు.",
        "login_required_emergency": "ఎమర్జెన్సీ అభ్యర్థన చేర్చడానికి లేదా మార్చడానికి ముందుగా లాగిన్ చేయండి.",
        "edit_success": "ఎమర్జెన్సీ కాంటాక్ట్ అప్‌డేట్ అయింది.",
        "edit_not_allowed": "అభ్యర్థన చేర్చిన వారు మాత్రమే మార్చగలరు.",
    },
}


def get_current_lang():
    lang = session.get("lang", "ta")
    return lang if lang in SUPPORTED_LANGUAGES else "ta"


def tr(key, **kwargs):
    # If a message is missing in the chosen language, fall back to English
    lang = get_current_lang()
    template = MESSAGES.get(lang, MESSAGES["ta"]).get(key) or MESSAGES["en"].get(key, key)
    return template.format(**kwargs) if kwargs else template


def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def _create_all_tables(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            donor_id INTEGER,
            mobile TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS donors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            mobile TEXT UNIQUE NOT NULL,
            age INTEGER NOT NULL,
            blood_group TEXT NOT NULL,
            city TEXT NOT NULL,
            agreed INTEGER NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS emergency_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_name TEXT NOT NULL,
            patient_age INTEGER NOT NULL,
            purpose TEXT NOT NULL,
            blood_group TEXT NOT NULL,
            units INTEGER NOT NULL,
            admin_mobile TEXT NOT NULL,
            hospital_name TEXT NOT NULL,
            hospital_location TEXT NOT NULL,
            req_date TEXT NOT NULL,
            req_time TEXT NOT NULL,
            status TEXT DEFAULT 'OPEN',
            accepted_user_email TEXT,
            accepted_donor_name TEXT,
            accepted_donor_mobile TEXT,
            accepted_donor_age TEXT,
            accepted_donor_city TEXT,
            accepted_donor_blood_group TEXT,
            owner_email TEXT,
            hospital_lat REAL,
            hospital_lng REAL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS push_subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_email TEXT NOT NULL,
            endpoint TEXT UNIQUE NOT NULL,
            p256dh TEXT NOT NULL,
            auth TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_request_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL,
            user_email TEXT NOT NULL,
            response_status TEXT NOT NULL,
            UNIQUE(request_id, user_email)
        )
    """)


def init_db():
    if os.path.exists(DB_NAME):
        try:
            test_conn = sqlite3.connect(DB_NAME)
            test_cur = test_conn.cursor()
            donor_cols = {r[1] for r in test_cur.execute("PRAGMA table_info(donors)").fetchall()}
            req_cols = {r[1] for r in test_cur.execute("PRAGMA table_info(emergency_requests)").fetchall()}
            test_conn.close()

            required_donor = {"name", "mobile", "age", "blood_group", "city", "agreed"}
            required_req = {
                "patient_name", "patient_age", "purpose", "blood_group", "units",
                "admin_mobile", "hospital_name", "hospital_location", "req_date",
                "req_time", "status", "accepted_user_email", "accepted_donor_name",
                "accepted_donor_mobile", "accepted_donor_age", "accepted_donor_city",
                "accepted_donor_blood_group"
            }
            if not required_donor.issubset(donor_cols) or not required_req.issubset(req_cols):
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                shutil.move(DB_NAME, f"{DB_NAME}.bak_{stamp}")
        except Exception:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            try:
                shutil.move(DB_NAME, f"{DB_NAME}.bak_{stamp}")
            except Exception:
                pass

    conn = get_db_connection()
    cursor = conn.cursor()
    _create_all_tables(cursor)

    # Upgrade an older database: add owner_email without losing any data
    req_cols_now = {r[1] for r in cursor.execute("PRAGMA table_info(emergency_requests)").fetchall()}
    if "owner_email" not in req_cols_now:
        cursor.execute("ALTER TABLE emergency_requests ADD COLUMN owner_email TEXT")
    user_cols_now = {r[1] for r in cursor.execute("PRAGMA table_info(users)").fetchall()}
    if "mobile" not in user_cols_now:
        cursor.execute("ALTER TABLE users ADD COLUMN mobile TEXT")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_mobile ON users(mobile)")
    if "hospital_lat" not in req_cols_now:
        cursor.execute("ALTER TABLE emergency_requests ADD COLUMN hospital_lat REAL")
    if "hospital_lng" not in req_cols_now:
        cursor.execute("ALTER TABLE emergency_requests ADD COLUMN hospital_lng REAL")

    conn.commit()
    conn.close()


init_db()


# ---------------- helpers ----------------

def verify_password(stored, given):
    if stored.startswith(("pbkdf2:", "scrypt:")):
        return check_password_hash(stored, given)
    # Old accounts saved before hashing was added
    return hmac.compare_digest(stored.encode("utf-8"), given.encode("utf-8"))


def login_session(user_row):
    lang = session.get("lang")
    my_ids = session.get("my_req_ids")
    session.clear()
    if my_ids:
        session["my_req_ids"] = my_ids
    if lang:
        session["lang"] = lang
    session.permanent = True  # stay logged in on this browser
    session["user_email"] = user_row["email"]
    try:
        session["account_mobile"] = user_row["mobile"] or ""
    except (KeyError, IndexError):
        session["account_mobile"] = ""
    if user_row["donor_id"]:
        session["donor_id"] = user_row["donor_id"]


def current_user_row(conn):
    email = session.get("user_email")
    if not email:
        return None
    row = conn.execute("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
    if not row:  # account was deleted by admin
        session.pop("user_email", None)
        session.pop("donor_id", None)
    return row


def has_completed_registration(conn):
    user = current_user_row(conn)
    if user and user["donor_id"]:
        return conn.execute("SELECT id FROM donors WHERE id = ?", (user["donor_id"],)).fetchone() is not None
    return False


def _parse_coords(lat_raw, lng_raw):
    """Return (lat, lng) as floats, or (None, None) if missing / invalid."""
    try:
        lat = float(str(lat_raw).strip())
        lng = float(str(lng_raw).strip())
    except (TypeError, ValueError):
        return None, None
    if -90 <= lat <= 90 and -180 <= lng <= 180:
        return lat, lng
    return None, None


def maps_url(r):
    """Google Maps link: exact GPS pin if saved, otherwise a search by hospital name + place."""
    try:
        lat, lng = r["hospital_lat"], r["hospital_lng"]
    except (KeyError, IndexError):
        lat = lng = None
    if lat is not None and lng is not None:
        query = f"{lat},{lng}"
    else:
        query = f"{r['hospital_name']} {r['hospital_location']}"
    return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(query)


def _after_login_target(conn):
    """Already registered donors go straight to Find Blood; others to the register form."""
    if has_completed_registration(conn):
        return url_for("find_blood")
    return url_for("register")


def parse_request_form(form):
    """Validate the emergency form. Returns (data, error_key)."""
    raw = {
        "patient_name": form.get("patient_name", "").strip(),
        "patient_age": form.get("patient_age", "").strip(),
        "purpose": form.get("purpose", "").strip(),
        "blood_group": form.get("blood_group", "").strip(),
        "units": form.get("units", "").strip(),
        "admin_mobile": form.get("admin_mobile", "").strip(),
        "hospital_name": form.get("hospital_name", "").strip(),
        "hospital_location": form.get("hospital_location", "").strip(),
        "req_date": form.get("req_date", "").strip(),
        "req_time": form.get("req_time", "").strip(),
    }
    raw["hospital_lat"], raw["hospital_lng"] = _parse_coords(
        form.get("hospital_lat", ""), form.get("hospital_lng", "")
    )
    if not (raw["admin_mobile"].isdigit() and len(raw["admin_mobile"]) == 10):
        return raw, "invalid_admin_mobile"
    if not (raw["patient_age"].isdigit() and int(raw["patient_age"]) > 0):
        return raw, "invalid_patient_age"
    if not (raw["units"].isdigit() and int(raw["units"]) > 0):
        return raw, "invalid_units"
    required = ["patient_name", "purpose", "blood_group", "hospital_name",
                "hospital_location", "req_date", "req_time"]
    if not all(raw[k] for k in required):
        return raw, "fill_all_fields"
    return raw, None


@app.context_processor
def inject_lang():
    return {
        "current_lang": get_current_lang(),
        "push_enabled": PUSH_ENABLED,
        "vapid_public_key": VAPID_PUBLIC_KEY,
        "maps_url": maps_url,
        "account_mobile": session.get("account_mobile", ""),
    }


# ---------------- push notifications ----------------

SERVICE_WORKER_JS = """
self.addEventListener('install', function () { self.skipWaiting(); });
self.addEventListener('activate', function (e) { e.waitUntil(self.clients.claim()); });

self.addEventListener('push', function (event) {
  var d = {};
  try { d = event.data.json(); } catch (e) {}
  event.waitUntil(
    self.registration.showNotification(d.title || 'Emergency Blood Donor', {
      body: d.body || '',
      tag: d.tag || 'emergency',
      requireInteraction: true,
      vibrate: [200, 100, 200, 100, 200],
      data: { url: d.url || '/emergency-contact' }
    })
  );
});

self.addEventListener('notificationclick', function (event) {
  event.notification.close();
  var url = (event.notification.data && event.notification.data.url) || '/emergency-contact';
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (list) {
      for (var i = 0; i < list.length; i++) {
        var c = list[i];
        if ('navigate' in c && 'focus' in c) {
          return c.navigate(url).then(function (w) { return w && w.focus(); });
        }
      }
      return self.clients.openWindow(url);
    })
  );
});
"""


@app.route("/sw.js")
def service_worker():
    resp = Response(SERVICE_WORKER_JS, mimetype="application/javascript")
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/push/subscribe", methods=["POST"])
def push_subscribe():
    email = session.get("user_email")
    if not (email and PUSH_ENABLED):
        return jsonify(ok=False), 403
    data = request.get_json(silent=True) or {}
    endpoint = data.get("endpoint")
    keys = data.get("keys") or {}
    p256dh = keys.get("p256dh")
    auth = keys.get("auth")
    if not (endpoint and p256dh and auth):
        return jsonify(ok=False), 400

    conn = get_db_connection()
    conn.execute(
        """
        INSERT INTO push_subscriptions (user_email, endpoint, p256dh, auth)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(endpoint) DO UPDATE SET
            user_email = excluded.user_email,
            p256dh = excluded.p256dh,
            auth = excluded.auth
        """,
        (email, endpoint, p256dh, auth),
    )
    conn.commit()
    conn.close()
    session["push_endpoint"] = endpoint
    return jsonify(ok=True)


def _push_worker(payload, exclude_email=None, only_email=None, registered_only=False):
    conn = get_db_connection()
    if registered_only:
        subs = conn.execute(
            """
            SELECT ps.* FROM push_subscriptions ps
            JOIN users u ON LOWER(u.email) = LOWER(ps.user_email)
            WHERE u.donor_id IS NOT NULL
            """
        ).fetchall()
    else:
        subs = conn.execute("SELECT * FROM push_subscriptions").fetchall()
    dead_ids = []
    for s in subs:
        if exclude_email and s["user_email"].lower() == exclude_email.lower():
            continue
        if only_email and s["user_email"].lower() != only_email.lower():
            continue
        try:
            webpush(
                subscription_info={
                    "endpoint": s["endpoint"],
                    "keys": {"p256dh": s["p256dh"], "auth": s["auth"]},
                },
                data=json.dumps(payload),
                vapid_private_key=VAPID_PRIVATE_KEY,
                vapid_claims={"sub": VAPID_SUBJECT},
                ttl=3600,
            )
        except WebPushException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in (404, 410):  # browser unsubscribed
                dead_ids.append(s["id"])
        except Exception:
            pass
    for sid in dead_ids:
        conn.execute("DELETE FROM push_subscriptions WHERE id = ?", (sid,))
    if dead_ids:
        conn.commit()
    conn.close()


def notify_new_request(req_id, blood_group, units, hospital_name, hospital_location, owner_email):
    """Send a push notification to every logged-in user (runs in background)."""
    if not PUSH_ENABLED:
        return
    payload = {
        "title": "\U0001FA78 அவசர ரத்தம் தேவை / Emergency: " + blood_group,
        "body": f"{units} unit(s) - {hospital_name}, {hospital_location}",
        "tag": f"req-{req_id}",
        "url": f"/emergency-contact#alert-{req_id}",
    }
    threading.Thread(target=_push_worker, args=(payload, owner_email, None, False), daemon=True).start()


def notify_request_accepted(req_id, owner_email):
    """Tell ONLY the person who submitted the request that a donor accepted (no personal details in the push)."""
    if not (PUSH_ENABLED and owner_email):
        return
    payload = {
        "title": "\u2705 ரத்த தானி Accept செய்தார் / A donor accepted",
        "body": "Open Emergency Contact to see the donor's details.",
        "tag": f"acc-{req_id}",
        "url": "/emergency-contact",
    }
    threading.Thread(target=_push_worker, args=(payload, None, owner_email), daemon=True).start()


@app.route("/set-language", methods=["POST"])
def set_language():
    lang = request.form.get("lang", "ta").strip()
    next_url = request.form.get("next_url", "")
    if lang in SUPPORTED_LANGUAGES:
        session["lang"] = lang
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect(url_for("home"))


@app.route("/")
def home():
    conn = get_db_connection()
    # Already logged in on this browser: skip the home / login page
    if current_user_row(conn):
        target = url_for("find_blood") if has_completed_registration(conn) else url_for("register")
        conn.close()
        return redirect(target)
    donor_count = conn.execute("SELECT COUNT(*) AS cnt FROM donors").fetchone()["cnt"]
    req_count = conn.execute("SELECT COUNT(*) AS cnt FROM emergency_requests").fetchone()["cnt"]
    conn.close()
    return render_template(
        "index.html",
        active_tab="home",
        donor_count=donor_count,
        req_count=req_count,
    )


# ---------------- account: signup / login / logout ----------------

@app.route("/signup", methods=["GET", "POST"])
def signup():
    # Account creation now happens on the single login form (mobile + email + password)
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    conn = get_db_connection()

    # Already logged in on this browser: never show the login page again
    if current_user_row(conn):
        target = _after_login_target(conn)
        conn.close()
        return redirect(target)

    if request.method == "GET":
        conn.close()
        return render_template("index.html", active_tab="login")

    action = request.form.get("action", "login")      # "login" or "create"
    mobile = request.form.get("mobile", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    def fail(key):
        conn.close()
        flash(tr(key), "error")
        return render_template("index.html", active_tab="login")

    if not (mobile.isdigit() and len(mobile) == 10):
        return fail("mobile_10_digits")
    if not GMAIL_PATTERN.match(email):
        return fail("invalid_email_format")
    if not password:
        return fail("fill_all_fields")

    by_email = conn.execute("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
    created = False

    if action == "create":
        # ---------- new account: email and mobile must both be unused ----------
        if by_email:
            return fail("email_exists")
        if conn.execute("SELECT id FROM users WHERE mobile = ?", (mobile,)).fetchone() or \
           conn.execute("SELECT id FROM donors WHERE mobile = ?", (mobile,)).fetchone():
            return fail("mobile_already_registered")
        if len(password) < 6:
            return fail("password_short")
        try:
            conn.execute(
                "INSERT INTO users (email, password, mobile) VALUES (?, ?, ?)",
                (email, generate_password_hash(password), mobile),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            return fail("mobile_already_registered")
        created = True

    else:
        # ---------- login: every field must be correct, and we say which one is wrong ----------
        if not by_email:
            return fail("email_incorrect")

        account_mobile = by_email["mobile"]
        if account_mobile and account_mobile != mobile:
            return fail("mobile_incorrect")

        if not verify_password(by_email["password"], password):
            return fail("password_incorrect")

        if not by_email["password"].startswith(("pbkdf2:", "scrypt:")):
            conn.execute("UPDATE users SET password = ? WHERE id = ?",
                         (generate_password_hash(password), by_email["id"]))

        if not account_mobile:
            # old account made before mobile numbers existed: attach the mobile now
            other = conn.execute("SELECT id FROM users WHERE mobile = ?", (mobile,)).fetchone()
            donor = conn.execute("SELECT id FROM donors WHERE mobile = ?", (mobile,)).fetchone()
            if other or (donor and donor["id"] != by_email["donor_id"]):
                return fail("mobile_already_registered")
            try:
                conn.execute("UPDATE users SET mobile = ? WHERE id = ?", (mobile, by_email["id"]))
            except sqlite3.IntegrityError:
                return fail("mobile_already_registered")
        conn.commit()

    user = conn.execute("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
    conn.close()
    login_session(user)
    flash(tr("signup_success" if created else "login_success"), "success")

    conn = get_db_connection()
    target = _after_login_target(conn)
    conn.close()
    return redirect(target)


@app.route("/logout")
def logout():
    endpoint = session.pop("push_endpoint", None)
    if endpoint:
        conn = get_db_connection()
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
        conn.commit()
        conn.close()
    session.pop("user_email", None)
    session.pop("donor_id", None)
    flash(tr("logout_success"), "success")
    return redirect(url_for("home"))


# ---------------- donor registration ----------------

@app.route("/register", methods=["GET", "POST"])
def register():
    conn = get_db_connection()

    user = current_user_row(conn)
    if not user:
        conn.close()
        flash(tr("login_before_register"), "error")
        return redirect(url_for("login"))

    # Already registered once: no need to register again
    if has_completed_registration(conn):
        conn.close()
        flash(tr("already_registered_go_find"), "success")
        return redirect(url_for("find_blood"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        mobile = request.form.get("mobile", "").strip()
        try:
            if user["mobile"]:
                mobile = user["mobile"]  # the account's own number, cannot be changed
        except (KeyError, IndexError):
            pass
        age_str = request.form.get("age", "").strip()
        blood_group = request.form.get("blood_group", "").strip()
        city = request.form.get("city", "").strip()
        agreed = 1 if request.form.get("agreed") else 0

        if not (mobile.isdigit() and len(mobile) == 10):
            conn.close()
            flash(tr("mobile_10_digits"), "error")
            return render_template("index.html", active_tab="register")

        if not name or not age_str or not blood_group or not city:
            conn.close()
            flash(tr("fill_all_fields"), "error")
            return render_template("index.html", active_tab="register")

        if not age_str.isdigit() or int(age_str) < 18 or int(age_str) > 65:
            conn.close()
            flash(tr("age_range_error"), "error")
            return render_template("index.html", active_tab="register")

        if agreed != 1:
            conn.close()
            flash(tr("agree_required"), "error")
            return render_template("index.html", active_tab="register")

        # Safety net (double click / two tabs): this person may register only once
        fresh = conn.execute("SELECT donor_id FROM users WHERE id = ?", (user["id"],)).fetchone()
        if fresh and fresh["donor_id"]:
            conn.close()
            flash(tr("already_registered_go_find"), "success")
            return redirect(url_for("find_blood"))

        existing_donor = conn.execute("SELECT id FROM donors WHERE mobile = ?", (mobile,)).fetchone()
        if existing_donor:
            conn.close()
            flash(tr("mobile_already_registered"), "error")
            return render_template("index.html", active_tab="register")

        try:
            cur = conn.execute(
                """
                INSERT INTO donors (name, mobile, age, blood_group, city, agreed)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, mobile, int(age_str), blood_group, city, agreed),
            )
            donor_id = cur.lastrowid
            conn.execute("UPDATE users SET donor_id = ?, mobile = COALESCE(mobile, ?) WHERE id = ?",
                         (donor_id, mobile, user["id"]))
            conn.commit()
        except sqlite3.IntegrityError:
            conn.close()
            flash(tr("mobile_already_registered"), "error")
            return render_template("index.html", active_tab="register")

        conn.close()
        session["donor_id"] = donor_id
        flash(tr("donor_registered"), "success")
        return redirect(url_for("find_blood"))

    conn.close()
    return render_template("index.html", active_tab="register")


@app.route("/find-blood", methods=["GET", "POST"])
def find_blood():
    donors = []
    searched = False
    selected_blood = ""
    selected_city = ""

    if request.method == "POST":
        searched = True
        selected_blood = request.form.get("blood_group", "").strip()
        selected_city = request.form.get("city", "").strip()

        conn = get_db_connection()
        donors = conn.execute(
            """
            SELECT * FROM donors
            WHERE UPPER(blood_group) = UPPER(?)
              AND LOWER(city) LIKE LOWER(?)
            ORDER BY id DESC
            """,
            (selected_blood, f"%{selected_city}%"),
        ).fetchall()
        conn.close()

    return render_template(
        "index.html",
        active_tab="find_blood",
        donors=donors,
        searched=searched,
        selected_blood=selected_blood,
        selected_city=selected_city,
    )


# ---------------- emergency contact ----------------

def _alerts_for(conn, email, rows=None):
    """Emergency requests waiting for this person (not their own, not rejected, not taken by someone else)."""
    if rows is None:
        rows = conn.execute("SELECT * FROM emergency_requests ORDER BY id DESC").fetchall()
    alerts = []
    for r in rows:
        resp = conn.execute(
            "SELECT response_status FROM user_request_responses WHERE request_id = ? AND LOWER(user_email) = LOWER(?)",
            (r["id"], email),
        ).fetchone()
        my_status = resp["response_status"] if resp else "PENDING"
        if my_status == "REJECTED":
            continue
        if not ALLOW_SELF_ACCEPT and (r["owner_email"] or "").lower() == email.lower():
            continue
        if r["status"] == "ACCEPTED" and r["accepted_user_email"] != email:
            continue
        alerts.append({"req": r, "my_status": my_status})
    return alerts


@app.route("/api/alert-count")
def alert_count():
    """Used by the page to show a 'new emergency request' banner (works even without push)."""
    email = session.get("user_email")
    if not email:
        return jsonify(count=0)
    conn = get_db_connection()
    pending = [a for a in _alerts_for(conn, email) if a["my_status"] == "PENDING"]
    conn.close()
    resp = jsonify(count=len(pending), latest=(pending[0]["req"]["id"] if pending else 0))
    resp.headers["Cache-Control"] = "no-store"
    return resp


_POSTED = {}  # ip -> times of recent emergency requests


def _posted_too_often(ip):
    now = time.time()
    recent = [t for t in _POSTED.get(ip, []) if now - t < 3600]
    _POSTED[ip] = recent
    return len(recent) >= 5


def _is_my_request(row, email):
    """Posted by this account, or from this browser without logging in."""
    if email and (row["owner_email"] or "").lower() == email.lower():
        return True
    return row["id"] in session.get("my_req_ids", [])


@app.route("/emergency-contact", methods=["GET", "POST"])
def emergency_contact():
    logged_in_email = session.get("user_email")

    if request.method == "POST":
        if REQUIRE_LOGIN_FOR_EMERGENCY and not logged_in_email:
            flash(tr("login_required_emergency"), "error")
            return redirect(url_for("login"))

        data, error_key = parse_request_form(request.form)
        if not error_key and not logged_in_email and _posted_too_often(_client_ip()):
            error_key = "too_many_requests"
        if error_key:
            flash(tr(error_key), "error")
        else:
            conn = get_db_connection()
            cur = conn.execute(
                """
                INSERT INTO emergency_requests (
                    patient_name, patient_age, purpose, blood_group, units,
                    admin_mobile, hospital_name, hospital_location, req_date, req_time,
                    owner_email, hospital_lat, hospital_lng
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["patient_name"], int(data["patient_age"]), data["purpose"],
                    data["blood_group"], int(data["units"]), data["admin_mobile"],
                    data["hospital_name"], data["hospital_location"],
                    data["req_date"], data["req_time"], logged_in_email,
                    data["hospital_lat"], data["hospital_lng"],
                ),
            )
            new_req_id = cur.lastrowid
            conn.commit()
            _POSTED.setdefault(_client_ip(), []).append(time.time())
            session.permanent = True
            session["my_req_ids"] = (session.get("my_req_ids", []) + [new_req_id])[-20:]
            users_count = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
            conn.close()
            notify_new_request(
                new_req_id, data["blood_group"], int(data["units"]),
                data["hospital_name"], data["hospital_location"], logged_in_email,
            )
            flash(tr("emergency_confirmed", count=users_count), "success")
            return redirect(url_for("emergency_contact"))

    conn = get_db_connection()
    rows = conn.execute("SELECT * FROM emergency_requests ORDER BY id DESC").fetchall()

    user_alerts = _alerts_for(conn, logged_in_email, rows) if current_user_row(conn) else []

    conn.close()

    # Only the person who submitted a request may see it here (with the donor's details)
    my_requests = [r for r in rows if _is_my_request(r, logged_in_email)]

    return render_template(
        "index.html",
        active_tab="emergency",
        requests=my_requests,
        logged_in_email=logged_in_email,
        user_alerts=user_alerts,
    )


@app.route("/edit-request/<int:req_id>", methods=["GET", "POST"])
def edit_request(req_id):
    email = session.get("user_email")

    conn = get_db_connection()
    row = conn.execute("SELECT * FROM emergency_requests WHERE id = ?", (req_id,)).fetchone()
    if not row:
        conn.close()
        flash(tr("request_not_found"), "error")
        return redirect(url_for("emergency_contact"))

    # Only the person who created the request can edit it
    if not _is_my_request(row, email):
        conn.close()
        flash(tr("edit_not_allowed"), "error")
        return redirect(url_for("emergency_contact"))

    req = dict(row)

    if request.method == "POST":
        data, error_key = parse_request_form(request.form)
        if error_key:
            conn.close()
            req.update(data)
            flash(tr(error_key), "error")
            return render_template("index.html", active_tab="edit_request", req=req)

        conn.execute(
            """
            UPDATE emergency_requests
            SET patient_name = ?, patient_age = ?, purpose = ?, blood_group = ?, units = ?,
                admin_mobile = ?, hospital_name = ?, hospital_location = ?,
                req_date = ?, req_time = ?, hospital_lat = ?, hospital_lng = ?
            WHERE id = ?
            """,
            (
                data["patient_name"], int(data["patient_age"]), data["purpose"],
                data["blood_group"], int(data["units"]), data["admin_mobile"],
                data["hospital_name"], data["hospital_location"],
                data["req_date"], data["req_time"],
                data["hospital_lat"], data["hospital_lng"], req_id,
            ),
        )
        conn.commit()
        conn.close()
        flash(tr("edit_success"), "success")
        return redirect(url_for("emergency_contact"))

    conn.close()
    return render_template("index.html", active_tab="edit_request", req=req)


@app.route("/respond-request/<int:req_id>/<action>", methods=["POST"])
def respond_request(req_id, action):
    logged_in_email = session.get("user_email")
    if not logged_in_email:
        flash(tr("login_for_alerts"), "error")
        return redirect(url_for("login"))

    if action not in ("accept", "reject"):
        return redirect(url_for("emergency_contact"))

    conn = get_db_connection()
    req_row = conn.execute("SELECT * FROM emergency_requests WHERE id = ?", (req_id,)).fetchone()
    if not req_row:
        conn.close()
        flash(tr("request_not_found"), "error")
        return redirect(url_for("emergency_contact"))

    user_row = conn.execute(
        "SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (logged_in_email,)
    ).fetchone()
    donor_row = None
    if user_row and user_row["donor_id"]:
        donor_row = conn.execute("SELECT * FROM donors WHERE id = ?", (user_row["donor_id"],)).fetchone()

    donor_name = donor_row["name"] if donor_row else logged_in_email.split("@")[0]
    donor_mobile = donor_row["mobile"] if donor_row else "-"
    donor_age = str(donor_row["age"]) if donor_row else "-"
    donor_city = donor_row["city"] if donor_row else "-"
    donor_blood_group = donor_row["blood_group"] if donor_row else "-"

    if action == "accept":
        if not ALLOW_SELF_ACCEPT and (req_row["owner_email"] or "").lower() == logged_in_email.lower():
            conn.close()
            return redirect(url_for("emergency_contact"))

        # Only registered donors can accept: the requester receives their real details
        if donor_row is None:
            conn.close()
            flash(tr("register_before_accept"), "error")
            return redirect(url_for("register"))

        if req_row["status"] == "ACCEPTED" and req_row["accepted_user_email"] != logged_in_email:
            conn.close()
            flash(tr("already_accepted_other"), "error")
            return redirect(url_for("emergency_contact"))

        conn.execute("""
            INSERT INTO user_request_responses (request_id, user_email, response_status)
            VALUES (?, ?, 'ACCEPTED')
            ON CONFLICT(request_id, user_email) DO UPDATE SET response_status = 'ACCEPTED'
        """, (req_id, logged_in_email))

        conn.execute("""
            UPDATE emergency_requests
            SET status = 'ACCEPTED',
                accepted_user_email = ?,
                accepted_donor_name = ?,
                accepted_donor_mobile = ?,
                accepted_donor_age = ?,
                accepted_donor_city = ?,
                accepted_donor_blood_group = ?
            WHERE id = ?
        """, (
            logged_in_email, donor_name, donor_mobile,
            donor_age, donor_city, donor_blood_group, req_id,
        ))
        conn.commit()
        conn.close()
        notify_request_accepted(req_id, req_row["owner_email"])
        flash(tr("accepted_success"), "success")

    else:  # reject
        conn.execute("""
            INSERT INTO user_request_responses (request_id, user_email, response_status)
            VALUES (?, ?, 'REJECTED')
            ON CONFLICT(request_id, user_email) DO UPDATE SET response_status = 'REJECTED'
        """, (req_id, logged_in_email))
        conn.commit()
        conn.close()
        flash(tr("rejected_success"), "error")

    return redirect(url_for("emergency_contact"))


# ---------------- admin (owner only, hidden URL) ----------------

_FAILED_ADMIN = {}


def _client_ip():
    fwd = request.headers.get("X-Forwarded-For", "")
    return fwd.split(",")[0].strip() or request.remote_addr or "unknown"


def _too_many_attempts(ip):
    now = time.time()
    recent = [t for t in _FAILED_ADMIN.get(ip, []) if now - t < 600]
    _FAILED_ADMIN[ip] = recent
    return len(recent) >= 5


def _admin_credentials_ok(username, password):
    if not ADMIN_USERNAME or not ADMIN_PASSWORD:
        return False
    u_ok = hmac.compare_digest(username.encode("utf-8"), ADMIN_USERNAME.encode("utf-8"))
    p_ok = hmac.compare_digest(password.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8"))
    return u_ok and p_ok


@app.after_request
def _protect_admin_pages(resp):
    if request.path.startswith(ADMIN_PATH):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


@app.route(ADMIN_PATH, methods=["GET", "POST"])
def admin_login():
    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        ip = _client_ip()
        if not ADMIN_PASSWORD:
            flash(tr("admin_disabled"), "error")
        elif _too_many_attempts(ip):
            flash(tr("admin_locked"), "error")
        else:
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            if _admin_credentials_ok(username, password):
                session["is_admin"] = True
                session.permanent = False
                flash(tr("admin_login_success"), "success")
                return redirect(url_for("admin_dashboard"))
            _FAILED_ADMIN.setdefault(ip, []).append(time.time())
            flash(tr("admin_login_failed"), "error")

    return render_template("admin_login.html")


@app.route(ADMIN_PATH + "/dashboard")
def admin_dashboard():
    if not session.get("is_admin"):
        flash(tr("admin_auth_required"), "error")
        return redirect(url_for("admin_login"))

    conn = get_db_connection()
    users_list = conn.execute("SELECT * FROM users ORDER BY id DESC").fetchall()
    donors = conn.execute(
        """
        SELECT donors.*, users.email AS user_email
        FROM donors
        LEFT JOIN users ON users.donor_id = donors.id
        ORDER BY donors.id DESC
        """
    ).fetchall()
    requests_list = conn.execute("SELECT * FROM emergency_requests ORDER BY id DESC").fetchall()
    conn.close()

    return render_template(
        "admin_dashboard.html",
        users=users_list,
        donors=donors,
        requests=requests_list,
        admin_logout_url=url_for("admin_logout"),
    )


@app.route(ADMIN_PATH + "/logout")
def admin_logout():
    session.pop("is_admin", None)
    flash(tr("admin_logout_success"), "success")
    return redirect(url_for("home"))


@app.route(ADMIN_PATH + "/delete-user/<int:user_id>", methods=["POST"])
def delete_user(user_id):
    if not session.get("is_admin"):
        flash(tr("admin_auth_required"), "error")
        return redirect(url_for("admin_login"))

    conn = get_db_connection()
    user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user_row:
        email_val = user_row["email"]
        donor_id_val = user_row["donor_id"]
        conn.execute("DELETE FROM user_request_responses WHERE LOWER(user_email) = LOWER(?)", (email_val,))
        conn.execute("DELETE FROM push_subscriptions WHERE LOWER(user_email) = LOWER(?)", (email_val,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        if donor_id_val:
            conn.execute("DELETE FROM donors WHERE id = ?", (donor_id_val,))
        conn.commit()
    conn.close()

    flash(tr("user_deleted"), "success")
    return redirect(url_for("admin_dashboard"))


@app.route(ADMIN_PATH + "/delete-donor/<int:donor_id>", methods=["POST"])
def delete_donor(donor_id):
    if not session.get("is_admin"):
        flash(tr("admin_auth_required"), "error")
        return redirect(url_for("admin_login"))

    conn = get_db_connection()
    linked_users = conn.execute("SELECT id, email FROM users WHERE donor_id = ?", (donor_id,)).fetchall()
    for u in linked_users:
        conn.execute("DELETE FROM user_request_responses WHERE LOWER(user_email) = LOWER(?)", (u["email"],))
        conn.execute("DELETE FROM push_subscriptions WHERE LOWER(user_email) = LOWER(?)", (u["email"],))
        conn.execute("DELETE FROM users WHERE id = ?", (u["id"],))
    conn.execute("DELETE FROM donors WHERE id = ?", (donor_id,))
    conn.commit()
    conn.close()

    flash(tr("donor_deleted"), "success")
    return redirect(url_for("admin_dashboard"))


@app.route(ADMIN_PATH + "/delete-request/<int:req_id>", methods=["POST"])
def delete_request(req_id):
    if not session.get("is_admin"):
        flash(tr("admin_auth_required"), "error")
        return redirect(url_for("admin_login"))

    conn = get_db_connection()
    conn.execute("DELETE FROM user_request_responses WHERE request_id = ?", (req_id,))
    conn.execute("DELETE FROM emergency_requests WHERE id = ?", (req_id,))
    conn.commit()
    conn.close()

    flash(tr("request_deleted"), "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/about")
def about():
    return render_template("index.html", active_tab="about")


if __name__ == "__main__":
    # Debug is OFF by default. For local debugging: set FLASK_DEBUG=1
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
