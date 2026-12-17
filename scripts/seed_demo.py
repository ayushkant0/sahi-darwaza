"""Build and load the SYNTHETIC demo inbox (data/demo/seed_complaints.jsonl).

    python scripts/seed_demo.py --build          # (re)generate the jsonl from the phrase banks below
    python scripts/seed_demo.py                   # load it into data/runtime/complaints.sqlite
    python scripts/seed_demo.py --build --db X --doors gold|engine|auto

Every item is synthetic, AI-drafted demo text ("synthetic": true, "source": "ai-drafted"); all
identifiers are obviously fake (90000xxxxx / 70000xxxxx phones, *.demo@ok* UPI IDs, .example
domains). Planted structure (with gold labels): 6 scam campaigns, 10 repeat chains, 3
multi-witness incidents (+ hard negatives), a task-scam surge in the last 2 weeks, and 3 novel
themes no door covers. Loading is idempotent: synthetic rows are deleted and re-inserted with
stable ids; timestamps are re-anchored to "now" so the radar always shows the last 8 weeks.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ.get("SAHI_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT / "src"))
SEED = ROOT / "data/demo/seed_complaints.jsonl"
ANCHOR = datetime(2026, 12, 17, 6, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))

CITIES = {
    "hi": ["Lucknow", "Patna", "Jaipur", "Bhopal", "Delhi", "Kanpur", "Ranchi", "Varanasi"],
    "hi-Latn": ["Delhi", "Noida", "Gurugram", "Jaipur", "Mumbai", "Pune"],
    "en": ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Kolkata", "Kochi"],
    "mr": ["Pune", "Mumbai", "Nagpur", "Nashik"], "ta": ["Chennai", "Coimbatore", "Madurai", "Salem"],
    "bn": ["Kolkata", "Howrah", "Siliguri"], "te": ["Hyderabad", "Warangal", "Vijayawada"],
    "gu": ["Ahmedabad", "Surat", "Rajkot"], "kn": ["Bengaluru", "Mysuru", "Hubballi"],
    "ml": ["Kochi", "Kozhikode", "Thiruvananthapuram"], "or": ["Bhubaneswar", "Cuttack"],
    "pa": ["Ludhiana", "Amritsar"], "as": ["Guwahati", "Jorhat"], "ur": ["Lucknow", "Srinagar", "Hyderabad"],
    "sat": ["Dumka", "Mayurbhanj"], "mai": ["Darbhanga", "Madhubani"],
}

# ---------------------------------------------------------------- shared clauses
PAY = {"en": "They asked me to pay to {upi}.", "hi": "{upi} पर पैसे भेजने को कहा।", "hi-Latn": "{upi} pe paise bhejne ko bola.",
       "mr": "{upi} वर पैसे पाठवायला सांगितले.", "ta": "{upi} க்கு பணம் அனுப்பச் சொன்னார்கள்.", "te": "{upi} కి డబ్బులు పంపమన్నారు.",
       "kn": "{upi} ಗೆ ಹಣ ಕಳುಹಿಸಲು ಹೇಳಿದರು.", "bn": "{upi} তে টাকা পাঠাতে বলল।", "gu": "{upi} પર પૈસા મોકલવાનું કહ્યું.",
       "ml": "{upi} ലേക്ക് പണം അയക്കാൻ പറഞ്ഞു.", "pa": "{upi} ਤੇ ਪੈਸੇ ਭੇਜਣ ਲਈ ਕਿਹਾ।", "ur": "{upi} پر پیسے بھیجنے کو کہا۔"}
SITE = {"en": "The website was {dom}.", "hi": "वेबसाइट {dom} थी।", "hi-Latn": "Website {dom} thi.", "mr": "वेबसाइट {dom} होती.",
        "ta": "இணையதளம் {dom}.", "te": "వెబ్‌సైట్ {dom}.", "kn": "ವೆಬ್‌ಸೈಟ್ {dom}.", "bn": "ওয়েবসাইট ছিল {dom}।",
        "gu": "વેબસાઇટ {dom} હતી.", "ml": "വെബ്സൈറ്റ് {dom} ആയിരുന്നു.", "pa": "ਵੈੱਬਸਾਈਟ {dom} ਸੀ।", "or": "ୱେବସାଇଟ୍ {dom} ଥିଲା।",
        "as": "ৱেবছাইট আছিল {dom}।"}
FROM = {"en": "The number was {ph}.", "hi": "नंबर {ph} था।", "hi-Latn": "Number {ph} tha.", "mr": "नंबर {ph} होता.",
        "ta": "எண் {ph}.", "te": "నంబర్ {ph}.", "kn": "ಸಂಖ್ಯೆ {ph}.", "bn": "নম্বর ছিল {ph}।", "gu": "નંબર {ph} હતો.",
        "ml": "നമ്പർ {ph} ആയിരുന്നു.", "pa": "ਨੰਬਰ {ph} ਸੀ।", "or": "ନମ୍ବର {ph} ଥିଲା।", "as": "নম্বৰ আছিল {ph}।",
        "ur": "نمبر {ph} تھا۔", "mai": "नंबर {ph} छल।", "sat": "ᱱᱚᱢᱵᱚᱨ {ph} ᱾"}
ACCT = {"en": "Money went to account no. {acct}.", "hi": "पैसे खाता नंबर {acct} में डलवाए।", "gu": "પૈસા ખાતા નંબર {acct} માં નખાવ્યા.",
        "mr": "पैसे खाते क्रमांक {acct} मध्ये भरले.", "bn": "টাকা অ্যাকাউন্ট {acct} এ জমা দিয়েছিলাম।", "or": "ଟଙ୍କା ଖାତା {acct} ରେ ଜମା କଲି।",
        "as": "টকা একাউণ্ট {acct} ত জমা দিছিলো।", "mai": "पाइ खाता {acct} मे जमा केलहुँ।", "ta": "பணம் கணக்கு எண் {acct} க்கு சென்றது.",
        "te": "డబ్బు ఖాతా నంబర్ {acct} కి వెళ్ళింది.", "kn": "ಹಣ ಖಾತೆ ಸಂಖ್ಯೆ {acct} ಗೆ ಹೋಯಿತು."}
HUB = {"en": "I called Bharat Demo Bank customer care at {hub} but got no help.", "hi": "भारत डेमो बैंक कस्टमर केयर {hub} पर फोन किया, कोई मदद नहीं मिली।",
       "hi-Latn": "Bank customer care {hub} pe call kiya, koi help nahi mili.", "mr": "बँकेच्या कस्टमर केअर {hub} वर फोन केला, मदत मिळाली नाही.",
       "ta": "வங்கி வாடிக்கையாளர் சேவை {hub} க்கு அழைத்தேன், உதவி இல்லை.", "te": "బ్యాంక్ కస్టమర్ కేర్ {hub} కి ఫోన్ చేశాను, సహాయం లేదు.",
       "bn": "ব্যাংকের কাস্টমার কেয়ার {hub} এ ফোন করেছিলাম, সাহায্য পাইনি।", "gu": "બેંક કસ્ટમર કેર {hub} પર ફોન કર્યો, મદદ ન મળી.",
       "kn": "ಬ್ಯಾಂಕ್ ಗ್ರಾಹಕ ಸೇವೆ {hub} ಗೆ ಕರೆ ಮಾಡಿದೆ, ಸಹಾಯ ಸಿಗಲಿಲ್ಲ.", "ml": "ബാങ്ക് കസ്റ്റമർ കെയർ {hub} ൽ വിളിച്ചു, സഹായം കിട്ടിയില്ല."}
HELP1930 = {"en": "I already called 1930 and filed on cybercrime.gov.in.", "hi": "1930 पर कॉल कर दिया और cybercrime.gov.in पर शिकायत डाली।",
            "hi-Latn": "1930 pe call kar diya, cybercrime.gov.in pe bhi complaint daali.", "mr": "1930 वर फोन केला आणि cybercrime.gov.in वर तक्रार केली.",
            "ta": "1930 க்கு அழைத்து cybercrime.gov.in இல் புகார் செய்தேன்.", "te": "1930 కి కాల్ చేసి cybercrime.gov.in లో ఫిర్యాదు చేశాను.",
            "bn": "1930 তে ফোন করেছি, cybercrime.gov.in এ অভিযোগ করেছি।", "gu": "1930 પર ફોન કર્યો અને cybercrime.gov.in પર ફરિયાદ કરી."}
HUB_PHONE = "+91 70000 00100"   # one fake customer-care line quoted by unrelated victims: the hub the guard must ignore

# ---------------------------------------------------------------- campaigns
# id, door, n victims, langs, phones, upis, domains, accts, brand, recent_share (surge), templates {lang: text}
CAMPAIGNS = [
    dict(id="camp_paisapatang", door="cyber_harassment_extortion", n=30, phones=["9000041101", "9000041102", "9000041103"],
         upis=["paisapatang.recovery.demo@okaxis"], doms=["paisapatang-loans.example"], accts=[], recent=0.2, t={
        "en": "I took a small loan of ₹{amt} from the PaisaPatang app. Now recovery agents call from {ph}, abuse me, send morphed photos to my contacts and demand ₹{big}.",
        "hi": "PaisaPatang ऐप से {amt} रुपये का लोन लिया था। अब {ph} से फोन करके गालियाँ देते हैं और मेरी फोटो एडिट करके रिश्तेदारों को भेजने की धमकी दे रहे हैं।",
        "hi-Latn": "PaisaPatang app se ₹{amt} loan liya tha, ab {ph} se roz call karke dhamki dete hain ki contacts ko gandi photo bhej denge. ₹{big} maang rahe hain.",
        "mr": "PaisaPatang ॲपवरून ₹{amt} कर्ज घेतले होते. आता {ph} वरून फोन करून शिवीगाळ करतात आणि माझे फोटो नातेवाईकांना पाठवण्याची धमकी देतात.",
        "te": "PaisaPatang యాప్ నుంచి ₹{amt} లోన్ తీసుకున్నాను. ఇప్పుడు {ph} నుంచి ఫోన్ చేసి బెదిరిస్తున్నారు, నా ఫోటోలు మార్ఫ్ చేసి కాంటాక్ట్స్‌కి పంపుతామంటున్నారు.",
        "ta": "PaisaPatang ஆப்பில் ₹{amt} கடன் வாங்கினேன். இப்போது {ph} எண்ணிலிருந்து அழைத்து மிரட்டுகிறார்கள், என் புகைப்படங்களை மாற்றி உறவினர்களுக்கு அனுப்புவோம் என்கிறார்கள்.",
        "kn": "PaisaPatang ಆ್ಯಪ್‌ನಿಂದ ₹{amt} ಸಾಲ ಪಡೆದಿದ್ದೆ. ಈಗ {ph} ನಿಂದ ಕರೆ ಮಾಡಿ ಬೆದರಿಸುತ್ತಿದ್ದಾರೆ ಮತ್ತು ನನ್ನ ಫೋಟೋಗಳನ್ನು ಸಂಪರ್ಕಗಳಿಗೆ ಕಳುಹಿಸುತ್ತಿದ್ದಾರೆ.",
        "bn": "PaisaPatang অ্যাপ থেকে ₹{amt} লোন নিয়েছিলাম। এখন {ph} থেকে ফোন করে হুমকি দিচ্ছে, আমার ছবি বিকৃত করে আত্মীয়দের পাঠাচ্ছে।",
        "gu": "PaisaPatang એપમાંથી ₹{amt} લોન લીધી હતી. હવે {ph} પરથી ફોન કરીને ધમકી આપે છે અને મારા ફોટા સંબંધીઓને મોકલવાની વાત કરે છે.",
        "sat": "PaisaPatang app ᱠᱷᱚᱱ ₹{amt} ᱞᱚᱱ ᱤᱧ ᱦᱟᱛᱟᱣ ᱞᱮᱫᱟ, ᱱᱤᱛᱚᱜ {ph} ᱠᱷᱚᱱ ᱵᱟᱨᱟᱭ ᱮᱫᱟ ᱠᱚ ᱾"}),
    dict(id="camp_tasktara", door="cyber_financial_fraud", n=22, phones=["7000052001"],
         upis=["tasktara.pay1.demo@okicici", "tasktara.pay2.demo@okicici"], doms=["tasktara-earn.example"], accts=[], recent=0.8, t={
        "en": "Got a part-time job offer to like videos. They added me to the TaskTara Telegram group, paid small amounts first, then made me deposit ₹1,050 and ₹3,150 for prepaid tasks. Lost ₹{amt} in total.",
        "hi": "पार्ट टाइम जॉब के नाम पर TaskTara टेलीग्राम ग्रुप में जोड़ा, पहले थोड़े पैसे दिए फिर ₹1,050 और ₹3,150 जमा करवाए। कुल ₹{amt} चले गए।",
        "hi-Latn": "Part time job ke naam pe TaskTara Telegram group mein add kiya, pehle thode paise diye phir task ke liye ₹1,050 aur ₹3,150 dalwaye. Total ₹{amt} doob gaye.",
        "ml": "പാർട്ട് ടൈം ജോലി എന്ന് പറഞ്ഞ് TaskTara ടെലിഗ്രാം ഗ്രൂപ്പിൽ ചേർത്തു. പിന്നെ ₹1,050, ₹3,150 അടപ്പിച്ചു. ആകെ ₹{amt} നഷ്ടമായി.",
        "ta": "பகுதி நேர வேலை என்று TaskTara டெலிகிராம் குழுவில் சேர்த்தார்கள். பிறகு ₹1,050, ₹3,150 கட்டச் சொன்னார்கள். மொத்தம் ₹{amt} இழந்தேன்.",
        "kn": "ಪಾರ್ಟ್ ಟೈಮ್ ಕೆಲಸ ಎಂದು TaskTara ಟೆಲಿಗ್ರಾಂ ಗುಂಪಿಗೆ ಸೇರಿಸಿದರು. ನಂತರ ₹1,050 ಮತ್ತು ₹3,150 ಕಟ್ಟಿಸಿದರು. ಒಟ್ಟು ₹{amt} ಕಳೆದುಕೊಂಡೆ.",
        "te": "పార్ట్ టైమ్ జాబ్ అని TaskTara టెలిగ్రామ్ గ్రూప్‌లో చేర్చారు. తర్వాత ₹1,050, ₹3,150 కట్టించారు. మొత్తం ₹{amt} పోయాయి.",
        "mr": "पार्ट टाइम नोकरीच्या नावाखाली TaskTara टेलिग्राम ग्रुपमध्ये जोडले. मग ₹1,050 आणि ₹3,150 भरायला लावले. एकूण ₹{amt} गेले.",
        "pa": "ਪਾਰਟ ਟਾਈਮ ਨੌਕਰੀ ਦੇ ਨਾਂ ਤੇ TaskTara ਟੈਲੀਗ੍ਰਾਮ ਗਰੁੱਪ ਵਿੱਚ ਜੋੜਿਆ। ਫਿਰ ₹1,050 ਅਤੇ ₹3,150 ਜਮ੍ਹਾਂ ਕਰਵਾਏ। ਕੁੱਲ ₹{amt} ਚਲੇ ਗਏ।"}),
    dict(id="camp_bijli_sms", door="cyber_financial_fraud", n=13, phones=["9000063210", "9000063211"], upis=[],
         doms=["bijli-bill-update.example"], accts=[], recent=0.3, t={
        "hi": "SMS आया कि आज रात 9:30 बजे बिजली कट जाएगी, बिल अपडेट के लिए {ph} पर कॉल करें। उन्होंने एक ऐप डाउनलोड करवाया और खाते से ₹{amt} निकाल लिए।",
        "mr": "आज रात 9:30 वाजता वीज कापली जाईल असा SMS आला, {ph} वर फोन करायला सांगितले. ॲप डाउनलोड करायला लावले आणि खात्यातून ₹{amt} गेले.",
        "gu": "SMS આવ્યો કે આજે રાત્રે 9:30 વાગ્યે વીજળી કપાઈ જશે, {ph} પર ફોન કરો. તેમણે એપ ડાઉનલોડ કરાવી અને ખાતામાંથી ₹{amt} ઉપાડી લીધા.",
        "bn": "এসএমএস এল আজ রাত 9:30 এ বিদ্যুৎ কেটে দেওয়া হবে, {ph} নম্বরে ফোন করতে বলল। একটা অ্যাপ ডাউনলোড করিয়ে অ্যাকাউন্ট থেকে ₹{amt} তুলে নিল।",
        "or": "SMS ଆସିଲା ଯେ ଆଜି ରାତି 9:30 ରେ ବିଜୁଳି କଟିଯିବ, {ph} କୁ ଫୋନ କରନ୍ତୁ। ଏକ ଆପ୍ ଡାଉନଲୋଡ୍ କରାଇ ଖାତାରୁ ₹{amt} ନେଇଗଲେ।",
        "as": "এছএমএছ আহিল যে আজি ৰাতি 9:30 ত বিদ্যুৎ কাটি দিয়া হ'ব, {ph} ত ফোন কৰিবলৈ ক'লে। এপ ডাউনলোড কৰাই একাউণ্টৰ পৰা ₹{amt} লৈ গ'ল।",
        "en": "Got an SMS that my electricity would be cut at 9:30 pm tonight unless I called {ph} to update the bill. They made me install an app and ₹{amt} was taken from my account."}),
    dict(id="camp_niveshninja", door="cyber_financial_fraud", n=11, phones=[], upis=["niveshninja.invest.demo@oksbi"],
         doms=["niveshninja-pro.example"], accts=["000099990001"], recent=0.3, t={
        "en": "Joined a WhatsApp group 'NiveshNinja Stock Tips' showing huge profits. They made us invest through their app {dom}. I put in ₹{amt}; now they want 20% tax before any withdrawal.",
        "hi": "व्हाट्सएप ग्रुप 'NiveshNinja Stock Tips' में शेयर ट्रेडिंग के नाम पर {dom} ऐप में ₹{amt} लगवाए, अब पैसा निकालने के लिए 20% टैक्स मांग रहे हैं।",
        "gu": "'NiveshNinja Stock Tips' વોટ્સએપ ગ્રુપમાં શેર ટ્રેડિંગના નામે {dom} એપમાં ₹{amt} રોકાવ્યા. હવે ઉપાડ માટે 20% ટેક્સ માંગે છે.",
        "mr": "'NiveshNinja Stock Tips' व्हॉट्सॲप ग्रुपमध्ये शेअर ट्रेडिंगच्या नावाखाली {dom} ॲपमध्ये ₹{amt} गुंतवायला लावले. आता पैसे काढण्यासाठी 20% कर मागतात.",
        "ta": "'NiveshNinja Stock Tips' வாட்ஸ்அப் குழுவில் பங்கு வர்த்தகம் என்று {dom} ஆப்பில் ₹{amt} முதலீடு செய்ய வைத்தார்கள். இப்போது பணம் எடுக்க 20% வரி கேட்கிறார்கள்.",
        "te": "'NiveshNinja Stock Tips' వాట్సాప్ గ్రూప్‌లో షేర్ ట్రేడింగ్ పేరుతో {dom} యాప్‌లో ₹{amt} పెట్టించారు. ఇప్పుడు డబ్బు తీయడానికి 20% టాక్స్ అడుగుతున్నారు.",
        "kn": "'NiveshNinja Stock Tips' ವಾಟ್ಸಾಪ್ ಗುಂಪಿನಲ್ಲಿ ಷೇರು ವ್ಯಾಪಾರದ ಹೆಸರಿನಲ್ಲಿ {dom} ಆ್ಯಪ್‌ನಲ್ಲಿ ₹{amt} ಹೂಡಿಸಿದರು. ಈಗ ಹಣ ತೆಗೆಯಲು 20% ತೆರಿಗೆ ಕೇಳುತ್ತಿದ್ದಾರೆ."}),
    dict(id="camp_sukhnidhi", door="economic_offences", n=9, phones=["7000074100"], upis=[], doms=[], accts=["000074100011"],
         recent=0.2, t={
        "bn": "Sukhnidhi Demo Chit Fund এ প্রতি মাসে ₹1,500 জমা দিতাম, এখন অফিস বন্ধ, এজেন্ট পালিয়ে গেছে। আমার ₹{amt} আটকে আছে।",
        "or": "Sukhnidhi Demo Chit Fund ରେ ପ୍ରତି ମାସ ₹1,500 ଜମା କରୁଥିଲି, ଏବେ ଅଫିସ ବନ୍ଦ, ଏଜେଣ୍ଟ ଫେରାର। ମୋର ₹{amt} ଫସିଛି।",
        "as": "Sukhnidhi Demo Chit Fund ত প্ৰতি মাহে ₹1,500 জমা দিছিলো, এতিয়া অফিচ বন্ধ, এজেণ্ট পলাতক। মোৰ ₹{amt} আবদ্ধ হৈ আছে।",
        "hi": "Sukhnidhi Demo Chit Fund में हर महीने ₹1,500 जमा करते थे, अब दफ्तर बंद है और एजेंट फरार है। मेरे ₹{amt} फँस गए।",
        "mai": "Sukhnidhi Demo Chit Fund मे सब मास ₹1,500 जमा करैत छलहुँ, आब ऑफिस बंद अछि। हमर ₹{amt} फँसि गेल।",
        "en": "We deposited ₹1,500 every month with Sukhnidhi Demo Chit Fund for 3 years. The office is shut and the agent is absconding. ₹{amt} of my savings is stuck."}),
    dict(id="camp_videocall_sextortion", door="cyber_harassment_extortion", n=7, phones=["9000085501", "9000085502"],
         upis=["help.fund.demo@okhdfcbank"], doms=[], accts=[], recent=0.3, t={
        "hi-Latn": "Ek anjaan ladki ne raat ko video call kiya, recording karke ab {ph} se blackmail kar rahe hain, ₹{amt} maang rahe hain warna video viral kar denge.",
        "en": "A stranger video-called me late at night and secretly recorded it. Now {ph} is threatening to upload the video unless I pay ₹{amt}.",
        "hi": "रात को एक अनजान वीडियो कॉल आई, उसकी रिकॉर्डिंग करके {ph} से ब्लैकमेल कर रहे हैं और ₹{amt} मांग रहे हैं।",
        "pa": "ਰਾਤ ਨੂੰ ਇੱਕ ਅਣਜਾਣ ਵੀਡੀਓ ਕਾਲ ਆਈ, ਹੁਣ {ph} ਤੋਂ ਬਲੈਕਮੇਲ ਕਰ ਰਹੇ ਹਨ ਅਤੇ ₹{amt} ਮੰਗ ਰਹੇ ਹਨ।",
        "ur": "رات کو ایک انجان ویڈیو کال آئی، اب {ph} سے بلیک میل کر رہے ہیں اور ₹{amt} مانگ رہے ہیں۔",
        "ta": "இரவு ஒரு தெரியாத வீடியோ அழைப்பு வந்தது, அதை பதிவு செய்து {ph} இலிருந்து மிரட்டி ₹{amt} கேட்கிறார்கள்."}),
]
UNKNOWN_NUM = {"en": "different numbers", "hi": "अलग-अलग नंबरों", "hi-Latn": "alag alag numbers", "mr": "वेगवेगळ्या नंबर",
               "te": "వేర్వేరు నంబర్ల", "ta": "பல்வேறு எண்கள்", "kn": "ಬೇರೆ ಬೇರೆ ನಂಬರ್", "bn": "বিভিন্ন নম্বর", "gu": "અલગ અલગ નંબર",
               "pa": "ਵੱਖ-ਵੱਖ ਨੰਬਰਾਂ", "ur": "مختلف نمبروں", "sat": "ᱟᱲᱟᱜ ᱱᱚᱢᱵᱚᱨ", "or": "ବିଭିନ୍ନ ନମ୍ବର", "as": "বিভিন্ন নম্বৰ"}

# ---------------------------------------------------------------- repeat chains (same person, escalating)
REPEATS = [
    ("rc01", "hi", "municipal_civic", "Indira Nagar, Lucknow", [
        "हमारी गली (इंदिरा नगर सेक्टर 14) की स्ट्रीट लाइट 10 दिन से खराब है, रात को बहुत अंधेरा रहता है।",
        "दूसरी बार शिकायत: इंदिरा नगर सेक्टर 14 की स्ट्रीट लाइट अब भी बंद है, अंधेरे में चोरी का डर है।",
        "तीसरी शिकायत: सेक्टर 14 की स्ट्रीट लाइट तीन हफ्ते से बंद है, नगर निगम से कोई नहीं आया।",
        "चौथी बार लिख रहा हूँ, स्ट्रीट लाइट अभी भी खराब है, कल एक महिला अंधेरे में गिर गई।",
        "पाँचवीं बार! एक महीने से ज़्यादा हो गया, सेक्टर 14 की स्ट्रीट लाइट ठीक नहीं हुई। अब मीडिया में जाऊँगा।"]),
    ("rc02", "mr", "municipal_civic", "Hadapsar, Pune", [
        "हडपसरमधील आमच्या सोसायटीत 5 दिवसांपासून पाणीपुरवठा बंद आहे.",
        "पुन्हा तक्रार: हडपसरमध्ये अजूनही पाणी येत नाही, टँकरवर खर्च करावा लागतो.",
        "तिसऱ्यांदा तक्रार: दोन आठवडे झाले, आमच्या सोसायटीला पाणी नाही, महापालिकेचे कोणी आले नाही.",
        "चौथी तक्रार! तीन आठवडे पाणी नाही, लहान मुले आणि वृद्ध त्रस्त आहेत."]),
    ("rc03", "or", "govt_services_grievance", "Cuttack, Odisha", [
        "ମୋର ବାର୍ଦ୍ଧକ୍ୟ ଭତ୍ତା ତିନି ମାସ ହେଲା ଖାତାକୁ ଆସିନାହିଁ।",
        "ପୁଣି ଅଭିଯୋଗ କରୁଛି, ମୋର ବାର୍ଦ୍ଧକ୍ୟ ଭତ୍ତା ଏବେ ବି ଆସିନାହିଁ। ବ୍ଲକ୍ ଅଫିସରେ କେହି ଶୁଣୁନାହାନ୍ତି।",
        "ତୃତୀୟ ଥର ଲେଖୁଛି, ଚାରି ମାସ ହେଲା ଭତ୍ତା ନାହିଁ, ଔଷଧ କିଣିବାକୁ ପଇସା ନାହିଁ।",
        "ଚତୁର୍ଥ ଥର! ମୋ ବାର୍ଦ୍ଧକ୍ୟ ଭତ୍ତା ଏବେ ବି ବନ୍ଦ, କେହି ଉତ୍ତର ଦେଉନାହାନ୍ତି।"]),
    ("rc04", "hi-Latn", "complaint_against_police", "Malviya Nagar, Jaipur", [
        "Meri bike Malviya Nagar market se chori ho gayi, thane mein FIR likhwani hai.",
        "Bike chori ki report ke liye do baar thane gaya, abhi tak FIR nahi likhi, bolte hain baad mein aana.",
        "Teesri baar likh raha hoon, Malviya Nagar thane wale bike chori ki FIR register nahi kar rahe, ulta daant ke bhaga diya.",
        "SHO se mila, unhone bhi bike chori ki FIR se mana kar diya. 3 hafte ho gaye. SP sahab se shikayat karni hai.",
        "Paanchvi baar! Bike chori ki FIR na likhne ki shikayat ki thi, koi jawab nahi aaya."]),
    ("rc05", "ta", "electricity", "Madurai, Tamil Nadu", [
        "எங்கள் தெருவில் தினமும் மாலை மின்வெட்டு, மின்னழுத்த ஏற்ற இறக்கத்தால் மின்விசிறி எரிந்துவிட்டது.",
        "மீண்டும் புகார்: எங்கள் தெருவில் மின்னழுத்த பிரச்சனை தீரவில்லை, இன்று டிவி பழுதானது.",
        "மூன்றாவது முறை புகார், மூன்று வாரமாக மின்வெட்டும் மின்னழுத்த பிரச்சனையும் தொடர்கிறது, யாரும் வரவில்லை.",
        "நான்காவது முறை! மின்வாரியம் பதில் சொல்லவில்லை, மின்னழுத்த ஏற்ற இறக்கத்தால் சாதனங்கள் கெடுகின்றன."]),
    ("rc06", "kn", "municipal_civic", "Mysuru, Karnataka", [
        "ನಮ್ಮ ಬಡಾವಣೆಯಲ್ಲಿ ಒಂದು ವಾರದಿಂದ ಕಸ ಸಂಗ್ರಹಿಸಿಲ್ಲ, ದುರ್ವಾಸನೆ ಬರುತ್ತಿದೆ.",
        "ಮತ್ತೆ ದೂರು: ಕಸ ಇನ್ನೂ ತೆಗೆದಿಲ್ಲ, ನಾಯಿಗಳು ಕಸ ಹರಡುತ್ತಿವೆ.",
        "ಮೂರನೇ ಬಾರಿ ದೂರು! ಮೂರು ವಾರವಾದರೂ ಕಸ ತೆಗೆದಿಲ್ಲ, ಮಕ್ಕಳಿಗೆ ಜ್ವರ ಬರುತ್ತಿದೆ."]),
    ("rc07", "te", "govt_services_grievance", "Warangal, Telangana", [
        "కొత్త రేషన్ కార్డ్ కోసం మూడు నెలల క్రితం దరఖాస్తు చేశాను, ఇంకా రాలేదు.",
        "మళ్ళీ ఫిర్యాదు: రేషన్ కార్డ్ ఇంకా మంజూరు కాలేదు, రేషన్ దొరకడం లేదు.",
        "మూడోసారి: రేషన్ కార్డ్ కోసం ఆఫీసు చుట్టూ తిరుగుతున్నాను, ఎవరూ స్పందించడం లేదు.",
        "నాలుగోసారి ఫిర్యాదు! నాలుగు నెలలుగా రేషన్ కార్డ్ లేదు, పిల్లలకు తిండి కష్టం."]),
    ("rc08", "gu", "municipal_civic", "Surat, Gujarat", [
        "અમારી સોસાયટી સામેના રસ્તા પર મોટો ખાડો પડ્યો છે, વાહનચાલકો પડી જાય છે.",
        "ફરીથી ફરિયાદ: રસ્તા પરનો ખાડો હજી પૂરાયો નથી, ગઈકાલે એક બાઈક સવાર પડ્યો.",
        "ત્રીજી વાર ફરિયાદ! એક મહિનો થયો, ખાડો એમ જ છે, મહાનગરપાલિકા કંઈ કરતી નથી."]),
    ("rc09", "bn", "senior_citizen", "Kolkata, West Bengal", [
        "আমার বয়স 76, ছেলে আর বউমা আমাকে খেতে দেয় না, ওষুধের টাকাও দেয় না।",
        "আবার অভিযোগ: ছেলে এখনও আমাকে দেখাশোনা করে না, একা ঘরে আটকে রাখে।",
        "তৃতীয়বার লিখছি, ছেলে আমার পেনশনের টাকা নিয়ে নেয়, আমি খেতে পাই না।",
        "চতুর্থবার! ছেলে আমাকে বাড়ি থেকে বের করে দেওয়ার হুমকি দিচ্ছে, কেউ সাহায্য করছে না।",
        "ষষ্ঠবার লিখছি, দুই মাস হয়ে গেল, ছেলের বিরুদ্ধে কোনো ব্যবস্থা হয়নি। আমি বৃদ্ধ, কোথায় যাব?"]),
    ("rc10", "en", "labour_wages", "Peenya, Bengaluru", [
        "My employer, a garment export unit in Peenya, has not paid my salary for 2 months.",
        "Second complaint: still no salary from the garment unit in Peenya. They say the buyer has not paid them.",
        "Third time writing. Three months without salary from the Peenya garment unit, and PF deposits stopped too.",
        "Fourth complaint. The labour office called a meeting but the garment unit owner did not come. Still unpaid."]),
]

# ---------------------------------------------------------------- incidents (many witnesses, one event) + hard negatives
INCIDENTS = [
    ("inc_chakan_hitrun", "road_accident_traffic", 240, 6, ["Chakan, Pune", "Pune-Nashik Highway, Chakan", "Chakan, Pune 410501"], [
        ("mr", "चाकण जवळ पुणे-नाशिक महामार्गावर एका भरधाव ट्रकने दुचाकीस्वाराला धडक दिली आणि पळून गेला, माणूस गंभीर जखमी आहे."),
        ("hi", "चाकण के पास पुणे-नाशिक हाईवे पर एक ट्रक ने बाइक वाले को टक्कर मारी और भाग गया, आदमी बहुत घायल है।"),
        ("en", "Hit and run on the Pune-Nashik highway near Chakan: a speeding truck hit a motorcyclist and drove off. The rider is badly injured."),
        ("hi-Latn", "Chakan ke paas highway pe truck ne bike wale ko takkar maari aur bhaag gaya, truck ka number MH-14 se shuru hota tha."),
        ("mr", "चाकण चौकाजवळ ट्रकने बाईकला उडवले, ट्रक चालक फरार. मी प्रत्यक्ष पाहिले."),
        ("en", "I saw a truck hit a biker near Chakan on the Nashik highway around 7 pm. The truck did not stop.")]),
    ("inc_tnagar_snatching", "local_police", 480, 3, ["T Nagar, Chennai", "Ranganathan Street, T Nagar, Chennai"], [
        ("ta", "தி.நகர் ரங்கநாதன் தெருவில் பைக்கில் வந்த இருவர் ஒரு பெண்ணின் தங்கச் சங்கிலியை பறித்துச் சென்றனர்."),
        ("en", "Two men on a bike snatched a gold chain from an elderly woman on Ranganathan Street, T Nagar, around 6 pm."),
        ("ta", "ரங்கநாதன் தெருவில் செயின் பறிப்பு நடந்தது, நான் நேரில் பார்த்தேன், அவர்கள் கருப்பு பைக்கில் தப்பினர்."),
        ("hi", "टी नगर, चेन्नई में बाइक पर आए दो लोगों ने एक महिला की सोने की चेन छीन ली।"),
        ("en", "Chain snatching near T Nagar just now. Two youths on a black bike without a number plate.")]),
    ("inc_aliganj_transformer", "electricity", 70, 10, ["Aliganj, Lucknow", "अलीगंज, लखनऊ", "Aliganj Sector C, Lucknow"], [
        ("hi", "अलीगंज में रात को ट्रांसफार्मर में धमाका हुआ और आग लग गई, पूरे इलाके की बिजली गुल है।"),
        ("ur", "علی گنج میں ٹرانسفارمر پھٹ گیا اور آگ لگ گئی، پورے علاقے کی بجلی بند ہے۔"),
        ("en", "A transformer exploded and caught fire in Aliganj sector C last night. No electricity since then."),
        ("hi-Latn", "Aliganj mein transformer blast hua, raat se light nahi hai, bijli vibhag ka koi nahi aaya."),
        ("hi", "अलीगंज सेक्टर सी में ट्रांसफार्मर फटने से बिजली नहीं है, पानी की मोटर भी नहीं चल रही।"),
        ("en", "Since the transformer blast in Aliganj there has been no power for 12 hours.")]),
]
HARD_NEG = [  # similar event type, different place or time: must NOT merge
    ("road_accident_traffic", 238, "Sitabuldi, Nagpur", "en", "A car hit a cyclist near Sitabuldi in Nagpur this evening and the driver fled."),
    ("local_police", 336, "Anna Nagar, Chennai", "ta", "அண்ணா நகரில் பைக்கில் வந்தவர்கள் என் அம்மாவின் தங்கச் சங்கிலியை பறித்தனர்."),
    ("electricity", 40, "Gomti Nagar, Lucknow", "hi", "गोमती नगर में कल से बिजली बार-बार जा रही है, वोल्टेज भी कम है।"),
]

# ---------------------------------------------------------------- novel themes (no door fits)
NOVEL = {
    "health_phc": [("hi", "हमारे गाँव के प्राथमिक स्वास्थ्य केंद्र में डॉक्टर हफ्ते में एक दिन आते हैं और दवाइयाँ भी नहीं मिलतीं।"),
                   ("mr", "आमच्या गावातील प्राथमिक आरोग्य केंद्रात डॉक्टर येत नाहीत आणि औषधे उपलब्ध नाहीत."),
                   ("or", "ଆମ ଗାଁ ପ୍ରାଥମିକ ସ୍ୱାସ୍ଥ୍ୟ କେନ୍ଦ୍ରରେ ଡାକ୍ତର ଆସନ୍ତି ନାହିଁ, ଔଷଧ ବି ମିଳୁନାହିଁ।"),
                   ("bn", "আমাদের গ্রামের স্বাস্থ্যকেন্দ্রে ডাক্তার আসেন না, ওষুধও পাওয়া যায় না।"),
                   ("en", "The government health centre in our village has no doctor most days and patients are sent back without medicines.")],
    "wild_elephants": [("as", "বনৰীয়া হাতীৰ জাকে প্ৰতি নিশা আমাৰ ধাননি নষ্ট কৰিছে, বন বিভাগে কোনো ক্ষতিপূৰণ দিয়া নাই।"),
                       ("or", "ହାତୀ ପଲ ପ୍ରତି ରାତିରେ ଆମ ଧାନ ଫସଲ ନଷ୍ଟ କରୁଛନ୍ତି, ଜଙ୍ଗଲ ବିଭାଗ କ୍ଷତିପୂରଣ ଦେଉନାହିଁ।"),
                       ("ml", "കാട്ടാനക്കൂട്ടം എല്ലാ രാത്രിയും ഞങ്ങളുടെ കൃഷി നശിപ്പിക്കുന്നു, വനം വകുപ്പ് നഷ്ടപരിഹാരം നൽകുന്നില്ല."),
                       ("kn", "ಕಾಡಾನೆಗಳ ಹಿಂಡು ಪ್ರತಿದಿನ ರಾತ್ರಿ ನಮ್ಮ ಬೆಳೆ ನಾಶ ಮಾಡುತ್ತಿದೆ, ಅರಣ್ಯ ಇಲಾಖೆ ಪರಿಹಾರ ನೀಡಿಲ್ಲ."),
                       ("en", "A herd of wild elephants destroys our paddy fields every night and the forest department pays no compensation.")],
    "exam_paper_leak": [("hi", "भर्ती परीक्षा का पेपर लीक हो गया और परीक्षा रद्द कर दी गई, हमारी फीस और मेहनत बर्बाद हो गई।"),
                        ("hi-Latn", "Recruitment exam ka paper leak ho gaya, exam cancel, dobara kab hoga koi info nahi. Fees bhi wapas nahi."),
                        ("en", "The state recruitment exam was cancelled after a paper leak. Students travelled and paid fees and there is no new date."),
                        ("te", "రిక్రూట్‌మెంట్ పరీక్ష పేపర్ లీక్ అయి రద్దు చేశారు, మా ఫీజు, శ్రమ వృథా అయ్యాయి."),
                        ("gu", "ભરતી પરીક્ષાનું પેપર ફૂટી ગયું અને પરીક્ષા રદ થઈ, અમારી મહેનત અને ફી બગડી.")],
}

# ---------------------------------------------------------------- background phrase bank: door -> [(lang, template)]
BG = {
    "local_police": [("hi", "मेरे घर में कल रात चोरी हो गई, ताला तोड़कर {amt} रुपये नकद और गहने ले गए।"),
                     ("mr", "आमच्या शेजाऱ्याने माझ्या भावाला काठीने मारहाण केली आणि जीवे मारण्याची धमकी दिली."),
                     ("pa", "ਕੱਲ੍ਹ ਰਾਤ ਸਾਡੇ ਘਰ ਦੇ ਬਾਹਰੋਂ ਮੋਟਰਸਾਈਕਲ ਚੋਰੀ ਹੋ ਗਿਆ।"),
                     ("en", "Some men broke into our shop at night and took goods worth ₹{amt}.")],
    "cyber_financial_fraud": [("hi", "किसी ने बैंक अधिकारी बनकर फोन किया और OTP पूछकर मेरे खाते से {amt} रुपये निकाल लिए।"),
                              ("en", "A caller said my KYC was expiring; I shared the OTP and ₹{amt} was debited within minutes."),
                              ("hi-Latn", "OLX pe sofa bechne daala tha, buyer ne QR code bheja, scan karte hi ₹{amt} kat gaye."),
                              ("ta", "வங்கி அதிகாரி என்று சொல்லி OTP கேட்டார், சொன்னவுடன் என் கணக்கிலிருந்து ₹{amt} எடுக்கப்பட்டது."),
                              ("te", "బ్యాంక్ నుంచి అని ఫోన్ చేసి OTP అడిగారు, చెప్పిన వెంటనే ₹{amt} పోయాయి."),
                              ("bn", "ব্যাংকের লোক পরিচয় দিয়ে OTP চাইল, বলার পরেই অ্যাকাউন্ট থেকে ₹{amt} কেটে গেল।"),
                              ("ml", "ബാങ്കിൽ നിന്നാണെന്ന് പറഞ്ഞ് OTP ചോദിച്ചു, പറഞ്ഞ ഉടനെ ₹{amt} പോയി."),
                              ("gu", "બેંક અધિકારી બનીને OTP પૂછીને મારા ખાતામાંથી ₹{amt} ઉપાડી લીધા.")],
    "cyber_harassment_extortion": [("hi", "कोई मेरी पुरानी फोटो एडिट करके व्हाट्सएप ग्रुप में डाल रहा है और धमका रहा है।"),
                                   ("kn", "ಯಾರೋ ನನ್ನ ಫೋಟೋಗಳನ್ನು ಬದಲಿಸಿ ನಕಲಿ ಖಾತೆಯಲ್ಲಿ ಹಾಕಿ ಸ್ನೇಹಿತರಿಗೆ ಕಳುಹಿಸುತ್ತಿದ್ದಾರೆ."),
                                   ("hi-Latn", "Ek unknown number se roz gandi galiyan aur dhamki wale messages aate hain.")],
    "women_safety": [("hi", "एक लड़का रोज़ कॉलेज जाते समय मेरा पीछा करता है और गंदे कमेंट करता है।"),
                     ("en", "My manager keeps making sexual comments at the office and HR is ignoring my complaint."),
                     ("ta", "ஒருவன் தினமும் பேருந்து நிறுத்தத்தில் என்னை பின்தொடர்ந்து தொல்லை செய்கிறான்.")],
    "domestic_violence": [("mr", "माझा नवरा दारू पिऊन मला मारहाण करतो आणि घरातून हाकलून देण्याची धमकी देतो."),
                          ("te", "నా భర్త రోజూ తాగి వచ్చి కొడుతున్నాడు, అత్తమామలు కట్నం కోసం వేధిస్తున్నారు."),
                          ("ur", "میرا شوہر روز مجھے مارتا ہے اور سسرال والے جہیز کے لیے تنگ کرتے ہیں۔")],
    "child_protection": [("hi", "पास की फैक्ट्री में 12-13 साल के बच्चों से रात तक काम करवाया जा रहा है।"),
                         ("kn", "ನಮ್ಮ ಊರಿನಲ್ಲಿ 14 ವರ್ಷದ ಹುಡುಗಿಯ ಮದುವೆ ಮಾಡಲು ತಯಾರಿ ನಡೆಯುತ್ತಿದೆ.")],
    "missing_person": [("hi", "मेरी 16 साल की बेटी कल शाम ट्यूशन गई थी और अब तक घर नहीं लौटी।"),
                       ("as", "মোৰ দেউতা কালি পুৱা বজাৰলৈ গৈছিল, এতিয়ালৈকে ঘৰলৈ উভতি অহা নাই।")],
    "road_accident_traffic": [("gu", "એક ગાડીએ મારા પિતાને ટક્કર મારી અને ભાગી ગયો, તેઓ હોસ્પિટલમાં દાખલ છે."),
                              ("en", "Heavy trucks park on both sides of the main road every night; there were three accidents this month.")],
    "lost_stolen_phone": [("te", "రైల్వే స్టేషన్‌లో నా మొబైల్ ఫోన్ దొంగిలించబడింది, దాన్ని బ్లాక్ చేయాలి."),
                          ("en", "I lost my phone in an auto rickshaw yesterday and need to block the SIM and IMEI."),
                          ("sat", "ᱤᱧᱟᱜ ᱢᱚᱵᱟᱭᱤᱞ ᱦᱟᱴ ᱨᱮ ᱪᱩᱨᱤ ᱮᱱᱟ ᱾"), ("mai", "हमर मोबाइल बजार मे चोरी भ' गेल।")],
    "economic_offences": [("en", "A local finance company promised 3% monthly returns, shut its office and 200 depositors are unpaid.")],
    "human_trafficking_bonded_labour": [("hi", "हमारे गाँव के 8 लड़कों को ईंट भट्ठे पर ले गए, अब घर आने नहीं दे रहे और मजदूरी भी नहीं देते।")],
    "drugs_narcotics": [("pa", "ਸਾਡੇ ਪਿੰਡ ਵਿੱਚ ਸਕੂਲ ਦੇ ਨੇੜੇ ਖੁੱਲ੍ਹੇਆਮ ਚਿੱਟਾ ਵਿਕ ਰਿਹਾ ਹੈ।"),
                        ("en", "Drugs are sold near the college hostel every night. I want to report it without my name.")],
    "sc_st_atrocity": [("hi", "गाँव के कुछ लोगों ने जाति के नाम पर गालियाँ दीं और कुएँ से पानी भरने से रोका।")],
    "complaint_against_police": [("en", "The station officer detained my brother overnight without reason and beat him."),
                                 ("ta", "காவல் நிலையத்தில் என் புகாரை எடுக்க மறுக்கிறார்கள், மூன்று முறை சென்றேன்.")],
    "corruption_officials": [("hi", "तहसील में दाखिल-खारिज के लिए पटवारी {amt} रुपये रिश्वत मांग रहा है।"),
                             ("bn", "পঞ্চায়েত অফিসে বাড়ির অনুমোদনের জন্য ₹{amt} ঘুষ চাইছে।")],
    "consumer": [("en", "I bought a washing machine for ₹{amt}; it stopped working in a week and the company refuses to replace it."),
                 ("kn", "ಅಂಗಡಿಯವನು ನಕಲಿ ಬೀಜ ಮಾರಿದ, ನನ್ನ ಬೆಳೆ ಎಲ್ಲಾ ಹಾಳಾಯಿತು."),
                 ("mr", "ऑनलाइन घेतलेला मोबाईल खराब निघाला आणि विक्रेता पैसे परत देत नाही.")],
    "banking_ombudsman": [("en", "My UPI payment of ₹{amt} failed but was debited; {days} days later the bank has not reversed it."),
                          ("hi", "बैंक ने बिना बताए मेरे खाते से {amt} रुपये चार्ज काट लिए, शाखा में कोई जवाब नहीं देता।"),
                          ("gu", "બેંકે મારા ખાતામાંથી ખોટી રીતે ₹{amt} કાપી લીધા, શાખામાં કોઈ જવાબ આપતું નથી.")],
    "insurance": [("en", "My health insurance claim of ₹{amt} was rejected as pre-existing disease though I disclosed everything."),
                  ("mr", "पीक विम्याचा दावा मंजूर होऊनही अजून पैसे खात्यात आले नाहीत.")],
    "telecom_spam": [("en", "I get 10-15 spam calls a day offering loans. No money lost, but it is harassment."),
                     ("bn", "প্রতিদিন লটারি জেতার ভুয়া এসএমএস আসে, লিংকে ক্লিক করতে বলে।")],
    "labour_wages": [("hi", "फैक्ट्री मालिक ने {months} महीने से तनख्वाह रोक रखी है और PF का पैसा भी जमा नहीं किया।"),
                     ("ta", "நான் வேலை செய்த நிறுவனம் {months} மாத சம்பளம் தரவில்லை."), ("or", "କମ୍ପାନି {months} ମାସ ଦରମା ଦେଇନାହିଁ।")],
    "municipal_civic": [("hi", "हमारे मोहल्ले में नाली जाम है और गंदा पानी सड़क पर बह रहा है।"),
                        ("en", "Stray dogs have bitten two children in our colony this week; the municipality has not responded."),
                        ("as", "আমাৰ এলেকাৰ পথৰ লাইট এমাহৰ পৰা বন্ধ হৈ আছে।"), ("sat", "ᱟᱞᱮ ᱟᱛᱩ ᱨᱮ ᱫᱟᱜ ᱵᱟᱹᱱᱩᱜᱼᱟ ᱵᱟᱨ ᱦᱟᱯᱛᱟ ᱠᱷᱚᱱ ᱾")],
    "electricity": [("hi", "हमारे गाँव में रोज़ 8-10 घंटे बिजली कटौती होती है, कोई सूचना नहीं।"),
                    ("te", "మా వీధిలో ట్రాన్స్‌ఫార్మర్ పాడై {days} రోజులుగా కరెంట్ లేదు."), ("mai", "हमर गाम मे तीन मास सँ बिजली नहि अछि।")],
    "land_revenue": [("mr", "सातबाऱ्यावर माझे नाव चुकीचे नोंदवले आहे, तलाठी दुरुस्ती करत नाही."),
                     ("hi", "पड़ोसी ने हमारी खेत की ज़मीन पर कब्ज़ा कर लिया है।")],
    "rent_tenancy": [("en", "My landlord threatens to throw out my belongings without notice though rent is paid till this month."),
                     ("kn", "ಮನೆ ಮಾಲೀಕರು ನೋಟಿಸ್ ಇಲ್ಲದೆ ಮನೆ ಖಾಲಿ ಮಾಡಲು ಒತ್ತಾಯಿಸುತ್ತಿದ್ದಾರೆ.")],
    "family_matrimonial": [("hi", "पति ने तलाक का केस डाला है, मुझे बच्चे की कस्टडी और गुज़ारा भत्ता चाहिए।"),
                           ("ml", "ഭർത്താവ് ജീവനാംശം നൽകുന്നില്ല, കുട്ടികളുടെ ചെലവ് താങ്ങാനാവുന്നില്ല.")],
    "senior_citizen": [("or", "ମୋ ପୁଅ ମୋତେ ଘରୁ ବାହାର କରିଦେଇଛି, ମୁଁ ଏକା ରହୁଛି।"), ("mai", "हमर बेटा हमरा घर सँ निकालि देलक, आब कतय जाइ।")],
    "real_estate_rera": [("hi", "बिल्डर ने फ्लैट का कब्ज़ा देने में 3 साल की देरी कर दी है और अब और पैसे मांग रहा है।")],
    "govt_services_grievance": [("hi", "विधवा पेंशन {months} महीने से खाते में नहीं आई, ब्लॉक ऑफिस में कोई सुनवाई नहीं।"),
                                ("as", "মোৰ বৃদ্ধ পেঞ্চন {months} মাহ ধৰি অহা নাই।"), ("ur", "میری بیوہ پنشن {months} مہینوں سے نہیں آئی۔")],
    "mental_health_crisis": [("en", "I have felt hopeless for weeks and cannot sleep. Sometimes I feel like ending everything.")],
    "legal_aid": [("hi", "मेरे पति जेल में हैं, वकील के पैसे नहीं हैं, मुफ्त कानूनी सहायता कैसे मिलेगी?"),
                  ("ur", "مجھے مفت وکیل کی ضرورت ہے، عدالت میں کیس لڑنے کے پیسے نہیں ہیں۔")],
    "not_a_complaint": [("en", "hello test 123"), ("hi-Latn", "Good morning sir, aap kaise ho")],
}
BG_N = {"cyber_financial_fraud": 34, "local_police": 16, "municipal_civic": 16, "consumer": 12, "banking_ombudsman": 12,
        "lost_stolen_phone": 10, "labour_wages": 10, "electricity": 10, "govt_services_grievance": 10, "women_safety": 9,
        "cyber_harassment_extortion": 9, "domestic_violence": 8, "road_accident_traffic": 7, "telecom_spam": 7}
HUB_DOORS = {"banking_ombudsman": 7, "cyber_financial_fraud": 6, "consumer": 3, "telecom_spam": 2, "govt_services_grievance": 3}
OPEN = {"hi": ["", "नमस्ते, ", "सर, "], "en": ["", "Hello, ", "Sir/Madam, "], "hi-Latn": ["", "Sir ", "Namaste, "]}
CLOSE = {"hi": ["", " कृपया कार्रवाई करें।", " जल्दी मदद चाहिए।"], "en": ["", " Please take action.", " Kindly help."],
         "hi-Latn": ["", " Please help karo.", " Jaldi action lo."], "mr": ["", " कृपया मदत करा."], "ta": ["", " உதவி செய்யுங்கள்."],
         "bn": ["", " দয়া করে সাহায্য করুন।"], "te": ["", " దయచేసి సహాయం చేయండి."], "gu": ["", " મહેરબાની કરીને મદદ કરો."],
         "kn": ["", " ದಯವಿಟ್ಟು ಸಹಾಯ ಮಾಡಿ."], "ml": ["", " ദയവായി സഹായിക്കൂ."]}


def inr(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head] + parts + [tail]) if head else ",".join(parts + [tail])


def fmt_phone(rng, p):
    return rng.choice([f"{p[:5]} {p[5:]}", f"+91 {p[:5]} {p[5:]}", p, f"+91-{p}"])


def build(rng: random.Random) -> list[dict]:
    items: list[dict] = []

    def add(text, lang, door, age_h, loc=None, ref=None, status=None, **gold):
        n = len(items) + 1
        if status is None:
            status = rng.choices(["new", "assigned", "resolved"], [6, 3, 1])[0] if age_h < 24 * 14 else \
                rng.choices(["new", "assigned", "resolved", "escalated"], [2, 4, 4, 1])[0]
        loc = loc or (rng.choice(CITIES.get(lang, CITIES["en"])))
        items.append({"id": f"demo-{n:04d}", "text": text, "lang": lang, "location": loc,
                      "complainant_ref": ref if ref is not None else (None if rng.random() < 0.12 else f"DEMO-CIT-{n:04d}"),
                      "age_hours": round(age_h, 2), "status": status, "synthetic": True, "source": "ai-drafted",
                      "gold": {"door": door, "campaign_id": gold.get("campaign_id"), "repeat_chain_id": gold.get("repeat_chain_id"),
                               "incident_id": gold.get("incident_id"), "novel_theme": gold.get("novel_theme"),
                               "hub": bool(gold.get("hub"))}})
        return items[-1]

    def amt(lo, hi, step=1):
        return inr(rng.randrange(lo, hi, step))

    # campaigns
    hub_campaign_slots = {"camp_tasktara": 2, "camp_bijli_sms": 2, "camp_niveshninja": 1}
    for c in CAMPAIGNS:
        langs = list(c["t"])
        for i in range(c["n"]):
            lang = langs[i % len(langs)]
            age = rng.uniform(0, (8 if c["recent"] > 0.5 else 14) * 24) if rng.random() < c["recent"] else rng.uniform(14 * 24, 56 * 24)
            mention_ph = c["phones"] and rng.random() < 0.7
            ph = fmt_phone(rng, rng.choice(c["phones"])) if mention_ph else UNKNOWN_NUM.get(lang, "different numbers")
            text = c["t"][lang].format(ph=ph, amt=amt(3000, 400000, 50) if "Nivesh" in c["t"]["en"] else amt(2000, 90000, 10),
                                       big=amt(15000, 60000, 1000), dom=(c["doms"] or ["their app"])[0])
            extra = []
            if c["upis"] and rng.random() < 0.45 and lang in PAY:
                extra.append(PAY[lang].format(upi=rng.choice(c["upis"])))
            if c["doms"] and "{dom}" not in c["t"][lang] and rng.random() < 0.3 and lang in SITE:
                extra.append(SITE[lang].format(dom=c["doms"][0]))
            if c["phones"] and "{ph}" not in c["t"][lang] and rng.random() < 0.5 and lang in FROM:
                extra.append(FROM[lang].format(ph=fmt_phone(rng, rng.choice(c["phones"]))))
            if c["accts"] and rng.random() < 0.4 and lang in ACCT:
                extra.append(ACCT[lang].format(acct=c["accts"][0]))
            hub = False
            if hub_campaign_slots.get(c["id"], 0) > 0 and lang in HUB:
                extra.append(HUB[lang].format(hub=HUB_PHONE))
                hub_campaign_slots[c["id"]] -= 1
                hub = True
            if c["door"] == "cyber_financial_fraud" and rng.random() < 0.35 and lang in HELP1930:
                extra.append(HELP1930[lang])
            add(" ".join([text] + extra), lang, c["door"], age, campaign_id=c["id"], hub=hub)
    # one campaign victim who complains twice (repeat inside a campaign)
    first = next(it for it in items if it["gold"]["campaign_id"] == "camp_paisapatang" and it["lang"] == "hi-Latn")
    first["complainant_ref"] = "DEMO-REP-11"
    first["gold"]["repeat_chain_id"] = "rc11"
    add("Dobara complaint kar raha hoon, PaisaPatang app wale abhi bhi 90000 41102 se call karke dhamka rahe hain, ab office mein bhi call kiya.",
        "hi-Latn", "cyber_harassment_extortion", max(1.0, first["age_hours"] - 120), loc=first["location"], ref="DEMO-REP-11",
        campaign_id="camp_paisapatang", repeat_chain_id="rc11")
    # repeat chains
    for rid, lang, door, loc, msgs in REPEATS:
        age = rng.uniform(30, 48) * 24
        for k, m in enumerate(msgs):
            d = "local_police" if (rid == "rc04" and k == 0) else door
            last = k == len(msgs) - 1
            st = ("resolved" if rid == "rc10" else "new") if last else "assigned"
            add(m, lang, d, age, loc=loc, ref=f"DEMO-REP-{rid[2:]}", status=st, repeat_chain_id=rid)
            age = max(2.0, age - rng.uniform(5, 10) * 24)
    # incidents + hard negatives
    for iid, door, age0, span_h, locs, reports in INCIDENTS:
        for k, (lang, t) in enumerate(reports):
            add(t, lang, door, age0 - rng.uniform(0, span_h), loc=locs[k % len(locs)], status="new", incident_id=iid)
    for door, age, loc, lang, t in HARD_NEG:
        add(t, lang, door, age, loc=loc, status="new")
    # novel themes (exam leak is new: last 2 weeks)
    for theme, rows in NOVEL.items():
        for lang, t in rows:
            age = rng.uniform(0, 13 * 24) if theme == "exam_paper_leak" else rng.uniform(0, 56 * 24)
            add(t, lang, None, age, novel_theme=theme)
    # background
    hub_left = dict(HUB_DOORS)
    for door, bank in BG.items():
        for i in range(BG_N.get(door, len(bank) + 1)):
            lang, tpl = bank[i % len(bank)]
            t = tpl.format(amt=amt(500, 90000, 10), days=rng.randint(4, 30), months=rng.randint(2, 7))
            t = rng.choice(OPEN.get(lang, [""])) + t + rng.choice(CLOSE.get(lang, [""]))
            hub = False
            if hub_left.get(door, 0) > 0 and lang in HUB:
                t += " " + HUB[lang].format(hub=HUB_PHONE)
                hub_left[door] -= 1
                hub = True
            elif door == "cyber_financial_fraud" and rng.random() < 0.35 and lang in HELP1930:
                t += " " + HELP1930[lang]
            add(t, lang, door, rng.uniform(0, 56 * 24), hub=hub)
    return items


# ======================================================================== loading
def _gold_result(item: dict) -> dict:
    door = item["gold"]["door"]
    if door is None:     # novel theme: nothing fits, as the engine would say
        return {"doors": [], "abstain": True, "lang": {"lang": item["lang"]}}
    return {"doors": [{"door_id": door, "score": 1.0, "confidence": "high"}], "abstain": False,
            "lang": {"lang": item["lang"]}}


def load(db: str, doors_mode: str) -> dict:
    from sahi.embed import get_client
    from sahi.linking import ComplaintStore, embed_for_linking
    items = [json.loads(l) for l in SEED.read_text(encoding="utf-8").splitlines() if l.strip()]
    client = get_client()
    vecs = embed_for_linking(client, [it["text"] for it in items])
    engine = None
    if doors_mode in ("engine", "auto") and client.backend != "fake":
        try:
            from sahi.engine import Engine
            engine = Engine.load(pack_dir=str(ROOT / "data/packs/core"), client=client)
        except Exception as e:  # noqa: BLE001
            if doors_mode == "engine":
                raise
            print(f"engine unavailable ({type(e).__name__}: {e}); using gold doors")
    store = ComplaintStore(db)
    removed = store.delete_synthetic()
    now = datetime.now(timezone.utc)
    agree = 0
    for it, v in zip(items, vecs):
        ts = now - timedelta(hours=it["age_hours"])
        result = _gold_result(it)
        if engine is not None:
            from sahi.engine.schema import AnalyzeRequest
            result = engine.analyze(AnalyzeRequest(text=it["text"], lang_hint=it["lang"], channel="desk",
                                                   location=it["location"], ts=ts))
            top = (result.doors[0].door_id if result.doors and not result.abstain else None)
            agree += int(top == it["gold"]["door"])
        store.add(it["text"], result, v, complainant_ref=it["complainant_ref"], location=it["location"], ts=ts,
                  status=it["status"], cid=it["id"], synthetic=True, lang=it["lang"],
                  meta={"gold": it["gold"], "source": it["source"]}, actor="seed")
    info = {"db": store.path, "removed": removed, "loaded": len(items), "backend": client.backend,
            "doors": "engine" if engine else "gold"}
    if engine:
        info["engine_top1_vs_gold"] = round(agree / len(items), 3)
    store.close()
    return info


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", action="store_true", help="regenerate data/demo/seed_complaints.jsonl")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--db", default=str(ROOT / "data/runtime/complaints.sqlite"))
    ap.add_argument("--doors", choices=["auto", "engine", "gold"], default="auto")
    a = ap.parse_args()
    if a.build or a.build_only or not SEED.exists():
        items = build(random.Random(2026))
        SEED.parent.mkdir(parents=True, exist_ok=True)
        with SEED.open("w", encoding="utf-8") as f:
            for it in items:
                it["ts"] = (ANCHOR - timedelta(hours=it["age_hours"])).isoformat()
                f.write(json.dumps(it, ensure_ascii=False) + "\n")
        print(f"wrote {len(items)} synthetic items to {SEED}")
        if a.build_only:
            return
    print(json.dumps(load(a.db, a.doors), indent=1))


if __name__ == "__main__":
    main()
