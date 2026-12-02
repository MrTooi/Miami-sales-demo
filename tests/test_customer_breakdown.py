"""Opening a customer shows every number behind it (Alex, 2026-11-30), inside the customer's own fold, closed until
opened.

- CSV path: each job with Sold for, every cost category it has and Left after job costs, then the customer's total,
  each category added up across the jobs in that total (exact Decimal), with "so far" / Needs a check kept.
- QuickBooks path: Sales, Job costs and Profit after job costs with their status, then "The lines behind these
  numbers" as its own closed fold: each line for that customer (or job), held lines marked, the first 10 then
  "See all (N)". Nothing new is added up.

Made-up figures only: every customer, job and amount here is fictional.
"""
import re
import sys
import unittest
from decimal import Decimal as D
from html import escape
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import job_profit as jp  # noqa: E402
import marginx_insights as mi  # noqa: E402
import marginx_ui as ui  # noqa: E402
import quickbooks_figures as qf  # noqa: E402
import quickbooks_results as qr  # noqa: E402
from test_marginx_ui import report_from  # noqa: E402

INVOICES = (b"Invoice,Date,Customer,Job,Description,Amount\n"
            b"I-1,10/21/2026,Bayside (fictional),J-1,Banner,1000.00\n"
            b"I-2,10/22/2026,Bayside (fictional),J-2,Signs,500.00\n"
            b"I-3,10/23/2026,Coral (fictional),J-3,Wrap,800.00\n")
COSTS = (b"Bill,Date,Vendor,Job,Type,Amount\n"
         b"B-1,10/21/2026,Paper (fictional),J-1,Materials,200.00\n"
         b"B-2,10/21/2026,Crew (fictional),J-1,Labor,150.00\n"
         b"B-3,10/21/2026,Print Co (fictional),J-1,Subcontractor,100.00\n"
         b"B-4,10/21/2026,Bank (fictional),J-1,Bank fees,5.00\n"
         b"B-5,10/21/2026,Rentals (fictional),J-1,Equipment rent,20.00\n"
         b"B-6,10/22/2026,Paper (fictional),J-2,Materials,100.00\n"
         b"B-7,10/22/2026,Crew (fictional),J-2,Labor,50.00\n"
         b"B-8,10/23/2026,Paper (fictional),J-3,Materials,300.00\n")


def render(report) -> str:
    out = []
    with mock.patch.object(ui, "_html", out.append):
        ui.results(report, mi.summarize(report), mi.attention(report), "Sales dated Oct 21, 2026")
    return "".join(out)


def customer_block(html: str, name: str) -> str:
    return next(b for b in re.findall(r'<details class="mx-d">(.*?)</details>', html)
                if f'<div class="n">{escape(name)}<' in b)


class CsvBreakdownTests(unittest.TestCase):
    def setUp(self):
        self.report = report_from(INVOICES, COSTS)
        self.html = render(self.report)

    def test_every_cost_category_of_a_job_appears_inside_its_customer(self):
        block = customer_block(self.html, "Bayside (fictional)")
        j1 = block[block.index("Banner · J-1"):block.index("Signs · J-2")]
        self.assertIn('<td>Sold for</td><td class="r">$1,000</td>', j1)
        for label, amount in (("Materials", "$200"), ("Labor", "$150"), ("Outsourced work", "$100"),
                              ("Fees &amp; overhead on this job", "$5"), ("Other job costs", "$20")):
            self.assertIn(f'<td>{label}</td><td class="r">−{amount}</td>', j1)
        self.assertIn('<tr class="tot"><td>Left after job costs</td><td class="r">$525</td>', j1)

    def test_the_customer_total_is_the_sum_of_its_jobs(self):
        customer = next(c for c in self.report.customers if c.customer == "Bayside (fictional)")
        counted, others = ui.customer_jobs(self.report, customer)
        self.assertEqual(["J-1", "J-2"], [j.job_id for j in counted])
        self.assertEqual([], others)
        # Exact Decimal, from the report's own figures: the same as job_profit's customer total.
        self.assertEqual(customer.sales, sum((j.sales for j in counted), D("0")))
        self.assertEqual(customer.total_costs, sum((j.total_costs for j in counted), D("0")))
        block = customer_block(self.html, "Bayside (fictional)")
        total = block[block.index("Customer total"):]
        self.assertIn('<td>Sales</td><td class="r">$1,500</td>', total)
        self.assertIn('<td>Materials</td><td class="r">−$300</td>', total)  # $200 + $100
        self.assertIn('<td>Labor</td><td class="r">−$200</td>', total)  # $150 + $50
        self.assertIn('<td>Outsourced work</td><td class="r">−$100</td>', total)
        self.assertIn(f'<td class="r">{mi.money(customer.contribution)}</td>', total)  # $875: what the row shows
        self.assertIn('<div class="lft pos">$875</div>', block)

    def test_needs_a_check_and_so_far_stay_visible(self):
        block = customer_block(self.html, "Coral (fictional)")  # J-3: no labor recorded
        self.assertIn('Wrap · J-3 <span class="mx-chip">Needs a check</span>', block)
        self.assertIn('<div class="sub ctot">Customer total <span class="mx-chip">Needs a check</span></div>', block)
        self.assertIn("<td>Left after job costs so far</td>", block)
        complete = customer_block(self.html, "Bayside (fictional)")
        self.assertNotIn("so far", complete[complete.index("Customer total"):])

    def test_a_credit_is_added_back_and_a_shared_job_is_left_out_of_the_total(self):
        report = report_from(INVOICES + b"I-4,10/24/2026,Coral (fictional),J-1,Banner,10.00\n", COSTS)
        report.jobs[2].costs["materials"] = D("-10.00")  # a net credit, built by hand as in test_marginx_ui
        html = render(report)
        coral = customer_block(html, "Coral (fictional)")
        self.assertIn("Not in this customer's total: billed to more than one customer.", coral)
        self.assertIn('<td>Materials (credit)</td><td class="r">+$10</td>', coral)
        self.assertNotIn("−-", html)

    def test_file_text_is_escaped(self):
        report = report_from(b"Invoice,Date,Customer,Job,Description,Amount\n"
                             b"I-1,10/21/2026,<b>Bold</b> (fictional),<i>J-1</i>,<script>x</script>,100.00\n",
                             b"Bill,Date,Vendor,Job,Type,Amount\nB-1,10/21/2026,P,<i>J-1</i>,Materials,30.00\n"
                             b"B-2,10/21/2026,C,<i>J-1</i>,Labor,20.00\n")
        html = render(report)
        for raw in ("<b>Bold</b>", "<i>J-1</i>", "<script>"):
            self.assertNotIn(raw, html)
        self.assertIn("&lt;script&gt;x&lt;/script&gt; · &lt;i&gt;J-1&lt;/i&gt;", customer_block(html, "<b>Bold</b> (fictional)"))

    def test_the_breakdown_is_inside_the_closed_customer_row(self):
        block = customer_block(self.html, "Bayside (fictional)")
        summary, _, inside = block.partition("</summary>")
        self.assertNotIn("Customer total", summary)  # the closed row stays as compact as before
        self.assertIn("Customer total", inside)
        self.assertNotIn('<details class="mx-d" open', self.html)


def done(amount) -> qf.Figure:
    return qf.Figure(D(amount), ())


def group(sales, costs, profit) -> dict:
    return {"sales": sales, "job_costs": costs, "profit_after_job_costs": profit}


class QuickBooksLinesTests(unittest.TestCase):
    X = "Customer X (fictional)"

    def figures(self, resolutions, held_row=None, jobs_on=False):
        holds = (qf.Hold(held_row, D("50"), f"Row {held_row} (50.00) isn't resolved yet."),) if held_row else ()
        company = {key: qf.Figure(D("0"), holds) for key in
                   ("sales", "job_costs", "profit_after_job_costs", "overhead", "other", "after_overhead")}
        customers = {self.X: group(done("1000"), done("400"), done("600"))}
        jobs = {(self.X, "Deck"): group(done("1000"), done("400"), done("600"))} if jobs_on else {}
        return qf.Figures(scope="Made-up scope.", jobs_on=jobs_on, company=company, customers=customers, jobs=jobs,
                          resolutions=tuple(resolutions), warnings=(), coverage=qf.CONFIRMED,
                          job_costs=qf.JOB_COSTS_ON_JOBS)

    def lines(self, rows):
        # A report line as the reader gives it (only what the results read: no Name, so nobody's by S5).
        return {row: SimpleNamespace(row=row, date="10/05/2026", account_path=("Expenses", "Job Materials"), name="",
                                     transaction_type="Bill", section="Expenses") for row in rows}

    def test_the_lines_are_a_closed_fold_inside_the_open_customer(self):
        resolutions = [qf.Resolution(2, D("1000"), qf.REVENUE, self.X, None, "Row 2 is a sale."),
                       qf.Resolution(5, D("400"), qf.JOB_COST, self.X, None, "Row 5 (400.00) is a job cost."),
                       qf.Resolution(9, D("50"), qf.NOT_RESOLVED, self.X, None, "Row 9 (50.00) isn't resolved yet."),
                       qf.Resolution(7, D("70"), qf.JOB_COST, "Someone else (fictional)", None, "Not this one.")]
        figures = self.figures(resolutions, held_row=9)
        html = qr._customers(figures, (), self.lines([2, 5, 9, 7]))
        summary, _, inside = html.partition("</summary>")
        self.assertNotIn("The lines behind these numbers", summary)
        # The breakdown first, then the lines in their own closed fold.
        self.assertLess(inside.index("Profit after job costs"), inside.index("The lines behind these numbers"))
        self.assertIn('<details class="mx-lines"><summary><span class="lbl">The lines behind these numbers (3)</span>'
                      '<span class="arw">›</span></summary>', inside)  # the arrow sits beside the label (a flex row)
        self.assertIn("details.mx-lines>summary{display:flex;", ui._CSS)
        self.assertNotIn('<details class="mx-lines" open', inside)
        self.assertIn('<div class="m">Row 5 · 10/05/2026 · Expenses › Job Materials</div>', inside)
        self.assertIn('<span>Counted as job cost</span><b>$400.00</b>', inside)
        self.assertIn("Row 5 ($400.00) is a job cost.", inside)  # why, in plain words
        # A held line says so.
        self.assertIn('<span><span class="mx-chip">Held</span> Not counted yet</span><b>$50.00</b>', inside)
        self.assertNotIn('<span class="mx-chip">Held</span> Counted as job cost', inside)
        self.assertNotIn("Not this one.", inside)  # another customer's line

    def test_first_ten_lines_then_see_all(self):
        resolutions = [qf.Resolution(n, D("10"), qf.JOB_COST, self.X, None, f"Row {n} is a job cost.")
                       for n in range(2, 16)]
        html = qr.lines_behind(self.figures(resolutions), self.lines(range(2, 16)), self.X)
        before, _, rest = html.partition('<details class="mx-more">')
        self.assertEqual(10, before.count('<div class="mx-line">'))
        self.assertEqual(4, rest.count('<div class="mx-line">'))
        self.assertIn('<span class="more">See all (14)</span>', rest)
        short = qr.lines_behind(self.figures(resolutions[:10]), self.lines(range(2, 12)), self.X)
        self.assertNotIn("See all", short)

    def test_a_job_shows_its_own_lines_only(self):
        resolutions = [qf.Resolution(5, D("400"), qf.JOB_COST, self.X, "Deck", "Row 5 is Deck's."),
                       qf.Resolution(6, D("40"), qf.JOB_COST, self.X, "Patio", "Row 6 is Patio's.")]
        html = qr._jobs(self.figures(resolutions, jobs_on=True), (), self.lines([5, 6]))
        self.assertIn("Row 5 is Deck&#x27;s.", html)
        self.assertNotIn("Patio", html)

    def test_file_text_in_the_lines_is_escaped(self):
        resolutions = [qf.Resolution(5, D("4"), qf.JOB_COST, self.X, None, "Row 5 says <img src=x onerror=y>.")]
        lines = {5: SimpleNamespace(date="<b>10/05</b>", account_path=("Expenses", "<script>a</script>"))}
        html = qr.lines_behind(self.figures(resolutions), lines, self.X)
        for raw in ("<img", "<b>10", "<script>"):
            self.assertNotIn(raw, html)
        self.assertIn("&lt;script&gt;a&lt;/script&gt;", html)


if __name__ == "__main__":
    unittest.main()
