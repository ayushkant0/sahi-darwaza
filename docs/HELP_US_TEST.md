# Messages to send (copy-paste into WhatsApp)

People reply in WhatsApp with plain text. You (the team lead) copy the replies into two text files; the coordinator converts them. No forms, no spreadsheets, no formats for helpers to learn.

---

## Message 1: for friends (any language). Takes about 3 minutes.

> 🙏 Quick favour, 3 minutes: we're building a free tool for the IIT Bombay Techfest (BharatGen) hackathon that tells people which office or helpline can help with their problem (police, cyber cell, consumer court…), in any Indian language. We need test sentences written by real people, in **your mother tongue**.
>
> **Just reply to this message** with your language and any 3–5 of the situations below, each written **in your own words, in your language**, the way you'd type it on WhatsApp. Informal is fine, spelling mistakes are fine, English words are fine. Please don't translate word-for-word; just tell the story. Imaginary situations: no real names or numbers.
>
> Format: `Language: Tamil` and then `3 - <your sentence>`
>
> 1. A video caller claiming to be CBI scared you and made you transfer ₹1,20,000 an hour ago
> 2. A loan app ("QuickRupee") is calling from 90000 12345, threatening to send your morphed photos to your contacts
> 3. You entered your UPI PIN on a "you will receive ₹2,000" request and ₹2,000 was deducted (UPI ID refundhelp@okaxis)
> 4. ATM gave no cash but ₹10,000 was debited, and the bank hasn't returned it in 12 days
> 5. The contractor hasn't paid your wages for 2 months
> 6. A woman's husband beats her when drunk and her in-laws demand money
> 7. Your phone was stolen on a crowded bus this morning
> 8. You ordered a ₹18,000 phone online and got a soap bar; no refund
> 9. The landlord won't return your ₹40,000 deposit
> 10. Garbage hasn't been collected for 2 weeks; you already complained twice
> 11. The neighbour attacked your brother with a stick and threatens to kill your family
> 12. Your 9-year-old didn't come home after playing; it's 8 pm
> 13. The police officer refuses to write your complaint and asks for ₹5,000
> 14. An old father's son took his house and now won't feed him
> 15. Someone made a fake Instagram account with your photos and is asking your friends for money
> 16. You paid ₹25,000 to a "job agency" for a Dubai job and they vanished
> 17. Your electricity bill is ₹14,000 instead of the usual ₹1,500
> 18. The builder hasn't given your flat for 4 years
>
> Example reply:
> `Language: Marathi`
> `7 - आज सकाळी गर्दीच्या बसमध्ये माझा मोबाईल कोणीतरी चोरला`
>
> Please forward to friends who speak **Tamil, Telugu, Bengali, Odia, Assamese, Malayalam, Kannada, Gujarati, Punjabi, Marathi, Manipuri, Santali, Bodo, Maithili, Konkani, Kashmiri, Dogri, Sindhi, Nepali or Urdu**. Even one reply helps! Your sentences will be shared anonymously as public test data. Thank you! 🙌

---

## Message 2: for the teammate (Hindi / English / Hinglish). About 30–40 minutes, by 3:15 PM.

> Hi! The most important thing for our evaluation, and it needs a human: please write **~90 short test complaints** by **3:15 PM**. The judges care most about an honest test, and this IS that test.
>
> **How:** in WhatsApp, or a Google Doc/Notes, one complaint per line: `<door number> - <complaint>`. Mix **Hindi (Devanagari), English and Hinglish** (roughly a third each). That's 3 per door below. Write it like a real person typing on a phone: short or long, angry, confused, typos OK.
>
> ⚠️ Rules: (1) **Don't open our repo's examples file** while writing (it would make the test meaningless). (2) Imaginary details only, no real names or numbers. (3) Make some of them **tricky**: vague ("paise kat gaye"), two problems in one message, or ones that look like one door but belong to another.
>
> Doors:
> 1 Theft, assault, threats (police station)
> 2 Online money fraud (UPI/OTP/fake call)
> 3 Online harassment, fake profile, sextortion
> 4 Stalking or sexual harassment of a woman
> 5 Domestic violence or dowry
> 6 Child abuse, child labour, child marriage
> 7 Missing person
> 8 Road accident or traffic
> 9 Lost or stolen phone
> 10 Chit fund or Ponzi scheme (many people cheated)
> 11 Human trafficking or bonded labour
> 12 Drugs
> 13 Caste atrocity (SC/ST)
> 14 Police refused FIR, asked for a bribe, misbehaved
> 15 Bribe by any other government official
> 16 Shop or online order cheating, defective product
> 17 Bank error or wrong charges (no fraudster)
> 18 Insurance claim rejected
> 19 Spam or fraud calls/SMS (no money lost)
> 20 Wages not paid, PF, fired illegally
> 21 Garbage, water, roads, streetlights
> 22 Electricity bill or power cuts
> 23 Land records or encroachment
> 24 Landlord or tenant dispute
> 25 Divorce, maintenance, custody (no violence)
> 26 Elderly parent neglected by children
> 27 Builder delay or defects (flat)
> 28 Pension, scheme benefit, certificate stuck at a govt office
> 29 Feeling suicidal or in deep distress (write carefully)
> 30 Needs a free lawyer or legal advice
> 31 Not a complaint ("hi", "what's the weather", gibberish)
>
> Example: `5 - pati roz sharab peeke maarta hai aur saas dahej ke liye taane deti hai`
>
> When done, just send me the text. I'll handle the rest. Thank you!!

---

## What YOU (team lead) do with the replies

- Friends' replies: open each WhatsApp chat, copy the messages, and paste them (in any order, with the `Language:` lines) into `data/eval/raw/friends_replies.txt`. WhatsApp's "Export chat → without media" .txt files can also go in `data/eval/raw/`.
- Teammate's list: paste it into `data/eval/raw/team_replies.txt`.
- If you also made the Google Form, save its CSV export as `data/eval/raw/crowd_responses.csv`.
- Then tell the coordinator ("test data is in"). It parses, cleans, removes phone numbers and labels everything.
