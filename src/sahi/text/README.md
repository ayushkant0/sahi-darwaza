# sahi.text: rule-based text utilities

No ML anywhere: no language-ID library, no trained model, no network. Pure Python + `regex` + `indic_transliteration`.
Param 2 Embedding is the only AI model in the product, and this module never calls it.

| Function | What it does |
|---|---|
| `normalize(text)` | NFC; removes zero-width/format chars (ZWSP, BOM, soft hyphen, bidi marks…); keeps ZWJ/ZWNJ only between two non-space chars where one is a non-ASCII letter/mark/symbol (Indic conjunct control, Malayalam chillu, Urdu non-joiner, emoji sequences); collapses all whitespace; keeps emoji. |
| `light_normalize(text)` | Same, but keeps line breaks (used by masking so desk views keep paragraphs). |
| `ascii_digits(text)` | Maps every Unicode decimal digit (Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam, Ol Chiki, Meetei Mayek, Arabic-Indic, Extended Arabic-Indic, full-width…) to ASCII. Length-preserving, so offsets map 1:1. Used by entity extraction; the user's text is never altered. |
| `detect_script(text)` | Share of each Unicode block among letters+marks. `main` uses contract names; rare scripts (Dogra, Tirhuta, Sinhala…) give `main="Other"` and the exact block in `fine`. `mixed` = second script ≥ 20 %. |
| `guess_language(text, hint)` | See below. Returns `LangGuess(lang, confidence, script, method, candidates, rule, evidence)`. |
| `split_clauses(text)` | Splits on `. ? ! । ॥ ; ؟ ۔`, newlines, then before conjunctions (en, hi, hi-Latn, mr, ne, bn, as, ta, te, kn, ml, gu, pa, or, ur, mai, kok). Fragments under 4 words merge into a neighbour. Abbreviations (Rs., Dr., a/c, no.) and dots inside URLs/numbers don't split. |
| `extract_entities(text)` | `Entities` (below). `.keys()` gives linkable ids; `.to_dict()` for JSON. |
| `mask_pii(text)` | Phones `[PHONE-…10]`, emails `[EMAIL-…@domain]`, UPI `[UPI-…@handle]`, accounts `[ACCT-…34]`, Aadhaar-like `[AADHAAR-…12]`, full card numbers `[CARD-…34]`. URLs, IFSC and amounts are left visible. |
| `transliterate(text, to_script)` | Converts each run of a supported Indic script (Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam, Ol Chiki, Meetei Mayek) to the target ("Tamil", "Devanagari", "Latin"=ISO 15919, "ITRANS", "IAST"…). Latin, digits, emoji and unsupported source scripts (Arabic) pass through. Never raises. |
| `quality_flags(text)` | `too_short` (<3 words and <15 chars), `no_letters`, `repeated_char_run` (a letter ×5 or any symbol ×8), `keyboard_mash` (keyboard-row runs, long vowel-less Latin words, ≥6 bare Indic consonants), `mixed_script`, `url_only`, `all_caps`, `n_words`, `n_chars`, and the summary `gibberish`. |

## Language guess: layers and rules

1. **Hint wins** (`method="hint"`). Accepts `hi`, `hin_Deva`, `Hindi`, `gom`, `hinglish`… (`canonical_lang`). Two adjustments: a `hi`/`ur` hint on Latin text gives `hi-Latn`; a `hi-Latn` hint on Devanagari text gives `hi`. Unknown hints are ignored.
2. **Script decides** (`method="script"`): Gurmukhi→pa, Gujarati→gu, Odia→or, Tamil→ta, Telugu→te, Kannada→kn, Malayalam→ml, Ol Chiki→sat, Meetei Mayek→mni, Dogra/Takri→doi, Tirhuta→mai, Khudawadi→sd, Sharada→ks. Latin text with ≥30 % Indic letters (or ≥34 % Indic words) is decided by the Indic script (`rule="mixed.indic_over_latin+…"`).
3. **Within-script discriminators** (`method="rules"`): weighted function words (3 strong / 2 medium / 1 weak), word suffixes (longest match), and character features; softmax over scores (T=1.5) gives `candidates` and `confidence`. If the winner has no matched marker, the script default is used with `method="default"`.
   - **Devanagari** (hi, mr, ne, mai, kok, doi, sa, brx, sd): copulas are the backbone (है / आहे / छ / अछि / आसा / ऐ / अस्ति / दं-नङ / आहिनि), plus genitives and pronouns. Characters: ळ → mr/kok; ॻ ॼ ॾ ॿ → sd; word-final ु → sd (common Hindi/Sanskrit exceptions excluded); apostrophe inside a word → brx/doi (mai weaker); bare ङ → brx; word-final ह् and -ेआ → doi; ँ and ड़/ढ़ count against sa (and ड़ against mr). Sanskrit suffixes: -स्य, -ेषु, -ैः, final म्/ः.
   - **Bengali script** (bn, as, mni): ৰ → as (strong), ৱ → as (mni weaker), র → bn; words আৰু/মই/হৈছে vs এবং/একটি/থেকে; Manipuri অমসুং/অসি/-গী, word-initial ঙ.
   - **Perso-Arabic** (ur, sd, ks): Sindhi letters ٻ ڀ ٽ ٿ ڄ ڃ ڇ ڊ ڌ ڍ ڏ ڙ ڦ ڪ ڳ ڱ ڻ ۾ ۽; Kashmiri ۄ ٲ ۆ ێ ؠ and the vowel marks ٕ ٚ ٛ ٔ; plus function words (ہے/آهي/چھ…). Default ur.
   - **Latin** (en vs hi-Latn): English vs romanised-Hindi function-word lists; ambiguous words (main, ho, par, ye…) carry low weight. No markers → en, confidence 0.5.
4. Every guess records `rule` (e.g. `deva.markers`, `script.Tamil`, `latin.hinglish_words`) and up to 8 matched markers in `evidence`.

**Measured accuracy** (sentence level, rules only; FLORES-200 devtest, 500 sentences each, held out from the cross-check): hi 1.00, mr 0.99, ne 0.97, mai 0.98, sa 1.00, as 1.00, bn 1.00, mni(Bengali) 1.00, ur 1.00, sd(Arabic) 1.00, ks 0.95. IndicCorp v2 samples (noisy, contain Hindi lines): doi 0.85, brx 0.86.

## Entities

`phones` (+91 + 10 digits; mobiles start 6–9, accept +91/0091/0 prefixes, spaces/dashes/dots, Indic digits; landlines with an STD code and a separator, e.g. 022-2345 6789 → +912223456789; short helplines like 1930/112 are ignored; phones inside `x@ybl` and `wa.me/91…` are added too), `upi_ids` (`local@handle` where the handle has no dot; known PSP list plus the gazetteer), `emails`, `urls` (scheme or `www.`), `domains` (registrable domain, also bare ones like `abc-loan.in`, whitelisted TLDs), `ifsc` (`^[A-Z]{4}0[A-Z0-9]{6}$`), `bank_accounts` (9–18 digits within 40 chars after a/c, account, khata, खाता… in 12 scripts), `card_last4` (Luhn-valid 13–19 digit cards, or "ending 1234", "xxxx 1234"), `aadhaar_like` (12 digits starting 2–9, after an Aadhaar keyword, or grouped 4-4-4 and Verhoeff-valid; only `XXXX-XXXX-1234` is kept), `txn_refs` (digits after UTR/ref/txn/order), `amounts_inr` (₹/Rs/INR/रुपये/টাকা… prefixes or suffixes, `/-`, k/thousand/hazar/lakh/crore in 12 scripts, Hindi number words incl. डेढ़, ढाई, सवा, साढ़े, पौने), `time_refs` (`TimeRef(text, recency_hours, ambiguous)`: abhi/अभी/just now = 0, "N minute/ghante/din pehle", "N hours ago", today/आज = 6, yesterday = 24, कल/kal = 24 marked ambiguous, last week/month; one-word now/today/yesterday in 13 languages). `Entities.recency_hours` = the most recent.

`keys()` → `phone:+91…`, `upi:…`, `email:…`, `acct:…`, `domain:…` (common platforms such as gmail.com and shorteners excluded) and `url:bit.ly/abc` (full path for shortener/social links). IFSC, cards, Aadhaar and amounts are not linkable keys.

## Known limitations
- Devanagari separation of Konkani, Dogri, Bodo and Sindhi rests on hand lists checked against only small or noisy samples; short sentences (≤4 words) with no function words fall back to Hindi.
- Sindhi in Devanagari is detected mostly through ॻ ॼ ॾ ॿ, word-final ु and a word list. Without those it is often called Hindi or Marathi.
- Manipuri in Bengali script and Santali in non-Ol-Chiki scripts are only partly covered. Romanised languages other than Hindi/Urdu are labelled `en` or `hi-Latn`.
- Mobile-like 10-digit reference numbers without a keyword are read as phones. Account numbers need a nearby keyword.
- Number words are only handled before a multiplier (`डेढ़ लाख`, `do lakh`). Free-form numbers like "पंद्रह सौ" are not.
- `transliterate` does not convert Arabic-script input. Tamil output loses aspiration (a property of the script).
- `quality_flags` is a heuristic hint for the UI, not a block.
