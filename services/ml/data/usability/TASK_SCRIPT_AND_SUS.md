# Usability Study Facilitator Script, Recording Sheet & SUS Questionnaire

**Project Title:** AI-Powered Multilingual Inventory Forecasting and Restock Recommendation System for Small Retail Businesses  
**Institution:** Miva Open University, BSc Computer Science (Final Year Project)  
**Researcher:** Jesse Abuaja (Reg. No.: `30119163` | Matric No.: `2024/A/CSC/0143` | `+234 704 562 1414` | `jesse.abuaja@miva.edu.ng`)  
**Project Supervisor:** Dr. Atanda Oladayo Gbenga  
**Traces To:** Objective 5 (`O5`), `NFR1`, `TC14`, Thesis Sections 3.7.4 & 3.9, Epic `E13-S1`  
**Target Sample:** 5–10 small retail traders (participant codes `P01`–`P10` only)

> **PRIVACY RULE (NDPA 2023 & Thesis Section 3.9):** Record **participant codes (`P01`–`P10`) ONLY** on this sheet and in `reports/usability/participants.csv`. **NEVER** write participant names, phone numbers, email addresses, shop names, or shop addresses anywhere in this packet or CSV. Signed consent forms and the separate code key are kept strictly locked away from study data.

---

## 1. Pre-Session Readiness Checklist (Before Participant Arrives)

- [ ] Supervisor ethics approval on file (`E06`).
- [ ] Printed Participant Information Sheet and Consent Form ready; consent explained orally (English and/or Nigerian Pidgin) and **signed before any data is recorded**.
- [ ] Participant reminded that participation is voluntary and they may pause, skip, or withdraw at any time without penalty.
- [ ] Demo environment verified with `make smoke` and demo shop freshly seeded with `make seed-demo` (demo shop only; never real shop accounts).
- [ ] Test phone charged, Chrome browser open to the prototype PWA, demo shop logged in, internet connection checked.
- [ ] Stopwatch / phone timer ready and participant code assigned (e.g., `P01`).

---

## 2. Opening & 2-Minute Demonstration Checklist

### Opening Script
- **English:** *"Thank you for agreeing to help test this shop-management app. Today we are testing the **app**, not you. There are no right or wrong answers, and if anything is confusing, that helps us fix the app. You will try four short tasks on this phone using a practice shop, and then answer ten quick questions about how easy it was to use. Feel free to speak your thoughts out loud and stop at any time."*
- **Pidgin guidance:** *"Thank you well-well say you gree help us check this app. Na the **app** we dey test today, no be you; nothing like fail or pass. Anything wey confuse you, just talk am make we know how to repair the app. You go try four small things for inside this practice shop, then answer ten short questions. If you wan stop anytime, no wahala at all."*

### Short 2-Minute Demonstration Checklist (Facilitator Shows Once on Phone)
- [ ] **0:00-0:30 (Dashboard & Stock Overview):** Show the home screen with the demo shop's products and current stock levels.
- [ ] **0:30-1:00 (Products Screen):** Point out where products live and where the **Add Product** button is (do not complete Task 1 for them).
- [ ] **1:00-1:30 (Transaction Note & Confirmation Screen):** Show the note input box, explain that they can type naturally in English or Nigerian Pidgin, and show that the app prepares a **draft for them to check and confirm** before saving anything.
- [ ] **1:30-2:00 (Restock Advice):** Briefly point out the dashboard / restock section so they know the app gives restocking advice (do not read out the Task 4 answer).
- [ ] Ask: *"Do you have any questions before we start the four tasks?"* (*"You get any question before we start?"*)

---

## 3. The Four Usability Tasks (Thesis Section 3.7.4 / `TC14`)

> **Facilitator Protocol:** Read each task aloud clearly (use the Pidgin guidance if preferred). Start the timer as soon as the participant begins. Do **not** tap the screen for them unless they ask to skip or are completely stuck (if assisted, mark the task as **Not Completed / Assisted** in notes and record what caused the block).

### Task 1: Add a Product
- **English prompt:** *"Imagine you just started selling a new item in your shop. Please add a new product to the app, for example **Golden Penny Spaghetti**, sold in **packs**, at **₦1,200** per pack, with **10 packs** currently in stock."*
- **Pidgin guidance:** *"Make we say you just start to sell new market for your shop. Abeg add new product for the app, like **Golden Penny Spaghetti**, per **pack**, **₦1,200** each, with **10 packs** wey dey ground now."*
- **Completion criterion:** Product is saved and appears in the product list with name, unit, selling price, and opening stock.

### Task 2: Record a Sale in Your Own Words (English or Nigerian Pidgin)
- **English prompt:** *"A customer just bought **4 packs of Peak milk at ₦2,500 each**. Please record this sale in the app by typing a short note in your own words (in English, Nigerian Pidgin, or a mix of both), then check the draft and confirm it."*
- **Pidgin guidance:** *"Customer just buy **4 pack Peak milk, ₦2,500 each**. Abeg enter this sale for the app as you normally dey write am (for English, Pidgin, or mix), then check wetin the app bring out before you confirm am."*
- **Completion criterion:** Note is submitted, extracted draft is reviewed (and edited if needed), and the sale is confirmed so stock decreases by 4 packs.

### Task 3: Record a Purchase
- **English prompt:** *"Your supplier just delivered **12 packs (or 1 carton) of Peak milk** to restock your shop. Please record this purchase in the app."*
- **Pidgin guidance:** *"Supplier just bring **12 packs (or 1 carton) of Peak milk** come fill your shop. Abeg record this purchase for inside the app."*
- **Completion criterion:** Purchase transaction is confirmed and Peak milk stock increases accordingly.

### Task 4: Find What the App Recommends Restocking
- **English prompt:** *"Before going to the market tomorrow, you want to know which items are running low and how much to buy. Please find what the app recommends you restock right now and tell me one item and the suggested quantity."*
- **Pidgin guidance:** *"Before you go market tomorrow, you wan know which market don dey finish and how many to buy. Abeg check wetin the app say make you restock now, then tell me one item and how many e suggest."*
- **Completion criterion:** Participant opens the restock advice list on the dashboard/restock view and correctly reads out a recommended item and suggested restock quantity.

---

## 4. Printable Timing & Task Completion Recording Sheet (`P01`–`P10` ONLY)

> **Reminder:** Enter **only** participant codes (`P01`–`P10`). Do **not** record names, phone numbers, emails, or addresses.

| Code | Lang (`en`/`pcm`/`mixed`) | T1 Add Product Done (Y/N) | T1 Time (s) | T2 Sale Note Done (Y/N) | T2 Time (s) | T3 Purchase Done (Y/N) | T3 Time (s) | T4 Restock Advice Done (Y/N) | T4 Time (s) | Key Comments / Difficulties Observed |
|---|---|---|---|---|---|---|---|---|---|---|
| `P01` | | | | | | | | | | |
| `P02` | | | | | | | | | | |
| `P03` | | | | | | | | | | |
| `P04` | | | | | | | | | | |
| `P05` | | | | | | | | | | |
| `P06` | | | | | | | | | | |
| `P07` | | | | | | | | | | |
| `P08` | | | | | | | | | | |
| `P09` | | | | | | | | | | |
| `P10` | | | | | | | | | | |

---

## 5. System Usability Scale (SUS) Questionnaire (Brooke, 1996)

**Participant Code:** `________` &nbsp;&nbsp;&nbsp; **Date:** `____________`  
*(No name, phone number, email, or address on this page.)*

**Instructions (English):** *For each of the 10 statements below, please circle or tick ONE number from **1 (Strongly Disagree)** to **5 (Strongly Agree)** that best reflects how you felt using the prototype app today. Do not spend too long on any statement; your first impression is best.*

**Oral Explanation Note (Pidgin):** *"For each of these 10 talk, just mark ONE number from **1 (I no gree at all)** reach **5 (I gree well-well)** wey match how you see the app today. No overthink am; just pick the first one wey enter your mind."*

Scale: **1** = Strongly Disagree &nbsp;|&nbsp; **2** = Disagree &nbsp;|&nbsp; **3** = Neutral &nbsp;|&nbsp; **4** = Agree &nbsp;|&nbsp; **5** = Strongly Agree

| # | Statement | 1 (Strongly Disagree) | 2 | 3 | 4 | 5 (Strongly Agree) |
|---:|---|:---:|:---:|:---:|:---:|:---:|
| **1** | I think that I would like to use this system frequently. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |
| **2** | I found the system unnecessarily complex. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |
| **3** | I thought the system was easy to use. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |
| **4** | I think that I would need the support of a technical person to be able to use this system. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |
| **5** | I found the various functions in this system were well integrated. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |
| **6** | I thought there was too much inconsistency in this system. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |
| **7** | I would imagine that most people would learn to use this system very quickly. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |
| **8** | I found the system very cumbersome to use. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |
| **9** | I felt very confident using the system. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |
| **10** | I needed to learn a lot of things before I could get going with this system. | `[ ] 1` | `[ ] 2` | `[ ] 3` | `[ ] 4` | `[ ] 5` |

**Optional Open Feedback (Code only, no identifying details):**  
1. What did you like most about the app? `____________________________________________________`  
2. What was the hardest or most confusing part? `_____________________________________________`  
3. What one thing would you change first? `___________________________________________________`

---

## 6. Transcription Schema (`reports/usability/participants.csv`) & Analysis Command

Transcribe paper sheets using **participant codes only** into `reports/usability/participants.csv` with the following columns (any PII column such as `name`, `phone`, `email`, or `address` is automatically rejected by the scorer):

```csv
participant_code,language,task1_completed,task1_time_s,task2_completed,task2_time_s,task3_completed,task3_time_s,task4_completed,task4_time_s,q1,q2,q3,q4,q5,q6,q7,q8,q9,q10,comments
P01,pcm,true,42.5,true,35.0,true,28.4,true,19.2,4,2,4,2,4,2,5,2,4,2,"Clear confirmation screen"
```

Run Equation 3.10 scoring and 95% t-CI analysis (`O5` passes when mean SUS $\ge 68.0$):

```bash
cd services/ml
python -m pipelines.usability.sus \
  --input ../../reports/usability/participants.csv \
  --out ../../reports/usability/sus_summary.json
```
