"""The desired profit margin (Alex, phase 2): "Desired profit margin: [30] %" near the top of the results, on both
pages. Its only effect: a margin below it shows in red (each job's, each customer's and the Profit margin card),
compared exactly, never on a "—" margin. Session only. Nothing is filtered, hidden or reordered.

Made-up figures only: every customer, job and amount here is fictional.
"""
import re
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import marginx_insights as mi  # noqa: E402
import marginx_ui as ui  # noqa: E402
import quickbooks_figures as qf  # noqa: E402
import quickbooks_results as qr  # noqa: E402
from test_marginx_ui import report_from  # noqa: E402

PAGE = HERE.parent / "pages" / "1_MargenX_Import.py"

# J-1 keeps 29.6% ($296 of $1,000: shown as 30%), J-2 exactly 30%, J-3 31%: all complete (labor and materials).
INVOICES = (b"Invoice,Date,Customer,Job,Amount\nI-1,10/21/2026,A (fictional),J-1,1000.00\n"
            b"I-2,10/22/2026,B (fictional),J-2,1000.00\nI-3,10/23/2026,C (fictional),J-3,1000.00\n")
COSTS = (b"Bill,Date,Vendor,Job,Type,Amount\n"
         b"B-1,10/21/2026,Crew,J-1,Labor,400.00\nB-2,10/21/2026,Paper,J-1,Materials,304.00\n"
         b"B-3,10/22/2026,Crew,J-2,Labor,400.00\nB-4,10/22/2026,Paper,J-2,Materials,300.00\n"
         b"B-5,10/23/2026,Crew,J-3,Labor,400.00\nB-6,10/23/2026,Paper,J-3,Materials,290.00\n")


def html_of(fn, *args) -> str:
    out = []
    with mock.patch.object(ui, "_html", out.append):
        fn(*args)
    return "".join(out)


class ExactComparisonTests(unittest.TestCase):
    def test_below_equal_and_above_compared_exactly(self):
        self.assertTrue(ui.below_target(D("296"), D("1000"), D("30")))  # 29.6%, shown as 30%: still below
        self.assertEqual(30, mi.percent(D("296"), D("1000")))
        self.assertFalse(ui.below_target(D("300"), D("1000"), D("30")))  # exactly 30%: not below
        self.assertFalse(ui.below_target(D("310"), D("1000"), D("30")))
        self.assertTrue(ui.below_target(D("-5"), D("1000"), D("0")))  # a loss is below a 0% target
        self.assertFalse(ui.below_target(D("0"), D("1000"), D("0")))

    def test_no_margin_is_never_below(self):
        for sales in (D("0"), D("-10")):
            self.assertFalse(ui.below_target(D("-50"), sales, D("30")))
        self.assertFalse(ui.below_target(None, D("100"), D("30")))
        self.assertFalse(ui.below_target(D("10"), D("100"), None))  # the static demo page: no desired margin


class CsvColourTests(unittest.TestCase):
    def setUp(self):
        self.report = report_from(INVOICES, COSTS)
        self.summary = mi.summarize(self.report)

    def test_each_job_margin_below_the_desired_margin_is_red(self):
        html = html_of(ui._jobs, self.report, self.summary, D("30"))
        margins = dict(re.findall(r'· (J-\d)</small>.*?<span class="(p[^"]*)">', html))
        self.assertEqual({"J-1": "p below", "J-2": "p", "J-3": "p"}, margins)
        self.assertIn('<span class="p below">30% margin</span>', html)  # shown as 30%, below a 30% desired margin
        # The profit amounts keep their own rule: green above $0.
        self.assertEqual(3, html.count('<div class="a pos">'))

    def test_each_customer_margin_below_the_desired_margin_is_red(self):
        html = html_of(ui._customers, self.report, D("30"))
        rows = dict(re.findall(r'<div class="n">([^<]*)<span.*?<div class="mg([^"]*)">', html))
        self.assertEqual({"A (fictional)": " neg", "B (fictional)": " pos", "C (fictional)": " pos"}, rows)
        self.assertEqual(3, html.count('<div class="lft pos">'))  # the amounts stay green

    def test_the_margin_card_is_red_below_and_keeps_its_colour_at_or_above(self):
        # All three: $906 of $3,000 = 30.2%.
        self.assertEqual("green", ui._margin_card(self.summary, D("30"))[3])
        self.assertEqual("red", ui._margin_card(self.summary, D("31"))[3])
        self.assertEqual("green", ui._margin_card(self.summary, None)[3])

    def test_a_dash_margin_is_never_coloured(self):
        report = report_from(b"Invoice,Date,Customer,Job,Amount\nI-1,10/21/2026,A,J-1,100.00\n"
                             b"I-2,10/22/2026,A,J-1,-100.00\n",
                             b"Bill,Date,Vendor,Job,Type,Amount\nB-1,10/21/2026,Crew,J-1,Labor,20.00\n"
                             b"B-2,10/21/2026,Paper,J-1,Materials,30.00\n")
        summary = mi.summarize(report)
        self.assertEqual(("—", ""), ui._margin_card(summary, D("30"))[1::2])
        customers = html_of(ui._customers, report, D("30"))
        self.assertIn('<div class="mg none">—</div>', customers)  # "none": no colour rule touches it
        self.assertNotIn("below", html_of(ui._jobs, report, summary, D("30")))

    def test_nothing_is_hidden_or_reordered(self):
        for fn, args in ((ui._jobs, (self.report, self.summary)), (ui._customers, (self.report,))):
            plain = html_of(fn, *args, None)
            coloured = html_of(fn, *args, D("50"))
            strip = lambda h: re.sub(r' (below|neg|pos)', "", h)  # noqa: E731
            self.assertEqual(strip(plain), strip(coloured))


def done(amount):
    return qf.Figure(D(amount), ())


def held(amount):
    return qf.Figure(D(amount), (qf.Hold(7, D("5"), "Row 7 (5.00) isn't resolved yet."),))


def group(sales, costs, profit):
    return {"sales": sales, "job_costs": costs, "profit_after_job_costs": profit}


def figures(customers=None, jobs=None, company=None):
    company = company or {"sales": done("1000"), "job_costs": done("704"), "profit_after_job_costs": done("296"),
                          "overhead": done("0"), "other": done("0"), "after_overhead": done("296")}
    return qf.Figures(scope="Made-up scope.", jobs_on=bool(jobs), company=company, customers=customers or {},
                      jobs=jobs or {}, resolutions=(), warnings=(), coverage=qf.CONFIRMED,
                      job_costs=qf.JOB_COSTS_ON_JOBS)


class QuickBooksColourTests(unittest.TestCase):
    def margin_class(self, html):
        return re.search(r'<div class="l">Profit margin</div><div class="v ([^"]*)">', html).group(1)

    def test_the_card(self):
        self.assertEqual("neg", self.margin_class(qr._metric_cards(figures(), D("30"))))  # 29.6% < 30%
        self.assertEqual("pos", self.margin_class(qr._metric_cards(figures(), D("29"))))
        self.assertEqual("pos", self.margin_class(qr._metric_cards(figures(), None)))
        zero = figures(company={**figures().company, "sales": done("0")})
        self.assertEqual("", self.margin_class(qr._metric_cards(zero, D("30"))))  # "—": never coloured

    def test_customers_and_jobs(self):
        customers = {"Low (fictional)": group(done("1000"), done("704"), done("296")),
                     "Even (fictional)": group(done("1000"), done("700"), done("300")),
                     "So far (fictional)": group(done("1000"), held("704"), held("296"))}
        html = qr._customers(figures(customers), (), None, D("30"))
        rows = dict(re.findall(r'<div class="n">([^<]*)<span.*?<div class="mg ([^"]*)">', html))
        self.assertEqual({"Low (fictional)": "neg", "Even (fictional)": "pos", "So far (fictional)": "neg"}, rows)
        self.assertIn('<div class="mg neg">30% so far</div>', html)  # "so far" and its chip stay
        jobs = {("C (fictional)", "Low"): customers["Low (fictional)"],
                ("C (fictional)", "Even"): customers["Even (fictional)"]}
        html = qr._jobs(figures(jobs=jobs), (), None, D("30"))
        self.assertIn('<span class="p below">30% margin</span>', html)
        self.assertIn('<span class="p">30% margin</span>', html)


class PageTests(unittest.TestCase):
    def test_the_input_defaults_to_30_refuses_other_values_and_resets_on_end_session(self):
        at = AppTest.from_file(str(PAGE), default_timeout=60)
        at.run()
        self.assertFalse(at.exception, at.exception)
        box = next(n for n in at.number_input if n.label == ui.TARGET_LABEL)
        self.assertEqual("Desired profit margin (%)", box.label)
        self.assertEqual(30, box.value)
        self.assertIn("Profit margins below your desired profit margin show in red.", [c.value for c in at.caption])
        box.set_value(150).run()  # outside 0-100: refused, the value stays
        self.assertEqual(30, next(n for n in at.number_input if n.label == ui.TARGET_LABEL).value)
        next(n for n in at.number_input if n.label == ui.TARGET_LABEL).set_value(60).run()
        self.assertEqual(60, next(n for n in at.number_input if n.label == ui.TARGET_LABEL).value)
        cards = next(m.value for m in at.markdown if m.value.startswith('<div class="mx-grid">'))
        self.assertRegex(cards, r'Profit margin</div><div class="v red">')  # the demo shop's 33% < 60%
        next(b for b in at.button if b.label == "End session and clear everything").click().run()
        self.assertEqual(30, next(n for n in at.number_input if n.label == ui.TARGET_LABEL).value)

    def test_the_quickbooks_results_have_it_too(self):
        import test_quickbooks_upload as up
        at = up.page({"pnl.xlsx": up.made_up_pnl()})
        self.assertEqual(30, next(n for n in at.number_input if n.label == ui.TARGET_LABEL).value)


if __name__ == "__main__":
    unittest.main()
