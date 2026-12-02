# Saffron Valley Foods: November collections and receivables

A web app for Meera, the CFO. It reads the company's Google Drive folder and shows every November bank credit (what
matched, what needs a person, and why), who owes what at 30 November, who to stop supplying, a proposed Friday payment
run, and what it would take to reach the DSO target.

**It never moves money and never posts to a ledger.** It proposes; a person decides and acts. A test
(`test_never_moves_money`) checks that no code can call a payment API or Tally.

- **Live app:** https://saffron-valley.streamlit.app (sign-in details are in the submission)
- **Why it works the way it does:** [DECISIONS.md](DECISIONS.md) · **How AI was used:** [AI_USE.md](AI_USE.md)
- **Hand-in CSVs:** [outputs/](outputs/) (matches, ageing, Friday payment run)

## What's in the app

| Tab | What it shows |
|---|---|
| Overview | The five headline numbers, and what needs doing today |
| Bank credits | All 26 November credits, the 5 that need a person, and a **Decisions** list to record what was decided |
| Post to Tally | The receipt entries as an import file for the accountant (the app never posts) |
| Who owes what | Each customer's balance by how overdue it is |
| Data problems | Every problem found in the files and what to do. Open a line to see the file rows or PDF it comes from, with the problem circled; edit any file in place and every tab updates |
| Reminders | A calendar of invoice and reminder emails; today's are written and sent from here (admin only) |
| Stop supply? | Who to stop supplying, and why |
| Friday payment run | A payment proposal that keeps Northstar above ₹10 L and holds anything suspicious |
| DSO target | What early-payment discounts would do to DSO by 31 December |
| Money map | Every bank line on one page: money in, our two accounts, money out |
| Files & settings | Add a file, choose the data source, change settings and approvals |
| Downloads | Every result as CSV, the Tally file and the decisions log |

## How new data gets in (no code changes)

- **The Drive folder** is read live. Put a new statement, invoice or master file in it and the app updates.
- **Add a file** on Files & settings takes a CSV or PDF straight away. Files are recognised by name, like the ones in
  the folder (`northstar…`, `sales_register…`, `NGP-…` and so on).
- **Judgment calls are data**, not code: approvals, call-backs, terms and limits live in `data/config/` and on the
  Files & settings tab.

## How matching works

Fixed rules, so the same input always gives the same answer, with a reason on every line (`recon/matching.py`):

1. Set aside money that isn't from customers (interest, tax refunds, our own transfers) and bounced cheques.
2. Work out who paid from the bank narration, including duplicate customer records, group companies and contact people.
3. Match to invoices by the reference, or by an amount only one invoice (or one combination) fits.
4. Accept differences only when a rule explains them: TDS, an approved credit note, or a discount earned in time.
5. Pass everything else to a person, with the reason and a suggested answer.

## Safety

- **Nothing moves money or posts to Tally.** Payments and Tally entries are proposals or files for a person.
- **Sign-in first.** No data is read until someone signs in. Passwords are stored as hashes in Streamlit Secrets.
- **Email is admin only**, one at a time, after a confirmation, and in test mode by default.
- **Claude is optional and limited.** With an Anthropic key, it's asked only about files the app can't use. It has no
  tools, and every row it cites is checked against the file.
- **Decisions are an append-only log** in a Google Sheet. Rows are added, never edited or deleted.

## Run it locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt pytest
brew install tesseract                     # only needed for scanned invoices
python scripts/hash_password.py reviewer >> .streamlit/secrets.toml   # creates a local sign-in
streamlit run app.py
pytest -q                                  # 62 tests on this dataset
python scripts/build_outputs.py            # rebuilds outputs/
```

## Deploy and settings

It runs on Streamlit Community Cloud (free): create an app from this repo, branch `main`, file `app.py`. A GitHub
Action opens it every 4 hours so it doesn't go to sleep. Settings go in the app's Secrets, never in this repo; only the
sign-in is required:

```toml
[auth.users]          # required: lines printed by scripts/hash_password.py
[email]               # optional: resend_api_key, from, test_mode = true, test_recipient, login_alert_to
[anthropic]           # optional: api_key (Claude for files the app can't use)
[google]              # optional: decisions_sheet + [google.service_account] (full format in decision_log.py)
```

## Code

| Where | What |
|---|---|
| `app.py`, `ui.py` | The Streamlit app and its look |
| `recon/` | Reading the files, matching, ageing, the payment run, DSO, Tally entries, reminders and decisions |
| `auth.py`, `mailer.py`, `advisor.py`, `decision_log.py` | Sign-in, email, Claude, the decisions sheet |
| `data/` | The folder as received on 1 Dec (used if Drive can't be reached), the emailed lines, and the settings |
| `tests/` | Expected results on this dataset |
