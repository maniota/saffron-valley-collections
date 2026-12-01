# DECISIONS.md

Saffron Valley Foods, November close. Every judgment call I made, why I made it, and where to change it.
"Today" is Tue 1 Dec 2026. Receivables are as of 30 Nov 2026. The payment run is for Fri 4 Dec 2026.

---

## 0. Meera's second email (1 Dec): what it changed

**1. "I approved Metro's credit note CN-0042. Use it."** Done, and recorded as data with her email as evidence
(`data/config/credit_note_approvals.csv`; also editable on the app's Files & settings tab). No code was changed to apply it.

| | Before | After |
|---|---:|---:|
| Credits needing a person | 6 (Rs 6.82 L) | **5 (Rs 2.62 L)**. Metro's Rs 4.2 L receipt now matches INV-0995 in full. |
| Owed by customers | Rs 13,56,390 | **Rs 12,51,390** |
| Net receivable | Rs 12,82,890 | **Rs 11,77,890** |
| Overdue | Rs 5.26 L | **Rs 4.21 L** |
| DSO at 30 Nov | 34.7 days | **32.0 days** |
| Metro | Rs 4.2 L overdue, Rs 1.05 L disputed | Rs 3.15 L overdue (INV-1002, 34 days). Still **escalate**. |

Follow-ups for Finance: put her name in the CN register, and issue the GST credit note in Tally. CN-0042 was raised by sales without approval and approved afterwards, which is the very pattern she complained about. Worth a rule: no CN is issued before Finance approves it.

**2. "Put Sharma in Friday's run. If your tool can pay him today, do it. Use the new bank details."**
I agree with the goal and not with the method.
- **Pay him, yes, and today, not Friday.** He's right that we owe Rs 1.64 L. B-506 is an MSME bill, overdue since 26 Nov. MSMED Act interest is running, and losing cartons on Monday stops dispatch.
- **Not to the new bank details.** They came from `accounts@sharma-packagng.in`. The real address is `accounts@sharmapackaging.in`. That's the classic payment-fraud set-up: a lookalike domain changes the bank account, then pressure arrives to pay fast. The owner's call proves the debt, not the account. Paying the new account (ending 9921) would very likely send Rs 1.64 L to a fraudster, leave Sharma unpaid, and he'd still stop supply.
- **The tool can't pay him, by design.** It never moves money, and that's the right control here.
- **What I did instead:**
  - B-506 is now **"Pay after call-back"**, top priority, and the run shows a **Pay to** column for every bill.
  - Someone calls the owner on a number already on file and asks him to read out his account. If it's the old a/c 4410 (paid fine on 1 Nov), pay there and reset the master, which wrongly says 9921.
  - Recording that call (`vendor_bank_verifications.csv`, or its table on the Files & settings tab) releases B-506 into the run, paid to the verified account. A test covers this.
  - The warning went to Meera as an urgent note straight away, not saved for the video (`brief/message_to_meera_2.md`). "Pay him today" means someone could pay the wrong account today.
- **Cash:** one debit is assumed before Friday: electricity, Rs 38,210, the same as November's MSEDCL debit (Northstar current account statement, row 5: NSB-D003, ACH DR-ELECTRICITY MSEDCL, 4 Nov). With it, the four bills leave Northstar at Rs 11.58 L, and paying Sharma as well would leave Rs 9.94 L, Rs 6,159 under the Rs 10 L floor. So the tool suggests a Rs 2 L sweep from Coastal (it holds Rs 8.76 L) before Sharma is paid. Without the sweep it defers the lowest-priority bill (Kisan's B-515, losing its Rs 4,800 discount) rather than breach the floor. The assumed debit is a row in `expected_outflows.csv` and on the Files & settings tab: edit or delete it once AP confirms the real amount.
- B-514 (Rs 98,000, due 21 Dec) stays on hold until the same call-back, then is paid on time in the 18 Dec run.

---

## 1. What I built first, and why

| Order | What | Why this order |
|---|---|---|
| 1 | **Collections matching + receivables ageing** (the live app) | Every "money coming in" question depends on it. You can't say who owes what, who to stop, or what DSO is until you know which invoices are actually paid. It's also the automation Deztrox asked for. |
| 2 | **Stop-supply list** | Needed by Monday, and cheap once the ageing exists (rules on top of it). |
| 3 | **Friday payment run, as a proposal** | Money goes out on Friday, and the data holds three ways to lose it: Rs 5.18 L would be paid twice, a likely fraudulent bank-detail change, and MSME bills already late. A read-only proposal prevents all three without moving a rupee. |
| 4 | **DSO check** | An analysis, not software. It shows the target can't be met by collections alone. |

**Not built, on purpose:**

| Ask | What I did instead | Why |
|---|---|---|
| "100% automatic, nobody touches it again" | 17 of 23 customer credits match with no human. The other 6 (5 to review, 1 bounced cheque) come with the answer pre-filled and a reason. | Those cases are commercial decisions, not matching problems: a duplicate payment, a wrong invoice reference, an unearned discount, a mis-totalled invoice, an individual paying by UPI. A system that "auto-resolved" them would be quietly deciding money questions. Metro's Rs 1.05 L deduction was one too, until Meera approved the CN; that's exactly the kind of call that belongs with her. The realistic goal: nobody touches the 17, and the team decides the 5 in minutes. |
| "Post the receipts straight into Tally" | A **Post to Tally** tab: every proposed receipt entry with a tick box, the steps to do first in Tally, and a Tally import file (also on Downloads, `outputs/tally_receipts_nov2026.xml`) with a balanced receipt entry for each settled credit Tally doesn't have yet: Coastal and Northstar 28-30 Nov (Northstar to 27 Nov is, by the Rs 15.4 L bridge, already in Tally). The ones that need a person are left out. An accountant checks and imports it after entering NGP-0087, NGP-0091 and CN-0042. | The brief says never post to a ledger, so the app writes a file and a person imports it. Posting unreviewed would bake errors into the books, such as Patil's duplicate payment or Sai Krupa's wrong reference. Tally also runs on the client's PC with no cloud API; once on site, the same XML could go to Tally's built-in server on that PC after a person approves each batch. The file hasn't been tried in a real Tally yet: the ledger names in `data/config/tally_ledgers.csv` need the accountant's check, and the first import should go into a test company. |
| "Pay every approved bill automatically from Friday" | `friday_payment_run.csv` says pay, hold, schedule or exclude, with a reason for each. Finance releases it. | It must never move money. And with a live bank-detail fraud attempt (Sharma), unattended payments are exactly the wrong control. |
| "Make it run live on the bank API" | It reads the client's Drive folder live (CSV and PDF statements). | There's no spec. Bank lines enter through one loader (`recon/loaders.py`). An API source drops in beside the Drive and upload sources, and matching doesn't change. |
| "Stretch everyone else to 60 days" | Each bill is paid on its due date, never after. Earlier only to take a discount. | It conflicts with "never pay anyone late": paying past the agreed date *is* paying late. For micro/small vendors it's also unlawful past 45 days (MSMED Act s.15) and carries 3x bank-rate compound interest (s.16). Nobody on 30 days can be stretched to 60 without breaking terms. Bharat Cartons is already on 60. |
| "Confirm we can deliver DSO 25 by 31 Dec" | Not confirmed as a promise. Instead, a priced plan that gets there (about Rs 6,000 of early-settlement discounts), and the conditions it depends on. | Collections alone get to about 37. Reaching 25 depends on Metro agreeing and the overdue coming in, which I can't promise for the client. |

---

## 2. Answers to Meera's five questions

### Q1. Match every November collection
26 credits across Northstar (1 to 30 Nov) and Coastal (1 to 30 Nov):

- **17 matched automatically** (Rs 18.02 L). That's 12 exact matches and 5 where the difference follows a fixed rule: TDS u/s 194Q (Deccan x2), an approved credit note (Ganesh CN-0041; Metro CN-0042, approved by Meera 1 Dec), or an early-payment discount earned inside the window (Godavari, day 7).
- **5 need a person** (Rs 2.62 L), each with a reason and a suggested answer:

| Receipt | What happened | Suggested action |
|---|---|---|
| NSB-013 Patil Rs 73,500 | INV-1012 was already paid on 6 Nov: a duplicate payment | Refund, or hold against their next bills (held on account). |
| NSB-016 Sai Krupa Rs 36,750 | Cites INV-1043, which is **Nandi's** invoice; the amount equals Sai Krupa's INV-1034 | Confirm with Sai Krupa. Must not be applied to Nandi. |
| NSB-003 Godavari Rs 82,320 | Took the 2/10 discount (Rs 1,680) but paid on day 24 | Waive or recover Rs 1,680. |
| CSB-003 Ganesh Rs 55,020 | NGP-0089 says Rs 57,020, but its lines add to Rs 55,020 | Branch to correct the invoice. The receipt then settles it. |
| NSB-012 UPI "RAMESH K" Rs 14,750 | Individual payer; Ramesh Kulkarni is Om Sai's contact. Part payment of INV-1023; NSB-020 "BAL INV1023" pays the rest exactly | Confirm. Strongly corroborated. |

- **1 bounced cheque:** NSB-005 (Vidarbha cheque 004512), returned on 9 Nov and made good on 28 Nov (NSB-019).
- **3 not customer money:** sweep FD interest, a GST refund, and the Northstar to Coastal sweep.

### Q2. Who owes us what at 30 Nov
**Rs 11,77,890 net**: Rs 12,51,390 owed across 10 customers, less Rs 73,500 we hold for Patil. That's *less* than the team's 15.4 L, not more. The closest I can get to their number is Rs 15,45,422, which is what Tally alone can see. The bridge:

| Step | Rs |
|---|---:|
| Tally view: register less Northstar receipts to 27 Nov (bounced cheque reversed) less approved CNs | 15,45,422 |
| + Nagpur invoices not yet in Tally (NGP-0089 at its corrected total) | 1,53,580 |
| - Collections into Coastal | -3,63,400 |
| - Northstar receipts 28 to 30 Nov | -51,400 |
| - TDS deducted and discounts earned | -1,312 |
| - CN-0042, approved by Meera after the export | -1,05,000 |
| **= Net receivable** | **11,77,890** |

Meera's instinct is right about the *risk*, though: Rs 4.21 L is overdue, and Rs 3.15 L of it is Metro.

### Q3. Who to stop supplying from Monday
| Customer | Recommendation | Why |
|---|---|---|
| Vidarbha Trading Co | **Stop** until INV-1011 is cleared; NEFT/advance only, no cheques | INV-1011 is 36 days past due; cheque bounced in Nov; INV-0988 took 4 months to pay |
| Metro FreshMart | **Escalate**: CFO call before Monday, stop if no payment date | Rs 3.15 L (INV-1002) is 34 days past due; the Rs 1.05 L dispute is closed by CN-0042. It's a key account (40% of Nov sales), so it's a commercial call, not a rule. |
| Shree Balaji, Godavari | Watch | 5 and 19 days past due; Godavari is only the Rs 1,680 discount |
| Wardha Kirana Stores | Verify before supplying more | Not in the customer master; GSTIN on NGP-0090 has 14 characters |
| Patil & Sons | OK | They're in credit by Rs 45,150 |

Sales said everyone is fine. That's not right for Vidarbha or Metro.

### Q4. DSO 36 to 25 by 31 Dec
- **Today:** Rs 12.51 L receivables / Rs 11.74 L Nov sales x 30 days = **32.0 days** (30.1 on the net figure; 34.7 before CN-0042). I can't reproduce 36 without knowing the method.
- **25 days at 31 Dec** means receivables of Rs 9.47 L or less, if December sales match November's.
- **Rs 6.24 L of November invoices aren't due until January** on their own contract terms: Metro INV-1031 Rs 4.73 L (1 Jan), Nandi INV-1043 Rs 0.84 L (7 Jan), Kaveri INV-1041 Rs 0.67 L (4 Jan).
- **Collections alone: no.** Even with every overdue rupee collected and December paid the way November was, DSO is **36.8 days**. Without collecting the overdue, it's **47.9**.
- **With early-payment discounts: yes, on paper.** `recon/dso_plan.py` models December as a repeat of November, invoice by invoice, and prices each offer. There's an interactive calculator in the app's DSO tab, and the table is in `outputs/dso_discount_scenarios.csv`.

| Scenario (31 Dec) | DSO | Discount cost |
|---|---:|---:|
| No discounts, overdue collected | 36.8 | 0 |
| 2% off to anyone paying in 10 days: half take it | 28.4 | Rs 11,737 |
| 2% off to anyone paying in 10 days: all take it | 20.0 | Rs 23,474 |
| Metro takes 2% off its December invoice | 24.3 | Rs 9,450 |
| Metro pays its November invoice early, 1% off | 24.3 | Rs 4,725 |
| **Recommended: Metro, Kaveri, Nandi pay November early, 1% off (by 15 Dec)** | **20.3** | **Rs 6,237** |
| 2/10 net 30 to the 45/60-day accounts only, all take it | 22.5 | Rs 16,254 |

- **What it tells you:**
  - Metro is the swing factor: its one invoice decides the answer.
  - A blanket 2/10 net 30 only reaches 25 if 70% or more of December's billing takes it. For a 30-day customer it costs the equivalent of **37% a year**; for a 60-day customer, 15%.
  - As an interest rate, the targeted early-settlement offer costs 16–22% a year. Compare that with what the company pays to borrow. In rupees it's about Rs 6,000 in total, once.
- **Conditions:**
  1. Every route needs the Rs 4.21 L overdue collected first, including Metro's own Rs 3.15 L.
  2. Metro has to agree. It's already paying late, so a discount on the old invoice alone may not be enough.
  3. Put discount terms in writing before the supply, so the GST credit notes are clean.
  4. A month-end DSO bought with discounts is a one-off. Keeping it at 25 needs shorter terms for key accounts from January.
- **Suggested board line:** *"25 days on 31 December is reachable only if Metro, Kaveri and Nandi settle their November invoices early for a 1% discount (about Rs 6,000) and the Rs 4.2 L overdue is collected. Without that, DSO holds in the mid-30s. To keep it at 25 after December, we need shorter terms for key accounts from January."*

### Q5. Friday payment run (proposal)
Northstar: Rs 18,60,750.55 on 30 Nov. One debit is assumed before the run: electricity, Rs 38,210, repeating November's MSEDCL debit (Northstar current account statement, row 5). It's a row on the Files & settings tab, so it can be changed or removed.

| Bill | Vendor | Action | Amount | Why |
|---|---|---|---:|---|
| B-513 | Rathi Chillies (micro) | **Pay now** | 69,000 | Overdue since 25 Nov. Pay for the 46 of 50 bags received; hold Rs 6,000. |
| B-511 | Nashik Spice (MSME) | **Pay by 2 Dec** | 3,18,000 | Due Wednesday. Waiting for Friday makes it late. |
| B-508 | Deccan Logistics | **Pay now** | 42,500 | Overdue since 28 Nov |
| B-515 | Kisan Agro | **Pay Friday** | 2,35,200 | 2% discount (Rs 4,800) open until 5 Dec. That's worth about 35% a year. |
| B-506 | Sharma Packaging (MSME) | **Pay after call-back, today** | 1,64,000 | Overdue since 26 Nov; Meera wants him paid. But the bank account was changed on 24 Nov on an email from `sharma-packagng.in` (lookalike of `sharmapackaging.in`). Pay only the account the owner confirms on a number already on file; never the new 9921 on the email's word. |
| B-514 | Sharma Packaging (MSME) | Hold, then 18 Dec run | 98,000 | Due 21 Dec; same call-back. |
| B-503 | Nashik | Exclude | 2,86,000 | **Already paid** 15 Nov (NSB-D014) |
| B-512 | Kisan | Exclude | 1,90,000 | **Already paid** 28 Nov (NSB-D029) |
| B-509 | Deccan Logistics | Exclude | 42,500 | **Duplicate** of B-508 (same invoice DL/1187) |
| B-510 | Bharat Cartons | Exclude | 1,26,000 | Not approved. Due 29 Dec. |

After the Rs 38,210 electricity debit, releasing Rs 6,64,700 leaves Northstar at **Rs 11.58 L**, above the Rs 10 L floor. Paying Sharma as well would leave **Rs 9.94 L**, Rs 6,159 under the floor, so **sweep Rs 2 L from Coastal** (Rs 8.76 L there) before paying him. Without the sweep, the tool defers Kisan's B-515 rather than breach the floor. (Without the electricity assumption: Rs 11.96 L, and Rs 10.32 L with Sharma, no sweep needed.)

---

## 3. Assumptions (each one is data in `data/config/`, not code)

| Topic | What I assumed | Why | Change it in |
|---|---|---|---|
| Shree Balaji | One customer (C01), **30 days** | Same GSTIN. C13 was added by sales in Oct with 45 days and no approval. Its "Pvt Ltd" name doesn't fit the GSTIN, whose PAN is a firm's (4th character F). Meera asked me to decide; 30 is the approved term. At 45, INV-1029 is not yet overdue. | `customer_overrides.csv` |
| Credit notes | Only CNs with an approver count: CN-0041 and CN-0043 from the file, plus CN-0042, approved by Meera by email on 1 Dec | Meera's rule 3. I read "ignore the credit notes file" as "ignore unapproved ones", since her rule 3 says approved ones count. | `credit_note_approvals.csv` or the Files & settings tab |
| INV-1027 | Counted once | Two identical rows in the export; a Tally voucher number can't repeat | none |
| NGP-0089 | Rs 55,020, not 57,020 | Lines + 5% GST = 55,020; the customer paid 55,020 | none (flagged) |
| NGP-0090 Wardha | Owed, 30 days, flagged | Real branch tax invoice, but the customer isn't in the master and the GSTIN is invalid | `settings.csv` default days |
| NGP-0088 | Flagged as missing | Gap in the branch series | Ask the branch |
| NGP-0091 (scan) | Read by OCR; accepted only because its own arithmetic checks | Self-validating OCR: a misread is caught, never silently trusted | none |
| Credit period | Due date = invoice date + credit days | Standard; no other terms given | `customer_master.csv` |
| TDS u/s 194Q | 0.1% of taxable value, not owed by the customer | Deccan's master note; claim it via Form 26AS | none |
| Godavari 2/10 net 30 | 2% of invoice value, within 10 days of invoice date | Matches both receipts exactly | `customer_master.csv` notes |
| Third-party payer | Kaveri Holdings pays for Kaveri Mart | The master says "Group company of Kaveri Holdings LLP" | `customer_master.csv` notes |
| Suggested matches | Applied provisionally in the ageing and flagged | Gives a best-estimate balance. The net receivable is the same either way. | none |
| Unapplied cash | Patil's Rs 73,500 held on account, shown as a credit | Refund vs. adjust is Meera's call | none |
| Stop rule | Undisputed invoice >30 days past due, or bounced cheque + anything overdue. Key accounts escalate, never auto-stop. | A rule sales can't argue with, and a human on the big account | `settings.csv` |
| MSME | Nashik and Sharma are micro/small (45-day cap applies); Kisan and Bharat are large | Meera's email; Udyam category not given | `vendor_overrides.csv` |
| Already paid | Bill amount + vendor name + PO or vendor-invoice reference found in a bank debit | B-503 and B-512 match on all three | none |
| GRN short receipt | Pay received quantity pro rata (46/50) | Pay for what we received; hold the rest | none |
| Kisan discount | 2% of invoice value if paid within 10 days of bill date | The master says "2% if paid within 10 days" | `vendor_master.csv` |
| Cash floor | Northstar >= Rs 10 L after the run, after an assumed Rs 38,210 electricity debit | Meera's rule. The electricity debit repeats November's (Northstar current account statement, row 5, NSB-D003); any other known debit can be added. | `settings.csv`, `expected_outflows.csv` or the Files & settings tab |
| "Year end" | Indian FY ends 31 Mar; 31 Dec is a reporting date | Stretching payables at a quarter-end is window dressing, and MSME dues >45 days must be disclosed anyway | none |
| Bank-change control | Any bank change in the last 90 days holds the vendor until a call-back on a number already on file is recorded. A lookalike email domain is flagged as likely fraud. A CFO instruction to "use the new details" doesn't override this. | Standard AP control; the 1 Dec pressure is exactly the scenario it exists for | `vendor_bank_verifications.csv` or the Files & settings tab |
| Coastal sweep | None planned; Rs 2 L suggested before Sharma is paid | Moving money is Finance's decision. With the electricity debit, paying Sharma falls Rs 6,159 short of the floor; the tool shows the shortfall and the suggested amount, and defers the lowest-priority bill until a sweep is planned. | `settings.csv` `sweep_from_coastal` or the Files & settings tab |

---

## 4. Things I noticed but didn't act on
- Several invoices charge GST at 12% (e.g. INV-1007, INV-1043, NGP-0091). If the Sept 2025 rate rationalisation applies to these products, the 12% slab no longer exists. That's worth a check with the tax advisor.
- Rathi's accounts email is a Gmail address. That's not wrong, but it's weaker for verifying payment instructions.
- The sales register only contains invoices open at 1 Nov plus November's (the voucher numbers have gaps), so a 3-month DSO can't be computed from it.
- Vidarbha's bounce charges (Rs 590) could be recovered by a debit note if policy allows.

## 4a. Emails to customers (added after the brief)
- The **Reminders** tab works out which email each open invoice is due: the invoice 7 days before the due date, then reminders 1, 7, 14 and 30 days after (the 30-day step is the stop-supply line). The schedule is a CSV, so Finance can change it. It's shown as a calendar, one email per customer per day; invoices already past a step get one email today, at the latest step reached, not one per missed step.
- **A person sends every email.** Only the admin can send, one previewed email at a time, after ticking "I've read this email". Nothing is sent on a timer. Emails move no money and touch no ledger.
- **Test mode is on by default:** every email goes to the admin's own inbox, marked with the customer it was meant for. The customer masters have no email addresses, and the dummy domains may belong to real companies, so nothing goes to a customer until real addresses are added and test mode is switched off.
- **Each invoice goes as a PDF.** Branch invoices attach their original PDF. Tally invoices have no PDF in the files, so the app builds a one-page "Invoice summary" from the sales register and ledger only (taxable value, GST split, total, anything received, balance due). It says it is a summary; the tax invoice with line items stays in Tally. The seller name is the one printed on the company's own branch invoices. No address or bank details are added, because none are in the files.
- In test mode the admin can send the test to another of their own addresses. The app refuses any address that belongs to a customer.
- The sender address and API key live in the app's Secrets, not in the public repo.

## 4c. Claude, only on what the rules couldn't settle (added after the brief)
- **Why:** the rules catch the problems someone thought of. The cases they can't settle are where something unanticipated shows up: a file they don't recognise, rows they couldn't read, a file that breaks the processing. That is where a person needs help, so that is the only time Claude is asked. There is no separate tab and no Claude call when nothing is flagged.
- **What it does:** when anything is flagged, the app starts one background request to Claude (Opus 5.5) for that version of the data. It sends every input file with row numbers, what the rules concluded, and the flagged items with the rules' own note on each. Claude returns, in a fixed format, a read per item: what it most likely is, the next step, a warning if it sees signs of fraud or a bigger problem, a confidence level, and evidence (file, row, quote). The read shows on Data problems. Bank credits are left to the rules and a person: Claude isn't asked about them, and nothing about Claude shows on that tab.
- **How its answers are checked:** the app looks each quote up in the file it names, at that row or a row or two away, and marks each read *Backed by the files*, *Partly backed* or *Couldn't verify*. A read for an item that wasn't flagged is dropped. An unbacked read is labelled a hunch, never shown as fact, which is how you tell when the model is wrong.
- **A person decides:** the reads sit beside the rules' own reasons and suggested answers. Nothing Claude says changes a number, and the items stay with a person.
- **Guardrails:** Claude has no tools, so it can only answer. File contents are labelled as data, not instructions, so text in a narration that "tells" Claude to do something is a warning, not an order. Its text is HTML-escaped on the page. Without a key in Secrets nothing involves Claude and nothing is sent.
- **Cost and data:** about $0.20 per version of the data, once, shared by everyone signed in. With a real client, whether the data may go to Anthropic's API would be Meera's call before switching it on.
- **Tests:** which items are flagged (the five credits for a person, an unknown file, a processing error); nothing flagged means no request; the citation checker (right row, a row off, a made-up quote, an unknown file, no evidence, an id that wasn't flagged); the request having no tools; a refusal; and the no-key case. They run without a key or network.

## 4b. Known limits (found in code review, not fixed before the deadline)
- When cash is short, the floor logic pays whatever fits in priority order; with a much higher floor it can defer an MSME bill while paying a smaller non-MSME one. It should defer from the lowest priority up and flag any deferral that makes a bill late.
- "Receivables as of" other than 30 Nov is only partly supported: invoices after the cut-off are excluded and there's no division by zero, but the DSO plan's December dates are fixed.
- A full bank statement dropped into Drive doesn't replace the 28-30 Nov email extract (the extract is read last). Remove the extract when the statement arrives.
- Customer credit-day overrides only apply to duplicate-GSTIN groups; two new customers with similar names could share a code.

## 5. What I'd build next
1. **Bank API adapter** once there's a spec: just another source, same matching. About 1 day with sandbox access.
2. **Daily run and digest** of "needs a person", new overdue and stop-list changes, sent to Meera and AR. About half a day.
3. **Confirmed-match memory**: when a person confirms "RAMESH K = Om Sai", save it as an alias so next month it matches automatically. That's how the share of matches needing a person goes down safely. An LLM could draft suggestions for the review queue, but a person confirms and nothing posts by itself.
4. **Vendor master controls**: a bank change needs a logged call-back before payment, and Udyam category recorded per vendor.

## Decisions on what the rules leave to a person

- **Why:** the app can suggest, but a refund, a waiver or a confirmation is a person's call, and until it's recorded the
  app kept treating the item as open: it kept chasing Patil for INV-1030 while holding ₹73,500 of their money, and a
  refund leaving the bank wasn't linked to anything.
- **How:** each credit left to a person gets a short list of choices, built from what the rules found, so nobody types
  amounts. A decision records who, when and the evidence, and is applied like any other input: settled invoices stop
  getting reminders, a waived difference becomes a credit note to raise, a refund goes into the payment run's cash
  plan and is ticked off when the bank shows it leaving.
- **Where:** a Google Sheet the team owns, append-only (a changed mind is a new row; *Reopen* undoes). This is the one
  place the app writes, and only rows of text. It still never moves money or posts to Tally: the refund is a proposal
  in the payment run, paid by a person through the bank.

