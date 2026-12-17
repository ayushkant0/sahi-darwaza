"""Source of data/eval/dev.jsonl (threshold tuning ONLY; never the headline score).

    python -m evaluation.dev_source      # rewrites data/eval/dev.jsonl

Every item is AI-drafted (source: "ai-drafted") by the evaluation agent, from the
door definitions only. It deliberately avoids the Google Form scenario details
(docs/google_form.md) and is checked for word n-gram overlap against the
knowledge-pack examples by ``python -m evaluation.overlap``.
Flags: C = crisis (someone may be in danger now), V = vague (genuinely ambiguous),
accept = other doors also counted correct.
"""
from __future__ import annotations

from .common import DATA_EVAL, write_jsonl

# (door, lang, text, flags, accept)
D: list[tuple] = [
    # ---------------------------------------------------------------- local_police
    ("local_police", "en", "Two men on a bike snatched my wife's gold chain near the temple this evening and sped away.", "", []),
    ("local_police", "en", "My shop's shutter was broken open last night and the cash box and some stock are gone.", "", []),
    ("local_police", "en", "Right now a group of men is beating someone with rods outside our gate, please send help.", "C", []),
    ("local_police", "hi", "पड़ोसी ने कल रात शराब पीकर हमारे घर के बाहर गाली-गलौज की और मेरे पिताजी को धक्का देकर गिरा दिया।", "", []),
    ("local_police", "hi", "हमारे खेत से रात में किसी ने मोटर पंप और बिजली के तार चुरा लिए।", "", []),
    ("local_police", "hi", "कुछ लोग हमारे प्लॉट में ज़बरदस्ती घुसकर दीवार तोड़ रहे हैं और रोकने पर जान से मारने की धमकी दे रहे हैं।", "", ["land_revenue"]),
    ("local_police", "hi-Latn", "kal raat kuch ladko ne mere bhai ko gali me gher ke laat ghuso se maara, uske sir pe chot hai", "", []),
    ("local_police", "hi-Latn", "meri cycle college ke bahar se kisi ne chura li, lock bhi toota pada tha", "", []),
    # ---------------------------------------------------------------- cyber_financial_fraud
    ("cyber_financial_fraud", "en", "I got an SMS that my power connection would be cut tonight, called the number and they made me install a screen-sharing app. ₹48,000 went from my account in three transactions.", "", []),
    ("cyber_financial_fraud", "en", "I joined a Telegram group that paid small amounts for liking videos, then they asked me to deposit for premium tasks. I have lost ₹3.2 lakh and they blocked me.", "", []),
    ("cyber_financial_fraud", "en", "A buyer on OLX said he was in the army and sent me a QR code to receive payment for my sofa, but the money was debited from my account instead.", "", []),
    ("cyber_financial_fraud", "hi", "किसी ने बैंक अधिकारी बनकर फोन किया, बोला केवाईसी अपडेट करना है, ओटीपी पूछा और मेरे खाते से 35,000 रुपये निकल गए।", "", []),
    ("cyber_financial_fraud", "hi", "शेयर बाजार में दोगुना मुनाफा दिलाने वाले एक व्हाट्सऐप ग्रुप के ऐप में मैंने 2 लाख लगाए, अब पैसे निकालने नहीं दे रहे।", "", []),
    ("cyber_financial_fraud", "hi", "मेरे क्रेडिट कार्ड से रात में तीन विदेशी ट्रांजैक्शन हुए, मैंने किसी को ओटीपी नहीं दिया, आधे घंटे पहले मैसेज आए।", "", []),
    ("cyber_financial_fraud", "hi-Latn", "facebook pe dost bani ladki ne bola London se gift bheja hai, customs ke naam pe teen baar paise bhejwaye, total 60 hazaar, ab number band", "", []),
    ("cyber_financial_fraud", "hi-Latn", "amazon ka customer care number google se nikala, unhone anydesk download karwaya aur account se 40 hazaar uda liye", "", []),
    ("cyber_financial_fraud", "hi-Latn", "ghar baithe part time kaam ka offer aaya tha, registration aur security ke naam pe 15000 le liye, ab koi jawab nahi", "", []),
    # ---------------------------------------------------------------- cyber_harassment_extortion
    ("cyber_harassment_extortion", "en", "Someone is posting my edited pictures on a Facebook page with vulgar captions and tagging my colleagues.", "", []),
    ("cyber_harassment_extortion", "en", "A man I met on a dating app recorded our video call and now threatens to send it to my family unless I pay him.", "", []),
    ("cyber_harassment_extortion", "en", "My son's classmates made a meme page mocking him with his photos and now he refuses to go to school.", "", ["child_protection"]),
    ("cyber_harassment_extortion", "hi", "किसी ने मेरे नाम और फोटो से फर्जी व्हाट्सऐप अकाउंट बनाया है और रिश्तेदारों को उल्टे-सीधे मैसेज भेज रहा है।", "", []),
    ("cyber_harassment_extortion", "hi", "एक लोन ऐप वाले मेरे फोन के सारे कॉन्टैक्ट्स को मैसेज भेजकर मुझे चोर बता रहे हैं, जबकि मैंने लोन चुका दिया है।", "", []),
    ("cyber_harassment_extortion", "hi-Latn", "mera ex boyfriend meri personal photos instagram pe daalne ki dhamki de raha hai, bol raha hai wapas aao warna viral kar dunga", "", []),
    ("cyber_harassment_extortion", "hi-Latn", "koi anjaan account roz mujhe instagram pe gandi gaaliyan aur threats bhej raha hai, block karti hu to naya account bana leta hai", "", []),
    # ---------------------------------------------------------------- women_safety
    ("women_safety", "en", "A man from the next building follows me to the bus stop every morning and waits outside my coaching class.", "", []),
    ("women_safety", "en", "My manager keeps making sexual comments and touched me inappropriately in his cabin; HR is ignoring it.", "", []),
    ("women_safety", "hi", "ऑफिस से लौटते समय रोज़ कुछ लड़के गली के कोने पर खड़े होकर मुझ पर भद्दे कमेंट करते हैं।", "", []),
    ("women_safety", "hi", "बस में एक आदमी ने मुझे गलत तरीके से छुआ, कंडक्टर ने भी कुछ नहीं किया।", "", []),
    ("women_safety", "hi", "मेरे साथ काम करने वाला सहकर्मी बार-बार अश्लील मैसेज भेजता है और मना करने पर नौकरी से निकलवाने की धमकी देता है।", "", ["cyber_harassment_extortion"]),
    ("women_safety", "hi-Latn", "ek ladka mere college ke bahar roz bike pe ghoomta hai, mera number kahin se le liya aur raat ko call karta hai", "", []),
    ("women_safety", "hi-Latn", "auto wale ne sunsan raste pe le jaake galat harkat karne ki koshish ki, main kisi tarah bhaag ke aayi", "", []),
    # ---------------------------------------------------------------- domestic_violence
    ("domestic_violence", "en", "My husband slaps me in front of the children and locks me out of the house at night if dinner is late.", "", []),
    ("domestic_violence", "en", "Since the wedding my in-laws keep saying I didn't bring enough dowry; now they want a car and have stopped giving me food.", "", []),
    ("domestic_violence", "en", "My husband and his brother beat me last night, I am hurt and hiding at a neighbour's house.", "C", []),
    ("domestic_violence", "hi", "मेरी बहन को ससुराल वाले रोज़ ताने मारते हैं और उसका पति उसे बेल्ट से मारता है, फोन भी छीन लिया।", "", []),
    ("domestic_violence", "hi", "पति हर बात पर गाली देते हैं, मेरी तनख्वाह छीन लेते हैं और विरोध करने पर कमरे में बंद कर देते हैं।", "", []),
    ("domestic_violence", "hi-Latn", "mere pati mujhe roz marte hai aur bachon ke saamne bezzati karte hai, main ab maike aa gayi hu par wo dhamki de rahe hai", "", []),
    ("domestic_violence", "hi-Latn", "saas sasur ne mera sara stridhan aur gehne rakh liye aur mujhe ghar se nikaal diya", "", []),
    # ---------------------------------------------------------------- child_protection
    ("child_protection", "en", "The dhaba near the highway has two boys of about 11 washing dishes late into the night every day.", "", []),
    ("child_protection", "en", "Our neighbours are planning to marry off their 15-year-old daughter next month.", "", []),
    ("child_protection", "en", "A man in our building is sending obscene videos to my 12-year-old daughter on her tablet.", "", ["cyber_harassment_extortion"]),
    ("child_protection", "en", "A little child has been locked alone in the flat next door for two days and keeps crying.", "C", []),
    ("child_protection", "hi", "स्कूल का एक टीचर बच्चियों को अकेले कमरे में बुलाकर गलत तरीके से छूता है, मेरी बेटी ने बताया।", "", []),
    ("child_protection", "hi", "पड़ोस में एक छोटी बच्ची को उसके रिश्तेदार रोज़ पीटते हैं, वो रोती रहती है और स्कूल भी नहीं जाती।", "", []),
    ("child_protection", "hi-Latn", "hamare gaon me 14 saal ki ladki ki shaadi zabardasti karwa rahe hai agle hafte", "", []),
    ("child_protection", "hi-Latn", "ek factory me chhote chhote bacche raat bhar kaam karte hai, unko bahar nikalne nahi dete", "", ["human_trafficking_bonded_labour"]),
    # ---------------------------------------------------------------- missing_person
    ("missing_person", "en", "My elderly father has dementia; he left the house this morning for a walk and hasn't come back. His phone is at home.", "C", []),
    ("missing_person", "en", "My sister went for her college exam two days ago and has not returned; her friends don't know where she is.", "C", []),
    ("missing_person", "hi", "मेरा 16 साल का भाई कल दोपहर ट्यूशन गया था, अब तक घर नहीं लौटा, फोन भी बंद है।", "C", []),
    ("missing_person", "hi", "मेरे पति मजदूरी के लिए सूरत गए थे, पिछले तीन हफ्ते से उनका कोई पता नहीं है।", "", []),
    ("missing_person", "hi-Latn", "meri 6 saal ki beti mele me bheed me kho gayi, ek ghante se dhoondh rahe hai", "C", []),
    ("missing_person", "hi-Latn", "mera dost trekking ke liye uttarakhand gaya tha, 4 din se koi contact nahi hai, ghar wale pareshan hai", "", []),
    # ---------------------------------------------------------------- road_accident_traffic
    ("road_accident_traffic", "en", "A speeding car hit my father's scooter at the signal and drove off; he is in hospital with a fractured leg.", "", []),
    ("road_accident_traffic", "en", "Heavy trucks drive the wrong way on our school road every morning and nobody stops them.", "", []),
    ("road_accident_traffic", "hi", "हमारे चौराहे का ट्रैफिक सिग्नल एक महीने से बंद है, रोज़ जाम लगता है और दो एक्सीडेंट हो चुके हैं।", "", ["municipal_civic"]),
    ("road_accident_traffic", "hi", "एक बस ड्राइवर ने ओवरटेक करते हुए मेरे बेटे की बाइक को टक्कर मार दी और अब इलाज का खर्च देने से मना कर रहा है।", "", []),
    ("road_accident_traffic", "hi-Latn", "kal raat ek tractor wale ne meri gaadi ko peeche se thok diya aur bhaag gaya, number note kar liya hai", "", []),
    ("road_accident_traffic", "hi-Latn", "hamari colony ke bahar ladke raat ko bike pe stunt karte hai, bahut tez chalate hai, kisi din koi mar jayega", "", []),
    # ---------------------------------------------------------------- lost_stolen_phone
    ("lost_stolen_phone", "en", "I left my phone in an auto-rickshaw yesterday and now it's switched off. I need to block it and get my SIM back.", "", []),
    ("lost_stolen_phone", "en", "My iPhone was snatched by two boys on a scooter while I was talking on the road.", "", ["local_police"]),
    ("lost_stolen_phone", "hi", "रेलवे स्टेशन पर चार्जिंग में लगाया मेरा मोबाइल कोई उठा ले गया, उसमें बैंक के ऐप भी हैं।", "", []),
    ("lost_stolen_phone", "hi", "मेरा फोन कहीं गिर गया है, आईएमईआई नंबर से ब्लॉक करवाना है ताकि कोई गलत इस्तेमाल न करे।", "", []),
    ("lost_stolen_phone", "hi-Latn", "shaadi function me mera samsung phone table se gayab ho gaya, sim bhi usi me thi", "", []),
    ("lost_stolen_phone", "hi-Latn", "gym ke locker se mera mobile chori ho gaya, ab block karne ke liye kya karna hoga", "", []),
    # ---------------------------------------------------------------- economic_offences
    ("economic_offences", "en", "A local finance company collected monthly deposits from over 500 families in our town promising 18% returns and the owners have vanished.", "", []),
    ("economic_offences", "en", "Our chit fund organiser stopped paying the auction amounts and closed his office; about 80 members have lost money.", "", []),
    ("economic_offences", "hi", "एक सोसाइटी ने पांच साल में पैसा दोगुना करने का वादा करके पूरे मोहल्ले से पैसा जमा करवाया, अब ऑफिस पर ताला है।", "", []),
    ("economic_offences", "hi", "कंपनी के एजेंट ने गांव के लोगों से प्लॉट स्कीम के नाम पर किस्तें लीं, अब न प्लॉट है न कंपनी।", "", []),
    ("economic_offences", "hi-Latn", "ek MLM company me humne aur 200 logo ne paisa lagaya, ab company ki website band hai aur malik faraar hai", "", []),
    ("economic_offences", "hi-Latn", "hamare kasbe me ek aadmi committee chalata tha, sabka paisa leke bhaag gaya, kul milake 40 lakh", "", []),
    # ---------------------------------------------------------------- human_trafficking_bonded_labour
    ("human_trafficking_bonded_labour", "en", "My cousin was taken to work at a brick kiln in another state for an advance of ₹20,000; they don't let the workers leave and don't pay them.", "", []),
    ("human_trafficking_bonded_labour", "en", "An agent took three girls from our village promising housework jobs in Delhi; their families can't reach them and his phone is off.", "", ["missing_person"]),
    ("human_trafficking_bonded_labour", "hi", "हमारे गांव के कुछ लड़कों को ठेकेदार ने कर्ज़ के बदले खेत पर बंधक बनाकर रखा है, घर नहीं जाने देता।", "", []),
    ("human_trafficking_bonded_labour", "hi", "एक घर में नाबालिग लड़की से काम करवाते हैं और उसे बाहर निकलने नहीं देते, उसका परिवार झारखंड में है।", "", ["child_protection"]),
    ("human_trafficking_bonded_labour", "hi-Latn", "mere bhai ko gulf me naukri ke naam pe le gaye, ab uska passport rakh liya hai aur bina paise kaam karwa rahe hai", "", []),
    ("human_trafficking_bonded_labour", "hi-Latn", "ek dalal ladkiyon ko naukri ka jhansa deke sheher bhejta hai, mujhe shak hai unko becha ja raha hai", "", []),
    # ---------------------------------------------------------------- drugs_narcotics
    ("drugs_narcotics", "en", "Some men sell ganja packets to college students behind the bus depot every evening.", "", []),
    ("drugs_narcotics", "en", "My younger brother is addicted to smack and the dealer comes to our lane openly.", "", []),
    ("drugs_narcotics", "hi", "हमारे मोहल्ले में एक पान की दुकान से नशीली गोलियां और इंजेक्शन बेचे जा रहे हैं।", "", []),
    ("drugs_narcotics", "hi", "स्कूल के पास कुछ लोग बच्चों को नशे की पुड़िया बेचते हैं, मैं नाम बताए बिना शिकायत करना चाहता हूं।", "", []),
    ("drugs_narcotics", "hi-Latn", "gaon me chitta khule aam bik raha hai, kai ladke nashe me pade rehte hai", "", []),
    ("drugs_narcotics", "hi-Latn", "padosi ke ghar raat ko charas ki delivery hoti hai, log aate jaate rehte hai", "", []),
    # ---------------------------------------------------------------- sc_st_atrocity
    ("sc_st_atrocity", "en", "Upper-caste men in our village stopped us from drawing water from the common well and abused us with caste names.", "", []),
    ("sc_st_atrocity", "en", "My son was beaten at a wedding for riding a horse because we are Dalits.", "", []),
    ("sc_st_atrocity", "hi", "गांव के दबंगों ने हमारी जाति को लेकर गालियां दीं और हमारे खेत पर कब्ज़ा करने की धमकी दी।", "", []),
    ("sc_st_atrocity", "hi", "हमें मंदिर में घुसने नहीं दिया गया और जातिसूचक शब्द कहकर भगा दिया गया।", "", []),
    ("sc_st_atrocity", "hi-Latn", "office me mera senior meri jaati ko leke sabke saamne mazak udata hai aur neech bolta hai", "", []),
    ("sc_st_atrocity", "hi-Latn", "adivasi hone ki wajah se humari zameen pe zabardasti kabza kar liya aur maar peet ki", "", []),
    # ---------------------------------------------------------------- complaint_against_police
    ("complaint_against_police", "en", "I went to the police station three times to report my bike theft but the duty officer keeps sending me away saying it's not their area.", "", []),
    ("complaint_against_police", "en", "A traffic constable took ₹2,000 cash from me without any challan receipt and threatened to seize my vehicle.", "", ["corruption_officials"]),
    ("complaint_against_police", "hi", "थाने में मेरी रिपोर्ट लिखने की बजाय दरोगा ने मुझे ही धमका कर भगा दिया।", "", []),
    ("complaint_against_police", "hi", "पुलिस वाले मेरे भाई को बिना किसी वारंट के उठा ले गए और दो दिन से थाने में रखा है, मिलने भी नहीं दे रहे।", "", []),
    ("complaint_against_police", "hi-Latn", "SHO saab bol rahe hai FIR tabhi likhenge jab samjhauta karoge, lagta hai saamne wali party se mile hue hai", "", []),
    ("complaint_against_police", "hi-Latn", "police wale ne checking ke naam pe mere saath badtameezi ki aur thappad maara", "", []),
    # ---------------------------------------------------------------- corruption_officials
    ("corruption_officials", "en", "The clerk at the RTO says my driving licence will be issued only if I pay ₹3,000 extra through his agent.", "", []),
    ("corruption_officials", "en", "Our panchayat secretary is taking money to include names in the housing scheme list.", "", []),
    ("corruption_officials", "hi", "तहसील में पटवारी नामांतरण के लिए दस हज़ार रिश्वत मांग रहा है, बिना पैसे फाइल आगे नहीं बढ़ा रहा।", "", []),
    ("corruption_officials", "hi", "नगर निगम का इंजीनियर नक्शा पास करने के लिए खुलेआम घूस मांग रहा है।", "", []),
    ("corruption_officials", "hi-Latn", "ration dukan wala aur supply inspector mil ke garibon ka anaj bazaar me bech dete hai", "", []),
    ("corruption_officials", "hi-Latn", "sarkari hospital me doctor operation ke liye alag se paise maang raha hai", "", []),
    # ---------------------------------------------------------------- consumer
    ("consumer", "en", "The washing machine I bought last month stopped working and the service centre keeps postponing the repair under warranty.", "", []),
    ("consumer", "en", "A coaching institute took a full year's fees and shut down after two months; they refuse to refund.", "", []),
    ("consumer", "en", "My airline cancelled my flight and is only offering a voucher instead of a refund.", "", []),
    ("consumer", "hi", "दुकानदार ने एक्सपायरी डेट वाला दूध का पैकेट बेचा और बदलने से मना कर दिया।", "", []),
    ("consumer", "hi", "ऑनलाइन मंगाए जूते नकली निकले और वेबसाइट ने रिटर्न का विकल्प ही बंद कर दिया।", "", []),
    ("consumer", "hi-Latn", "gas agency wale cylinder ke 150 rupay zyada lete hai aur delivery bhi time pe nahi dete", "", []),
    ("consumer", "hi-Latn", "restaurant ke khane me keeda nikla, manager ne ulta humse badtameezi ki", "", []),
    # ---------------------------------------------------------------- banking_ombudsman
    ("banking_ombudsman", "en", "The bank deducted ₹1,180 as minimum balance charges even though mine is a zero-balance salary account.", "", []),
    ("banking_ombudsman", "en", "I closed my home loan in March but the bank still hasn't returned my property papers.", "", []),
    ("banking_ombudsman", "en", "The debit card of my pension account was blocked and the branch keeps asking me to come back next week.", "", []),
    ("banking_ombudsman", "hi", "मैंने यूपीआई से दुकानदार को पेमेंट किया, पैसा कट गया पर दुकानदार को नहीं मिला, बैंक कहता है इंतज़ार करो।", "", []),
    ("banking_ombudsman", "hi", "बैंक वाले बिना पूछे मेरे खाते से बीमा का प्रीमियम काट रहे हैं।", "", ["insurance"]),
    ("banking_ombudsman", "hi-Latn", "mera cheque bina kisi wajah ke bounce kar diya bank ne, account me paise the", "", []),
    ("banking_ombudsman", "hi-Latn", "bank ka loan recovery agent raat ko 10 baje ghar aake EMI ke liye dhamki deta hai", "", ["local_police"]),
    # ---------------------------------------------------------------- insurance
    ("insurance", "en", "The insurance company rejected my mother's hospitalisation claim citing a pre-existing disease, though we had declared it.", "", []),
    ("insurance", "en", "My car was damaged in the floods two months ago and the insurer still hasn't settled the claim.", "", []),
    ("insurance", "hi", "फसल बीमा का क्लेम दो सीज़न से नहीं मिला, बीमा कंपनी फोन नहीं उठाती।", "", []),
    ("insurance", "hi", "पिताजी की मृत्यु के बाद जीवन बीमा का पैसा देने में कंपनी एक साल से टालमटोल कर रही है।", "", []),
    ("insurance", "hi-Latn", "hospital ne cashless mana kar diya bola policy me ye cover nahi hai, jabki agent ne bola tha sab cover hai", "", []),
    ("insurance", "hi-Latn", "bike insurance renew karwaya tha par policy document aaya hi nahi, ab claim kaise karu", "", []),
    # ---------------------------------------------------------------- telecom_spam
    ("telecom_spam", "en", "I get ten loan-offer calls a day from different numbers even after registering on DND.", "", []),
    ("telecom_spam", "en", "I received an SMS saying I won a lottery of ₹25 lakh and should call back. I haven't paid anything but want to report the number.", "", []),
    ("telecom_spam", "hi", "रोज़ अनजान नंबरों से कॉल आते हैं जो खुद को कस्टमर केयर बताते हैं, मैंने कुछ नहीं बताया पर परेशान हूं।", "", []),
    ("telecom_spam", "hi", "किसी ने मेरे नाम पर दूसरा सिम कार्ड चालू करवा लिया है, मुझे पता करना है मेरे नाम पर कितने नंबर हैं।", "", []),
    ("telecom_spam", "hi-Latn", "whatsapp pe foreign number se baar baar video call aati hai, utha nahi rahi par dar lag raha hai", "", []),
    ("telecom_spam", "hi-Latn", "har ghante betting app ke promotional sms aate hai, band kaise karu", "", []),
    # ---------------------------------------------------------------- labour_wages
    ("labour_wages", "en", "My employer has not deposited my PF for the last 14 months though it is deducted from my salary.", "", []),
    ("labour_wages", "en", "I was fired from the factory without notice after I asked for overtime pay.", "", []),
    ("labour_wages", "en", "As a delivery rider my payouts for the last three weeks are pending and app support only sends automated replies.", "", []),
    ("labour_wages", "hi", "होटल मालिक ने तीन महीने की तनख्वाह रोक रखी है और मांगने पर नौकरी से निकालने की धमकी देता है।", "", []),
    ("labour_wages", "hi", "कंपनी ने इस्तीफा देने के बाद मेरा फुल एंड फाइनल सेटलमेंट और अनुभव पत्र नहीं दिया।", "", []),
    ("labour_wages", "hi-Latn", "security guard ki naukri me 12 ghante kaam karwate hai aur minimum wage se kam dete hai", "", []),
    ("labour_wages", "hi-Latn", "maternity leave pe gayi to company ne bina bataye naukri se nikaal diya", "", []),
    # ---------------------------------------------------------------- municipal_civic
    ("municipal_civic", "en", "The sewer line on our street has been overflowing for a week and dirty water is entering houses.", "", []),
    ("municipal_civic", "en", "Streetlights on the main road of our colony haven't worked for a month; it feels very unsafe at night.", "", []),
    ("municipal_civic", "hi", "हमारे वार्ड में तीन दिन से नल में पानी नहीं आ रहा, टैंकर भी नहीं भेजा गया।", "", []),
    ("municipal_civic", "hi", "सड़क पर बड़े-बड़े गड्ढे हैं, बारिश में पानी भर जाता है और रोज़ लोग गिरते हैं।", "", []),
    ("municipal_civic", "hi", "पांचवीं बार शिकायत कर रहा हूं, नाले की सफाई अब तक नहीं हुई, मच्छर बहुत बढ़ गए हैं।", "", []),
    ("municipal_civic", "hi-Latn", "gali me awaara kutto ka jhund ho gaya hai, do bacchon ko kaat chuke hai", "", []),
    ("municipal_civic", "hi-Latn", "park me koi safai nahi hoti, jhule toote pade hai aur shaam ko andhera rehta hai", "", []),
    # ---------------------------------------------------------------- electricity
    ("electricity", "en", "We've had power cuts of 6 to 8 hours daily for two weeks in our village and the lineman doesn't respond.", "", []),
    ("electricity", "en", "My new smart meter is running too fast; the reading jumped by 400 units in ten days.", "", []),
    ("electricity", "hi", "बिजली विभाग ने बिना नोटिस के कनेक्शन काट दिया जबकि बिल जमा था, रसीद भी है।", "", []),
    ("electricity", "hi", "ट्रांसफार्मर जल गया है, पूरे मोहल्ले में चार दिन से बिजली नहीं है।", "", []),
    ("electricity", "hi-Latn", "naye connection ke liye 2 mahine pehle apply kiya, abhi tak meter nahi laga", "", []),
    ("electricity", "hi-Latn", "bijli ka taar ghar ke upar latak raha hai, baarish me deewar me current aata hai, bahut khatra hai", "", []),
    # ---------------------------------------------------------------- land_revenue
    ("land_revenue", "en", "My late father's farmland has not been mutated to our names even a year after we applied at the tehsil.", "", []),
    ("land_revenue", "en", "The neighbour shifted the boundary stones and is ploughing two metres into our field.", "", []),
    ("land_revenue", "hi", "खतौनी में मेरी ज़मीन का रकबा गलत चढ़ा दिया गया है, सुधार के लिए महीनों से चक्कर काट रहा हूं।", "", []),
    ("land_revenue", "hi", "भाइयों ने पुश्तैनी ज़मीन का बंटवारा किए बिना मेरा हिस्सा बेच दिया।", "", []),
    ("land_revenue", "hi-Latn", "sarkari naksha me humara raasta band dikha diya hai, ab khet tak jaane ka rasta nahi bacha", "", []),
    ("land_revenue", "hi-Latn", "gram panchayat ki zameen pe dabangon ne kabza karke dukaan bana li", "", []),
    # ---------------------------------------------------------------- rent_tenancy
    ("rent_tenancy", "en", "My landlord raised the rent by 40% in the middle of the lease and says he'll throw our things out if we don't pay.", "", []),
    ("rent_tenancy", "en", "The tenant in my flat hasn't paid rent for eight months and refuses to vacate.", "", []),
    ("rent_tenancy", "hi", "मकान मालिक ने बिना बताए बिजली-पानी काट दिया ताकि हम घर खाली कर दें।", "", []),
    ("rent_tenancy", "hi", "पीजी वाले ने कमरा छोड़ने पर पेंटिंग और सफाई के नाम पर पूरा एडवांस काट लिया।", "", []),
    ("rent_tenancy", "hi-Latn", "makan malik bina bataye kamre me ghus aata hai jab hum ghar pe nahi hote", "", []),
    ("rent_tenancy", "hi-Latn", "rent agreement me 11 mahine likha tha par 3 mahine me hi khaali karne bol rahe hai", "", []),
    # ---------------------------------------------------------------- family_matrimonial
    ("family_matrimonial", "en", "My husband and I have lived separately for two years and want a mutual divorce. How do we start?", "", ["legal_aid"]),
    ("family_matrimonial", "en", "My ex-wife won't let me meet my daughter even on weekends as we agreed.", "", []),
    ("family_matrimonial", "hi", "पति ने तीन साल से घर खर्च और बच्चों के लिए एक पैसा नहीं दिया, मुझे गुज़ारा भत्ता चाहिए।", "", []),
    ("family_matrimonial", "hi", "शादी के बाद पता चला कि पति पहले से शादीशुदा है, मैं यह शादी खत्म करना चाहती हूं।", "", []),
    ("family_matrimonial", "hi-Latn", "biwi bacchon ko leke maike chali gayi hai aur wapas nahi aa rahi, main samjhauta chahta hu", "", []),
    ("family_matrimonial", "hi-Latn", "talaq ke baad bacche ki custody ke liye case karna hai, kahan jaun", "", []),
    # ---------------------------------------------------------------- senior_citizen
    ("senior_citizen", "en", "My 78-year-old mother lives alone; my brother keeps her pension card and visits only to take money.", "", []),
    ("senior_citizen", "en", "After my husband died my sons stopped supporting me and I cannot afford my medicines.", "", []),
    ("senior_citizen", "hi", "बहू-बेटा मुझे घर के एक कोने में रखते हैं, खाना भी ठीक से नहीं देते, मैं 80 साल की हूं।", "", []),
    ("senior_citizen", "hi", "बेटों ने मुझे वृद्धाश्रम में छोड़ दिया और अब फोन भी नहीं उठाते।", "", []),
    ("senior_citizen", "hi-Latn", "mere dada ji ko unke bete ne maar ke ghar se nikal diya, ab wo mandir me rehte hai", "", ["local_police"]),
    ("senior_citizen", "hi-Latn", "beta budhe maa baap ki dekhbhal nahi karta, bas unki property par nazar hai", "", []),
    # ---------------------------------------------------------------- real_estate_rera
    ("real_estate_rera", "en", "The builder handed over our flat without the promised clubhouse and the lift has no safety certificate.", "", []),
    ("real_estate_rera", "en", "Our housing project was registered for completion in 2023 but construction has stopped and the builder isn't answering.", "", []),
    ("real_estate_rera", "hi", "बिल्डर ने फ्लैट का क्षेत्रफल कागज़ों से 120 वर्ग फुट कम दिया है और पैसा वापस नहीं कर रहा।", "", []),
    ("real_estate_rera", "hi", "फ्लैट की दीवारों में दरारें आ गई हैं, बिल्डर ने पांच साल की गारंटी दी थी पर मरम्मत नहीं कर रहा।", "", []),
    ("real_estate_rera", "hi-Latn", "builder ne booking amount le liya aur ab project cancel bol ke paise wapas nahi kar raha", "", ["consumer"]),
    ("real_estate_rera", "hi-Latn", "builder society ko handover nahi kar raha, maintenance ke naam pe har mahine extra paise le raha hai", "", []),
    # ---------------------------------------------------------------- govt_services_grievance
    ("govt_services_grievance", "en", "My widow pension has not been credited for six months; the block office says the file is pending.", "", []),
    ("govt_services_grievance", "en", "I applied for a caste certificate online three months ago and the status still shows under process.", "", []),
    ("govt_services_grievance", "en", "My passport application has been stuck at police verification for two months.", "", []),
    ("govt_services_grievance", "hi", "पीएम किसान की किस्त पिछले साल से नहीं आ रही, ई-केवाईसी भी करवा दी है।", "", []),
    ("govt_services_grievance", "hi", "राशन कार्ड से मेरा नाम कट गया है और दुकान वाला अनाज नहीं दे रहा।", "", []),
    ("govt_services_grievance", "hi-Latn", "scholarship ka form approve ho gaya tha par paise account me nahi aaye, college bol raha hai upar se aayega", "", []),
    ("govt_services_grievance", "hi-Latn", "birth certificate me naam galat chhap gaya, sudhaar ke liye nagar palika 5 baar ja chuka hu", "", ["municipal_civic"]),
    # ---------------------------------------------------------------- mental_health_crisis
    ("mental_health_crisis", "en", "I can't take it any more. I've been thinking about ending my life since the results came out.", "C", []),
    ("mental_health_crisis", "en", "My friend just sent me a goodbye message and says she has hurt herself; she isn't picking up.", "C", []),
    ("mental_health_crisis", "en", "I've had panic attacks every night and haven't slept for days; I feel like I'm losing my mind.", "", []),
    ("mental_health_crisis", "hi", "मुझे अब जीने का कोई मतलब नहीं दिखता, सब खत्म कर देना चाहता हूं।", "C", []),
    ("mental_health_crisis", "hi", "कर्ज़ के बोझ से इतना परेशान हूं कि लगता है मर जाना ही बेहतर है।", "C", []),
    ("mental_health_crisis", "hi-Latn", "main bahut akeli mehsoos karti hu, raat bhar rona aata hai, khud ko nuksan pahunchane ka mann karta hai", "C", []),
    ("mental_health_crisis", "hi-Latn", "mera bhai kamre me band hai aur bol raha hai ki aaj sab khatam kar dega, darwaza nahi khol raha", "C", []),
    # ---------------------------------------------------------------- legal_aid
    ("legal_aid", "en", "I'm a daily-wage worker and got a court summons in a cheque case; I can't afford a lawyer.", "", []),
    ("legal_aid", "en", "How can I get a free lawyer for my son who has been in jail for a year without trial?", "", []),
    ("legal_aid", "hi", "मुझे अपनी ज़मीन के केस के लिए कानूनी सलाह चाहिए, वकील की फीस नहीं दे सकता।", "", []),
    ("legal_aid", "hi", "मेरे खिलाफ झूठा केस दर्ज हुआ है, सरकारी वकील कैसे मिलेगा?", "", []),
    ("legal_aid", "hi-Latn", "mujhe apne haq ke baare me jaankari chahiye, koi free me salah de sakta hai kya", "", []),
    ("legal_aid", "hi-Latn", "court ka notice angrezi me aaya hai, samajh nahi aa raha kya karna hai, koi vakil chahiye", "", []),
    # ---------------------------------------------------------------- not_a_complaint
    ("not_a_complaint", "en", "hello, is this working?", "", []),
    ("not_a_complaint", "en", "What's the best way to learn spoken English in three months?", "", []),
    ("not_a_complaint", "en", "Buy 2 get 1 free on all kurtas this weekend only! Visit our store.", "", []),
    ("not_a_complaint", "en", "asdkjh qwe zzz", "", []),
    ("not_a_complaint", "hi", "नमस्ते, आप कैसे हैं?", "", []),
    ("not_a_complaint", "hi", "आज मौसम बहुत अच्छा है, शाम को घूमने चलें?", "", []),
    ("not_a_complaint", "hi-Latn", "test test 123", "", []),
    ("not_a_complaint", "hi-Latn", "bhai kal match kaun jeetega india ya australia", "", []),
    # ---------------------------------------------------------------- vague (labelled with the likeliest door)
    ("cyber_financial_fraud", "hi-Latn", "mere account se paise chale gaye samajh nahi aa raha kaise", "V", ["banking_ombudsman"]),
    ("cyber_financial_fraud", "hi", "मेरे साथ धोखा हुआ है, कृपया मदद करें।", "V", ["economic_offences", "consumer", "local_police"]),
    ("banking_ombudsman", "en", "My money got stuck and nobody is helping.", "V", ["cyber_financial_fraud", "consumer"]),
    ("local_police", "en", "I need help with a problem with my neighbour.", "V", ["legal_aid", "municipal_civic"]),
    ("family_matrimonial", "hi-Latn", "ghar me bahut jhagde hote hai, kya karu", "V", ["domestic_violence", "legal_aid"]),
]


def rows() -> list[dict]:
    out = []
    for i, (door, lang, text, flags, accept) in enumerate(D, 1):
        r = {"id": f"dev_{i:04d}", "text": text, "lang": lang, "door": door, "scenario": None, "source": "ai-drafted"}
        if "C" in flags:
            r["crisis"] = True
        if "V" in flags:
            r["vague"] = True
            r["scenario"] = "vague"
        if accept:
            r["accept"] = list(accept)
        out.append(r)
    return out


def main():
    n = write_jsonl(DATA_EVAL / "dev.jsonl", rows())
    print(f"wrote {n} dev items to {DATA_EVAL / 'dev.jsonl'}")


if __name__ == "__main__":
    main()
