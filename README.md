# Saffron Valley Foods: collections matching and receivables

A read-only automation for the CFO. Open the link to see a money map of both bank accounts, every November bank credit
(what matched, what needs a person, and why), who owes what as of 30 Nov, who to stop supplying, a proposed Friday
payment run, and an early-payment discount calculator for the DSO target.

**It never moves money and never posts to a ledger.** No code path calls a payment API or Tally. A test
(`test_never_moves_money`) checks for that.

- Live app: _see submission_
- Decisions and assumptions: [DECISIONS.md](DECISIONS.md)
- How AI was used: [AI_USE.md](AI_USE.md)
- Hand-in CSVs: [outputs/](outputs/)

## How the inputs reach it (no code edits)

| Source | How it updates |
|---|---|
| The client's Google Drive folder | Read live; re-read every 5 min or on **Refresh now**. Drop a new statement, master or bills file into the folder and the page changes. |
| **Add a file**, on the Files & settings tab | Drop a CSV or PDF. It's recognised by its name, and the tab says what it was taken as. A new sales register, master or bills file replaces the folder's; bank statements and branch invoices are added. A file it doesn't know is left out and listed under Data problems. Added files last for the session; put them in the Drive folder to keep them. |
| "Northstar lines that came by email", on the Files & settings tab | The 28 to 30 Nov Northstar lines arrived by email, so they sit here. Edit or add rows and results update immediately. |
| `data/config/*.csv` | Judgment calls kept as data: Shree Balaji's terms, MSME status, cash floor, stop-supply threshold, expected debits. |

Files are recognised by name (`recon/loaders.py`, `ROLE_PATTERNS`): `sales_register…`, `customer_master…`,
`credit_note…`, `northstar…` (CSV or PDF, any number), `coastal…` (PDF or CSV), `vendor_master…`, `…open_bills…`,
and branch invoices in a `nagpur…` folder or named `NGP-…`. Bank lines are de-duplicated by bank and reference, so a
full statement can later replace the email extract safely.

## How matching works

`recon/matching.py`. Deterministic rules, so the same input always gives the same, explainable answer.

1. **Not customer money**: interest, tax refunds, transfers between our own accounts (it spots the mirror debit).
2. **Bounced cheques**: a cheque credit later reversed by a `CHQ RTN` debit for the same cheque and amount.
3. **Who paid**: the narration is matched against customer names and their aliases. That includes duplicate master
   records sharing a GSTIN, group companies named in the master notes, and a customer's contact person for individual
   UPI payers.
4. **Which invoice**: references are parsed (`INV1004`, `INV 1009`, `NGP87`, `NGP-91`). With no reference, it uses the
   payer's only open invoice of that amount, or the only combination of invoices that sums to it.
5. **Explained differences** auto-match: TDS u/s 194Q (0.1% of taxable), approved credit notes, and early-payment
   discounts earned inside their window.
6. **Everything else needs a person**, with a reason and a suggested match. Examples: a reference to *another*
   customer's invoice, a duplicate payment, an unearned discount, a deduction against an unapproved credit note,
   a mis-totalled invoice, an individual payer.

Receipts are applied in date order, so a second payment of an already-settled invoice is caught as a duplicate.

Scanned branch invoices are OCR'd at several settings, and a reading is accepted only if the invoice's own
arithmetic checks (taxable + tax = total). A misread can't slip through silently.

## Code

```
app.py                 Streamlit UI (read-only)
ui.py                  visual system: frosted-glass cards, segmented tabs, system colours, blue accent
recon/
  sources.py           live Google Drive folder reader (public link, no API key)
  loaders.py           CSV/PDF/OCR loaders; records every data problem found
  parties.py           customer resolution: duplicates by GSTIN, aliases, group payers, contact persons
  matching.py          bank credit -> invoice matching
  ageing.py            ageing as of cut-off, stop-supply rules, DSO check
  payments.py          Friday payment-run PROPOSAL (approval, duplicates, already-paid, bank-change hold,
                       GRN, discounts, MSME cap, cash floor)
  exports.py           CSVs, the 15.4 L bridge, DSO explanation
  dso_plan.py          what early-payment discounts would do to DSO on 31 Dec (scenarios + calculator)
  moneymap.py          every bank line shaped for the money map: money in -> accounts -> money out (moneymap_view.html, D3)
  viz.py               data for the visual on each page: bank-credit summary, who-owes bars, stop-line bars, data-problem board,
                       cash waterfall, DSO options (viz_view.html, D3)
  tally.py             Tally receipt entries + XML import file for an accountant to check and import (never posts)
auth.py                sign-in: PBKDF2 password hashes from Streamlit Secrets, fail closed
mailer.py              sends one email through Resend (the only network write; admin only, test mode by default)
  recon/decisions.py   the choices for each credit left to a person, and what each decision changes
  recon/outreach.py    which email each open invoice is due (schedule) and the drafted text
  recon/invoice_pdf.py one-page invoice summary PDF from the sales register (in memory, no extra library)
decision_log.py        keeps the decisions log in the team's Google Sheet (append only)
advisor.py             asks Claude about what the rules couldn't settle (read-only: no tools; only with a key)
  recon/exceptions.py  what the rules couldn't settle, what Claude reads, and the check of every citation
  pipeline.py          files -> all outputs
data/inputs/           the folder as received on 1 Dec (fallback when Drive is unreachable)
data/supplementary/    Northstar 28 to 30 Nov from Meera's email
data/config/           judgment calls as data
outputs/               matches.csv, ageing.csv, friday_payment_run.csv (+ customer_summary, data_issues, dso_discount_scenarios)
scripts/build_outputs.py
tests/test_recon.py    expected results on this dataset
```

## Sign-in

The link is public, but the app asks for a username and password before it reads any data. Users are kept in
Streamlit **Secrets** (never in this repo) as salted PBKDF2 hashes, checked in constant time; after 5 wrong tries a
browser session waits 60 seconds. With no user configured the app stays locked. There are two users: `admin`
(the owner) and `reviewer` (shared with the reviewers); both see the whole app. To add or change one:

```bash
python scripts/hash_password.py reviewer      # prompts for the password, prints the [auth.users] line
```

Paste the printed lines into the app's Secrets (Streamlit Cloud: app menu > Settings > Secrets), or locally into
`.streamlit/secrets.toml` (gitignored).

## Invoices and reminders by email (Resend)

The **Reminders** tab is a calendar of every email the schedule asks for: the invoice 7 days before its
due date, then reminders 1, 7, 14 and 30 days after it (`data/config/outreach_schedule.csv`). Each day shows one
email per customer; click a day for the list. Today holds the backlog: an invoice that has already passed steps gets
one email today, at the latest step it reached. Later days assume nothing is paid meanwhile. Nothing is sent on its
own. Under the calendar, the admin picks one of today's emails, reads and edits the draft (all their open invoices, each with a PDF:
the original if it's on file, otherwise a one-page summary built from the sales register), ticks a confirmation and
clicks Send. In test mode the admin can choose which of their own addresses gets the test; a customer's address is
refused. Reviewers can see everything but can't send.

Settings go in the app's Secrets, never in this repo:

```toml
[email]
resend_api_key = "re_..."
from = "Your Name <you@your-verified-domain.com>"
test_mode = true                 # every email goes to test_recipient, never to the customer
test_recipient = "you@your-verified-domain.com"
```

The sending domain must be verified in Resend. Customer addresses come from `data/config/customer_contacts.csv`
(empty: the masters have contact names but no emails, and none are guessed). Keep `test_mode` on while the data
is the dummy data.

## Claude, only on what the rules couldn't settle (optional: needs an Anthropic API key)

The fixed rules handle what someone thought of in advance. Claude is used only when they can't use a file: one the app
doesn't recognise, rows it couldn't read, or a file that breaks the processing. Then, in the background and once per
version of the data, Claude reads every input file (with row numbers) and what the rules concluded, and gives its read
on each of those files: what it most likely is, the next step, and a warning if anything looks wrong. The read shows
on **Data problems**. Every read must cite a file, a row and a quote, and the app looks each quote up in the real file
(*Backed by the files* / *Partly backed* / *Couldn't verify*). Bank credits stay with the rules and a person: Claude
isn't asked about them. When nothing is flagged, Claude isn't called at all.

Claude only reads and answers: the request carries no tools, so it can't move money, post to Tally, send email or
change a file. A read costs roughly $0.20 per version of the data, shared by everyone signed in.

```toml
[anthropic]
api_key = "sk-ant-..."
model = "claude-opus-5-5"   # optional; this is the default
```

Without the key the app is exactly as before, and nothing is sent anywhere.

## Decisions on the credits left to a person (saved to a Google Sheet)

The rules leave some credits to a person (on **Bank credits**, under *Decisions*). Each one gets a short list of
choices worked out from what the rules found: apply a duplicate payment to an open invoice and refund the rest, refund
it all, keep it for the next invoice, waive a short payment with a credit note, ask the customer for it, or confirm a
provisional match. The admin picks one, says who decided and what the evidence is (an email, a call), and records it.

Every tab follows the decision. Take Patil's duplicate ₹73,500: *apply ₹28,350 to INV-1030 and refund ₹45,150*
settles INV-1030, so its reminders stop. The ₹45,150 goes into the Friday payment run's cash plan, to be paid to the
account the money came from. The tick shows *waiting for the bank* until a debit to Patil for that amount appears on
a statement; then it shows the bank reference and the item is done. *Reopen* puts a credit back to undecided. The
whole log is in **Downloads** (`decisions_log.csv`).

Decisions are kept in a Google Sheet the team owns, one row per decision. The app only reads it and adds rows to the
end, as plain text; it never edits or deletes one. The Google key is limited to Google Sheets and can only open the
sheets shared with it. Without the key, decisions last for the browser session and the app says so.

```toml
[google]
decisions_sheet = "https://docs.google.com/spreadsheets/d/..."   # shared with the service account as Editor

[google.service_account]   # the fields of the service account's JSON key, as they are
type = "service_account"
project_id = "..."
private_key_id = "..."
private_key = "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n"
client_email = "...@....iam.gserviceaccount.com"
client_id = "..."
token_uri = "https://oauth2.googleapis.com/token"
```

## Light and dark

The sun / moon switch in the header (or Streamlit's ⋮ menu) changes the theme in place, with no reload; the choice
is kept in the browser. Both themes are Streamlit's own (`.streamlit/config.toml`), so its inputs, menus and tables
follow; the app's cards and visuals take their colours from the same switch. Scrolling eases to a stop, except for
anyone whose system asks for reduced motion.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt pytest
brew install tesseract          # or apt-get install tesseract-ocr (only for scanned invoices)
python scripts/hash_password.py reviewer >> .streamlit/secrets.toml   # a local sign-in
streamlit run app.py
pytest -q
python scripts/build_outputs.py            # bundled copy -> outputs/
python scripts/build_outputs.py --drive    # live Drive folder -> outputs/
```

## Deploy (Streamlit Community Cloud, free)

Push the repo to GitHub, go to share.streamlit.io, choose **Create app**, then this repo, branch `main` and `app.py`
(Python 3.12). Add the `[auth.users]` lines under Settings > Secrets, and set sharing to public: the sign-in screen
is the gate.
`packages.txt` installs tesseract for OCR; `requirements.txt` installs the rest.
