# Loom outline (under 10 min, transcript on)

Record on the deployed link, not localhost. Reload the page before you start so the sidebar is back to its defaults.

1. **0:00 to 0:45: The frame.** "Meera asked for five things. I built one read-only automation for money coming in,
   plus a payment proposal, and said no to three things: auto-pay, posting to Tally, and confirming DSO 25. Here's why."
2. **0:45 to 2:30: What I told Meera, and what her second email changed.** Day one: Sharma's lookalike-domain
   bank change, Rs 5.18 L that would have been paid twice, MSME bills due before Friday.
   Her second email:
   - **CN-0042 approved.** Recorded as data with her email as evidence; no code change. Metro's receipt now matches,
     needs-a-person goes from 6 to 5, receivables fall Rs 1.05 L to Rs 11.78 L net, and DSO goes from 34.7 to 32.
     Show it live: delete the approval row in the sidebar and watch the numbers go back.
   - **"Pay Sharma today, use the new bank details."** Yes to paying today; no to the new details. They came from the
     lookalike domain, and the owner's call proves the debt, not the account. Show B-506 as "Pay after call-back"
     and the Pay-to column. Then add a verification row (a/c 4410) in the sidebar: B-506 moves into the run, paid to
     4410, and the tool flags that the master says 9921.
     Paying Sharma too leaves Northstar at Rs 10.32 L: above the floor, but only Rs 32K of headroom. The app assumes no
     other debits; add one in the sidebar (e.g. if November's Rs 38,210 electricity ACH repeats) and it shows the sweep needed.
   - I sent her the warning immediately, not in this video, because someone could pay the wrong account today.
3. **2:30 to 4:45: The live app, Bank credits tab.** Start on the bar: Rs 23.47 L in 26 credits, mostly green, 17 matched
   automatically. Then the "6 to look at" list; hover a line to show the full reason and what to do. Walk through 3:
   - Sai Krupa citing Nandi's invoice (a naive matcher would credit the wrong customer)
   - Patil paying INV-1012 twice
   - Ganesh paying Rs 55,020 against a branch invoice that says Rs 57,020 (the invoice is mis-totalled)
   Then show "no code edits": add a row in the extra-bank-lines table and watch the numbers move.
   Then 20 seconds on **Post to Tally**: "She asked me to post receipts into Tally. The rule says never post, so the
   app prepares 20 balanced entries and an import file, and lists what to enter in Tally first (two branch invoices and
   CN-0042). The 5 that need a person start unticked. Her accountant checks and imports; the app never touches Tally."
4. **4:45 to 6:00: Who owes what.** The bars: Metro is the big one, and Patil's grey bar is money we hold for them.
   Rs 11.78 L, and the bridge from the team's 15.4 L (open "Why this isn't Rs 15.4 lakh"): Coastal receipts and the
   last three days aren't in Tally. Then Stop supply: the stop line. Vidarbha is 6 days past it (stop), Metro 4 past
   (escalate, it's a key account), everyone else has days to go.
5. **6:00 to 7:15: Friday run.** The waterfall: Northstar Rs 18.61 L steps down to Rs 11.96 L, above the red Rs 10 L
   line. Paying Sharma too leaves Rs 10.32 L, still above it; no sweep needed. Four to pay, Sharma after
   call-back, four excluded (two already paid, one duplicate, one unapproved).
6. **7:15 to 8:45: DSO.** Collections alone get to about 37, because Rs 6.24 L of November invoices aren't due until
   January. Then open the discount calculator. 1% early settlement from Metro, Kaveri and Nandi costs about Rs 6,000 and
   gets to 20.3, but only if the Rs 4.2 L overdue comes in and Metro agrees. Close with the board line.
   If there's time, 15 seconds on the Money map tab: every bank line in one picture, in -> accounts -> out.
7. **8:45 to 9:45: What I'd build next, and how I used AI.** Rules, not an LLM, in the matching path. AI as a
   pair-engineer; the decisions were mine.
