# Sahi Darwaza: web interface guide

For hackathon judges and team members. No technical knowledge needed. This guide describes what the pages do today, based on the code in `src/sahi/app/`.

## 1. Overview

The app has six pages. All six share the same header, a language toggle, a menu and a red "In danger? Call 112" bar.

| Page | Address | Who it is for |
|---|---|---|
| Right Door | `/` | A citizen. Types a problem in any language and sees which office or helpline to go to. |
| Assisted intake | `/assist` | An operator (CSC, paralegal, NGO worker, call-taker) typing for someone else. |
| Desk | `/desk` | Department staff. An inbox of saved complaints, with correction and status tools. |
| Radar | `/radar` | Senior officers. Trends, scam campaigns and repeat complaints. |
| Phone menu | `/ivr` | Anyone. A simulated phone keypad that reaches the same offices without typing. |
| How it works | `/about` | Judges and curious users. The pipeline, the model calls, languages, limits, privacy. |

Other things the server provides, none of them pages you would visit:

- `/favicon.ico` and `/robots.txt`. The robots file asks search engines to skip `/desk`, `/radar` and `/api/`.
- `/index.html` redirects to `/`.
- `/api/...` data endpoints used by the pages. Unknown API paths return a "not found" error.

A "door" means the right office or helpline for a problem, for example "Labour office" or "Cyber financial fraud". There are 31 doors.

## 2. Parts shared by every page

Top to bottom:

- **Skip link.** Hidden until you press Tab. It jumps to the main content.
- **Demo-mode bar.** A coloured strip that says "Demo mode: some parts are running on a stand-in (mock)...". It appears only when the real engine, the real store or the real door data is not loaded. If you see it, results are not real. When the real engine runs, the bar is hidden.
- **Brand.** "सही दरवाज़ा / Sahi Darwaza". Clicking it goes to `/`.
- **Language toggle.** A link at the top right ("हिंदी" or "English"). It reloads the page with `?ui=hi` or `?ui=en` and remembers your choice in a cookie. This changes the screen text only (see section 6).
- **Menu.** Right Door, Assisted intake, Desk, Radar, Phone menu, How it works. The current page is marked.
- **SOS bar.** "In danger? Call 112". The number is a tap-to-call link. It is on every page.
- **Footer.** A "not legal advice" notice, a line saying Param 2 Embedding is the only AI model with a link to the model-call table on `/about`, and a note to verify helplines.

Every page also works with the keyboard. Text from users is always shown as plain text, never as web markup.

## 3. Page by page

### 3.1 Right Door (`/`)

**Purpose.** A person describes a problem and gets the right doors, helplines and next steps.

**Elements, top to bottom**

1. **Heading and intro.** "Tell us what happened. We'll show you the right door."
2. **Text box.** "Describe your problem". Up to 5000 characters. Text direction adjusts to the script. Do not type passwords, OTPs or card numbers; the hint says so.
   - **Ctrl+Enter** (or Cmd+Enter) submits.
3. **"Find the right door" button.** One big button right under the box. Sends the text. While waiting, the button is disabled and the status line says "working". Empty text gives "Please write a few words about your problem first."
4. **"Or tap a picture" (optional).** Ten picture buttons: Money lost or cheated, Threat or violence, Online harassment or phone, Someone is missing, Home/landlord/land, Work or wages, Shop or online order, Government office, Street/water/power, Family matter. This helps people who find typing hard.
   - Tap one to select it. Tap it again to clear it.
   - A hint box then lists the doors that usually handle that category, with up to two helpline numbers each. The numbers are tap-to-call, so a person can get help without typing.
   - The picked category does not change the routing. It is used only after a result: if none of the shown doors belong to that category, a note appears ("You picked ... These doors also handle it") with the category's doors.
5. **"Try an example" list** (a folded section). Ten chips: Marathi digital arrest, Hinglish money deducted, Hindi unpaid wages, Tamil phone stolen, English builder delay, Hinglish violence at home, Bengali streetlight, Hindi police refused FIR, English fake profile, Gujarati deposit. Clicking a chip fills the text box and sets the language to "Auto". It does not submit. You still press the button.
6. **Language you wrote in.** A drop-down: Auto-detect plus the 22 scheduled languages, English and Hinglish. Leave it on Auto unless the guess is wrong. Your choice is remembered in the browser. If you change it after a result, the same text is analysed again with the new language.
7. **Privacy note.** The text is used only to find the door and is not sent to any office unless you choose to.

**Result area** (appears below the form; the page scrolls to it). Parts appear only when they apply, in this order:

- **Mock note.** A small notice if the result came from the stand-in engine.
- **Crisis banner** (red, announced to screen readers). "Please get help right now", a short message and big call buttons. Shown when the engine finds an emergency such as self-harm, a child in danger, or violence happening now. It always comes first. If no helpline is attached it shows 112.
- **Golden-hour banner** (gold). "Money lost just now? Call 1930 immediately". It has a 1930 call button, a four-step checklist (call 1930 or report online; keep the transaction ID, time, amount and the fraudster's number or UPI ID ready; ask your bank to block the card or stop the transaction; keep messages and take screenshots) and a link to cybercrime.gov.in.
- **"Language: X. Wrong? Change it"** line. Shows the detected language. The button moves focus to the language drop-down.
- **"Do not go back to the same station" banner.** For complaints against police or officials. Says to go to a senior officer (SP or Commissioner), the Police Complaints Authority or the anti-corruption bureau.
- **Privacy banner.** For sensitive matters (for example sexual violence, children, domestic violence). Says the complaint is kept confidential.
- **Urgency line.** "Urgency: urgent" or "emergency". Shown only for levels 2 and 3 and only when there is no crisis banner. Levels are routine, soon, urgent, emergency.
- **Clarify question.** A card titled "One quick question, so we send you to the right door". It shows one question and two or more answer buttons. It appears when two doors are too close to call. Clicking an answer re-runs the analysis with your answer, and the result replaces the question. The questions are pre-written; no AI writes them.
- **Not sure / not a complaint.** If no door is found you get a card with one of these titles: "We are not sure which door fits" or "This does not look like a complaint". It gives a reason (too short, unreadable, low confidence or not a complaint) and shows buttons for 15100 (free legal aid) and 112.
- **Door cards.** Up to three, titled "The right doors for you" (or "Doors that might fit" when the system is unsure). The first says "Best match". Each card has:
  - A door name and icon.
  - A match strength badge: strong, likely or weak match.
  - A "Police matter" or "Not a police matter" badge.
  - Helpline call buttons (number plus name), and links to official portals. Only links that begin with http or https are shown.
  - **"Why this door?"** (folded). Up to five reasons: a similar example complaint with its language and similarity score, or the part of the office's mandate that matched, or the clause of your message that matched.
  - **"Your rights and next steps"** (folded). Loads the door's card the first time you open it, from `/api/card/<door>/<ui language>`. It has headings, lists and links: what to bring, steps, rights. If the card is missing in your screen language it shows another language with a note. If no card exists it says details are being prepared.
- **"Your message has more than one problem."** Shown when the message has several parts that belong to different doors. Each quoted part is listed with its doors.
- **Result actions** (below the cards):
  - **Print or save slip.** Builds a one-page slip with the doors, helplines, portals, a golden-hour line if relevant, and the **Zero FIR** right if any police-side door is present. Then it opens the print dialog. Choose "Save as PDF" to keep it. The slip is in the screen language only.
  - **Share on WhatsApp.** Opens `wa.me` in a new tab with a text summary (doors, numbers, one portal link, a "not legal advice" line). Nothing is sent until the user picks a contact in WhatsApp.
  - **Send to the help desk (demo).** Saves the complaint into the demo desk inbox. The message "Sent to the demo desk. Reference: ..." shows a complaint ID. A note says it does not file a police complaint.

**Data it calls.** `GET /api/doors` (door names for the icon hints), `POST /api/analyze`, `GET /api/card/{door}/{lang}`, `POST /api/complaints`.

**States and errors.**
- Working: the status line says so and the button is disabled.
- Errors appear in red under the form: empty text, "Could not reach the server...", "Too many requests. Please wait a minute..." (rate limit, about 30 analyses a minute per visitor), "Something in the form is not valid", "routing engine unavailable", or "the model budget is used up; the demo is in offline mode".
- A failed card load shows the error inside the folded section, and you can open it again to retry.

### 3.2 Assisted intake (`/assist`)

**Purpose.** A faster, keyboard-first version for an operator who types for the complainant, saves the case to the desk and prints a bilingual slip.

**Elements.** The page has the form on the left and results on the right.

1. **Heading, intro and keyboard help.** "Ctrl+Enter find doors, Ctrl+S save to desk, Ctrl+P print slip, Esc twice to clear for the next person."
2. **Complainant reference** (phone or ID, up to 80 characters). Used only to spot repeat complaints. The hint says it is stored as a scrambled code and never shown.
3. **Language of the complaint.** Same drop-down as the citizen page (Auto-detect first). It is not remembered here.
4. **State.** A type-ahead list of states.
5. **District.** A type-ahead list that fills after you pick a state. Both come from `/api/places`. Free text is allowed. State and district are saved together as the complaint's location.
6. **What happened (in their words).** Text box, 5000 characters, with a counter.
7. **Voice note (optional).** Pick an audio file, up to 5 MB.
   - The file is uploaded at once. A line shows "Voice note attached (N KB). It will be kept for the officer, not transcribed."
   - A file that is too big or not audio is rejected with a message. The server also checks that the file content really looks like audio. Storage is capped.
   - **Nothing converts the audio to text.** A human officer plays it on the desk.
8. **Buttons.**
   - **Find doors** (Ctrl+Enter). Analyses the text. The results appear on the right. Save and Print become available.
   - **Save to desk** (Ctrl+S). Disabled until there is a result. Saves the complaint. The status line then shows "Saved to the desk. Reference: ...". If the same person has complained before, it adds "This person has complained about this N times: it is flagged as unresolved." If the same incident was reported by others, it adds "N other report(s) of the same incident found." Editing the text box after analysing disables Save again; analyse once more first.
   - **Print slip** (Ctrl+P). Disabled until there is a result. Prints a **side-by-side English and Hindi** slip, with the complaint reference if it was saved.
   - **Next person** (Esc twice). Clears the form, results and voice note, and puts the cursor in the reference box.
9. **Status line** under the buttons.

**Results panel.** Starts with "Doors, helplines and rights will appear here." After Find doors it shows the same result cards as the citizen page (crisis, golden hour, escalation, privacy, clarify question, abstain, door cards, multi-problem list). There are no WhatsApp or "Send to desk" buttons; the Save button replaces the latter. The channel is recorded as "assisted".

**Data it calls.** `GET /api/places`, `POST /api/voice-note`, `POST /api/analyze`, `POST /api/complaints`.

**Errors.** Same kinds as the citizen page, plus the voice-note messages above.

### 3.3 Desk (`/desk`)

**Purpose.** Department staff review saved complaints, correct the routing, change the status and read the audit trail.

**Login and PIN.**
- **No PIN set on the server.** The desk opens without a login, but only for a browser on the same machine as the server (127.0.0.1 or localhost). A remote visitor, or anyone arriving through a proxy that adds forwarding headers, is treated as not local. They see the login form, and entering a PIN does not help: the server answers that the desk is disabled until `SAHI_DESK_PIN` is set.
- **PIN set** (environment variable `SAHI_DESK_PIN`). Everyone sees a "Desk login" form with a password box and an "Open desk" button. A wrong PIN shows "Wrong PIN." A correct PIN sets a cookie that lasts 12 hours. Too many tries are rate-limited (about 10 per 5 minutes).
- If the login expires while you work, the desk hides itself and shows the login form again.
- The **Radar** page uses the same rule (section 3.4).

**Elements, top to bottom (once open).**

1. **Heading and intro.** "Sorted by urgency. Repeats mean the problem is still unresolved. Personal details are masked."
2. **Filter bar.**
   - **Door.** All, any of the 31 doors, or "Unmatched" (complaints that fit no door).
   - **Urgency.** All, 3 emergency, 2 urgent, 1 soon, 0 routine.
   - **Status.** Default "Open (not resolved)". Other choices: All, New, Assigned, Escalated, Resolved.
   - **I read.** English or Hindi. This sets the language for the "meaning bridge" below. It starts as the screen language.
   - **Refresh** button. Reloads the inbox. Changing a filter reloads it too.
3. **Summary line.** "Showing N of M complaints."
4. **Inbox table.** Columns: Urgency (a number 0 to 3, coloured), Door (name plus a snippet of the masked text), Language, Age (minutes, hours or days), Flags, Status.
   - **Order.** Highest urgency first. A complaint flagged "escalate" counts as one level higher. Within the same level, the newest first.
   - **Snippet.** The first 160 characters of the masked text. For sensitive complaints the snippet is replaced by "Sensitive: open to view".
   - Click a row, or use the arrow keys and Enter or Space, to open it.
   - The list shows up to 200 rows.
5. **Flags (badges).**
   - **repeat xN.** The same person complained about the same problem. N counts the current one too. A repeat means it is still unresolved.
   - **same incident xN.** Other people reported the same incident (duplicates).
   - **campaign ID.** The complaint is part of a linked scam campaign (same phone number, UPI ID, website or account, and a similar way of cheating).
   - **sensitive.** Sexual violence, children, domestic violence and similar. Text is hidden in the list.
   - **escalate.** The door is one that should go above the station (complaints against police or officials), or the status is Escalated, or the person has complained three or more times.
   - **synthetic demo.** The complaint is part of the demo data.

**Complaint detail** (right panel, opens when you pick a row). From top to bottom:

- Title "Complaint <ID>", then flags.
- The masked text. Phone numbers, account numbers and IDs are masked. The note says so.
- A facts list: door, language, urgency with its name, "Why urgent" reasons, age, location. Empty items are left out.
- **Meaning bridge.** "No translation": the app never translates. It shows (a) the text spelled in the script you read (letter-by-letter transliteration, when the language and script differ), (b) the closest known complaints in your reading language, or "typical complaints at this door" if none are close, with similarity scores, and (c) details found in the text, such as phone, UPI ID, URL or amount (masked).
- **Why this door?** (folded). Up to five reasons for the top door.
- **Voice note.** An audio player, only if the operator attached one at `/assist`. It plays the raw recording. It is never transcribed.
- **Linked complaints.** Repeats (with date), same-incident duplicates, and the campaign line (number of victims, languages, states, shared evidence). Each linked ID is a button that opens that complaint. "No linked complaints." if none.
- **Actions.**
  - **Correct the door.** A drop-down of all doors and a "Save door" button. It changes the complaint's door. If the new door is a real door (not "not a complaint"), the masked text is also added as an example for that door, so later routing can improve. The message says "Door changed. The system learned from this correction" or "Door changed." or "No change."
  - **Status.** New, Assigned, Escalated or Resolved, with an "Update status" button. Resolved complaints leave the default "Open" view.
- **Audit trail.** One line per action: time, action (created, override, status) and the new door or status. Each event is also appended to `audit.jsonl` in the runtime folder. Complaints made before the audit log existed (such as the demo data) may show no lines.

**Data it calls.** `POST /api/desk/login`, `GET /api/doors`, `GET /api/inbox`, `GET /api/complaint/{id}`, `POST /api/override`, `POST /api/status`, `GET /api/voice-note/{id}`. (`/api/desk/logout` and `/api/campaigns` exist but have no button on the page.)

**States and errors.**
- Locked: the login form (see above).
- Empty: "Select a complaint to see details."
- Loading: "Loading..." in the detail panel.
- Any action error appears in a line under the action buttons.
- The inbox in this build is mostly **synthetic demo complaints** (marked "synthetic demo") plus anything you save during the demo.

### 3.4 Radar (`/radar`)

**Purpose.** An oversight view for senior officers. It is read-only.

**Access.** Same rule as the desk. It loads data with the desk's permission. If you are not allowed it shows "Please log in on the Desk page first." Log in at `/desk`, then come back. With no PIN set, it works on the local machine only. If the data is stand-in data, it says "Showing stand-in (mock) data."

**Sections, top to bottom**

1. **Rising this week.** A list of doors with more complaints this week than usual, such as "Labour office: 9 this week (usual: 3 a week)". Or "Nothing unusual this week."
2. **Complaints per door, week by week.** One small line chart (sparkline) per door, for the last 8 weeks, busiest doors first. The red dot is this week. Beside each is "N in 8 weeks, M this week". A door that is rising is highlighted. A line below shows the week range. Screen readers get the weekly numbers.
3. **Linked scam campaigns.** A table: campaign ID, number of victims, languages, states, total money lost (in rupees) and the shared evidence (phone, UPI ID, URL, account). It shows complaints joined across languages and states.
4. **Top unresolved repeats.** A table: complaint ID, door, number of times, first seen date, status. These are people who keep coming back, a sign nothing was done.
5. **New themes with no door yet.** Groups of complaints that matched no door, grouped by meaning, with example texts. A growing group may need a new door.

**Data it calls.** `GET /api/doors`, `GET /api/radar?weeks=8`. The charts are drawn by hand in the page, not by a chart library.

### 3.5 Phone menu / IVR simulator (`/ivr`)

**Purpose.** Shows how a person with a basic phone could reach the same doors by pressing digits. No AI and no typing are involved. The tree is read from `ivr.yaml` and checked against the door list.

**Elements**

- **Phone screen.** Shows the current prompt and a numbered list of options. It first says "Calling..." while the menu loads.
- **Keypad.** Keys 1 to 9, `*`, 0 and `#`. You can also press the same keys on your computer keyboard (not while typing in a form field).
- **Keys pressed.** A list on the right showing each key you pressed and its label.
- **Door card.** When you reach a leaf, a card shows "Door: <name>", its mandate, call buttons for its helplines and a note that a real deployment would also send the numbers by SMS. The phone screen shows the door name and helplines too.

**How the tree works**

- The main menu has 8 branches, each with 2 to 7 options in a second level:
  - 1 money, online fraud, phone or bank
  - 2 crime, violence or police help
  - 3 women, children, family or elders
  - 4 work, shopping, house or land
  - 5 civic problems, electricity or government services
  - 6 complaints against police or officials
  - 7 feeling hopeless or wanting to talk to someone (goes straight to the mental-health door)
  - 8 free legal help or something else
- A key either opens a sub-menu or ends at a door.
- **`*`** goes back one level. **`#`** goes to the main menu. **`0`** shows the emergency numbers (112, 1930, 181, 1098, 14416), also from inside a sub-menu.
- Prompts are shown in the screen language (English or Hindi).

**Data it calls.** `GET /api/ivr`, `GET /api/doors`. If the pack has no IVR file, the server builds a menu from the door list instead.

### 3.6 How it works (`/about`)

**Purpose.** An explanation for judges. It does not need login.

**Sections**

1. **Pipeline.** Five numbered steps, then three desk steps (repeat detection, campaign linking, override learning). Each step is tagged by what does the work: rules, the model, math or curated content.
2. **Every model call.** A table of when the one model (Param 2 Embedding, `POST /v1/embeddings`) is called, and what text goes in. It says what is never used (no language model, translation, speech recognition). Below it, a **live table** from `GET /api/model-calls` with counts only: total calls, inputs, errors, the model and backend in use, and per-purpose rows with calls, inputs and average milliseconds.
3. **Languages.** A list of every accepted input language.
4. **Limitations (honestly).** Six bullet points.
5. **Privacy.** Four bullet points.
6. **Credits.** The model, the libraries, the content sources.
7. **Not legal advice.** The standard notice.

## 4. Five-minute demo walk-through

Assumes the app is running with the real engine, and you opened `http://127.0.0.1:8000` on the same machine. If the demo-mode bar is red at the top, the stand-in engine is running and the results below will not match.

**Minute 0 to 1: the citizen page (`/`)**

1. Notice the red 112 bar and the language toggle. Click "हिंदी" and back to see the screen change language.
2. Paste into the text box, leave the language on Auto, and click "Find the right door":

   | Text | What to look for |
   |---|---|
   | `mera beta school se ghar nahi aaya, 8 baj gaye, kahin nahi mil raha` (Hinglish) | A **red crisis banner** first, with helpline buttons, then the **Missing person** door. |
   | `ठेकेदार ने दो महीने से मज़दूरी नहीं दी` (Hindi) | The **Labour office** door with the "Not a police matter" badge. |
   | `ATM didn't give cash but ₹10,000 was debited, bank not refunding for 12 days` (English) | A **Bank / RBI ombudsman** door, not cyber fraud. |
   | `என் கைப்பேசி இன்று காலை பேருந்தில் திருடப்பட்டது` (Tamil) | **Lost or stolen phone**. The detected language says Tamil, and the cards are in English or Hindi. |
   | `বাড়িওয়ালা আমার জমা দেওয়া টাকা ফেরত দিচ্ছে না` (Bengali) | **Rent or tenancy** (deposit). |
   | `एक तासापूर्वी व्हिडिओ कॉलवर एक माणूस CBI अधिकारी असल्याचे सांगत होता. त्याने मला धमकावून १ लाख २० हजार रुपये ट्रान्सफर करायला लावले.` (Marathi digital arrest) | The **gold golden-hour banner** ("call 1930") with its checklist, and the **Cyber financial fraud** door. |

   The Marathi text is also the first chip in "Try an example".
3. On one result, open **"Why this door?"** (similar example complaints with scores) and **"Your rights and next steps"**.
4. Click **Print or save slip** to see the slip (notice the Zero FIR text on police-side doors). Cancel the print dialog.
5. Click **Send to the help desk (demo)** on the Marathi or Hinglish result. Note the reference number.

**Minute 2: the assisted page (`/assist`)**

1. Type a reference such as `demo-1`, pick a state and district, paste the Hindi wages text, press **Ctrl+Enter**.
2. Press **Ctrl+S** to save. Read the status line. Save the same text again under the same reference to see "complained N times: flagged as unresolved".
3. Optionally attach a short audio file. It says "not transcribed".
4. Press Esc twice to clear.

**Minute 3: the desk (`/desk`)**

1. Open it on the same machine as the server. If you see a PIN form, enter the PIN set on the server.
2. Look at the inbox order (urgent first) and the badges: repeat, same incident, campaign, sensitive.
3. Open the complaint you just saved. Point out the masked text, the meaning bridge (switch "I read" to Hindi), the linked complaints and the audit trail.
4. Change the door with "Correct the door", then change the status to Assigned. Check the audit trail now has two lines.
5. Open a row with a **campaign** badge to see the linked victims, languages and states.

**Minute 4: the radar (`/radar`)**

Go through "Rising this week", the weekly lines, the campaigns table and the repeats table.

**Minute 5: phone menu and About**

1. `/ivr`: press **1**, then **1**. You reach "Cyber financial fraud" with its helpline. Press `*` to go back, `#` for the main menu, `0` for emergency numbers.
2. `/about`: show the model-call table and the live counts. They show that only embedding calls are made.

## 5. What it does NOT do

- **No voice recognition.** A voice note is stored as a raw audio file for a human officer. It is never turned into text. The people who cannot type are served by the assisted page and the icon picker.
- **No translation.** There is no translation of complaints or cards. The desk "meaning bridge" only re-spells the text in another script and shows similar complaints in the officer's language.
- **Cards and screen text are in Hindi and English only.** You can write the complaint in 22 Indian languages, English or Hinglish. Helpline numbers and icons do not depend on language.
- **It does not file anything.** Nothing is sent to the police or any authority. "Send to the help desk" and "Save to desk" put the complaint in the demo inbox only. It is not legal advice; officers decide.
- **No language model writes text.** The only AI model is Param 2 Embedding, which finds and ranks doors. Clarifying questions, banners and cards are pre-written.
- **Language detection uses script and word rules.** Close languages in the same script, such as Hindi and Marathi, can be confused. The "Wrong? Change it" button lets the user correct it.
- **Emergency detection can miss indirectly described emergencies.** That is why the 112 bar is always visible.
- **Very short text** gets a "not sure" or clarifying question, not a door.
- **Desk data is mostly synthetic demo data.** Do not type real names or numbers.
- **No chart library or user accounts.** The radar charts are small hand-drawn lines. The desk has one shared PIN, not individual logins. The inbox has no free-text search.
- **Helplines and rules are national.** State-level offices and numbers are not shown first.
