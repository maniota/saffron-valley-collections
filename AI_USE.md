# AI_USE.md

## Tool
Claude Code (Anthropic, model Claude Opus 5.5) in VS Code, used as a pair-engineer with access to the project folder,
a terminal, the Google Drive connector (to read the shared folder) and a headless browser (to check the app).

## What the AI did

| Step | What the AI did | How I checked it |
|---|---|---|
| Reading the brief | Separated Meera's asks from Deztrox's constraints and listed where they conflict (auto-pay vs never move money; "stretch to 60" vs "never late"; DSO commitment) | Read the original brief alongside it |
| Getting the data | Pulled the 11 files from the Drive folder and rendered the scanned invoice NGP-0091 to read it | File sizes matched what Drive reports |
| Analysis | Went through every bank line by hand before writing code: bounced cheque, duplicate payment, reference to another customer's invoice, unearned vs earned discount, TDS 194Q, unapproved CN, mis-totalled branch invoice, lookalike bank-change email, bills already paid, duplicate bill | A script re-derived the totals and running balances. The final code reproduces the hand analysis line for line, and the tests pin it. |
| Message to Meera | Drafted the one-shot message: urgent risks first, then questions with defaults | [Manas: say what you changed before sending] |
| Code | Wrote the loaders, matching engine, ageing, payment-run proposal, Streamlit app, tests and build script | 36 tests: the provided data plus changed inputs (short payments, blank refs and balances, an incomplete call-back, script-breaking text); app checked in a browser against live Drive data |
| Self-correction | Caught its own bugs: the interest line misread as a sweep, OCR misreading Rs 31,360 at one resolution (it switched to self-validating OCR), a DSO sentence that inverted a percentage, rounding of lakh figures | Each fix re-tested |
| Meera's second email | Recorded the CN-0042 approval as data. Flagged "use the new bank details" as the fraud pattern. Built the call-back verification path and the Coastal sweep setting; drafted the urgent reply. | [Manas: your call on refusing the new details; what you sent] |
| Documents | Drafted README, DECISIONS and this file | [Manas: say what you rewrote] |

## Where I deliberately did NOT use AI
- **No LLM in the matching path.** Matching is rules a CFO can audit: same input, same answer, a reason on every line.
  An LLM is a good fit later for *suggesting* matches on the review queue, with a person confirming (DECISIONS §5).
- **Decisions stayed human.** Stopping Vidarbha, escalating Metro, holding Sharma, refusing the DSO commitment:
  the AI laid out the evidence; I made the calls.

## What I did myself
<!-- Manas: fill in honestly. For example: reviewed every 'needs a person' reason against the bank lines; edited and
sent the message to Meera; handled her follow-up; chose Streamlit; deployed; recorded the Loom. -->
- 
