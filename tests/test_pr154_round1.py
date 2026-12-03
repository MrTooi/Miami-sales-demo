"""ChatGPT's round-1 review of PR #154: a regression test for each finding (the second-tab wording and behaviour,
warning 1, is in test_trial_second_tab).

Made-up figures only: every customer, job and amount here is fictional.
"""
import re
import sys
import unittest
from decimal import Decimal as D
from html import escape
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import marginx_insights as mi  # noqa: E402
import marginx_ui as ui  # noqa: E402
import quickbooks_figures as qf  # noqa: E402
import quickbooks_questions as qq  # noqa: E402
import quickbooks_results as qr  # noqa: E402
import test_attention_actions as aa  # noqa: E402
from test_marginx_ui import report_from  # noqa: E402


def done(amount):
    return qf.Figure(D(amount), ())


def held(amount, held_amount="50", row=7):
    return qf.Figure(D(amount), (qf.Hold(row, D(held_amount), f"Row {row} ({held_amount}) isn't resolved yet."),))


def unknown(amount):
    return qf.Figure(D(amount), (qf.Hold(None, None, qf.COVERAGE_NOT_YET, kind=qf.COVERAGE_HOLD),))


def group(sales, costs, profit):
    return {"sales": sales, "job_costs": costs, "profit_after_job_costs": profit}


def figures(company=None, customers=None, jobs=None):
    company = company or {"sales": done("1000"), "job_costs": done("400"), "profit_after_job_costs": done("600"),
                          "overhead": done("0"), "other": done("0"), "after_overhead": done("600")}
    return qf.Figures(scope="", jobs_on=bool(jobs), company=company, customers=customers or {}, jobs=jobs or {},
                      resolutions=(), warnings=(), coverage=qf.CONFIRMED, job_costs=qf.JOB_COSTS_ON_JOBS)


def margin_card(html: str) -> str:
    start = html.index('<div class="mx-metric"><div class="l">Profit margin</div>')
    end = html.find('<div class="mx-metric">', start + 10)
    return html[start:end if end != -1 else len(html)]


def html_of(fn, *args) -> str:
    out = []
    with mock.patch.object(ui, "_html", out.append):
        fn(*args)
    return "".join(out)


class MarginCardStatusTests(unittest.TestCase):
    """Blocker 1: the margin card carries the status of the figures it is made of, on the card itself."""

    def test_an_unfinished_margin_says_so_with_what_is_held_or_unknown(self):
        f = figures({"sales": unknown("5500"), "job_costs": done("0"), "profit_after_job_costs": held("5500", "3600"),
                     "overhead": done("0"), "other": done("0"), "after_overhead": done("0")})
        card = margin_card(qr._metric_cards(f))
        self.assertIn('<span class="mx-chip">Needs a check</span>', card)
        self.assertIn("Profit after job costs: $3,600.00 held", card)
        self.assertIn("Sales: missing amount unknown", card)
        self.assertIn("100% so far", card)
        self.assertNotIn("$0.00 held", card)  # never an amount made up for what's missing

    def test_a_final_margin_says_complete(self):
        card = margin_card(qr._metric_cards(figures()))
        self.assertIn('<span class="mx-chip ok">Complete</span>', card)
        self.assertNotIn("Needs a check", card)

    def test_the_real_page_with_the_made_up_report(self):
        import test_quickbooks_upload as up
        at = up.page({"pnl.xlsx": up.made_up_pnl()})
        cards = next(m.value for m in at.markdown if m.value.startswith('<div class="mx-grid">'))
        card = margin_card(cards)
        self.assertIn('<span class="mx-chip">Needs a check</span>', card)
        self.assertIn("held", card)
        self.assertIn("missing amount unknown", card)

    def test_the_csv_margin_card_keeps_its_may_change_note(self):
        report = report_from((aa.HERE.parent / "sample_data" / "marginx" / "demo_sign_shop_invoices.csv").read_bytes(),
                             (aa.HERE.parent / "sample_data" / "marginx" / "demo_sign_shop_costs.csv").read_bytes())
        card = margin_card(html_of(ui.results, report, mi.summarize(report), mi.attention(report), "Sales"))
        self.assertIn("may change, some jobs need a check", card)


class SameWordsTests(unittest.TestCase):
    """Blocker 2: lines that read alike keep their own identity (buttons, Fix it, Reviewed)."""

    def test_quickbooks_losses_that_read_alike(self):
        loss = group(done("100"), done("200"), done("-100"))
        jobs = {("B · C", "A"): loss, ("C", "A · B"): loss}
        f = figures(customers={"B · C": loss, "C": loss}, jobs=jobs)
        rows = [r for r, _ in qr.attention_rows(f)]
        losses = [r for r in rows if r.level == "loss"]
        self.assertEqual(["A · B · C lost $100.00 after job costs"] * 2, [r.title for r in losses])
        self.assertEqual(2, len({r.id for r in losses}))
        self.assertEqual({qr.line_id("loss", ("B · C", "A")), qr.line_id("loss", ("C", "A · B"))},
                         {r.id for r in losses})

    def test_both_lines_show_and_got_it_acts_on_its_own_line_only(self):
        at = AppTest.from_function(same_words_page, default_timeout=60)
        at.run()
        self.assertFalse(at.exception, at.exception)  # no StreamlitDuplicateElementKey
        got = [b for b in at.button if b.label == "Got it"]
        self.assertEqual(2, len(got))
        first = qr.line_id("loss", ("B · C", "A"))
        next(b for b in got if b.key.endswith(first)).click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual(["Show again"], [b.label for b in at.button if b.key.endswith(first)])
        other = qr.line_id("loss", ("C", "A · B"))
        self.assertEqual(["Got it"], [b.label for b in at.button if b.key.endswith(other)])

    def test_csv_jobs_that_read_alike_each_get_their_own_fix_it(self):
        sales = ("Invoice,Date,Customer,Job,Description,Amount\nI-1,10/21/2026,X (fictional),C,A · B,100.00\n"
                 "I-2,10/22/2026,Y (fictional),B · C,A,100.00\n")
        costs = ("Bill,Date,Vendor,Job,Type,Amount\nB-1,10/21/2026,Paper (fictional),C,Materials,30.00\n"
                 "B-2,10/22/2026,Paper (fictional),B · C,Materials,30.00\n")
        at, _, tmp = aa.page(sales, costs)
        self.addCleanup(tmp.cleanup)
        self.assertFalse(at.exception, at.exception)
        titles = re.findall(r'<div class="t">(A · B · C needs a check)</div>', aa.html(at))
        self.assertEqual(2, len(titles))  # both lines show, with the same words
        fixes = [b.key for b in at.button if b.label == "Fix it"]
        self.assertEqual({ui.row_id("check:C"), ui.row_id("check:B · C")}, {k.rsplit("-", 1)[1] for k in fixes})
        aa.button(at, "Fix it", contains=ui.row_id("check:B · C")).click().run()
        asked = [r for r in at.radio if r.label == "Did this job have labor?"]
        self.assertEqual(["B · C"], [r.key.split("-", 3)[3] for r in asked])  # its own job only
        asked[0].set_value(ui.NO_LABOR_NONE).run()
        next(b for b in at.button if b.label == "Save answer" and b.key.endswith("-B · C")).click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual("Complete", aa.status_of(at, "B · C")[0])
        self.assertEqual("Provisional", aa.status_of(at, "C")[0])


def same_words_page():
    import sys
    from decimal import Decimal as D
    from pathlib import Path
    for folder in (Path.cwd(), Path.cwd() / "tests"):
        sys.path.insert(0, str(folder))
    import marginx_ui as ui
    import quickbooks_figures as qf
    import quickbooks_results as qr

    def done(amount):
        return qf.Figure(D(amount), ())
    loss = {"sales": done("100"), "job_costs": done("200"), "profit_after_job_costs": done("-100")}
    company = {k: done("0") for k in ("sales", "job_costs", "profit_after_job_costs", "overhead", "other",
                                      "after_overhead")}
    f = qf.Figures(scope="", jobs_on=True, company=company, customers={"B · C": loss, "C": loss},
                   jobs={("B · C", "A"): loss, ("C", "A · B"): loss}, resolutions=(), warnings=(),
                   coverage=qf.CONFIRMED, job_costs=qf.JOB_COSTS_ON_JOBS)
    ui.attention_box([r for r, _ in qr.attention_rows(f)], "same", "note")


class DollarTests(unittest.TestCase):
    """Warning 2: a "$" from a file never reads as maths in Markdown."""

    def test_md_safe(self):
        self.assertEqual("J-\\$10\\$ · \\$5", ui.md_safe("J-$10$ · $5"))

    def test_the_take_back_line_escapes_it(self):
        sales = "Invoice,Date,Customer,Job,Amount\nI-1,10/21/2026,X (fictional),J-$10$,100.00\n"
        costs = "Bill,Date,Vendor,Job,Type,Amount\nB-1,10/21/2026,Paper (fictional),J-$10$,Materials,30.00\n"
        at, _, tmp = aa.page(sales, costs)
        self.addCleanup(tmp.cleanup)
        aa.button(at, "Fix it", contains=ui.row_id("check:J-$10$")).click().run()
        next(r for r in at.radio if r.label == "Did this job have labor?").set_value(ui.NO_LABOR_NONE).run()
        next(b for b in at.button if b.label == "Save answer").click().run()
        self.assertFalse(at.exception, at.exception)
        line = next(m.value for m in at.markdown if ui.NO_LABOR_FINAL in m.value and not m.value.startswith("<"))
        self.assertIn("J-\\$10\\$", line)
        self.assertNotRegex(line, r"(?<!\\)\$")
        notes = [c.value for c in at.caption if "had no labor" in c.value]
        self.assertTrue(notes and all(not re.search(r"(?<!\\)\$", n) for n in notes), notes)


class JobCostsLastTests(unittest.TestCase):
    """Warning 3: the job-cost confirmation (J1) is asked last, never early through Fix it."""

    def question(self, kind):
        return qq.Question(key=kind, kind=kind, number=1, total=1, title="t", details=(), small_print="", choices=())

    def test_not_while_another_question_is_open(self):
        hold = qf.Hold(None, None, "You haven't confirmed that every job cost...", kind=qf.JOB_COSTS_HOLD)
        j1, other = self.question(qq.JOB_COSTS), self.question(qq.COVERAGE)
        self.assertIsNone(qr.question_for(hold, (other, j1)))
        self.assertEqual(qr.LAST, qr.fix_for(hold, (other, j1)))
        self.assertIs(j1, qr.question_for(hold, (j1,)))  # once it's the only one left
        self.assertEqual(qr.HERE, qr.fix_for(hold, (j1,)))
        panel = qr.wrong_html(group(done("1"), qf.Figure(D("1"), (hold,)), qf.Figure(D("0"), (hold,))), (other, j1))
        self.assertIn(escape(qr.FIX_LAST), panel)
        self.assertNotIn(qr.FIX_HERE, panel)

    def test_the_page_offers_no_fix_it_for_it_early(self):
        import test_quickbooks_upload as up
        at = up.page({"pnl.xlsx": up.made_up_pnl()})
        line = next(t for t in aa.fx.messages(at) if t.startswith("You haven't confirmed that every job cost"))
        key = qr.line_id("report", "Profit and Loss Detail", qf.JOB_COSTS_HOLD, line)
        self.assertEqual([], [b for b in at.button if b.label == "Fix it" and b.key.endswith(key)])


class BreakdownNoteTests(unittest.TestCase):
    """Warning 4: the no-labor note beside the job inside its customer's breakdown too."""

    def test_the_note_is_beside_the_job_in_the_customer(self):
        invoices, costs = aa.read(aa.SALES, aa.COSTS)
        import job_profit as jp
        report = jp.job_profit(invoices, costs, no_labor=frozenset({"J-1"}))
        customer = next(c for c in report.customers if c.customer == "X (fictional)")
        block = ui._customer_breakdown(report, customer)
        self.assertIn(f'Job · J-1<span class="mx-ans">{ui.NO_LABOR_FINAL}</span></div>', block)
        other = next(c for c in report.customers if c.customer == "Y (fictional)")
        self.assertNotIn("mx-ans", ui._customer_breakdown(report, other))


class DashMarginTests(unittest.TestCase):
    """Warning 5: a "—" margin is never coloured, not even on a losing row."""

    def test_csv(self):
        report = report_from(b"Invoice,Date,Customer,Job,Amount\nI-1,10/21/2026,A,J-1,100.00\n"
                             b"I-2,10/22/2026,A,J-1,-100.00\n",
                             b"Bill,Date,Vendor,Job,Type,Amount\nB-1,10/21/2026,Crew,J-1,Labor,20.00\n"
                             b"B-2,10/21/2026,Paper,J-1,Materials,30.00\n")
        html = html_of(ui._customers, report)
        self.assertIn('<div class="mx-row loss">', html)  # the row is a loss...
        self.assertIn('<div class="mg none">—</div>', html)  # ...but its "—" margin isn't red
        self.assertIn(".mx-row .mg.none{color:var(--mx-muted)!important}", ui._CSS)

    def test_quickbooks(self):
        customers = {"A (fictional)": group(done("0"), done("50"), done("-50"))}
        html = qr._customers(figures(customers=customers), ())
        self.assertIn('<div class="mg none">—</div>', html)


if __name__ == "__main__":
    unittest.main()
