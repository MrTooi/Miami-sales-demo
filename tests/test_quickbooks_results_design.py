"""The QuickBooks results in MargenX's look (the design touch-up): every shop sees its own numbers in the polished
screen, and nothing on it makes an unfinished figure look final.

- Profit is green above $0 and red below $0, whatever its status (the owner's choice, 2026-11-30); an unfinished
  figure is told apart by its "Needs a check" chip and what's held, always beside it.
- Every figure that isn't final has its status and what's held beside it (plan v7), on the card or the row itself.
- Customers: the top 5, then "See more (N)".
- A job that needs a check has "What's wrong?", listing that job's own reasons, and where each can be fixed: an open
  question in MargenX ("You can fix this here", with a link to the questions), or QuickBooks.
- Every value from a file reaches the page escaped.

Made-up figures only: every customer and job here is fictional.
"""
import re
import sys
import unittest
from decimal import Decimal as D
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import quickbooks_figures as qf  # noqa: E402
import quickbooks_questions as qq  # noqa: E402
import quickbooks_results as qr  # noqa: E402


def done(amount) -> qf.Figure:
    return qf.Figure(D(amount), ())


def held(amount, row=7, held_amount="50", reason="Row 7 (50.00) is a cost, but whether it's a job cost or overhead "
                                                   "isn't known yet.", kind="") -> qf.Figure:
    return qf.Figure(D(amount), (qf.Hold(row, None if held_amount is None else D(held_amount), reason, kind=kind),))


def group(sales, costs, profit) -> dict:
    return {"sales": sales, "job_costs": costs, "profit_after_job_costs": profit}


def figures(customers=None, jobs=None, company=None, jobs_on=False, coverage=qf.CONFIRMED,
            job_costs=qf.JOB_COSTS_ON_JOBS) -> qf.Figures:
    company = company or {"sales": done("1000"), "job_costs": done("400"), "profit_after_job_costs": done("600"),
                          "overhead": done("100"), "other": done("0"), "after_overhead": done("500")}
    return qf.Figures(scope="Made-up scope.", jobs_on=jobs_on, company=company, customers=customers or {},
                      jobs=jobs or {}, resolutions=(), warnings=(), coverage=coverage, job_costs=job_costs)


def value_class(html: str, label: str) -> str:
    return re.search(rf'<div class="l">{re.escape(label)}</div><div class="v ([^"]*)">', html).group(1)


class ColourTests(unittest.TestCase):
    """The owner's choice (2026-11-30): every profit above $0 is green and every profit below $0 is red, whatever its
    status. What tells an unfinished figure apart is its "Needs a check" chip and what's held, always beside it."""

    def test_green_above_zero_and_red_below_for_every_status(self):
        for make in (done, held):
            self.assertEqual("pos", qr.tone(make("10")))
            self.assertEqual("neg", qr.tone(make("-10")))
            self.assertEqual("", qr.tone(make("0")))

    def test_the_cards_colour_profit_and_keep_the_status_beside_it(self):
        complete = qr._metric_cards(figures())
        self.assertEqual("pos", value_class(complete, "Profit after job costs"))
        self.assertEqual("pos", value_class(complete, "Profit margin"))
        self.assertIn('<div class="v pos">$600.00</div><div class="st"><span class="mx-chip ok">Complete</span>',
                      complete)
        unfinished = figures(company={"sales": held("1000"), "job_costs": done("400"),
                                      "profit_after_job_costs": held("600"), "overhead": done("0"),
                                      "other": done("0"), "after_overhead": held("600")})
        html = qr._metric_cards(unfinished)
        self.assertEqual("pos", value_class(html, "Profit after job costs"))
        self.assertEqual("pos", value_class(html, "Profit margin"))
        # Green, and still says it needs a check, with what's held, right beside the figure.
        self.assertIn('<div class="v pos">$600.00</div><div class="st"><span class="mx-chip">Needs a check</span> '
                      '$50.00 held</div>', html)
        self.assertIn('<div class="v pos">60% so far</div>', html)  # 600 / 1000, and not final
        self.assertEqual("", value_class(html, "Sales"))  # colour is for profit only
        loss = figures(company={"sales": done("1000"), "job_costs": done("1400"), "profit_after_job_costs": done("-400"),
                                "overhead": done("0"), "other": done("0"), "after_overhead": done("-400")})
        self.assertEqual("neg", value_class(qr._metric_cards(loss), "Profit after job costs"))
        loss_so_far = qr._metric_cards(figures(company={**loss.company, "profit_after_job_costs": held("-400")}))
        self.assertEqual("neg", value_class(loss_so_far, "Profit after job costs"))
        self.assertIn('<div class="v neg">-$400.00</div><div class="st"><span class="mx-chip">Needs a check</span> '
                      '$50.00 held</div>', loss_so_far)
        # No margin (sales of $0 or less) means no colour, even with a profit.
        no_sales = qr._metric_cards(figures(company={**loss.company, "sales": done("0"),
                                                     "profit_after_job_costs": done("50")}))
        self.assertEqual("", value_class(no_sales, "Profit margin"))

    def test_rows_colour_profit_and_keep_the_status_beside_it(self):
        customers = {"Up (fictional)": group(done("100"), done("40"), done("60")),
                     "Down (fictional)": group(done("100"), done("140"), done("-40")),
                     "Down so far (fictional)": group(done("100"), held("140"), held("-40")),
                     "Up so far (fictional)": group(done("100"), held("40"), held("60"))}
        html = qr._customers(figures(customers), ())
        rows = dict(re.findall(r'<div class="n">([^<]*)<span.*?<div class="lft ([^"]*)">', html))
        self.assertEqual({"Up (fictional)": "pos", "Down (fictional)": "neg", "Down so far (fictional)": "neg",
                          "Up so far (fictional)": "pos"}, rows)
        for name in ("Down so far (fictional)", "Up so far (fictional)"):
            row = re.search(rf'<div class="n">{re.escape(name)}<.*?</summary>', html).group(0)
            self.assertIn('<small class="chk">Needs a check</small>', row)
            self.assertIn('<div class="mx-sub">Profit after job costs: Needs a check ($50.00 held)</div>', row)
        jobs = {("C (fictional)", "Up"): group(done("100"), done("40"), done("60")),
                ("C (fictional)", "Down"): group(done("100"), done("140"), done("-40")),
                ("C (fictional)", "Maybe"): group(done("100"), held("140"), held("-40"))}
        html = qr._jobs(figures(jobs=jobs, jobs_on=True), ())
        found = dict(re.findall(r'<div class="w">([^<]*)<span.*?<div class="a ([^"]*)">', html))
        self.assertEqual({"Up": "pos", "Down": "neg", "Maybe": "neg"}, found)
        maybe = re.search(r'<div class="w">Maybe<.*?</summary>', html).group(0)
        self.assertIn('<span class="mx-tag provisional">Needs a check</span>', maybe)
        self.assertIn("Needs a check ($50.00 held)", maybe)
        self.assertIn('<span class="mx-dot provisional"></span><div class="w">Maybe', html)  # never the loss dot

    def test_only_complete_losses_count_as_losing_money(self):
        customers = {"Down (fictional)": group(done("100"), done("140"), done("-40")),
                     "Maybe (fictional)": group(done("100"), held("140"), held("-40")),
                     "Up (fictional)": group(done("100"), done("40"), done("60"))}
        html = qr._metric_cards(figures(customers))
        self.assertIn('<div class="l">Customers losing money</div><div class="v neg">1 of 2</div>'
                      '<div class="s">customers with Complete figures · 1 more may have lost money, still needs a '
                      'check</div>', html)
        attention = qr._attention(figures(customers))
        self.assertIn("Down (fictional) lost $40.00 after job costs", attention)
        self.assertNotIn("Maybe (fictional) lost", attention)


class StatusBesideEveryFigureTests(unittest.TestCase):
    def test_status_comes_word_for_word_from_cell(self):
        self.assertEqual((True, ""), qr.status(done("10")))
        figure = held("10")
        self.assertEqual((False, "$50.00 held"), qr.status(figure))
        self.assertEqual(qr.cell(figure), f"$10.00 · {qr.NOT_FINAL} ($50.00 held)")

    def test_every_card_that_isnt_final_says_so_with_what_is_held(self):
        unfinished = figures(company={"sales": held("1000", held_amount="25"), "job_costs": done("400"),
                                      "profit_after_job_costs": held("600", held_amount="75"),
                                      "overhead": held("0", held_amount=None), "other": done("0"),
                                      "after_overhead": held("600", held_amount="75")})
        html = qr._metric_cards(unfinished)
        self.assertIn('<div class="l">Sales</div><div class="v ">$1,000.00</div><div class="st"><span class="mx-chip">'
                      'Needs a check</span> $25.00 held</div>', html)
        self.assertIn('<div class="l">Profit after job costs</div><div class="v pos">$600.00</div><div class="st">'
                      '<span class="mx-chip">Needs a check</span> $75.00 held</div>', html)
        # Behind the ⓘ: overhead, other items and the profit after them, each with its own status.
        tip = re.search(r'<span class="mx-tip" role="tooltip">(.*?)</span></span></div>', html).group(1)
        self.assertIn('Overhead<span class="ts"><span class="mx-chip">Needs a check</span> 1 line of unknown amount '
                      'held</span>', tip)
        self.assertIn('Other income and expenses<span class="ts"><span class="mx-chip ok">Complete</span>', tip)
        self.assertIn('Profit after overhead and other items<span class="ts"><span class="mx-chip">Needs a check'
                      '</span> $75.00 held</span>', tip)
        # Hover, keyboard focus and a tap all open it; the title says the same in plain text.
        self.assertIn('<span class="mx-i" tabindex="0" role="button"', html)
        self.assertIn('title="After overhead and other items Overhead Needs a check 1 line of unknown amount held',
                      html)

    def test_every_row_that_isnt_final_says_so_with_what_is_held(self):
        customers = {"A (fictional)": group(held("100", held_amount="30"), done("40"), held("60", held_amount="30")),
                     "B (fictional)": group(done("100"), done("40"), held("60", held_amount=None))}
        html = qr._customers(figures(customers), ())
        self.assertIn('<div class="mx-sub">Sales and profit: Needs a check ($30.00 held)</div>', html)
        self.assertIn('<div class="mx-sub">Profit after job costs: Needs a check (1 line of unknown amount held)</div>',
                      html)
        self.assertIn('<div class="mg pos">60% so far</div>', html)
        jobs = {("C (fictional)", "Deck"): group(done("100"), held("40", held_amount="40"), held("60", held_amount="40"))}
        html = qr._jobs(figures(jobs=jobs, jobs_on=True), ())
        self.assertIn('<div class="mx-sub">Profit after job costs: Needs a check ($40.00 held)</div>', html)
        self.assertIn("60% margin so far", html)
        # The breakdown inside the row gives each figure its own status.
        self.assertIn('<td>Job costs<span class="ts"><span class="mx-chip">Needs a check</span> $40.00 held</span>',
                      html)

    def test_a_complete_row_has_no_needs_a_check_and_no_whats_wrong(self):
        html = qr._customers(figures({"A (fictional)": group(done("100"), done("40"), done("60"))}), ())
        self.assertNotIn("Needs a check", html)
        self.assertNotIn("What's wrong", html)
        self.assertIn('<div class="mg pos">60%</div>', html)

    def test_margin_is_a_dash_when_sales_are_zero_or_less(self):
        self.assertEqual(("—", True), qr.margin(done("0"), done("-50")))
        self.assertEqual(("—", False), qr.margin(held("-10"), done("-50")))
        self.assertEqual(("33%", True), qr.margin(done("3"), done("1")))  # rounded as marginx_insights.percent
        self.assertEqual(("67% so far", False), qr.margin(done("3"), held("2")))


class TopFiveTests(unittest.TestCase):
    def test_five_customers_then_see_more(self):
        customers = {f"Customer {n} (fictional)": group(done("100"), done(str(n)), done(str(100 - n)))
                     for n in range(1, 9)}
        html = qr._customers(figures(customers), ())
        before, _, rest = html.partition('<details class="mx-more">')
        self.assertEqual(5, before.count('<details class="mx-d">'))
        self.assertEqual(3, rest.count('<details class="mx-d">'))
        self.assertIn('<summary><span class="more">See more (3)</span>', html)
        # By what they leave you: the most first.
        self.assertLess(before.index("Customer 1 (fictional)"), before.index("Customer 5 (fictional)"))
        self.assertIn("Customer 8 (fictional)", rest)

    def test_five_or_fewer_have_no_see_more(self):
        customers = {f"Customer {n} (fictional)": group(done("100"), done("1"), done("99")) for n in range(5)}
        self.assertNotIn("See more", qr._customers(figures(customers), ()))


class WhatsWrongTests(unittest.TestCase):
    def jobs(self):
        deck = group(done("500"), held("300", row=12, held_amount="120",
                                       reason="Row 12 (120.00) is a cost, but whether it's a job cost or overhead "
                                              "isn't known yet."),
                     held("200", row=12, held_amount="120", reason="Row 12 (120.00) is a cost, but whether it's a "
                                                                    "job cost or overhead isn't known yet."))
        roof = group(held("900", row=30, held_amount="900", reason="Row 30 (900.00) is money received or moved, so "
                                                                     "MargenX never counts it (AGENTS.md rule 4)."),
                     done("100"), held("800", row=30, held_amount="900", reason="Row 30 (900.00) is money received or "
                                                                                 "moved, so MargenX never counts it "
                                                                                 "(AGENTS.md rule 4)."))
        fence = group(done("100"), done("40"), done("60"))
        return {("C (fictional)", "Deck"): deck, ("D (fictional)", "Roof"): roof, ("E (fictional)", "Fence"): fence}

    def test_each_job_lists_its_own_reasons_once_with_the_amount_held(self):
        jobs = self.jobs()
        self.assertEqual([("$120.00 held · Row 12 is a cost, but whether it's a job cost or overhead isn't known yet.",
                           qr.QUICKBOOKS)], qr.own_reasons(jobs[("C (fictional)", "Deck")]))
        html = qr._jobs(figures(jobs=jobs, jobs_on=True), ())
        blocks = dict(re.findall(r'<div class="w">([^<]*)<span.*?</summary>(.*?)</details>', html))
        self.assertIn("Row 12 is a cost", blocks["Deck"])
        self.assertNotIn("Row 30", blocks["Deck"])  # another job's reason is never listed here
        self.assertIn("$900.00 held · Row 30 is money received or moved, so MargenX never counts it.", blocks["Roof"])
        self.assertNotIn("AGENTS.md", blocks["Roof"])  # the rule code stays in small print elsewhere
        self.assertNotIn("What's wrong", blocks["Fence"])  # a Complete job has nothing wrong
        self.assertEqual(2, html.count('<span class="mx-wrong">What\'s wrong?</span>'))

    def test_a_reason_an_open_question_can_clear_points_to_that_question(self):
        jobs = self.jobs()
        line = qq.Question(key="line:12", kind=qq.LINE, number=1, total=1, title="t", details=(), small_print="",
                           choices=(), row=12)
        html = qr._jobs(figures(jobs=jobs, jobs_on=True), (line,))
        deck = re.search(r'<div class="w">Deck<span.*?</summary>(.*?)</details>', html).group(1)
        self.assertIn(f'<b class="fixh">{qr.FIX_HERE}</b>', deck)
        self.assertIn(f'<a href="#{qr.QUESTIONS_ANCHOR}">Go to the questions ↑</a>', deck)
        self.assertNotIn(escape(qr.FIX_QUICKBOOKS), deck)
        # Money received or moved is never a question: only QuickBooks can change it.
        roof = re.search(r'<div class="w">Roof<span.*?</summary>(.*?)</details>', html).group(1)
        self.assertIn(escape(qr.FIX_QUICKBOOKS), roof)
        self.assertNotIn(qr.FIX_HERE, roof)

    def test_where_each_kind_of_reason_is_fixed(self):
        def question(kind, **kw):
            return qq.Question(key=kind, kind=kind, number=1, total=1, title="t", details=(), small_print="",
                               choices=(), **kw)
        coverage = qf.Hold(None, None, qf.COVERAGE_NOT_YET, kind=qf.COVERAGE_HOLD)
        self.assertEqual(qr.HERE, qr.fix_for(coverage, (question(qq.COVERAGE),)))
        self.assertEqual(qr.QUICKBOOKS, qr.fix_for(qf.Hold(None, None, qf.COVERAGE_SAID_MISSING,
                                                           kind=qf.COVERAGE_HOLD), ()))
        job_costs = qf.Hold(None, None, "not confirmed", kind=qf.JOB_COSTS_HOLD)
        self.assertEqual(qr.HERE, qr.fix_for(job_costs, (question(qq.JOB_COSTS),)))
        self.assertEqual(qr.QUICKBOOKS, qr.fix_for(job_costs, ()))  # "some in overhead": move them in QuickBooks
        account = question(qq.ACCOUNT, entries=((12, "10/01/2026", "", "x", "120.00"),))
        self.assertEqual(qr.HERE, qr.fix_for(qf.Hold(12, D("120"), "r"), (account,)))
        self.assertEqual(qr.QUICKBOOKS, qr.fix_for(qf.Hold(13, D("120"), "r"), (account,)))
        self.assertEqual(qr.HERE, qr.fix_for(qf.Hold(None, None, qf.NO_FILTER_YET), (question(qq.NO_FILTER),)))
        self.assertEqual(qr.SECOND_REPORT, qr.fix_for(qf.Hold(None, None, qf.ONE_REPORT), ()))
        no_costs = qf.Hold(None, None, "no job costs", kind=qf.NO_JOB_COSTS_HOLD)
        mine = {12: ("A (fictional)", "Deck")}  # whose each line is (attribution()), by row
        own_line = question(qq.LINE, row=12)
        self.assertEqual(qr.HERE, qr.fix_for(no_costs, (own_line,), {no_costs: ("A (fictional)", None)}, mine))
        self.assertEqual(qr.ABOVE, qr.fix_for(no_costs, (account,)))  # whose it is unknown: never "fix this here"
        self.assertEqual(qr.QUICKBOOKS, qr.fix_for(no_costs, ()))
        # A line of the second report is fixed in QuickBooks: MargenX asks nothing about it.
        self.assertEqual(qr.QUICKBOOKS, qr.fix_for(qf.Hold(12, D("1"), "r", report="Sales by Customer Detail"),
                                                   (question(qq.LINE, row=12),)))


class NoJobCostsQuestionTests(unittest.TestCase):
    """The PR #154 review, finding 2: a customer's "no job costs" line points only to a question about that
    customer's (or job's) own lines, never to an unrelated one."""

    def question(self, kind, **kw):
        return qq.Question(key=f"{kind}:{kw.get('row', '')}", kind=kind, number=1, total=1, title="t", details=(),
                           small_print="", choices=(), **kw)

    def test_a_question_about_the_other_customer_never_says_fix_this_here(self):
        hold = qf.Hold(None, None, "A (fictional): no job costs are counted for this customer...",
                       kind=qf.NO_JOB_COSTS_HOLD)
        who = {hold: ("A (fictional)", None)}
        lines = {5: ("B (fictional)", "Job 1"), 6: (None, None)}  # row 6: a payee's line, nobody's
        others = (self.question(qq.LINE, row=5),
                  self.question(qq.ACCOUNT, entries=((5, "10/05/2026", "B-1", "B (fictional):Job 1", "100.00"),)))
        self.assertIsNone(qr.question_for(hold, others, who, lines))
        self.assertEqual(qr.ABOVE, qr.fix_for(hold, others, who, lines))
        figs = group(done("100"), held_by(hold, "0"), held_by(hold, "100"))
        panel = qr.wrong_html(figs, others, who, lines)
        self.assertNotIn(qr.FIX_HERE, panel)
        self.assertIn(escape(qr.FIX_ABOVE), panel)
        # A payee's line (nobody's) isn't A's either.
        self.assertIsNone(qr.question_for(hold, (self.question(qq.LINE, row=6),), who, lines))

    def test_a_question_about_its_own_lines_does(self):
        hold = qf.Hold(None, None, "A (fictional) › Deck: no job costs...", kind=qf.NO_JOB_COSTS_HOLD)
        who = {hold: ("A (fictional)", "Deck")}
        lines = {5: ("B (fictional)", "Deck"), 7: ("A (fictional)", "Deck")}
        line_q = self.question(qq.LINE, row=7)
        self.assertIs(line_q, qr.question_for(hold, (self.question(qq.LINE, row=5), line_q), who, lines))
        account = self.question(qq.ACCOUNT, entries=((7, "10/07/2026", "B-2", "A (fictional):Deck", "50.00"),))
        self.assertIs(account, qr.question_for(hold, (account,), who, lines))
        # Another job of the same customer isn't this job's.
        patio = {hold: ("A (fictional)", "Patio")}
        self.assertIsNone(qr.question_for(hold, (line_q, account), patio, lines))

    def test_the_sub_customers_question_only_when_its_lines_name_jobs(self):
        hold = qf.Hold(None, None, "A (fictional): no job costs...", kind=qf.NO_JOB_COSTS_HOLD)
        jobs = self.question(qq.JOBS)
        who = {hold: ("A (fictional)", None)}
        self.assertIs(jobs, qr.question_for(hold, (jobs,), who, {2: ("A (fictional)", "Deck")}))
        self.assertIsNone(qr.question_for(hold, (jobs,), who, {2: ("B (fictional)", "Deck")}))
        self.assertIsNone(qr.question_for(hold, (jobs,), who, {2: ("A (fictional)", None)}))  # no job named

    def test_owners_say_whose_each_hold_is(self):
        job_hold = qf.Hold(None, None, "A › Deck: no job costs...", kind=qf.NO_JOB_COSTS_HOLD)
        own = qf.Hold(None, None, "B: no job costs...", kind=qf.NO_JOB_COSTS_HOLD)
        f = qf.Figures(scope="", jobs_on=True, company={},
                       customers={"A": group(done("1"), held_by(job_hold, "0"), done("1")),
                                  "B": group(done("1"), held_by(own, "0"), done("1"))},
                       jobs={("A", "Deck"): group(done("1"), held_by(job_hold, "0"), done("1"))},
                       resolutions=(), warnings=())
        self.assertEqual({job_hold: ("A", "Deck"), own: ("B", None)}, qr.owners(f))


class SameNamePayeeTests(unittest.TestCase):
    """The round-2 review, warning 2: whose a line is comes from the domain (S5), not its raw Name. A Bill whose Name
    is also a customer's is a payee's line: its account question is never offered as that customer's fix."""

    def test_a_bill_named_like_a_customer_is_not_that_customers_line(self):
        import quickbooks_fixtures as fx
        import quickbooks_pnl as qp
        L = fx.line
        report = qp.read_profit_and_loss_detail("p.xlsx", fx.xlsx(fx.report_rows({
            "Income": [("Design income", [L(2, "Invoice", "1001", "Acme (fictional)", D("1000"), None)])],
            "Expenses": [("Supplies", [L(5, "Bill", "B-1", "Acme (fictional)", D("300"), None)])]})))
        f = qf.figures(report)
        bill = next(line for line in report.lines if line.transaction_type.strip() == "Bill")
        whose = qr.attribution(f, report.lines)
        self.assertEqual((None, None), whose[bill.row])  # a payee: nobody's line
        questions = qq.open_questions(report, None).questions
        account = next(q for q in questions if q.kind == qq.ACCOUNT)
        self.assertIn(bill.row, [entry[0] for entry in account.entries])
        hold = next(h for figs in f.customers.values() for fig in figs.values() for h in fig.holds
                    if h.kind == qf.NO_JOB_COSTS_HOLD)
        who = qr.owners(f)
        self.assertEqual(("Acme (fictional)", None), who[hold])
        self.assertIsNot(account, qr.question_for(hold, questions, who, whose))
        self.assertNotEqual(qr.HERE, qr.fix_for(hold, questions, who, whose))

    def test_a_job_line_is_its_jobs(self):
        import quickbooks_fixtures as fx
        import quickbooks_pnl as qp
        L = fx.line
        report = qp.read_profit_and_loss_detail("p.xlsx", fx.xlsx(fx.report_rows({
            "Income": [("Design income", [L(2, "Invoice", "1001", "Acme (fictional):Deck", D("1000"), None)])],
            "Expenses": [("Supplies", [L(5, "Bill", "B-1", "Acme (fictional):Deck", D("300"), None)])]})))
        f = qf.figures(report)
        bill = next(line for line in report.lines if line.transaction_type.strip() == "Bill")
        self.assertEqual(("Acme (fictional)", "Deck"), qr.attribution(f, report.lines)[bill.row])


def held_by(hold, amount):
    return qf.Figure(D(amount), (hold,))


class EscapingTests(unittest.TestCase):
    def test_names_and_reasons_from_a_file_are_escaped(self):
        name, job = "<script>alert(1)</script> (fictional)", "<img src=x onerror=alert(1)>"
        reason = "Row 9 (10.00) says <b>bold</b>."
        customers = {name: group(held("100", row=9, held_amount="10", reason=reason), done("40"),
                                 held("60", row=9, held_amount="10", reason=reason))}
        jobs = {(name, job): customers[name]}
        f = figures(customers, jobs, jobs_on=True)
        html = qr._customers(f, ()) + qr._jobs(f, ()) + qr._attention(f) + qr._metric_cards(f)
        for raw in ("<script>", "<img", "<b>bold</b>"):
            self.assertNotIn(raw, html)
        self.assertIn(escape(name), html)
        self.assertIn(escape(job), html)
        self.assertIn("says &lt;b&gt;bold&lt;/b&gt;", html)


if __name__ == "__main__":
    unittest.main()
