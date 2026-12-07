""""What needs your attention" with buttons (Alex, "ya do that", 2026-11-30).

- Fix it on the CSV path: "Did this job have labor?". Only "No labor on this job" clears anything, and only that job's
  "No labor recorded." reason; the job then goes through the normal code (job_profit) and its figure, customer and
  every total follow. Amounts never change. The answer is keyed to the exact files: a changed file asks again.
- Fix it on the QuickBooks path: the open question that can clear a line, asked inside that line, with the questions
  flow's own widgets and saving; once the answer clears the hold, the line is gone.
- Got it: business news moves to "Reviewed (N)"; no figure changes; "Show again" brings it back.

Made-up files only: every customer, job and amount here is fictional.
"""
import re
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import job_profit as jp  # noqa: E402
import marginx_insights as mi  # noqa: E402
import marginx_ui as ui  # noqa: E402
import quickbooks_figures as qf  # noqa: E402
import quickbooks_fixtures as fx  # noqa: E402
import quickbooks_results as qr  # noqa: E402
from test_marginx_ui import report_from  # noqa: E402

PAGE = HERE.parent / "pages" / "1_MargenX_Import.py"
SALES = ("Invoice,Date,Customer,Job,Amount\nI-1,10/21/2026,X (fictional),J-1,100.00\n"
         "I-2,10/22/2026,Y (fictional),J-2,100.00\nI-3,10/23/2026,Y (fictional),J-3,100.00\n")
# J-1: materials only (just "No labor recorded."). J-2: nothing but a $0.00 labor line and materials. J-3: labor and
# materials (Complete).
COSTS = ("Bill,Date,Vendor,Job,Type,Amount\nB-1,10/21/2026,Paper (fictional),J-1,Materials,30.00\n"
         "B-2,10/22/2026,Crew (fictional),J-2,Labor,0.00\nB-3,10/22/2026,Paper (fictional),J-2,Materials,30.00\n"
         "B-4,10/23/2026,Crew (fictional),J-3,Labor,20.00\nB-5,10/23/2026,Paper (fictional),J-3,Materials,30.00\n")


def read(invoices: str, costs: str):
    """The two intake results, as the page reads them (job_profit's input)."""
    import job_intake as ji
    out = []
    for data, kind in ((invoices, "invoices"), (costs, "costs")):
        headers, rows = ji.read_csv(data.encode())
        out.append(ji.intake(headers, rows, ji.suggest_mapping(headers, kind), kind, "MM/DD/YYYY"))
    return out


def jobs(report) -> dict:
    return {j.job_id: j for j in report.jobs}


class NoLaborAnswerTests(unittest.TestCase):
    """job_profit with the owner's "no labor on this job" answer (no_labor): the status logic itself."""

    def test_the_answer_clears_that_reason_only_for_that_job(self):
        sales = ("Invoice,Date,Customer,Job,Amount\nI-1,10/01/2026,X (fictional),J-1,100.00\n"
                 "I-2,10/02/2026,Y (fictional),J-5,100.00\n")
        costs_text = ("Bill,Date,Vendor,Job,Type,Amount\nB-1,10/01/2026,Paper (fictional),J-1,Materials,30.00\n"
                      "B-2,10/02/2026,Paper (fictional),J-5,Materials,30.00\n")
        invoices, costs = read(sales, costs_text)
        before = jobs(jp.job_profit(invoices, costs))
        self.assertEqual([jp.NO_LABOR], before["J-1"].reasons)
        self.assertEqual([jp.NO_LABOR], before["J-5"].reasons)
        after = jobs(jp.job_profit(invoices, costs, no_labor=frozenset({"J-1"})))
        self.assertEqual(("complete", [], True), (after["J-1"].status, after["J-1"].reasons, after["J-1"].no_labor_by_owner))
        # The other job, with the same reason, is untouched.
        self.assertEqual(("provisional", [jp.NO_LABOR], False),
                         (after["J-5"].status, after["J-5"].reasons, after["J-5"].no_labor_by_owner))
        # Amounts never change.
        for job in ("J-1", "J-5"):
            self.assertEqual((before[job].sales, before[job].costs, before[job].contribution),
                             (after[job].sales, after[job].costs, after[job].contribution))

    def test_no_other_reason_is_ever_cleared(self):
        # No labor and no materials: the materials reason stays, so the job stays provisional.
        report = report_from(b"Invoice,Date,Customer,Job,Amount\nI-1,10/01/2026,A,J-1,100.00\n",
                             b"Bill,Date,Vendor,Job,Type,Amount\nB-1,10/01/2026,X,J-1,Other,10.00\n")
        self.assertIn(jp.NO_LABOR, report.jobs[0].reasons)
        invoices, costs = read("Invoice,Date,Customer,Job,Amount\nI-1,10/01/2026,A,J-1,100.00\n",
                               "Bill,Date,Vendor,Job,Type,Amount\nB-1,10/01/2026,X,J-1,Other,10.00\n")
        job = jp.job_profit(invoices, costs, no_labor=frozenset({"J-1"})).jobs[0]
        self.assertEqual(("provisional", ["No materials or outsourced work recorded."], True),
                         (job.status, job.reasons, job.no_labor_by_owner))
        # A $0.00 labor line is never cleared by the answer.
        invoices, costs = read(SALES, COSTS)
        j2 = jobs(jp.job_profit(invoices, costs, no_labor=frozenset({"J-2"})))["J-2"]
        self.assertEqual(("provisional", ["Labor recorded only as $0.00."], False),
                         (j2.status, j2.reasons, j2.no_labor_by_owner))
        # A cost with no job number still holds every job back.
        invoices, costs = read(SALES, COSTS + "B-9,10/03/2026,Paper (fictional),,Materials,5.00\n")
        j1 = jobs(jp.job_profit(invoices, costs, no_labor=frozenset({"J-1"})))["J-1"]
        self.assertEqual("provisional", j1.status)
        self.assertNotIn(jp.NO_LABOR, j1.reasons)
        self.assertTrue(any("no job number" in r for r in j1.reasons), j1.reasons)
        # Rows that couldn't be read still hold the job back.
        invoices, costs = read(SALES, COSTS + "B-8,10/03/2026,Paper (fictional),J-1,Materials,abc\n")
        j1 = jobs(jp.job_profit(invoices, costs, no_labor=frozenset({"J-1"})))["J-1"]
        self.assertEqual("provisional", j1.status)
        self.assertTrue(any("couldn't be imported" in r for r in j1.reasons), j1.reasons)

    def test_a_job_with_labor_is_not_marked_by_the_answer(self):
        invoices, costs = read(SALES, COSTS)
        j3 = jobs(jp.job_profit(invoices, costs, no_labor=frozenset({"J-3"})))["J-3"]
        self.assertEqual(("complete", False), (j3.status, j3.no_labor_by_owner))

    def test_look_alike_job_numbers_stay_provisional(self):
        invoices, costs = read("Invoice,Date,Customer,Job,Amount\nI-1,10/01/2026,A (fictional),J-1,100.00\n"
                               "I-2,10/01/2026,A (fictional),j 1,50.00\n",
                               "Bill,Date,Vendor,Job,Type,Amount\nB-1,10/01/2026,P,J-1,Materials,30.00\n"
                               "B-2,10/01/2026,C,j 1,Labor,10.00\nB-3,10/01/2026,P,j 1,Materials,10.00\n")
        j1 = jobs(jp.job_profit(invoices, costs, no_labor=frozenset({"J-1"})))["J-1"]
        self.assertEqual("provisional", j1.status)
        self.assertTrue(any("look alike" in r for r in j1.reasons), j1.reasons)

    def test_the_customer_and_every_total_follow_through_the_normal_code(self):
        invoices, costs = read(SALES, COSTS)
        before = jp.job_profit(invoices, costs)
        after = jp.job_profit(invoices, costs, no_labor=frozenset({"J-1"}))
        x_before = next(c for c in before.customers if c.customer == "X (fictional)")
        x_after = next(c for c in after.customers if c.customer == "X (fictional)")
        self.assertEqual(("provisional", "complete"), (x_before.status, x_after.status))
        self.assertEqual(x_before.contribution, x_after.contribution)
        s_before, s_after = mi.summarize(before), mi.summarize(after)
        self.assertEqual((s_before.sales, s_before.left_after_job_costs), (s_after.sales, s_after.left_after_job_costs))
        self.assertEqual((1, 2), (s_before.complete_jobs, s_after.complete_jobs))
        self.assertTrue(any("You said 1 job(s) had no labor: J-1." in n for n in after.notes), after.notes)
        self.assertFalse(any("had no labor" in n for n in before.notes))

    def test_the_note_beside_the_job(self):
        invoices, costs = read(SALES, COSTS)
        report = jp.job_profit(invoices, costs, no_labor=frozenset({"J-1"}))
        html = []
        from unittest import mock
        with mock.patch.object(ui, "_html", html.append):
            ui.results(report, mi.summarize(report), mi.attention(report), "Sales dated Oct 1, 2026")
        html = "".join(html)
        j1 = html[html.index("· J-1</small>"):]
        j1 = j1[:j1.index("</summary>")]
        self.assertIn(f'<span class="mx-ans">{ui.NO_LABOR_FINAL}</span>', j1)  # beside the job, in its own row
        self.assertIn('<span class="mx-tag complete">Complete</span>', j1)
        # Beside that job only: in its row and in its customer's breakdown (the PR #154 review, warning 4).
        self.assertEqual(2, html.count(f'<span class="mx-ans">{ui.NO_LABOR_FINAL}</span>'))
        x_block = html[html.index('<div class="n">X (fictional)<'):]
        x_block = x_block[:x_block.index("</details>")]
        self.assertIn(f'Job · J-1<span class="mx-ans">{ui.NO_LABOR_FINAL}</span>', x_block)
        # Still held back for another reason: it says only that the answer was given, never "Final".
        invoices, costs = read(SALES, COSTS + "B-9,10/03/2026,Paper (fictional),,Materials,5.00\n")
        report = jp.job_profit(invoices, costs, no_labor=frozenset({"J-1"}))
        self.assertEqual(ui.NO_LABOR_SAID, ui.owner_answer_note(jobs(report)["J-1"]))


def page(sales=SALES, costs=COSTS, sample_set="test"):
    """The real upload page on two made-up files a test can rewrite between runs."""
    tmp = tempfile.TemporaryDirectory()
    paths = Path(tmp.name, "fictional_invoices.csv"), Path(tmp.name, "fictional_costs.csv")
    paths[0].write_text(sales, encoding="utf-8")
    paths[1].write_text(costs, encoding="utf-8")
    source = PAGE.read_text(encoding="utf-8")
    if sample_set == "test":  # the made-up pair above, in place of the messy test files
        source = source.replace('SAMPLES = Path(_REPO_ROOT) / "sample_data" / "marginx"',
                                f"SAMPLES = Path({tmp.name!r})").replace(
            'DEFAULT_SAMPLE_SET = "demo"', 'DEFAULT_SAMPLE_SET = "test"')
    at = (AppTest.from_string(source, default_timeout=60) if sample_set == "test"
          else AppTest.from_file(str(PAGE), default_timeout=60))
    at.run()
    assert not at.exception, at.exception
    return at, paths, tmp


def status_of(at, job):
    table = next(d.value for d in at.dataframe if "Direct contribution" in d.value.columns and "Job" in d.value.columns)
    row = table.set_index("Job").loc[job]
    return row["Status"], row["Direct contribution"]


def html(at) -> str:
    return " ".join(m.value for m in at.markdown)


def cards(at) -> str:
    return next(m.value for m in at.markdown if m.value.startswith('<div class="mx-grid">'))


def button(at, label, *, contains=""):
    return next(b for b in at.button if b.label == label and contains in (b.key or ""))


class CsvFixItTests(unittest.TestCase):
    def setUp(self):
        self.at, self.paths, self.tmp = page()
        self.addCleanup(self.tmp.cleanup)

    def fix(self, job_key, choice, fresh=True):
        """Fix it on the line about this job (its key, "check:J-1": what the line is about, not its words)."""
        at = self.at
        button(at, "Fix it", contains=ui.row_id(job_key)).click().run()
        self.assertFalse(at.exception, at.exception)
        question = next(r for r in at.radio if r.label == "Did this job have labor?")
        self.assertEqual([ui.NO_LABOR_CHOICES[k] for k in (ui.NO_LABOR_NONE, ui.NO_LABOR_MISSING, ui.NO_LABOR_NOT_SURE)],
                         list(question.options))
        if fresh:
            self.assertIsNone(question.value)  # nothing chosen for the owner
        question.set_value(choice).run()
        button(at, "Save answer", contains="nolabor-save").click().run()
        self.assertFalse(at.exception, at.exception)

    def test_no_labor_makes_only_that_job_complete_and_says_why(self):
        at = self.at
        self.assertEqual("Provisional", status_of(at, "J-1")[0])
        before = cards(at)
        self.assertIn("From all 3 jobs · some still need a check", before)
        self.fix("check:J-1", ui.NO_LABOR_NONE)
        self.assertEqual(("Complete", "$70.00"), status_of(at, "J-1"))
        self.assertEqual("Provisional", status_of(at, "J-2")[0])  # its $0.00 labor line isn't cleared
        page_html = html(at)
        self.assertIn(f'<span class="mx-ans">{ui.NO_LABOR_FINAL}</span>', page_html)  # beside the job
        self.assertEqual(2, page_html.count('<span class="mx-ans">'))  # beside J-1 only: its row and its customer
        # In the details too, with a way to take it back.
        self.assertIn(f"Job J-1: {ui.NO_LABOR_FINAL}.", [m.value for m in at.markdown])
        self.assertTrue(any("You said 1 job(s) had no labor: J-1." in c.value for c in at.caption))
        # Every total follows: same amounts, one more Complete job.
        after = cards(at)
        self.assertIn('<div class="l">Sales</div><div class="v ">$300</div>', after)
        self.assertIn('<div class="l">Left after job costs</div><div class="v green">$190</div>', after)
        self.assertIn('<div class="l">Left after job costs</div><div class="v green">$190</div>', before)
        self.assertIn("0 of 2</div>", after)  # Jobs losing money: of the Complete ones
        self.assertIn("0 of 1</div>", before)
        # The attention line about J-1 is gone.
        self.assertNotIn("Job J-1 needs a check", page_html)

    def test_the_other_answers_keep_the_hold(self):
        for n, choice in enumerate((ui.NO_LABOR_MISSING, ui.NO_LABOR_NOT_SURE)):
            self.fix("check:J-1", choice, fresh=n == 0)  # the second time, the first answer shows
            self.assertEqual("Provisional", status_of(self.at, "J-1")[0], choice)
            self.assertNotIn(ui.NO_LABOR_FINAL, html(self.at))

    def test_a_changed_file_asks_again(self):
        self.fix("check:J-1", ui.NO_LABOR_NONE)
        self.assertEqual("Complete", status_of(self.at, "J-1")[0])
        self.paths[1].write_text(COSTS + "B-7,10/23/2026,Paper (fictional),J-3,Materials,1.00\n", encoding="utf-8")
        self.at.run()
        self.assertFalse(self.at.exception, self.at.exception)
        self.assertEqual("Provisional", status_of(self.at, "J-1")[0])
        self.assertNotIn(ui.NO_LABOR_FINAL, html(self.at))

    def test_taking_the_answer_back(self):
        self.fix("check:J-1", ui.NO_LABOR_NONE)
        button(self.at, "Take back").click().run()
        self.assertEqual("Provisional", status_of(self.at, "J-1")[0])


class MoreJobsFixItTests(unittest.TestCase):
    """The list names at most three jobs that need a check; every other job with "No labor recorded." is answered
    from the "N more jobs need a check" line."""
    SALES = "Invoice,Date,Customer,Job,Amount\n" + "".join(
        f"I-{n},10/2{n}/2026,C{n} (fictional),J-{n},100.00\n" for n in range(1, 6))
    COSTS = "Bill,Date,Vendor,Job,Type,Amount\n" + "".join(
        f"B-{n},10/2{n}/2026,Paper (fictional),J-{n},Materials,30.00\n" for n in range(1, 6))

    def setUp(self):
        self.at, self.paths, self.tmp = page(self.SALES, self.COSTS)
        self.addCleanup(self.tmp.cleanup)

    def test_every_job_without_labor_can_be_answered_on_the_page(self):
        at = self.at
        self.assertFalse(at.exception, at.exception)
        own = [f"check:J-{n}" for n in (1, 2, 3)]
        fixable = {b.key.rsplit("-", 1)[1] for b in at.button if b.label == "Fix it"}
        self.assertEqual({ui.row_id(k) for k in own} | {ui.row_id("more-check")}, fixable)
        self.assertIn("2 more jobs need a check", html(at))
        button(at, "Fix it", contains=ui.row_id("more-check")).click().run()
        self.assertFalse(at.exception, at.exception)
        asked = [r for r in at.radio if r.label == "Did this job have labor?"]
        self.assertEqual(["J-4", "J-5"], [r.key.split("-", 3)[3] for r in asked])  # the 4th and the 5th job
        next(r for r in asked if r.key.endswith("-J-5")).set_value(ui.NO_LABOR_NONE).run()
        next(b for b in at.button if b.label == "Save answer" and b.key.endswith("-J-5")).click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual(("Complete", "$70.00"), status_of(at, "J-5"))
        for n in (1, 2, 3, 4):
            self.assertEqual("Provisional", status_of(at, f"J-{n}")[0])
        self.assertIn(f'<span class="mx-ans">{ui.NO_LABOR_FINAL}</span>', html(at))
        # The panel stays open for the one left, under the line's new count.
        asked = [r.key.split("-", 3)[3] for r in at.radio if r.label == "Did this job have labor?"]
        self.assertEqual(["J-4"], asked)
        self.assertTrue(any(b.label == "Close" and ui.row_id("more-check") in b.key for b in at.button))
        self.assertIn("1 more job needs a check", html(at))
        self.assertNotIn("1 more jobs need a check", html(at))  # the singular, said right

    def test_the_other_answers_keep_the_4th_job_on_needs_a_check(self):
        at = self.at
        button(at, "Fix it", contains=ui.row_id("more-check")).click().run()
        for choice in (ui.NO_LABOR_MISSING, ui.NO_LABOR_NOT_SURE):
            next(r for r in at.radio if r.key.endswith("-J-4")).set_value(choice).run()
            next(b for b in at.button if b.label == "Save answer" and b.key.endswith("-J-4")).click().run()
            self.assertFalse(at.exception, at.exception)
            self.assertEqual("Provisional", status_of(at, "J-4")[0], choice)


class GotItTests(unittest.TestCase):
    def test_got_it_moves_news_to_reviewed_and_changes_no_figure(self):
        at, _, tmp = page(sample_set="demo")
        self.addCleanup(tmp.cleanup)
        title = "Rush banner (next-day) · J-105 lost $140"
        before_cards = cards(at)
        before_tables = [d.value.to_csv() for d in at.dataframe]
        attention = next(e for e in at.expander if e.label.startswith("What needs your attention"))
        count = int(re.search(r"\((\d+)\)", attention.label).group(1))
        button(at, "Got it", contains=ui.row_id("loss:J-105")).click().run()
        self.assertFalse(at.exception, at.exception)
        attention = next(e for e in at.expander if e.label.startswith("What needs your attention"))
        self.assertEqual(f"What needs your attention ({count - 1})", attention.label)
        reviewed = next(e for e in at.expander if e.label == "Reviewed (1)")
        self.assertTrue(any(title in m.value for m in reviewed.markdown))
        self.assertEqual(before_cards, cards(at))  # "Jobs losing money" and every card unchanged
        self.assertEqual(before_tables, [d.value.to_csv() for d in at.dataframe])
        button(at, "Show again").click().run()
        attention = next(e for e in at.expander if e.label.startswith("What needs your attention"))
        self.assertEqual(f"What needs your attention ({count})", attention.label)
        self.assertEqual([], [e for e in at.expander if e.label.startswith("Reviewed")])

    def test_missing_information_never_gets_got_it(self):
        at, _, tmp = page(sample_set="demo")
        self.addCleanup(tmp.cleanup)
        got = {b.key.rsplit("-", 1)[1] for b in at.button if b.label == "Got it"}
        self.assertNotIn(ui.row_id("check:J-108"), got)
        self.assertIn(ui.row_id("check:J-108"),
                      {b.key.rsplit("-", 1)[1] for b in at.button if b.label == "Fix it"})


class QuickBooksFixItTests(unittest.TestCase):
    def test_fix_it_asks_the_question_inside_the_line_and_the_line_goes_once_answered(self):
        import test_quickbooks_upload as up
        at = up.page({"pnl.xlsx": up.made_up_pnl()})
        line = "$500.00 held · Row 20 is a cost, but whether it's a job cost or overhead isn't known yet."
        self.assertIn(line, fx.messages(at))
        top = [r.key for r in at.radio if r.label == "Your answer"]
        self.assertEqual(1, len(top))  # the first question, at the top
        button(at, "Fix it", contains=qr.line_id("held", "Profit and Loss Detail", 20)).click().run()
        self.assertFalse(at.exception, at.exception)
        asked = [r for r in at.radio if r.label == "Your answer" and "account" in r.key]
        self.assertEqual(1, len(asked))  # once, inside the line: never twice on the page
        self.assertEqual(1, len([r for r in at.radio if r.key == top[0]]))  # the top question is still there
        radio = asked[0]
        radio.set_value(next(o for o in radio.options if o.startswith("Overhead"))).run()
        next(b for b in at.button if b.label == "Save answer" and "account" in b.key).click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertNotIn(line, fx.messages(at))  # the hold is cleared: the line is gone
        self.assertIn("$1,000.00 held · Row 16 is a cost, but whether it's a job cost or overhead isn't known yet.",
                      fx.messages(at))  # the other lines stay
        self.assertEqual([], [r for r in at.radio if "account" in r.key and "Office" in r.key])


    def test_the_question_at_the_top_moves_into_the_line_and_is_never_shown_twice(self):
        import test_quickbooks_upload as up
        at = up.page({"pnl.xlsx": up.made_up_pnl()})
        line = ("Customer X (fictional): no job costs are counted for this customer in this report yet, or they add up "
                "to $0 or less (credits included), so its profit may be misstated.")
        jobs_key = next(r.key for r in at.radio if r.label == "Your answer")
        self.assertIn("-jobs-", jobs_key)  # the sub-customers question is the one at the top
        line_key = qr.line_id("report", "Profit and Loss Detail", qf.NO_JOB_COSTS_HOLD, line)
        button(at, "Fix it", contains=line_key).click().run()
        self.assertFalse(at.exception, at.exception)
        keys = [r.key for r in at.radio if r.label == "Your answer"]
        self.assertEqual(1, keys.count(jobs_key))  # once: inside the line now
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(any("-jobs-" not in k for k in keys), keys)  # the top moved on to the next question
        # Closing it puts it back at the top.
        button(at, "Close", contains=line_key).click().run()
        self.assertEqual(jobs_key, next(r.key for r in at.radio if r.label == "Your answer"))


    def test_two_lines_waiting_on_one_question_open_it_under_the_line_clicked(self):
        import test_quickbooks_upload as up
        at = up.page({"pnl.xlsx": up.made_up_pnl()})
        first = "$1,000.00 held · Row 16 is a cost, but whether it's a job cost or overhead isn't known yet."
        second = "$2,100.00 held · Row 17 is a cost, but whether it's a job cost or overhead isn't known yet."
        first, second = (qr.line_id("held", "Profit and Loss Detail", row) for row in (16, 17))
        button(at, "Fix it", contains=second).click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual([second], [b.key.rsplit("-", 1)[1] for b in at.button if b.label == "Close"])
        self.assertIn(first, [b.key.rsplit("-", 1)[1] for b in at.button if b.label == "Fix it"])
        self.assertEqual(1, len([r for r in at.radio if r.label == "Your answer" and "account" in r.key]))



def orphan_page():
    """The questions and the results for the made-up full export; with session_state["no lines"], no attention line
    points to any question (as when another answer cleared the line a question was opened from)."""
    import sys
    from pathlib import Path
    import streamlit as st
    for folder in (Path.cwd(), Path.cwd() / "tests"):
        sys.path.insert(0, str(folder))
    import quickbooks_results as qresults
    import quickbooks_screens as qscreens
    import test_quickbooks_coverage as t
    report = t.full_export()
    real = qresults.attention_rows
    if st.session_state.get("no lines"):
        qresults.attention_rows = lambda *a, **k: [(row, None) for row, _ in real(*a, **k)]
    try:
        answers = qscreens.question_screen(report, key="orphan")
        qresults.results_screen(report, answers, questions_key="orphan")
    finally:
        qresults.attention_rows = real


class FixItReviewTests(unittest.TestCase):
    """The PR #154 review, findings 1 and 3."""

    def start(self):
        at = AppTest.from_function(orphan_page, default_timeout=60)
        at.run()
        self.assertFalse(at.exception, at.exception)
        return at

    def test_a_question_whose_line_is_gone_comes_back_to_the_top(self):
        at = self.start()
        next(b for b in at.button if b.label == "Fix it").click().run()
        self.assertEqual(1, len([b for b in at.button if b.label == "Close"]))
        keys = [r.key for r in at.radio if r.label == "Your answer"]
        self.assertEqual(2, len(keys))  # the next question at the top, and the fixed one inside its line
        fixed = keys[-1]
        at.session_state["no lines"] = True  # the line it was opened from is gone; the question is still open
        at.run()
        self.assertFalse(at.exception, at.exception)
        keys = [r.key for r in at.radio if r.label == "Your answer"]
        self.assertEqual([fixed], [k for k in keys if k == fixed])  # shown, once
        self.assertEqual([], [b for b in at.button if b.label == "Close"])  # at the top, not in a line
        self.assertEqual(fixed, keys[0])

    def test_closing_a_skipped_question_leaves_it_skipped(self):
        import quickbooks_screens as qscreens
        import test_quickbooks_coverage as tc
        report = tc.full_export()
        import quickbooks_questions as qq
        question = qq.open_questions(report).questions[0]
        qid = qscreens.question_id(question)
        with mock.patch.object(qscreens.st, "session_state", {}):
            state = qscreens._state(report, "k")
            state.skipped = [qid]
            qscreens.fix(report, "k", question)  # Fix it: asked in its line
            self.assertEqual((qid, []), (state.fixing, state.skipped))
            qscreens.fix(report, "k", None)  # Close, with no answer
            self.assertEqual((None, [qid]), (state.fixing, state.skipped))
            # One that wasn't skipped stays not skipped after Close.
            state.skipped = []
            qscreens.fix(report, "k", question)
            qscreens.fix(report, "k", None)
            self.assertEqual([], state.skipped)
            # Moving from a skipped question to another puts the first back on the skipped list.
            other = qq.open_questions(report).questions[1]
            state.skipped = [qid]
            qscreens.fix(report, "k", question)
            qscreens.fix(report, "k", other)
            self.assertEqual((qscreens.question_id(other), [qid]), (state.fixing, state.skipped))



def j1_page():
    """The made-up full export with its Sales by Customer Detail; session_state["sales saved"] picks which export of
    that report (another export is another pair of reports: the no-filter question opens again)."""
    import sys
    from pathlib import Path
    import streamlit as st
    for folder in (Path.cwd(), Path.cwd() / "tests"):
        sys.path.insert(0, str(folder))
    import quickbooks_crosscheck as qc
    import quickbooks_results as qresults
    import quickbooks_screens as qscreens
    import test_quickbooks_coverage as t
    report = t.full_export()
    check = qc.cross_check(report, t.sales_report(saved_at=st.session_state.get("sales saved", "2026-10-26T19:04:00Z")))
    answers = qscreens.question_screen(report, check, key="j1")
    qresults.results_screen(report, answers, check, questions_key="j1")


class JobCostsStaysLastTests(unittest.TestCase):
    """The round-2 review, warning 1: J1 opened through Fix it goes back to its place at the end as soon as an
    earlier question opens again (here: the Sales by Customer Detail replaced, so the no-filter question reopens)."""

    def test_replacing_the_second_report_puts_j1_back_last(self):
        import test_quickbooks_coverage as tc
        import test_quickbooks_upload as up
        at = AppTest.from_function(j1_page, default_timeout=60)
        at.run()
        self.assertFalse(at.exception, at.exception)
        for _ in range(8):  # every question but J1
            title = at.subheader[0].value if at.subheader else ""
            if title == tc.JOB_COSTS_TITLE:
                break
            radio = next(r for r in at.radio if r.label == "Your answer")
            label = {"Do you use sub-customers for jobs in your books?": "Yes, each sub-customer is a job",
                     up.NO_FILTER: "Yes, both have no filter", tc.COVERAGE_TITLE: "Yes, I checked"}.get(title)
            radio.set_value(label or next(o for o in radio.options if o.startswith("Job costs"))).run()
            next(b for b in at.button if b.label == "Save answer").click().run()
            self.assertFalse(at.exception, at.exception)
        self.assertEqual(tc.JOB_COSTS_TITLE, at.subheader[0].value)  # only J1 is left
        fix = [b for b in at.button if b.label == "Fix it"]
        self.assertTrue(fix)  # now it can be opened from its line
        fix[0].click().run()
        self.assertTrue(any("job-costs" in r.key for r in at.radio if r.label == "Your answer"))
        self.assertTrue(any(b.label == "Close" for b in at.button))
        at.session_state["sales saved"] = "2026-11-17T09:00:00Z"  # the second report replaced
        at.run()
        self.assertFalse(at.exception, at.exception)
        keys = [r.key for r in at.radio if r.label == "Your answer"]
        self.assertTrue(keys and "no-filter" in keys[0], keys)  # the reopened question first, at the top
        self.assertFalse([k for k in keys if "job-costs" in k], keys)  # J1 is nowhere ahead of it
        self.assertEqual([], [b for b in at.button if b.label == "Close"])
        # And it can't be saved before no-filter: no Save answer for it exists on the page.
        self.assertFalse([b for b in at.button if b.label == "Save answer" and "job-costs" in (b.key or "")])


    def test_changing_an_earlier_answer_keeps_a_skipped_j1_skipped(self):
        # The round-3 review: skip J1, open it through Fix it, Change an earlier answer, Keep my answer. J1 is still
        # the same open question and must still be skipped, not shown at the top on its own.
        import test_quickbooks_coverage as tc
        at = AppTest.from_function(orphan_page, default_timeout=60)
        at.run()
        for _ in range(8):  # every question but J1
            title = at.subheader[0].value if at.subheader else ""
            if title == tc.JOB_COSTS_TITLE:
                break
            radio = next(r for r in at.radio if r.label == "Your answer")
            label = {"Do you use sub-customers for jobs in your books?": "Yes, each sub-customer is a job",
                     tc.COVERAGE_TITLE: "Yes, I checked"}.get(title)
            radio.set_value(label or next(o for o in radio.options if o.startswith("Job costs"))).run()
            next(b for b in at.button if b.label == "Save answer").click().run()
        self.assertEqual(tc.JOB_COSTS_TITLE, at.subheader[0].value)
        next(b for b in at.button if b.label == "Skip for now").click().run()  # 1. skip J1
        self.assertTrue(any(i.value.startswith("You skipped 1 question") for i in at.info))
        line = next(t for t in fx.messages(at) if t.startswith("You haven't confirmed that every job cost"))
        key = qr.line_id("report", "Profit and Loss Detail", qf.JOB_COSTS_HOLD, line)
        fix_button = next(b for b in at.button if b.label == "Fix it" and b.key.endswith(key))
        fix_button.click().run()  # 2. open it through Fix it
        self.assertTrue(any("job-costs" in r.key for r in at.radio if r.label == "Your answer"))
        review = next(e for e in at.expander if e.label.startswith("Your answers"))
        next(b for b in review.button if b.label == "Change").click().run()  # 3. change an earlier answer
        self.assertFalse(at.exception, at.exception)
        next(b for b in at.button if b.label == "Keep my answer").click().run()  # 4. keep it
        self.assertFalse(at.exception, at.exception)
        # J1 is still skipped: not asked at the top, not open in its line.
        self.assertTrue(any(i.value.startswith("You skipped 1 question") for i in at.info),
                        [i.value for i in at.info])
        self.assertFalse([r for r in at.radio if r.label == "Your answer" and "job-costs" in r.key])
        self.assertEqual([], [b for b in at.button if b.label == "Close"])


if __name__ == "__main__":
    unittest.main()
