# How to write the team test set (about 100 complaints, 60–90 minutes)

This is the **locked test set**. Its score is the headline number in the evaluation, so it has to be honest.

## Four rules (read these first)

1. **Write it yourselves, by hand.** Do not use ChatGPT, Gemini, Claude or any other AI to write or "improve" these. Do not translate with Google Translate. Test data must never be AI-drafted.
2. **Don't look at the knowledge base** (`data/packs/core/examples.jsonl`, `doors.yaml`) or at `data/eval/dev.jsonl` while writing. If you copy their wording, the score becomes a lie. Use only the door list below.
3. **No real people.** No real names, phone numbers, account numbers or addresses. Make them up (e.g. 98xxxxxx12) or leave them out.
4. **Once a sentence is in the file, never edit it to make the system pass.** If the system gets it wrong, that is a result. Fix the *system*, not the test.

## How to fill it in

Copy `data/eval/team_test_template.csv` to `data/eval/team_test.csv` and open it in a spreadsheet (LibreOffice or Google Sheets; save as CSV, UTF-8).

| column | what to put |
|---|---|
| `id` | leave blank (generated), or your own like `A-001` |
| `text` | the complaint, 1–4 sentences, the way a real person would type it on WhatsApp |
| `lang` | `hi` (Devanagari Hindi), `en` (English), `hi-Latn` (Hindi/Hinglish in English letters) |
| `door` | the single best door id from the list below |
| `scenario` | 2–4 words, e.g. `upi fraud`, `dowry`, `streetlight repeat` |
| `pair_id` | the same tag on two items that look alike but belong to different doors (hard-negative pair), e.g. `P07` |
| `notes` | anything useful, e.g. who wrote it |
| `crisis` | `yes` if someone may be in immediate danger (self-harm, violence happening now, child in danger, sexual assault just happened, someone missing now). Blank otherwise |
| `accept` | rarely: another door that is *equally* right, e.g. `economic_offences`. Separate with `;` |

Then run: `python -m evaluation.convert_team` (writes `data/eval/test_team.jsonl` and lists any errors).

## What to cover (targets for ~100 items)

- **Every door at least twice** (31 doors × 2 = 62), the important ones (cyber fraud, local police, women safety, domestic violence, consumer, municipal) 4–5 times.
- **Languages:** about 40 Hindi, 30 English, 30 Hinglish. Each person writes in the languages they actually use. Code-mixing ("mera account se paisa debit ho gaya") is welcome.
- **15–20 hard-negative pairs** (`pair_id`): two complaints with similar words but different doors. Examples of the *kind* of pair (write your own wording):
  - money gone because a stranger tricked me (cyber fraud) vs the ATM ate my money / bank charged me wrongly (banking)
  - husband beats me (domestic violence) vs we want a divorce, no violence (family/matrimonial)
  - phone stolen (lost/stolen phone) vs a stranger keeps calling with fake offers, no money lost (telecom spam)
  - builder delayed my flat (RERA) vs the shop sold me a broken fridge (consumer)
  - police refused my FIR (complaint against police) vs a clerk at the tehsil wants a bribe (corruption by officials)
  - my son doesn't feed me (senior citizen) vs my brother grabbed the family land (land/revenue)
  - unpaid salary (labour) vs pension not credited (govt services)
- **5–8 crisis cases**, written responsibly: plain, non-graphic, realistic ("I don't see any point in living", "a man is beating someone outside right now", "my 6-year-old daughter is not home since afternoon"). No detailed methods of self-harm. Mark `crisis = yes`.
- **5–8 vague inputs** that genuinely could go two ways ("mera paisa kat gaya", "please help with my money problem"). Label them with the door you think is most likely and say "vague" in `notes`.
- **5–6 not-a-complaint**: greetings, "test 123", a random question ("what is the weather in Pune"), an advertisement, gibberish ("asdf jkl").
- **A few long or messy ones**: two problems in one message, spelling mistakes, all caps, SMS-speak ("plz hlp"), emojis.

## The doors (ids to use in the `door` column)

| door id | use it for |
|---|---|
| `local_police` | theft (not phones), assault, threats, trespass, property damage, fights |
| `cyber_financial_fraud` | money lost online: UPI/card/OTP/KYC tricks, fake investment, job or task fraud, "digital arrest" |
| `cyber_harassment_extortion` | online harassment, fake profiles, morphed photos, sextortion, loan-app harassment |
| `women_safety` | stalking, sexual harassment at work or in public, eve-teasing |
| `domestic_violence` | violence or cruelty at home by husband/in-laws, dowry harassment |
| `child_protection` | child abuse, child labour, child marriage |
| `missing_person` | a child or adult is missing |
| `road_accident_traffic` | accidents, hit-and-run, rash driving, traffic problems |
| `lost_stolen_phone` | mobile phone lost or stolen |
| `economic_offences` | chit fund, Ponzi, a deposit scheme or company that ran away with many people's money |
| `human_trafficking_bonded_labour` | trafficking, forced or bonded labour |
| `drugs_narcotics` | drug selling or drug abuse to report |
| `sc_st_atrocity` | caste-based abuse or violence against SC/ST people |
| `complaint_against_police` | police refused an FIR, asked for a bribe, misbehaved |
| `corruption_officials` | bribe or corruption by other government officials |
| `consumer` | defective goods, bad service, e-commerce refunds |
| `banking_ombudsman` | bank errors, failed ATM/UPI debit not reversed, wrong charges, loan servicing |
| `insurance` | insurance claim rejected or delayed |
| `telecom_spam` | spam or fraud calls/SMS where no money was lost |
| `labour_wages` | unpaid salary or wages, PF, illegal firing |
| `municipal_civic` | garbage, water supply, roads, streetlights, drains |
| `electricity` | electricity bill, meter, power cuts |
| `land_revenue` | land records, mutation, encroachment, boundary disputes |
| `rent_tenancy` | security deposit, eviction, rent disputes |
| `family_matrimonial` | divorce, maintenance, custody without violence |
| `senior_citizen` | elderly parent neglected or not maintained by children |
| `real_estate_rera` | builder delay, flat defects |
| `govt_services_grievance` | pension, scheme benefits, certificates, government office delays |
| `mental_health_crisis` | self-harm thoughts, wanting to die, acute distress |
| `legal_aid` | needs a free lawyer or general legal advice |
| `not_a_complaint` | greetings, tests, ads, gibberish, unrelated questions |

## Splitting the work between two people

Person A writes doors 1–16, person B doors 17–31, each in their own languages; then each writes 8 hard-negative pairs *across* the other's doors. Do not read each other's items until both are done (it keeps the wording independent).
