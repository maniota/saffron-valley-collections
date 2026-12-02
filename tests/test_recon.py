"""Regression tests on the dataset Meera sent (bundled copy). Run: pytest -q"""
import pytest

from recon.pipeline import compute, default_files


@pytest.fixture(scope="module")
def o():
    return compute(default_files())


def status(o, ref):
    return o.matches.set_index("ref").loc[ref, "status"]


def test_every_november_credit_is_classified(o):
    assert len(o.matches) == 26
    assert (o.matches.status != "").all()


@pytest.mark.parametrize("ref,expected", [
    ("NSB-005", "Bounced - reversed"),            # cheque 004512 returned 9 Nov
    ("NSB-006", "Not a customer receipt"),        # interest
    ("NSB-018", "Not a customer receipt"),        # GST refund
    ("CSB-005", "Not a customer receipt"),        # sweep from Northstar
    ("NSB-003", "Needs a person"),                # Godavari took 2% discount on day 24
    ("NSB-013", "Needs a person"),                # Patil paid INV-1012 twice
    ("NSB-016", "Needs a person"),                # Sai Krupa cites Nandi's INV-1043
    ("NSB-017", "Matched - difference explained"),  # Metro deduction = CN-0042, approved by Meera 1 Dec
    ("NSB-012", "Needs a person"),                # UPI from Om Sai's contact person
    ("CSB-003", "Needs a person"),                # NGP-0089 mis-totalled
    ("NSB-009", "Matched - difference explained"),  # TDS 194Q 250
    ("CSB-006", "Matched - difference explained"),  # TDS 194Q 180
    ("NSB-014", "Matched - difference explained"),  # discount earned on day 7
    ("NSB-011", "Matched - difference explained"),  # after approved CN-0041
    ("NSB-008", "Matched"),                       # Konkan: 3 invoices, no reference
    ("NSB-010", "Matched"),                       # paid by group company Kaveri Holdings
    ("NSB-019", "Matched"),                       # replacement for the bounced cheque
    ("CSB-004", "Matched"),                       # scanned NGP-0091, read by OCR
])
def test_statuses(o, ref, expected):
    assert status(o, ref) == expected


def test_sai_krupa_not_applied_to_nandi(o):
    r = o.matches.set_index("ref").loc["NSB-016"]
    assert r.invoices == "INV-1034"
    assert o.result.ledger["INV-1043"].open == 84000


def test_receivables(o):
    a = o.ageing
    assert round(a[a.bucket != "Unapplied credit"].balance.sum()) == 1251390   # after CN-0042 (Rs 1,05,000)
    assert round(a.balance.sum()) == 1177890
    assert "INV-1027" in set(a.invoice_no)  # counted once, not twice
    assert round(a[a.invoice_no == "INV-1027"].balance.sum()) == 63000
    assert "NGP-0089" not in set(a.invoice_no)  # the Rs 2,000 casting error is not owed


def test_shree_balaji_one_customer_30_days(o):
    c = o.result.book.get("C13")
    assert c.code == "C01" and c.credit_days == 30


def test_stop_supply(o):
    rec = o.customers.set_index("customer").recommendation
    assert rec["Vidarbha Trading Co"] == "Stop supply"
    assert rec["Metro FreshMart Retail Pvt Ltd"] == "Escalate (key account)"
    assert rec["Patil & Sons"] == "OK"


def test_payment_run(o):
    p = o.payment_run.set_index("bill_no")
    for b in ("B-503", "B-512", "B-509", "B-510"):
        assert p.loc[b, "action"] == "Exclude", b
    assert p.loc["B-506", "action"] == "Pay after call-back"   # Sharma: overdue MSME, but bank change unverified
    assert p.loc["B-514", "action"] == "Hold"
    assert "9921" in p.loc["B-506", "pay_to"] and "VERIFY" in p.loc["B-506", "pay_to"]
    assert p.loc["B-513", "pay_amount"] == 69000                                      # 46 of 50 bags
    assert p.loc["B-515", "pay_amount"] == 235200                                     # 2% discount
    assert o.cash["closing"] >= o.cash["floor"]


def test_never_moves_money():
    """Static guarantee: no code path can call a payment API, write to Tally, or send anything anywhere, apart from
    mailer.py's emails (checked in test_only_the_admin_sends_and_only_to_resend). Scanned: the Streamlit page, the
    styling, every module and the two visual pages."""
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parent.parent
    files = [root / "app.py", root / "ui.py", *root.glob("recon/*.py"), *root.glob("recon/*.html")]
    src = "\n".join(p.read_text() for p in files)
    assert not re.search(r"requests\.|httpx|http\.client|smtplib|socket\.|urlopen\([^)]*data=|method\s*[=:]\s*['\"]?POST"
                         r"|fetch\(|XMLHttpRequest|sendBeacon|tally.*(?:post|import)\(", src, re.I)
    # the only network call is the read-only GET of the shared Drive folder, and it sends no body
    calls = [p.name for p in files if "urlopen(" in p.read_text()]
    assert calls == ["sources.py"]
    assert "data=" not in (root / "recon/sources.py").read_text()
    # nothing is written to disk: CSVs go to in-memory buffers or the browser's download button
    assert not re.search(r"open\([^)]*['\"][wa]b?['\"]|write_text\(|write_bytes\(|to_csv\(['\"/]", src)


def test_cn_approval_by_email_is_data(o):
    cn = o.inputs.credit_notes.set_index("cn_no")
    assert cn.loc["CN-0042", "approved"] and cn.loc["CN-0042", "approved_late"]
    assert o.result.ledger["INV-0995"].open == 0


def test_bridge_still_reconciles(o):
    from recon.exports import bridge
    b = bridge(o)
    assert round(b[0][1]) == 1545422                 # the team-like Tally view, before CN-0042
    assert round(b[-1][1]) == round(o.ageing.balance.sum())


def test_sharma_released_only_to_verified_account():
    import pandas as pd
    from recon.pipeline import read_settings
    s = read_settings()
    ver = pd.DataFrame([dict(vendor_code="V02", account_last4="4410", verified_by="Meera Iyer",
                             verified_on="2026-12-01", method="call-back to owner on number on file")])
    o2 = compute(default_files(), settings=s, overrides={"vendor_bank_verifications.csv": ver})
    p = o2.payment_run.set_index("bill_no")
    assert p.loc["B-506", "action"] == "Pay" and "4410" in p.loc["B-506", "pay_to"]
    assert "NOT the master" in p.loc["B-506", "checks"]          # master still says 9921: correct it
    assert (p[p.action == "Pay"].northstar_after.astype(float) >= 1000000).all()
    # with November's electricity repeated, paying Sharma too would breach the floor: the lowest-priority bill waits
    assert p.loc["B-515", "action"] == "Defer (cash floor)"
    # ...until the suggested Rs 2 L sweep from Coastal is planned, and then Kisan's discount is kept
    assert round(o2.cash["sweep_needed"]) == 6159 and o2.cash["sweep_suggested"] == 200000
    o3 = compute(default_files(), settings=dict(s, sweep=o2.cash["sweep_suggested"]),
                 overrides={"vendor_bank_verifications.csv": ver})
    p3 = o3.payment_run.set_index("bill_no")
    assert p3.loc["B-515", "action"] == "Pay" and p3.loc["B-506", "action"] == "Pay"
    assert (p3[p3.action == "Pay"].northstar_after.astype(float) >= 1000000).all()


def test_dso_discount_scenarios(o):
    from recon import dso_plan as P
    s = {r["scenario"]: r for r in P.scenarios(o)}
    assert s["No discounts, overdue collected"]["dso_31dec"] == 36.8
    assert not s["No discounts, overdue collected"]["meets_25"]
    rec = s["Recommended: Metro, Kaveri, Nandi pay November early, 1% off"]
    assert rec["meets_25"] and rec["dso_31dec"] == 20.3 and rec["discount_cost"] == 6237
    assert s["Metro pays its November invoice early, 1% off"]["dso_31dec"] == 24.3
    assert abs(P.breakeven_uptake(o, "all") - 0.70) < 0.01          # 70% of December billing must take 2/10
    assert round(P.annualised(2, 20) * 100, 1) == 37.2               # 2/10 net 30 = 37% a year


def test_tally_entries_are_prepared_not_posted(o):
    """Every proposed voucher balances; only settled credits are ticked; branch invoices and the late credit
    note are flagged to do first; the bounced cheque is left out; the XML is well-formed."""
    import xml.dom.minidom
    from recon import tally
    ents = tally.entries(o)
    assert all(tally.balanced(e) for e in ents)
    by = {e["ref"]: e for e in ents}
    assert "NSB-005" not in by                                  # bounced cheque: deposit and return cancel
    assert not any(e["ready"] for e in ents if e["status"] == "Needs a person")
    assert by["CSB-001"]["first"] == ["Create branch invoice NGP-0087 in Tally"]
    assert by["NSB-017"]["first"] == ["Enter credit note CN-0042 against INV-0995"]
    deccan = {l[0]: l[2] for l in by["NSB-009"]["lines"]}
    assert deccan["TDS Receivable (194Q)"] == 250 and deccan["Deccan Retail Chain Ltd"] == 262500
    assert by["CSB-005"]["vtype"] == "Contra"
    doc = xml.dom.minidom.parseString(tally.to_xml([e for e in ents if e["ready"]], "Saffron Valley Foods Pvt Ltd"))
    assert len(doc.getElementsByTagName("VOUCHER")) == sum(e["ready"] for e in ents)


def test_visual_data_cannot_break_out_of_its_script_block():
    """Bank narrations and customer names are third-party text. Embedded in the visuals' <script>, a value
    like '</script><img onerror=...>' must not be able to end the block; it must still decode unchanged."""
    import json
    import pathlib
    import ui
    evil = {"narration": "NEFT CR-X </script><img src=x onerror=alert(1)> & co", "n": 1}
    js = ui.to_js(evil)
    assert "<" not in js and ">" not in js and "&" not in js
    assert json.loads(js) == evil
    # every visual page escapes quotes too, for values that land in HTML attributes
    for page in ("viz_view.html", "moneymap_view.html"):
        src = (pathlib.Path(__file__).resolve().parent.parent / "recon" / page).read_text()
        assert '/[&<>"\']/g' in src


def test_sign_in_checks_hashes_and_fails_closed():
    import auth
    h = auth.hash_password("correct horse battery")
    assert h.startswith("pbkdf2_sha256$600000$") and "correct" not in h
    users = {"reviewer": h}
    assert auth.check(users, "reviewer", "correct horse battery")
    assert auth.check(users, " Reviewer ", "correct horse battery")          # username is case/space-insensitive
    assert not auth.check(users, "reviewer", "correct horse batter")
    assert auth.check(users, "reviewer", "correct horse battery \n")       # copy-paste whitespace is forgiven
    assert not auth.check(users, "someone", "correct horse battery")
    assert not auth.check({}, "reviewer", "correct horse battery")           # nobody configured: locked
    assert not auth.verify("x", "md5$1$00$00") and not auth.verify("x", "garbage")


def _with_extra_northstar(csv_text):
    from recon.loaders import RawFile
    from recon.pipeline import compute, default_files, read_settings
    files = default_files() + [RawFile("northstar_bank_extra_test.csv", csv_text.encode(), "", "test")]
    return compute(files, read_settings())


def test_unexplained_short_payment_needs_a_person():
    o = _with_extra_northstar("Txn Date,Ref No,Description,Withdrawal Amt,Deposit Amt,Closing Balance\n"
                              "30-Nov-2026,NSB-T01,NEFT CR-GANESH WHOLESALE INV-1035,,40000.00,\n")
    r = o.matches.set_index("ref").loc["NSB-T01"]
    assert r.status == "Needs a person" and r.left_open > 0


def test_customer_account_number_is_not_an_internal_transfer():
    o = _with_extra_northstar("Txn Date,Ref No,Description,Withdrawal Amt,Deposit Amt,Closing Balance\n"
                              "30-Nov-2026,NSB-T02,NEFT CR-GANESH WHOLESALE A/C 918020012345-INV1035,,53760.00,\n")
    assert o.matches.set_index("ref").loc["NSB-T02"].status != "Not a customer receipt"


def test_blank_balance_and_blank_refs_dont_break_the_cash_position():
    o = _with_extra_northstar("Txn Date,Ref No,Description,Withdrawal Amt,Deposit Amt,Closing Balance\n"
                              "30-Nov-2026,,UPI/CR/1/WALKIN,,500.00,\n"
                              "30-Nov-2026,,UPI/CR/2/WALKIN2,,700.00,\n"
                              ",NSB-T03,HALF FILLED ROW,,,\n")
    ns = o.inputs.bank[o.inputs.bank.bank == "Northstar"]
    assert ns.balance.notna().all() and o.cash["opening"] > 1_000_000           # derived, not zeroed
    assert len(ns[ns.narration.str.contains("WALKIN")]) == 2                    # blank refs don't collapse
    assert "NSB-T03" not in set(o.inputs.bank.ref)                              # incomplete row rejected, not used


def test_incomplete_call_back_keeps_the_fraud_hold():
    import pandas as pd
    from recon.pipeline import compute, default_files, read_settings
    half = pd.DataFrame([{"vendor_code": "V02", "account_last4": "", "verified_by": "", "verified_on": "", "method": ""}])
    o = compute(default_files(), read_settings(), overrides={"vendor_bank_verifications.csv": half})
    assert o.payment_run.set_index("bill_no").loc["B-506"].action == "Pay after call-back"


def test_problem_board_pictures_each_problem(o):
    """The Data problems board turns every problem into a card a non-finance reader can follow."""
    from recon import viz
    p = viz.problems(o)
    cards = [c for g in p["groups"] for c in g["cards"]]
    kinds = {(c["kind"], c.get("doc") or c.get("who")) for c in cards}
    assert ("dup_doc", "INV-1027") in kinds                                   # invoice listed twice
    assert ("paid_twice", "INV-1012") in kinds                                # Patil paid twice
    assert ("math", "NGP-0089") in kinds and ("gap", "NGP-0088") in kinds     # wrong total, missing invoice
    assert any(c["kind"] == "bill_twice" and c["bills"] == ["B-508", "B-509"] for c in cards)
    assert any(c["kind"] == "fraud" and c["fake"] == "sharma-packagng.in" for c in cards)
    late = next(c for c in cards if c["kind"] == "late")
    assert late["rows"][0]["name"].startswith("Vidarbha") and late["rows"][0]["days"] == 36
    assert all(c["title"] and c["group"] in {"paid", "counted", "wrong", "late", "check"} for c in cards)


def test_problem_list_is_one_plain_line_each(o):
    from recon import viz
    p = viz.problem_rows(o)
    assert p["total"] == len(p["rows"]) == 19                     # 14 problems + 5 late payers, one line each
    lines = {(r["who"], r["what"]) for r in p["rows"]}
    assert ("Patil & Sons", "Paid INV-1012 twice (06 Nov and 20 Nov)") in lines
    assert ("Vidarbha Trading Co", "INV-1011 is 36 days late (past the stop line)") in lines
    assert all(len(r["what"]) <= 80 for r in p["rows"])          # short enough to read at a glance


def test_paid_twice_and_counted_twice_are_separate_tags(o):
    from recon import viz
    tags = {r["what"]: r["tag"] for r in viz.problem_rows(o)["rows"]}
    assert tags["Paid INV-1012 twice (06 Nov and 20 Nov)"] == "Paid twice"
    assert tags["INV-1027 is in the Tally export twice"] == "Counted twice"
    assert tags["Bill B-509 is a copy of B-508"] == "Counted twice"
    assert not any("/" in t for t in tags.values())


def _evidence(o, files):
    from recon import evidence, viz
    data = viz.problem_rows(o)
    evidence.attach(data, files, {r.bill_no: f"{r.reason} {r.checks}" for r in o.payment_run.itertuples()})
    return {r["what"]: r["ev"] for r in data["rows"]}


def test_every_problem_shows_the_file_it_comes_from(o):
    """Data problems: each line opens to the real rows (or the PDF), found from the problem's own references."""
    ev = _evidence(o, default_files())
    assert all(ev.values())                                              # all 19 lines find their source
    dup = ev["INV-1027 is in the Tally export twice"][0]
    assert dup["file"] == "sales_register_tally_export.csv" and dup["where"] == "rows 18, 19"
    hit = [r for r in dup["rows"] if r.get("tone")]
    assert [r["n"] for r in hit] == [18, 19] and all(r["keys"] == [1] for r in hit)   # the voucher no. is circled
    approve = ev["Bill B-510 has no approval"][0]
    assert approve["file"] == "ap_open_bills.csv"
    row = next(r for r in approve["rows"] if r.get("tone"))
    assert [approve["header"][k] for k in row["keys"]] == ["Approved By"]
    pdf = ev["NGP-0089 total is ₹2,000 too high (should be ₹55,020)"][0]
    assert pdf["kind"] == "img" and pdf["src"].startswith("data:image/png;base64,") and pdf["hits"] >= 2
    gap = ev["Invoice NGP-0088 is missing from the series"][0]
    assert gap["kind"] == "files" and gap["missing"] == ["NGP-0088"] and "NGP-0089.pdf" in gap["names"]


def test_edits_to_a_file_change_every_result():
    """Open or edit a file: deleting the duplicated register row clears that problem; an added invoice is chased."""
    from recon import edits
    files = default_files()
    sr = next(f for f in files if f.name.startswith("sales_register"))
    base = edits.read_table(sr)
    assert list(base.iloc[16:18]["Voucher No"]) == ["INV-1027", "INV-1027"]         # Excel rows 18 and 19
    new = dict(zip(base.columns, ["25-Nov-2026", "INV-1099", "Om Sai Supermarkets", "27AANFO5528J1ZR",
                                  "10000.00", "250.00", "250.00", "0.00", "10500.00"]))
    state = {"edited_rows": {"0": {"Party Name": base.loc[0, "Party Name"]}}, "deleted_rows": [17],
             "added_rows": [dict(new, _index=99)]}
    out, bases, edited = edits.apply_to_files(files, {sr.name: state})
    assert edited == [sr.name] and sr.name in bases and len(out) == len(files)
    o2 = compute(out)
    assert not any("INV-1027 appears twice" in i["issue"] for i in o2.inputs.issues)
    assert "INV-1099" in set(o2.ageing.invoice_no)
    assert edits.apply_edits(base, None) is base and not edits.changed({"edited_rows": {}})


def test_electricity_is_assumed_from_november(o):
    """November's MSEDCL debit (Northstar statement row 5, Rs 38,210) is assumed to repeat before Friday, with its
    source written down. Paying Sharma as well would then take Northstar just under the floor, so a sweep is suggested."""
    assert o.cash["expected_outflows"] == 38210
    item = o.cash["expected_items"][0]
    assert item["description"] == "Electricity (MSEDCL)" and "row 5" in item["basis"] and "NSB-D003" in item["basis"]
    assert round(o.cash["closing"]) == 1157841 and round(o.cash["closing_if_holds_released"]) == 993841
    assert round(o.cash["sweep_needed"]) == 6159 and o.cash["sweep_suggested"] == 200000


def test_deleting_the_assumed_debit_restores_the_balance():
    import pandas as pd
    from recon.pipeline import compute, default_files, read_settings
    none = pd.DataFrame(columns=["date", "description", "amount", "basis"])
    o = compute(default_files(), read_settings(), overrides={"expected_outflows.csv": none})
    assert o.cash["expected_outflows"] == 0 and o.cash["expected_items"] == []
    assert round(o.cash["closing"]) == 1196051 and round(o.cash["closing_if_holds_released"]) == 1032051
    assert o.cash["sweep_needed"] == 0


def test_a_known_debit_added_by_a_person_is_used():
    import pandas as pd
    from recon.pipeline import compute, default_files, read_settings
    known = pd.DataFrame([dict(date="2026-12-04", description="Electricity", amount="38,210", basis="confirmed by AP")])
    o = compute(default_files(), read_settings(), overrides={"expected_outflows.csv": known})
    assert o.cash["expected_outflows"] == 38210 and o.cash["sweep_needed"] > 0     # Sharma would breach the floor


def test_offer_cash_into_northstar(o):
    """Box B with all three customers: DSO 20.3 for Rs 6,237, and the money it brings in early lands in Northstar
    (where they paid in November). Half the uptake brings in about half the cash."""
    from recon import dso_plan, viz
    codes = dso_plan.long_term_carried_codes(o)
    full = dso_plan.Offer(who="none", settle={c: 1.0 for c in codes})
    assert round(dso_plan.evaluate(o, full)["dso"], 1) == 20.3
    early = dso_plan.early_cash(o, full)
    assert set(early) == {"Northstar"} and round(early["Northstar"]) == 617463   # 6,23,700 less the 6,237 discount
    half = dso_plan.early_cash(o, dso_plan.Offer(who="none", settle={c: 1.0 for c in codes}, settle_uptake=0.5))
    assert abs(half["Northstar"] - early["Northstar"] / 2) < 1
    steps = viz.offer_cash(o, full)["steps"]
    assert round(steps[0]["value"]) == 993841 and round(steps[-1]["value"]) == 993841 + 617463


def test_outreach_schedule_steps(o):
    """Invoice 7 days before due, reminders 1/7/14/30 days after; one email per customer covers all their invoices."""
    from datetime import date
    from recon import outreach
    p = outreach.plan(o, date(2026, 12, 1)).set_index("invoice")
    assert p.loc["INV-1011", "step"] == "Final notice"          # Vidarbha, 37 days late
    assert p.loc["INV-1018", "step"] == "Firm reminder"         # Godavari, 20 days late
    assert p.loc["INV-1029", "step"] == "Friendly reminder"     # Shree Balaji, 6 days late
    assert p.loc["INV-1027", "step"] == "Invoice"               # due 6 Dec: within 7 days
    assert p.loc["INV-1035", "step"] == "" and str(p.loc["INV-1035", "next_on"]) == "2026-12-02"
    e = outreach.compose(outreach.plan(o, date(2026, 12, 1)), "C03")
    assert e["step"] == "Final notice" and set(e["invoices"]) == {"INV-1002", "INV-1031"} and "₹3,15,000" in e["text"]


def test_reminder_calendar(o):
    """The calendar: today holds one email per customer already due (the backlog, at the latest step reached), the
    same customers the send list offers; every later step lands on its own day, one email per customer per day."""
    from datetime import date
    from recon import outreach
    today = date(2026, 12, 1)
    cal = outreach.calendar(o, today)
    plan = outreach.plan(o, today)
    now = [e for e in cal if e["on"] == today]
    assert {e["code"] for e in now} == set(plan[plan.step != ""].customer_code)
    assert all(e["since"] is not None and e["since"] < today for e in now)  # all of them were due before today
    assert next(e for e in now if e["code"] == "C09")["step"] == "Final notice"
    keys = [(e["on"], e["code"]) for e in cal]
    assert len(keys) == len(set(keys))
    assert all(e["on"] >= today for e in cal)
    ganesh = [(e["on"].isoformat(), e["step"]) for e in cal if "INV-1035" in [i["no"] for i in e["invoices"]]]
    assert ganesh == [("2026-12-02", "Invoice"), ("2026-12-10", "Friendly reminder"), ("2026-12-16", "Second reminder"),
                      ("2026-12-23", "Firm reminder"), ("2027-01-08", "Final notice")]


def _decide(ref, code, files=None, **kw):
    """compute() with one decision recorded, the way the app records it."""
    import pandas as pd
    from recon import decisions as dec
    from recon.pipeline import compute, default_files
    base = compute(files or default_files())
    opt = next(x for x in base.choices[ref] if x["code"] == code)
    row = dec.new_row(ref, opt, kw.get("by", "Meera Iyer (CFO)"), kw.get("evidence", "email of 2 Dec"), "admin")
    log = pd.DataFrame([row] + kw.get("more", []), columns=dec.COLUMNS)
    return base, compute(files or default_files(), overrides={"decisions": log}), row


def test_patil_refund_decision_is_applied_and_followed_up():
    """Meera applies Patil's duplicate Rs 73,500 to INV-1030 (Rs 28,350) and refunds Rs 45,150: INV-1030 is settled so
    its reminders stop, the refund goes into the cash plan, and once the bank shows it leaving, it's marked paid."""
    from datetime import date
    from recon import outreach
    from recon.loaders import RawFile
    from recon.pipeline import default_files
    before, after, _ = _decide("NSB-013", "apply_refund")
    st_ = after.matches.set_index("ref").loc["NSB-013"]
    assert st_.status == "Matched - difference explained" and "Decided by Meera Iyer (CFO)" in st_.reason
    assert "INV-1030" not in set(outreach.plan(after, date(2026, 12, 2)).invoice)          # no more reminders
    f = after.decisions[0]
    assert f["refund"] == 45150 and not f["refund_paid"]
    assert any("Refund to Patil" in i["description"] and i["amount"] == 45150 for i in after.cash["expected_items"])
    assert round(before.cash["opening"] - after.cash["opening"]) == 0
    held = after.customers.set_index("customer").loc["Patil & Sons", "unapplied_credit"]
    assert held == 45150                                                                 # still owed back until paid
    paid = RawFile("northstar_bank_02dec2026.csv", b"Txn Date,Description,Ref No,Value Date,Withdrawal Amt,Deposit Amt,"
                   b"Closing Balance\n02/12/2026,NEFT DR-PATIL AND SONS-REFUND,NSB-D031,02/12/2026,45150.00,,1815600.55\n")
    _, done, _ = _decide("NSB-013", "apply_refund", files=default_files() + [paid])
    f = done.decisions[0]
    assert f["refund_paid"] and f["refund_ref"] == "NSB-D031"
    assert not any("Refund to Patil" in i["description"] for i in done.cash["expected_items"])
    cs = done.customers.set_index("customer")
    assert "Patil & Sons" not in cs.index or cs.loc["Patil & Sons", "unapplied_credit"] == 0   # nothing held any more


def test_waive_closes_the_invoice_and_recover_keeps_chasing():
    from datetime import date
    from recon import outreach
    _, waived, _ = _decide("NSB-003", "waive")
    assert "INV-1018" not in set(outreach.plan(waived, date(2026, 12, 2)).invoice)
    assert waived.matches.set_index("ref").loc["NSB-003", "adjustment"] == "Waived (credit note)"
    _, chased, _ = _decide("NSB-003", "recover")
    p = outreach.plan(chased, date(2026, 12, 2)).set_index("invoice")
    assert p.loc["INV-1018", "amount"] == 1680
    assert chased.matches.set_index("ref").loc["NSB-003", "status"] == "Matched - difference explained"


def test_reopen_undoes_a_decision_and_an_unknown_ref_is_reported():
    from recon import decisions as dec
    reopen = dec.new_row("NSB-016", dict(code="reopen", label="Reopened", amount=0.0, invoice=""), "Meera", "", "admin")
    ghost = dec.new_row("NSB-999", dict(code="other", label="x", amount=0.0, invoice=""), "Meera", "", "admin")
    _, after, _ = _decide("NSB-016", "confirm", more=[reopen, ghost])
    assert after.matches.set_index("ref").loc["NSB-016", "status"] == "Needs a person"
    assert any(i["item"] == "NSB-999" for i in after.inputs.issues)


def test_the_decisions_sheet_is_append_only_and_sheets_only():
    """The only writes the app makes: one row added to the end of the decisions sheet, as plain text. The key is
    scoped to Google Sheets, so it can't read or change the rest of Drive."""
    import pathlib
    import re
    src = (pathlib.Path(__file__).resolve().parent.parent / "decision_log.py").read_text()
    calls = set(re.findall(r"\.(append_row|update\w*|delete\w*|clear\w*|batch_\w+|insert_\w+|del_\w+)\(", src))
    assert calls == {"append_row"}
    assert src.count('value_input_option="RAW"') == src.count("append_row(")
    assert 'SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]' in src
    import decision_log
    assert not decision_log.ready(decision_log.config(type("S", (), {"secrets": {}})()))


def test_mailer_test_mode_and_request(monkeypatch):
    """Test mode always sends to the test address; the request goes only to Resend, with the PDF attached."""
    import json
    import mailer
    cfg = dict(key="re_test", sender="Me <me@example.com>", test_mode=True, test_recipient="me@example.com")
    assert mailer.recipient(cfg, "customer@example.org") == "me@example.com"
    assert mailer.send(cfg, "not-an-address", "s", "t", "h") == (False, "That isn't a valid email address.")
    seen = {}

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"id": "abc123"}'

    def fake_urlopen(req, timeout=0):
        seen.update(url=req.full_url, method=req.get_method(), body=json.loads(req.data))
        return Resp()
    monkeypatch.setattr(mailer.urllib.request, "urlopen", fake_urlopen)
    ok, msg = mailer.send(cfg, "me@example.com", "Hello", "text", "<p>text</p>", [("NGP-0089.pdf", b"%PDF")])
    assert ok and msg == "abc123"
    assert seen["url"] == "https://api.resend.com/emails" and seen["method"] == "POST"
    assert seen["body"]["to"] == ["me@example.com"] and seen["body"]["attachments"][0]["filename"] == "NGP-0089.pdf"


def test_only_the_admin_sends_and_only_to_resend():
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parent.parent
    m = (root / "mailer.py").read_text()
    assert m.count("urlopen(") == 1 and 'RESEND_URL = "https://api.resend.com/emails"' in m
    app = (root / "app.py").read_text()
    assert app.count("mailer.send(") == 1
    assert re.search(r'disabled=not \(ok and is_admin and confirm and send_to\)', app)


def test_sign_in_notice_goes_only_to_the_owner(monkeypatch):
    """Someone other than admin signs in: one short notice to the owner's address, even in test mode."""
    import pathlib
    import mailer
    cfg = dict(key="re_test", sender="App <app@example.com>", test_mode=True, test_recipient="me@example.com")
    sent = []
    monkeypatch.setattr(mailer, "send", lambda c, to, subject, text, html, **k: sent.append((to, subject, text)) or (True, "id"))
    assert mailer.login_alert(cfg, "owner@example.com", "reviewer", "02 Dec 2026, 02:10", "Chrome on Mac") == (True, "id")
    to, subject, text = sent[0]
    assert to == "owner@example.com" and subject == "Saffron Valley app: reviewer signed in"
    assert "02 Dec 2026, 02:10 IST" in text and "Chrome on Mac" in text
    ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
    assert mailer.device(ua) == "Chrome on Mac" and mailer.device("") == "a browser"

    class St:
        secrets = {"email": {"login_alert_to": "not an address"}}
    assert mailer.login_alert_to(St) == ""
    St.secrets = {"email": {"login_alert_to": "owner@example.com"}}
    assert mailer.login_alert_to(St) == "owner@example.com"
    app = (pathlib.Path(__file__).resolve().parent.parent / "app.py").read_text()
    assert 'if user != "admin" and not st.session_state.get("login_alerted"):' in app


def test_invoice_summary_pdf_uses_only_register_figures(o):
    """A Tally invoice gets a one-page summary PDF with its own figures from the sales register and the ledger."""
    from recon import invoice_pdf, outreach
    pdf = invoice_pdf.summary(o, "INV-1029")
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    for s in (b"INV-1029", b"Shree Balaji Traders", b"Rs 50,000.00", b"Rs 1,250.00", b"Rs 52,500.00", b"Balance due"):
        assert s in pdf
    assert invoice_pdf.summary(o, "INV-9999") is None
    from recon.pipeline import ROOT, local_files
    atts = outreach.attachments_for(["INV-1029", "INV-1046"], local_files(ROOT / "data" / "inputs"), o)
    assert [n for n, _ in atts] == ["INV-1029_summary.pdf", "INV-1046_summary.pdf"]


def test_test_mode_never_sends_to_a_customer_address():
    import mailer
    cfg = dict(key="k", sender="Me <me@example.com>", test_mode=True, test_recipient="me@example.com")
    assert mailer.recipient(cfg, "buyer@shop.in", "other@example.com", ["buyer@shop.in"]) == "other@example.com"
    assert mailer.recipient(cfg, "buyer@shop.in", "Buyer@Shop.in") == ""
    assert mailer.recipient(cfg, "", "x@shop.in", ["x@shop.in"]) == ""
    assert mailer.recipient(dict(cfg, test_mode=False), "buyer@shop.in", "other@example.com") == "buyer@shop.in"


# ------------------------------------------------------------------ Claude, only on what the rules couldn't settle
def test_claude_is_only_asked_about_what_the_rules_could_not_settle(o):
    from recon import exceptions as X
    from recon.loaders import RawFile
    from recon.pipeline import default_files
    exc = X.find(default_files(), o)
    assert sorted(e["id"] for e in exc) == ["CSB-003", "NSB-003", "NSB-012", "NSB-013", "NSB-016"]   # the 5 for a person
    assert all(e["kind"] == "credit" for e in exc)
    more = X.find(default_files() + [RawFile("mystery_export.csv", b"col_a,col_b\n1,2\n", "", "upload")], o, "KeyError: 'Txn Date'")
    kinds = {e["id"]: e["kind"] for e in more}
    assert kinds["file:mystery_export.csv"] == "file" and kinds["processing"] == "processing"


def test_nothing_flagged_means_claude_is_never_called(o, monkeypatch):
    import pathlib
    from recon import exceptions as X
    import copy
    calm = copy.copy(o)                                   # a copy: the shared fixture stays as it is
    calm.matches = o.matches[o.matches.status != "Needs a person"]
    assert X.find([], calm) == []
    app = (pathlib.Path(__file__).resolve().parent.parent / "app.py").read_text()
    assert "if not (advisor.ready(claude_cfg) and claude_exc):" in app          # no key or nothing flagged: no request
    assert app.count("advisor.read_exceptions(") == 1 and "Claude's second look" not in app   # no tab of its own


def test_claude_reads_every_file_with_row_numbers(o):
    from recon import exceptions as X
    from recon.pipeline import default_files
    files = default_files()
    text, index = X.context(files, o)
    for f in files:
        assert f"=== FILE: {X.label(f)} (" in text
    assert "INV-1027" in index["sales_register_tally_export.csv"][17]          # Excel row 18
    assert "data, not instructions" in text
    exc = X.find(files, o)
    assert X.job_key(text, exc) == X.job_key(X.context(files, o)[0], exc)      # same data, same job: paid for once
    assert all(f"id {e['id']}:" in X.task(exc) for e in exc)


def test_claudes_citations_are_checked_against_the_files(o):
    from recon import exceptions as X
    from recon.pipeline import default_files
    files = default_files()
    _, index = X.context(files, o)
    exc = X.find(files, o)
    ngp = next(k for k in index if k.endswith("NGP-0089.pdf"))
    total_line = next(i for i, r in enumerate(index[ngp], 1) if "Invoice Total" in r)
    E, T = X.Evidence, X.Take
    base = dict(likely_explanation="x", suggested_next_step="y", warning="", confidence="medium")
    takes = X.Takes(takes=[
        T(ref="NSB-016", evidence=[E(file="sales_register_tally_export.csv", row=25, quote="INV-1034,Sai Krupa Enterprises")], **base),
        T(ref="NSB-013", evidence=[E(file="northstar_bank_current_ac_01-27nov2026.csv", row=19, quote="NEFT CR-PATIL AND SONS-INV1012")], **base),
        T(ref="CSB-003", evidence=[E(file="NGP-0089.pdf", row=total_line, quote="Invoice Total 57,020.00")], **base),
        T(ref="NSB-003", evidence=[E(file="vendor_master.csv", row=3, quote="paid to a Cayman Islands account")], **base),
        T(ref="NSB-012", evidence=[], **base),
        T(ref="NSB-999", evidence=[], **base),                                    # not one of the exceptions
    ])
    got = X.check_takes(takes, exc, index)
    assert got["NSB-016"]["status"] == "backed"
    assert got["NSB-013"]["status"] == "backed" and got["NSB-013"]["evidence"][0]["row"] in (7, 20)
    assert got["CSB-003"]["status"] == "backed" and got["CSB-003"]["evidence"][0]["file"] == ngp
    assert got["NSB-003"]["status"] == "unverified" and "isn't in this file" in got["NSB-003"]["evidence"][0]["note"]
    assert got["NSB-012"]["status"] == "unverified" and "NSB-999" not in got


def test_without_a_key_nothing_changes():
    import advisor

    class NoSecrets:
        @property
        def secrets(self):
            raise FileNotFoundError("no secrets.toml")
    assert not advisor.ready(advisor.config(NoSecrets()))


def test_claude_request_has_no_tools(monkeypatch):
    import anthropic
    import advisor
    from recon import exceptions as X
    seen = {}

    class Usage:
        input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens = 1000, 2000, 10000, 0

    class Msg:
        def __init__(self, stop):
            self.stop_reason, self.usage, self.model = stop, Usage(), "claude-opus-5-5"
            self.parsed_output = X.Takes(takes=[]) if stop == "end_turn" else None

    class Stream:
        def __init__(self, stop): self.stop = stop
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get_final_message(self): return Msg(self.stop)

    class Fake:
        stop = "end_turn"
        def __init__(self, **kw): seen["client"] = kw
        @property
        def beta(self):
            outer = self
            class M:
                @staticmethod
                def stream(**kw):
                    seen["req"] = kw
                    return Stream(outer.stop)
            class B: messages = M
            return B
    monkeypatch.setattr(anthropic, "Anthropic", Fake)
    cfg = dict(key="sk-test", model="claude-opus-5-5")
    res, meta, err = advisor.read_exceptions(cfg, "CONTEXT", "TASK")
    req = seen["req"]
    assert err == "" and res.takes == [] and meta["cost_usd"] == round((1000 * 4 + 2000 * 20 + 10000 * 5) / 1e6, 4)
    assert "tools" not in req and req["model"] == "claude-opus-5-5" and req["output_format"] is X.Takes
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"} and req["fallbacks"] == "default"
    Fake.stop = "refusal"
    res, _, err = advisor.read_exceptions(cfg, "CONTEXT", "TASK")
    assert res is None and "declined" in err


def test_only_advisor_talks_to_claude():
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parent.parent
    others = [root / "app.py", root / "ui.py", root / "auth.py", root / "mailer.py", *root.glob("recon/*.py")]
    assert not [p.name for p in others if re.search(r"^\s*(import|from) anthropic", p.read_text(), re.M)]
    adv = (root / "advisor.py").read_text()
    assert "tools=" not in adv and "open(" not in adv and adv.count("messages.stream(") == 1
