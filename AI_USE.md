# AI_USE.md

## Tool
Claude Code (Anthropic, model Claude Opus 5.5) inside the Antigravity editor, used as a pair-engineer with access to the
project folder, a terminal, the Google Drive connector (to read the shared folder) and a headless browser (to check the
app). The AI wrote all of the code; I directed it and made the decisions (see *What I did myself*).

## What the AI did

| Step | What the AI did | How I checked it |
|---|---|---|
| Reading the brief | Separated Meera's asks from Deztrox's constraints and listed where they conflict (auto-pay vs never move money; "stretch to 60" vs "never late"; DSO commitment) | Read the original brief alongside it |
| Getting the data | Pulled the 11 files from the Drive folder and rendered the scanned invoice NGP-0091 to read it | File sizes matched what Drive reports |
| Analysis | Went through every bank line by hand before writing code: bounced cheque, duplicate payment, reference to another customer's invoice, unearned vs earned discount, TDS 194Q, unapproved CN, mis-totalled branch invoice, lookalike bank-change email, bills already paid, duplicate bill | A script re-derived the totals and running balances. The final code reproduces the hand analysis line for line, and the tests pin it. |
| Message to Meera | Drafted the one-shot message: urgent risks first, then questions with defaults | I decided what to ask and what to flag first, reviewed it and sent it myself |
| Code | Wrote the loaders, matching engine, ageing, payment-run proposal, Streamlit app, tests and build script | 59 tests: the provided data plus changed inputs (short payments, blank refs and balances, an incomplete call-back, script-breaking text, recorded decisions and refunds); app checked in a browser against live Drive data |
| Self-correction | Caught its own bugs: the interest line misread as a sweep, OCR misreading Rs 31,360 at one resolution (it switched to self-validating OCR), a DSO sentence that inverted a percentage, rounding of lakh figures | Each fix re-tested |
| Meera's second email | Recorded the CN-0042 approval as data. Flagged "use the new bank details" as the fraud pattern. Built the call-back verification path and the Coastal sweep setting; drafted the urgent reply. | Refusing the new bank details until a call-back on a number already on file was my call; I reviewed the reply and sent it |
| Documents | Drafted README, DECISIONS and this file | I set what they had to cover and reviewed them against the app; the drafting is the AI's |

## Where I deliberately did NOT use AI
- **No LLM in the matching path.** Matching is rules a CFO can audit: same input, same answer, a reason on every line.
  An LLM is a good fit later for *suggesting* matches on the review queue, with a person confirming (DECISIONS §5).
- **Decisions stayed human.** Stopping Vidarbha, escalating Metro, holding Sharma, refusing the DSO commitment:
  the AI laid out the evidence; I made the calls.

## AI inside the app
- Claude (Opus 5.5, through the Anthropic API) is called only when the app can't use a file: one it doesn't recognise,
  rows it can't read, or a file that breaks the processing. It reads the files with row numbers and suggests what the
  file is and what to do; every quote it cites is looked up in the real file before it's shown.
- It has no tools: it can't move money, post to Tally, send email or change any data. It isn't asked about bank
  credits; those stay with the rules and a person. Without the API key in Secrets it's never called.

## What I did myself
- **Directed the work and made the decisions.** The AI wrote all of the code. I decided what to build, what to push back
  on, and every judgment call in the data (above).
- **Kept the app easy to understand.** Much of my time went on the design, layout and functionality: what each tab
  shows and in what order, the wording, what a first-time reader sees first. I sent screens back until they were right.
- **Brainstormed features the brief and Meera's team didn't ask for, and the AI didn't suggest.** For example: the
  decisions list (recording who decided what, on what evidence, with the follow-through checked against the bank), the
  reminders calendar, the Overview page, the Files & settings tab, light and dark mode, and the phone layout.
