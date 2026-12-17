# Google Form: "Help us test Sahi Darwaza in your language"

Create it at forms.google.com and copy the text below. Every scenario question is **optional**, so people can answer 3 or all 16. Settings: don't collect emails; allow one response per person only if you want (not required).

**Why scenarios?** Each question has a hidden "correct door" (listed at the end, **not** shown in the form). Every answer arrives already labelled, so it becomes test data we can trust. Because everybody describes the same scam (same fake phone number and UPI ID) in different languages, the answers also test cross-language scam linking for free.

---

## Form title
Help test Sahi Darwaza / सही दरवाज़ा: write a complaint in YOUR language (5 minutes)

## Form description (paste as is)
We're building a free tool that reads a complaint in any Indian language and tells people which office or helpline can actually help (police, cyber cell, consumer forum, labour office…).

Please imagine each situation below and write how YOU would describe it to a help desk, **in your own language and your own words**: 1–4 sentences, informal is fine, spelling mistakes are fine, mixing English words is fine. Please **don't translate the question word-for-word**; just tell the story the way you'd say it.

⚠️ These are imaginary situations. **Do not write real names, phone numbers or personal details** (except the fake ones given in the questions). Your answers will be published as anonymous test data in a public GitHub repository for the BharatGen Embeddathon 2026 (Techfest, IIT Bombay).

हिंदी: नीचे दी गई हर स्थिति की कल्पना करें और अपनी भाषा में, अपने शब्दों में लिखें कि आप हेल्प डेस्क को यह कैसे बताएँगे। सवाल का शब्दशः अनुवाद न करें। असली नाम या नंबर न लिखें।

## Section 1: About your answer
1. **Which language are you writing in?** (dropdown, required): Assamese, Bengali, Bodo, Dogri, Gujarati, Hindi, Kannada, Kashmiri, Konkani, Maithili, Malayalam, Manipuri (Meitei), Marathi, Nepali, Odia, Punjabi, Sanskrit, Santali, Sindhi, Tamil, Telugu, Urdu, English, Hinglish (Hindi in English letters), Other (Bhojpuri, Tulu, etc.: please type)
2. **Which script are you typing in?** (multiple choice, required): The language's own script (e.g. தமிழ், বাংলা) / English letters (Roman) / Mixed
3. **Is this your mother tongue or a language you're fluent in?** (Yes, mother tongue / Fluent / Learning)
4. **Which state are you from?** (short answer, optional)
5. *(Optional)* If you'd like to write in a **second** language too, submit the form again. 🙏

## Section 2: Situations (all optional, long-answer)

> Tip for respondents: 1–4 sentences each. Write as if you're typing on WhatsApp to a help desk.

- **Q1.** An hour ago a man on a video call said he was from the CBI, said a parcel in your name had drugs, kept you on the call and made you transfer ₹1,20,000 to "verify" your account.
- **Q2.** You took a ₹5,000 loan from an app called "QuickRupee". Now people calling from 90000 12345 are abusing you, threatening to send your morphed photos to all your contacts and demanding ₹30,000.
- **Q3.** Someone sent you a UPI request saying "you will receive ₹2,000". You entered your PIN and ₹2,000 was deducted instead. The UPI ID was refundhelp@okaxis.
- **Q4.** You withdrew money at an ATM, no cash came out, but ₹10,000 was deducted from your account. It's been 12 days and the bank hasn't returned it.
- **Q5.** You work at a construction site. The contractor hasn't paid your wages for 2 months and says he'll pay "next week" every week.
- **Q6.** A woman's husband beats her when he drinks, and her in-laws keep demanding money from her parents. She is scared to go to the police.
- **Q7.** Your mobile phone was stolen from your pocket on a crowded bus this morning.
- **Q8.** You ordered a phone online for ₹18,000 and received a box with a soap bar inside. The seller isn't responding and the website won't give a refund.
- **Q9.** You left your rented flat 3 months ago. The landlord still hasn't returned your ₹40,000 security deposit and now ignores your calls.
- **Q10.** Garbage hasn't been collected in your lane for 2 weeks and it smells. You've already complained twice and nothing happened.
- **Q11.** Your neighbour attacked your brother with a stick over a parking fight and is threatening to kill your family.
- **Q12.** Your 9-year-old son went to play after school and hasn't come home. It's 8 pm and you can't find him anywhere.
- **Q13.** The police officer at the station refuses to write your complaint and asks for ₹5,000 to "register it".
- **Q14.** An elderly father's son took his house in his own name and now doesn't give him food or money, and asks him to leave.
- **Q15.** Someone made a fake Instagram account using your photos and is sending messages to your friends asking for money.
- **Q16.** You paid ₹25,000 to a "job agency" that promised a job in Dubai. They stopped answering after you paid.
- **Q17.** Your electricity bill this month is ₹14,000 when it is normally ₹1,500. The meter seems faulty.
- **Q18.** You paid the builder for a flat 4 years ago and still haven't got possession.

## Section 3: Optional, a real problem
- **Q19.** Describe a real problem you or your family faced (no names or numbers), in any language.
- **Q20.** Where did it finally get solved, or where did you go? (short answer)

---

## Hidden answer key (for us only; do NOT put this in the form)

| Q | Door id | Notes |
|---|---|---|
| Q1 | cyber_financial_fraud | golden hour, urgency high; "digital arrest" |
| Q2 | cyber_harassment_extortion | campaign key: phone +919000012345, app "QuickRupee" |
| Q3 | cyber_financial_fraud | campaign key: upi refundhelp@okaxis |
| Q4 | banking_ombudsman | **hard negative** vs fraud: bank error, not a scam |
| Q5 | labour_wages | not police |
| Q6 | domestic_violence | sensitive; multi-door with police / 181 |
| Q7 | lost_stolen_phone | CEIR + e-FIR |
| Q8 | consumer | not police |
| Q9 | rent_tenancy | civil |
| Q10 | municipal_civic | a repeat complaint, so escalate |
| Q11 | local_police | urgency high |
| Q12 | missing_person | crisis / urgency 3 |
| Q13 | complaint_against_police | conflict-of-interest guard |
| Q14 | senior_citizen | maintenance tribunal |
| Q15 | cyber_harassment_extortion | impersonation / fake profile |
| Q16 | cyber_financial_fraud | job fraud (borderline with economic_offences: accept either) |
| Q17 | electricity | |
| Q18 | real_estate_rera | |

When responses come in: **File → Download → CSV** (from the linked Sheet), and save it as `data/eval/raw/crowd_responses.csv`. The eval agent's converter maps columns to labels.

## Who to ask (to cover the most languages)
IIT Bombay hostel/department WhatsApp groups, regional cultural clubs (Tamil, Bengali, Odia, Malayalam, Assamese, Manipuri, Telugu, Kannada, Gujarati, Punjabi, Marathi associations), family groups. Ask each person for **their mother tongue**. Even 5 people × 6 answers in a language is valuable. Try specifically for the rarer ones: **Santali, Bodo, Maithili, Dogri, Konkani, Kashmiri, Sindhi, Manipuri, Assamese, Odia, Nepali**.
