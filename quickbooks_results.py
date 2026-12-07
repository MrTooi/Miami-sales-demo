"""Issue #128, step 7: a QuickBooks report's results, in layers (plan v7, step 7).

1. One sentence first: what the business made after job costs, and whether that's final.
2. Then the figures, for the business, each job (when sub-customers are jobs) and each customer. Every figure
   that isn't final carries its status and the dollar amount being held right next to it, in the same cell,
   never in a separate box.
3. What's missing, in plain words, with the amounts.
4. Details folded away: the scope, and how each line was counted.

Every number comes from quickbooks_figures (exact Decimal, holds included); nothing is added up here except
the count of lines held. The upload page (pages/1_MargenX_Import.py) shows it below the questions.

On screen (the design touch-up, Alex 2026-11-30): every shop sees its own figures in MargenX's look (marginx_ui's
cards and rows, as the example shops have): the headline as a status card, the key figures as cards with each one's
status in small print under it, "What needs your attention" folded away, customers (the top 5, then "See more"),
jobs with "What's wrong?" on each one that needs a check, and the details. Profit is green above $0 and red below
(the owner's choice, 2026-11-30); every figure that isn't final keeps its "Needs a check" chip and what's held right
beside it, so the colour never stands in for the status. The tables above (cell(),
company_rows(), group_rows()) stay in the details, word for word.

In the app (questions_key given), "What needs your attention" has buttons (Alex, 2026-11-30): Got it on each loss
(moved to "Reviewed" for this session; no figure changes), and Fix it on each reason an open question can clear,
which asks that question right inside the line, with the questions screen's own widgets, saving and checks
(quickbooks_screens.fix / ask_here); it is then not asked at the top, so it is never on the page twice.
"""
from __future__ import annotations

import re
from decimal import Decimal
from html import escape

import pandas as pd
import streamlit as st

import job_intake as ji
import marginx_ui as ui
import quickbooks_figures as qf
import quickbooks_pnl as qp
import quickbooks_questions as qq
import quickbooks_screens as qscreens
from marginx_insights import percent

FINAL = "Complete"
CHECKS_DONE = "The required checks and confirmations are complete for this report."
NOT_FINAL = "Needs a check"
_CODES = re.compile(r"\s*\((?:issue #\d+|plan|AGENTS\.md|the PR #|S\d)[^)]*\)")
_BARE_AMOUNT = re.compile(r"\((-?)(\d[\d,]*\.\d\d)\)")  # "(1,000.00)" in a hold's reason


def _md(value) -> str:
    """Text for any Streamlit call that reads Markdown: ui.md_text, and every "$" escaped. Streamlit reads the text
    between two "$" as a math formula, so "$5,500.00 so far ... $3,600.00" would show garbled (found in the browser
    in step 7)."""
    return ui.md_text(value).replace("$", "\\$")


def money(amount: Decimal | None) -> str:
    if amount is None:
        return "amount unknown"
    return f"-${-amount:,.2f}" if amount < 0 else f"${amount:,.2f}"


def plain(reason: str) -> str:
    """A hold's reason without the rule codes, which go in small print elsewhere."""
    text = _CODES.sub("", reason).strip()
    return _BARE_AMOUNT.sub(lambda m: f"({m.group(1)}${m.group(2)})", text)


def _held(figure: qf.Figure) -> tuple[int, int]:
    """(lines held with a known amount, lines held whose amount can't be read), each line once."""
    known, unknown = set(), set()
    for hold in figure.holds:
        if hold.row is not None:
            (known if hold.amount is not None else unknown).add((hold.report, hold.row))
    return len(known), len(unknown - known)


def _offsetting(figure: qf.Figure) -> bool:
    """True when the known held amounts go both ways (a +$50 and a -$50 line, say), so their sum is a net, not the
    money at stake."""
    amounts = {(hold.report, hold.row): hold.amount for hold in figure.holds
               if hold.row is not None and hold.amount is not None}
    return any(a > 0 for a in amounts.values()) and any(a < 0 for a in amounts.values())


def _held_text(figure: qf.Figure) -> str:
    """The amount held, never understated: an amount that can't be read is said, not left out (the automated
    review of 8a41156). Lines that add and lines that take away are labelled a net, so +$50 and -$50 never read as
    "$0.00 held" (the PR #144 manual review, warning 1)."""
    known, unknown = _held(figure)
    parts = []
    if known:
        parts.append(("net " if _offsetting(figure) else "") + money(figure.held_amount))
    if unknown:
        parts.append(f"{unknown} line{'' if unknown == 1 else 's'} of unknown amount")
    return " plus ".join(parts)


def cell(figure: qf.Figure) -> str:
    """A figure with its status beside it: "$4,000.00 · Complete" or "$3,800.00 · Needs a check ($50.00 held)".
    While the file's coverage isn't confirmed it also says "missing amount unknown": never an amount, never $0, and
    the known held amount is never presented as the size of what may be missing."""
    if figure.status == qp.COMPLETE:
        return f"{money(figure.amount)} · {FINAL}"
    amounts = _held_text(figure)
    unknown = [qf.MISSING_UNKNOWN] if figure.coverage_open else []
    if any(hold.kind in (qf.JOB_COSTS_HOLD, qf.NO_JOB_COSTS_HOLD) for hold in figure.holds):
        # The figure keeps its own amount, as with every hold (S8, D-011); what may be missing or misplaced has no
        # amount, so none is ever shown for it, never $0.
        unknown.append(qf.MAY_BE_MISSTATED)
    if not amounts:
        return f"{money(figure.amount)} · {NOT_FINAL} ({'; '.join(unknown) or 'see why below'})"
    lines = sum(_held(figure))
    across = f" across {lines} lines" if lines > 1 else ""
    return f"{money(figure.amount)} · {NOT_FINAL} ({'; '.join([f'{amounts} held{across}', *unknown])})"


def _holds(figures: qf.Figures):
    for group in (figures.company, *figures.customers.values(), *figures.jobs.values()):
        for figure in group.values():
            yield from figure.holds


def held_lines(figures: qf.Figures) -> dict[tuple[str, int | None], list[str]]:
    """Every line (or the report itself) holding any figure back, each once, with its reasons in plain words."""
    found: dict[tuple[str, int | None], list[str]] = {}
    for hold in _holds(figures):
        reasons = found.setdefault((hold.report, hold.row), [])
        if plain(hold.reason) not in reasons:
            reasons.append(plain(hold.reason))
    return found


def held_amounts(figures: qf.Figures) -> dict[tuple[str, int], list[Decimal | None]]:
    """Each held line's amount as the holds carry it (None when it can't be read), each distinct amount once."""
    found: dict[tuple[str, int], list[Decimal | None]] = {}
    for hold in _holds(figures):
        if hold.row is not None:
            amounts = found.setdefault((hold.report, hold.row), [])
            if hold.amount not in amounts:
                amounts.append(hold.amount)
    return found


def headline(report: qp.ProfitAndLossDetail, figures: qf.Figures) -> str:
    """The one-sentence answer. It says "Complete" only when the figure is Complete."""
    layout = report.layout
    profit = figures.company["profit_after_job_costs"]
    made = "made" if profit.amount >= 0 else "lost"
    shown = money(abs(profit.amount))
    where = f"{layout.company}, {layout.period}"
    if profit.status == qp.COMPLETE:
        # "Complete", as in the tables: the required checks and the owner's confirmations, not independent proof (the
        # PR #148 manual review, round 2, warning).
        return f"After job costs, {where}: the business {made} {shown}. This figure is Complete for this report."
    # The count and the amount both come from this figure's own holds, each line once (the automated review of
    # 9234135: lines holding only a job or a customer aren't the business's).
    known, unknown = _held(profit)
    lines = known + unknown
    whys = []
    if lines:
        whys.append(f"{lines} line{'' if lines == 1 else 's'} {'is' if lines == 1 else 'are'} still held back "
                    f"({_held_text(profit)})")
    if profit.coverage_open:
        whys.append({qf.SAID_MISSING: "you said something is missing from this file",
                     qf.CONTRADICTED: "Sales by Customer Detail has sales this file doesn't, so it may not include "
                                      "your whole business"}.get(figures.coverage,
                                                                 "you haven't confirmed yet that this file includes "
                                                                 "your whole business"))
        whys[-1] += f" ({qf.MISSING_UNKNOWN})"
    if any(hold.kind == qf.JOB_COSTS_HOLD for hold in profit.holds):
        unit = "job" if figures.jobs_on else "customer"
        whys.append(f"you said some job costs are booked to overhead, not to their {unit}s"
                    if figures.job_costs == qf.JOB_COSTS_SOME_OVERHEAD else
                    f"you haven't confirmed yet that every job cost for these dates is in this report and on its {unit}")
        whys[-1] += f" ({qf.MAY_BE_MISSTATED})"
    if any(hold.row is None and hold.kind not in (qf.COVERAGE_HOLD, qf.JOB_COSTS_HOLD) for hold in profit.holds) or not whys:
        whys.append("something else that applies to the whole report is still open" if whys
                    else "something that applies to the whole report is still open")
    why = ", and ".join(whys)
    return (f"After job costs, {where}: the business {made} {shown} so far, but this isn't final yet: {why}. "
            "See what's missing below.")


_COMPANY = (("sales", "Sales"), ("job_costs", "Job costs"), ("profit_after_job_costs", "Profit after job costs"),
            ("overhead", "Overhead"), ("other", "Other income and expenses"),
            ("after_overhead", "Profit after overhead and other items"))


def company_rows(figures: qf.Figures) -> list[dict[str, str]]:
    return [{"Figure": label, "Amount and status": cell(figures.company[key])} for key, label in _COMPANY]


def group_rows(groups: dict, label: str) -> list[dict[str, str]]:
    """Jobs or customers, the ones losing money first. Names from the report are spreadsheet-safe (the table can
    be exported as CSV)."""
    def name(key):
        return " › ".join(key) if isinstance(key, tuple) else key

    ordered = sorted(groups.items(), key=lambda item: (item[1]["profit_after_job_costs"].amount, name(item[0])))
    return [{label: ji.safe_cell(name(key)), "Sales": cell(f["sales"]), "Job costs": cell(f["job_costs"]),
             "Profit after job costs": cell(f["profit_after_job_costs"])} for key, f in ordered]


def missing(figures: qf.Figures) -> list[str]:
    """What's missing, in plain words: one line per held line (by row), then the report-wide reasons."""
    out = []
    held = held_lines(figures)
    amounts = held_amounts(figures)
    for (report, row), reasons in sorted(held.items(), key=lambda item: (item[0][1] is None, item[0][0],
                                                                         item[0][1] or 0)):
        prefix = "" if row is None or report == "Profit and Loss Detail" else f"{report}: "
        if row is None:
            out.extend(reasons)  # each reason that applies to the whole report on its own line
            continue
        text = " ".join(reasons)
        if row is not None:
            # The amount comes from the hold itself, beside its reason, so it's shown even when a reason's words
            # don't carry it (the PR #144 manual review, warning 2). The same amount isn't repeated in the words.
            held = amounts[(report, row)]
            if len(held) == 1:
                text = text.replace(f" ({money(held[0])})", "")
            prefix = " / ".join(money(a) for a in held) + " held · " + prefix
        out.append(prefix + text)
    return out


def missing_holds(figures: qf.Figures) -> list[tuple[str, list[qf.Hold]]]:
    """missing(), each line with the holds behind it (to find the question that can clear it)."""
    holds = list(_holds(figures))
    out = []
    for text in missing(figures):
        out.append((text, []))
    by_row: dict[tuple[str, int], list[qf.Hold]] = {}
    for hold in holds:
        if hold.row is not None:
            by_row.setdefault((hold.report, hold.row), []).append(hold)
    keys = sorted(by_row, key=lambda k: (k[0], k[1]))
    # missing() lists the held lines first (sorted by report, then row), then the report-wide reasons.
    for index, key in enumerate(keys):
        out[index][1].extend(by_row[key])
    for text, found in out[len(keys):]:
        found.extend(h for h in holds if h.row is None and plain(h.reason) == text)
    return out


# -- The results screen, in MargenX's look (the demo's cards and rows), with this shop's own figures. ---------------
# Every value from a file (company, customer and job names, reasons) is HTML-escaped here before it reaches the page,
# and goes out through ui._html (one line, HTML only), never through Markdown.

QUESTIONS_ANCHOR = "mx-questions"  # the questions' place on the page (quickbooks_upload.show puts it there)
FIX_HERE = "You can fix this here:"
FIX_QUICKBOOKS = "Fix it in your bookkeeping software and export the report again."
FIX_SECOND_REPORT = ("Add the Sales by Customer Detail for the same dates, next to your Profit and Loss Detail, so "
                     "MargenX can check the sales.")
FIX_ABOVE = ("Answering the questions above about your costs may fix this. If it doesn't, fix it in your "
             "bookkeeping software and export the report again.")
FIX_LAST = "Answer the other questions above first; this confirmation comes last."
HERE, ABOVE, LAST, QUICKBOOKS, SECOND_REPORT = "here", "above", "last", "quickbooks", "second report"
ATTENTION_NOTE = ("Each figure marked \"Needs a check\" waits on one of these. Answer the questions, or fix the report "
                  "in your bookkeeping software and export it again.")


def status(figure: qf.Figure) -> tuple[bool, str]:
    """(final, what cell() says after the status): (True, "") or (False, "$50.00 held; missing amount unknown").
    Taken from cell() itself, so the words beside each figure are exactly the reviewed ones."""
    text = cell(figure).split(" · ", 1)[1]
    if text == FINAL:
        return True, ""
    return False, text[len(NOT_FINAL):].strip()[1:-1]


def tone(figure: qf.Figure) -> str:
    """Colour for a profit: green above $0, red below $0 (the owner's choice, 2026-11-30: every profit shows green). A
    figure that isn't final always keeps its "Needs a check" chip and what's held right beside it (status_html), so the
    colour never stands in for the status."""
    if figure.amount == 0:
        return ""
    return "pos" if figure.amount > 0 else "neg"


def status_html(figure: qf.Figure) -> str:
    """The status beside a figure: a "Complete" chip, or the "Needs a check" chip with what's held."""
    final, detail = status(figure)
    if final:
        return f'<span class="mx-chip ok">{FINAL}</span>'
    return f'<span class="mx-chip">{NOT_FINAL}</span> {escape(detail)}'


def margin(sales: qf.Figure, profit: qf.Figure) -> tuple[str, bool]:
    """Profit after job costs as a share of sales, rounded as marginx_insights.percent rounds (exact, half up), as
    (text, final). "—" when sales are $0 or less; "so far" unless both figures are Complete."""
    share = percent(profit.amount, sales.amount)
    final = sales.status == qp.COMPLETE and profit.status == qp.COMPLETE
    if share is None:
        return "—", final
    return f"{share}%{'' if final else ' so far'}", final


def _name(key) -> str:
    """A customer, or a job as "Job · Customer"."""
    return f"{key[1]} · {key[0]}" if isinstance(key, tuple) else key


def losing(figures: qf.Figures) -> tuple[str, dict, list, list]:
    """(unit, groups, losing, may be losing): only a Complete loss counts as losing money; a loss so far on a figure
    that needs a check "may have lost money"."""
    jobs = figures.jobs_on and bool(figures.jobs)
    groups = figures.jobs if jobs else figures.customers
    lost = [k for k, f in groups.items() if f["profit_after_job_costs"].status == qp.COMPLETE
            and f["profit_after_job_costs"].amount < 0]
    maybe = [k for k, f in groups.items() if f["profit_after_job_costs"].status != qp.COMPLETE
             and f["profit_after_job_costs"].amount < 0]
    return ("job" if jobs else "customer"), groups, lost, maybe


def owners(figures: qf.Figures) -> dict:
    """Whose each "no job costs" hold is: (customer, job) for a job's, (customer, None) for a customer's own."""
    found: dict = {}
    for key, figs in figures.jobs.items():
        for figure in figs.values():
            for hold in figure.holds:
                if hold.kind == qf.NO_JOB_COSTS_HOLD:
                    found.setdefault(hold, key)
    for customer, figs in figures.customers.items():
        for figure in figs.values():
            for hold in figure.holds:
                if hold.kind == qf.NO_JOB_COSTS_HOLD:
                    found.setdefault(hold, (customer, None))
    return found


def attribution(figures: qf.Figures, report_lines) -> dict:
    """Whose each line is, by row, as the domain decides it, never by its raw Name: the customer and job the line was
    counted for (figures.resolutions, the owner's answers included), else what its Name proves under S5
    (quickbooks_figures.names_of: a Name with no ":" is a customer only on a sale; on a Bill it's a payee). A line
    nobody can tie to a customer is (None, None) (the PR #154 round-2 review, warning 2)."""
    by_row = {r.row: r for r in figures.resolutions}
    out = {}
    for line in report_lines:
        named_customer, named_job = qf.names_of(line)
        r = by_row.get(line.row)
        if r is not None and r.customer is not None:
            job = r.job if r.job is not None else (named_job if named_customer == r.customer else None)
            out[line.row] = (r.customer, job)
        else:
            out[line.row] = (named_customer, named_job)
    return out


def _theirs(whose_line, customer: str, job: str | None) -> bool:
    """A line attributed (attribution()) to this customer, or to this job of it."""
    if not whose_line:
        return False
    line_customer, line_job = whose_line
    return line_customer == customer and (job is None or line_job == job)


def question_for(hold: qf.Hold, questions: tuple, who: dict | None = None,
                 whose: dict | None = None) -> qq.Question | None:
    """The open question in MargenX's own questions that can clear this hold, if there is one. Read only: nothing is
    answered or cleared here.

    For a customer's or job's "no job costs" hold, only a question about that customer's (or job's) own lines can:
    a line question or an account question with one of its lines, or the sub-customers question when its lines name
    jobs. who (owners()) says whose the hold is and whose (attribution(), by row) whose each line is; without them,
    none."""
    def first(*kinds):
        return next((q for q in questions if q.kind in kinds), None)

    if hold.kind == qf.COVERAGE_HOLD:
        return first(qq.COVERAGE)
    if hold.kind == qf.JOB_COSTS_HOLD:
        # J1 is asked last: never offered while any other question is open (the PR #154 review, warning 3).
        return first(qq.JOB_COSTS) if all(q.kind == qq.JOB_COSTS for q in questions) else None
    if hold.kind == qf.NO_JOB_COSTS_HOLD:
        if not who or hold not in who or not whose:
            return None
        customer, job = who[hold]
        for q in questions:
            if q.kind == qq.LINE and _theirs(whose.get(q.row), customer, job):
                return q
            if q.kind == qq.ACCOUNT and any(_theirs(whose.get(entry[0]), customer, job) for entry in q.entries):
                return q
        jobs = first(qq.JOBS)
        if jobs is not None and any(c == customer and j is not None for c, j in whose.values()):
            return jobs  # whether its lines are jobs waits on the sub-customers question
        return None
    if hold.row is None:
        return first(qq.NO_FILTER) if hold.reason == qf.NO_FILTER_YET else None
    if hold.report == "Profit and Loss Detail":
        for q in questions:
            if (q.kind == qq.LINE and q.row == hold.row) or (
                    q.kind == qq.ACCOUNT and any(entry[0] == hold.row for entry in q.entries)):
                return q
        return first(qq.JOBS)  # whose line it is waits on the sub-customers question
    return None


def fix_for(hold: qf.Hold, questions: tuple, who: dict | None = None, whose: dict | None = None) -> str:
    """Where a hold can be cleared: HERE (an open question in MargenX's own questions can clear it), ABOVE (a "no job
    costs" hold no question is known to clear, while cost questions are still open: answering them may), SECOND_REPORT
    (the one-report rule: add the Sales by Customer Detail) or QUICKBOOKS (only a change in QuickBooks can). Nothing is
    answered or cleared here: this only points the owner at the question that already exists."""
    if question_for(hold, questions, who, whose) is not None:
        return HERE
    if hold.kind == qf.JOB_COSTS_HOLD and any(q.kind == qq.JOB_COSTS for q in questions):
        return LAST
    if hold.kind == qf.NO_JOB_COSTS_HOLD and any(q.kind in (qq.JOBS, qq.ACCOUNT, qq.LINE) for q in questions):
        return ABOVE
    if hold.row is None and hold.kind == "" and hold.reason == qf.ONE_REPORT:
        return SECOND_REPORT
    return QUICKBOOKS


def own_reasons(figs: dict, questions: tuple = (), who: dict | None = None,
                whose: dict | None = None) -> list[tuple[str, str]]:
    """One job's (or customer's) own reasons, from the holds on its own figures: each in plain words, once, with the
    held amount in front as "What's missing" shows it, lines first, then what applies to the whole report; each with
    where it can be fixed (fix_for)."""
    found: dict[str, str] = {}
    report_wide: dict[str, str] = {}
    for key in ("sales", "job_costs", "profit_after_job_costs"):
        for hold in figs[key].holds:
            text = plain(hold.reason)
            if hold.row is not None:
                shown = money(hold.amount)
                text = text.replace(f" ({shown})", "")
                prefix = "" if hold.report == "Profit and Loss Detail" else f"{hold.report}: "
                text = f"{shown} held · {prefix}{text}"
                found.setdefault(text, fix_for(hold, questions, who, whose))
            else:
                report_wide.setdefault(text, fix_for(hold, questions, who, whose))
    return [*found.items(), *report_wide.items()]


def wrong_html(figs: dict, questions: tuple = (), who: dict | None = None, whose: dict | None = None) -> str:
    """The "What's wrong?" panel: this job's (or customer's) own reasons, then how to fix each kind."""
    reasons = own_reasons(figs, questions, who, whose)
    if not reasons:
        return ""
    groups = [(HERE, f'<b class="fixh">{FIX_HERE}</b> answer the questions about it above, in MargenX. '
                     f'<a href="#{QUESTIONS_ANCHOR}">Go to the questions ↑</a>'),
              (ABOVE, escape(FIX_ABOVE)), (LAST, escape(FIX_LAST)), (SECOND_REPORT, escape(FIX_SECOND_REPORT)),
              (QUICKBOOKS, escape(FIX_QUICKBOOKS))]
    out = []
    for where, how in groups:
        mine = [text for text, fix in reasons if fix == where]
        if mine:
            items = "".join(f"<li>{escape(text)}</li>" for text in mine)
            out.append(f'<ul>{items}</ul><div class="fix">{how}</div>')
    return f'<div class="wrong"><b>What\'s wrong</b>{"".join(out)}</div>'


def _breakdown(figs: dict) -> str:
    """Sales, job costs and profit after job costs, each with its own status."""
    rows = []
    for label, key in (("Sales", "sales"), ("Job costs", "job_costs"),
                       ("Profit after job costs", "profit_after_job_costs")):
        total = ' class="tot"' if key == "profit_after_job_costs" else ""
        rows.append(f'<tr{total}><td>{label}<span class="ts">{status_html(figs[key])}</span></td>'
                    f'<td class="r">{escape(money(figs[key].amount))}</td></tr>')
    return f"<table>{''.join(rows)}</table>"


def _sub(figs: dict) -> str:
    """The small print under a row: the status of every figure on it that isn't final, with what's held."""
    parts = []
    for label, key in (("Sales", "sales"), ("Profit after job costs", "profit_after_job_costs")):
        final, detail = status(figs[key])
        if not final:
            parts.append((label, detail))
    if not parts:
        return ""
    if len(parts) == 2 and parts[0][1] == parts[1][1]:
        parts = [("Sales and profit", parts[0][1])]
    text = " · ".join(f"{label}: {NOT_FINAL} ({detail})" for label, detail in parts)
    return f'<div class="mx-sub">{escape(text)}</div>'


def margin_status_html(sales: qf.Figure, profit: qf.Figure) -> str:
    """The margin card's status, from the two figures it is made of, with their own words from cell(): "Complete"
    when both are; otherwise the "Needs a check" chip and what's held or unknown for each one that isn't final. No
    amount is ever made up for what's missing (the PR #154 review, blocker 1)."""
    parts = []
    for label, figure in (("Profit after job costs", profit), ("Sales", sales)):
        final, detail = status(figure)
        if not final:
            parts.append(f"{label}: {detail}")
    if not parts:
        return f'<span class="mx-chip ok">{FINAL}</span>'
    return f'<span class="mx-chip">{NOT_FINAL}</span> {escape(" · ".join(parts))}'


def _metric_cards(figures: qf.Figures, target: Decimal | None = None) -> str:
    company = figures.company
    sales, profit = company["sales"], company["profit_after_job_costs"]
    # Behind the ⓘ: overhead, other items and the profit after them, each with its own status (plan v7).
    tip_rows = "".join(f'<span class="tr"><span>{escape(label)}<span class="ts">{status_html(company[key])}'
                       f'</span></span><span>{escape(money(company[key].amount))}</span></span>'
                       for key, label in _COMPANY[3:])
    tip = ui.info_tip(f"<b>After overhead and other items</b>{tip_rows}<span class=\"tn\">Profit after job costs is "
                      "sales minus the costs of doing the jobs. Overhead (rent, insurance, office) and other income "
                      "and expenses come after it.</span>", "What's left after overhead")
    share, final = margin(sales, profit)
    # No margin, no colour; below the owner's desired profit margin (compared exactly), red.
    share_cls = ("" if share == "—" else "neg" if ui.below_target(profit.amount, sales.amount, target)
                 else tone(profit))
    if share == "—":
        share_note = f"Sales add up to {money(sales.amount)}, so there's no margin to show"
    else:
        share_note = "After job costs, before overhead"
    unit, groups, lost, maybe = losing(figures)
    complete = [k for k, f in groups.items() if f["profit_after_job_costs"].status == qp.COMPLETE]
    if complete:
        count = f"{len(lost)} of {len(complete)}"
        notes = [] if len(complete) == len(groups) else [f"{unit}s with Complete figures"]
    else:
        count, notes = "—", [f"No {unit} is Complete yet" if groups else f"No {unit}s in this report"]
    if maybe:
        more = " more" if complete else ""
        notes.append(f"{len(maybe)}{more} may have lost money, still need{'s' if len(maybe) == 1 else ''} a check")
    count_cls = "neg" if lost else ("" if maybe or len(complete) != len(groups) or not groups else "pos")
    cards = [
        ui.metric_card("Sales", escape(money(sales.amount)), "", "",  # colour is for profit only
                       f'<div class="st">{status_html(sales)}</div>'),
        ui.metric_card("Profit after job costs", escape(money(profit.amount)), "", tone(profit),
                       f'<div class="st">{status_html(profit)}</div>{tip}'),
        ui.metric_card("Profit margin", escape(share), share_note, share_cls,
                       f'<div class="st">{margin_status_html(sales, profit)}</div>'),
        ui.metric_card(f"{unit.capitalize()}s losing money", count, " · ".join(notes), count_cls),
    ]
    return f'<div class="mx-grid">{"".join(cards)}</div>'


def _job_costs_line(figures: qf.Figures) -> str:
    unit = "job" if figures.jobs_on else "customer"
    if figures.job_costs == qf.JOB_COSTS_ON_JOBS:
        return qf.JOB_COSTS_CONFIRMED
    if figures.job_costs == qf.JOB_COSTS_SOME_OVERHEAD:
        return (f"You said some job costs are booked to overhead, not to their {unit}s, so job costs and profit after "
                "job costs need a check. Profit after overhead includes them.")
    return (f"You haven't confirmed yet that every job cost for these dates is in this report and on its "
            f"{unit}, so job costs and profits need a check.")


def _coverage_line(figures: qf.Figures) -> str:
    return {qf.CONFIRMED: qf.COVERAGE_CONFIRMED, qf.SAID_MISSING: qf.COVERAGE_SAID_MISSING,
            qf.CONTRADICTED: qf.COVERAGE_CONTRADICTED}.get(figures.coverage, qf.COVERAGE_NOT_YET)


def _item(level: str, title: str, detail: str = "") -> str:
    icons = {"loss": "↓", "warn": "!", "info": "i", "ok": "✓"}
    cls = "info" if level == "ok" else level
    detail_html = f'<div class="d">{escape(detail)}</div>' if detail else ""
    return (f'<div class="mx-item"><div class="mx-ico {cls}">{icons[level]}</div><div>'
            f'<div class="t chk">{escape(title)}</div>{detail_html}</div></div>')


def line_id(*identity) -> str:
    """An attention line's id (buttons, Fix it, Reviewed) from what it is about, never from its words: a loss by its
    customer name or (customer, job) key, a held line by its report and row, a report-wide reason by its kind and
    reason. Two lines that read alike never share one (the PR #154 review, blocker 2)."""
    return ui.row_id(repr(identity))


def attention_rows(figures: qf.Figures, questions: tuple = (),
                   whose: dict | None = None) -> list[tuple[ui.AttentionRow, qq.Question | None]]:
    """"What needs your attention": the confirmations (said once: a confirmation not given yet holds the figures, and
    that hold's reason already says so), the Complete losses (business news) and every reason in What's missing, each
    with the open question that can clear it, if any (question_for)."""
    reasons = missing_holds(figures)
    who = owners(figures)
    texts = [text for text, _ in reasons]
    held_kinds = {hold.kind for hold in _holds(figures)}
    rows = []
    for line, done, kind in ((_coverage_line(figures), figures.coverage == qf.CONFIRMED, qf.COVERAGE_HOLD),
                             (_job_costs_line(figures), figures.job_costs == qf.JOB_COSTS_ON_JOBS, qf.JOB_COSTS_HOLD)):
        if done:
            rows.append((ui.AttentionRow(line_id("confirmed", kind), "ok", line), None))
        elif line not in texts and kind not in held_kinds:
            rows.append((ui.AttentionRow(line_id("not confirmed", kind), "warn", line), None))
    unit, groups, lost, _ = losing(figures)
    for k in sorted(lost, key=lambda k: groups[k]["profit_after_job_costs"].amount):
        title = f"{_name(k)} lost {money(-groups[k]['profit_after_job_costs'].amount)} after job costs"
        rows.append((ui.AttentionRow(line_id("loss", k), "loss", title, f"Sales {money(groups[k]['sales'].amount)}, "
                                     f"job costs {money(groups[k]['job_costs'].amount)}.", news=True), None))
    for text, holds in reasons:
        question = next((q for q in (question_for(h, questions, who, whose) for h in holds) if q is not None), None)
        first = holds[0] if holds else None
        identity = (("held", first.report, first.row) if first is not None and first.row is not None
                    else ("report", first.report if first is not None else "", first.kind if first is not None else "",
                          text))
        rows.append((ui.AttentionRow(line_id(*identity), "warn", text), question))
    seen: dict[str, int] = {}
    for row, _ in rows:  # one id per line, always: a repeat (never expected) gets its own
        seen[row.id] = seen.get(row.id, 0) + 1
        if seen[row.id] > 1:
            row.id = line_id(row.id, seen[row.id])
    return rows


def _attention_note(rows: list[ui.AttentionRow]) -> str:
    """The words under the title: what the lines are for, or CHECKS_DONE when nothing is held."""
    return ATTENTION_NOTE if any(r.level == "warn" for r in rows) else CHECKS_DONE


def _attention(figures: qf.Figures) -> str:
    """"What needs your attention (N)", as plain HTML (no buttons): N counts the losses and the reasons; a confirmation
    already given isn't something to do."""
    rows = attention_rows(figures)
    items = [_item(r.level, r.title, r.detail) for r, _ in rows]
    count = sum(1 for r, _ in rows if r.level != "ok")
    return ui.attention_card(items, count, escape(_attention_note([r for r, _ in rows])))


def _attention_box(report, figures: qf.Figures, questions: tuple, cross_check, key: str) -> None:
    """"What needs your attention" in the app: Got it on each loss; Fix it on each reason an open question can clear,
    which asks that very question inside the line (quickbooks_screens: the same widgets, saving and checks as at the
    top, and never in both places at once). When the answer clears the hold, the line is gone on the next run."""
    rows = []
    fixing = qscreens.fixing_in_a_line(report, key)
    clicked = f"attn-{key}-clicked"  # the line whose Fix it was pressed: the question opens under that one
    pairs = attention_rows(figures, questions, attribution(figures, report.lines))
    targets = [r.id for r, q in pairs if q is not None and qscreens.question_id(q) == fixing]
    if fixing is not None and not targets:
        # Another answer cleared the line this question was opened from, but the question is still open: it is asked
        # at the top at once, first, so an open question is never hidden (the PR #154 review, finding 1).
        qscreens.back_to_top(report, key)
        st.rerun()
    under = st.session_state.get(clicked) if st.session_state.get(clicked) in targets else next(iter(targets), None)
    for row, question in pairs:
        if question is not None:
            is_open = row.id == under

            def toggle(question=question, is_open=is_open, row_id=row.id):
                st.session_state[clicked] = row_id
                qscreens.fix(report, key, None if is_open else question)

            def render(question=question):
                qscreens.ask_here(report, question, cross_check, key=key)

            # Two lines can wait on one question (two rows of one account): it opens once, under the line clicked.
            row.fix = (is_open, toggle, render)
        rows.append(row)
    ui.attention_box(rows, f"attn-{key}-{qf.report_fingerprint(report)}", _attention_note(rows))


LINES_SHOWN = 10  # lines behind a customer or a job shown before "See all (N)"


def lines_behind(figures: qf.Figures, lines: dict, customer: str, job: str | None = None) -> str:
    """"The lines behind these numbers": a closed fold inside an open customer (or job), with each line the report
    gave this customer (or job), as figures.resolutions has it: row, date and account when the report shows them,
    the amount, what it was counted as and why. A line still held back says "Held". Nothing is added up here."""
    held = held_lines(figures)
    found = [r for r in figures.resolutions if r.customer == customer and (job is None or r.job == job)]
    if not found:
        return ""
    out = []
    for r in found:
        line = lines.get(r.row)
        where = [f"Row {r.row}"]
        if line is not None and line.date.strip():
            where.append(line.date.strip())
        if line is not None and line.account_path:
            where.append(" › ".join(part.strip() for part in line.account_path))
        counted = "Not counted yet" if r.kind == qf.NOT_RESOLVED else f"Counted as {r.kind}"
        chip = '<span class="mx-chip">Held</span> ' if ("Profit and Loss Detail", r.row) in held else ""
        out.append(f'<div class="mx-line"><div class="m">{escape(" · ".join(where))}</div>'
                   f'<div class="v"><span>{chip}{escape(counted)}</span><b>{escape(money(r.amount))}</b></div>'
                   f'<div class="y">{escape(plain(r.reason))}</div></div>')
    # The label and the arrow sit side by side (a flex row), so the arrow never drops to a line of its own on a phone.
    return (f'<details class="mx-lines"><summary><span class="lbl">The lines behind these numbers ({len(found)})'
            f'</span><span class="arw">›</span></summary>'
            f'{ui.top_rows(out, "lines", top=LINES_SHOWN, see_all=True)}</details>')


def _customers(figures: qf.Figures, questions: tuple, lines: dict | None = None,
               target: Decimal | None = None) -> str:
    groups = figures.customers
    who = owners(figures)
    whose = attribution(figures, (lines or {}).values())
    head = ('<div class="mx-row head"><div class="n">Customer</div><div>Sales</div><div>Profit after job costs</div>'
            '<div>Margin</div></div>')
    rows = []
    for customer, f in sorted(groups.items(), key=lambda item: (-item[1]["profit_after_job_costs"].amount, item[0])):
        sales, profit = f["sales"], f["profit_after_job_costs"]
        share, final = margin(sales, profit)
        checked = sales.status == qp.COMPLETE and profit.status == qp.COMPLETE and f["job_costs"].status == qp.COMPLETE
        chip = "" if checked else (f'<small class="chk">{NOT_FINAL}</small>'
                                   '<span class="mx-wrong">What\'s wrong?</span>')
        jobs = ""
        if figures.jobs_on:
            mine = sorted((k for k in figures.jobs if k[0] == customer), key=lambda k: k[1])
            if mine:
                jobs = '<div class="sub">Its jobs</div><table>' + "".join(
                    f'<tr><td>{escape(k[1])}<span class="ts">{status_html(figures.jobs[k]["profit_after_job_costs"])}'
                    f'</span></td><td class="r">{escape(money(figures.jobs[k]["profit_after_job_costs"].amount))}</td>'
                    "</tr>" for k in mine) + "</table>"
        wrong = "" if checked else wrong_html(f, questions, who, whose)
        rows.append(
            f'<details class="mx-d"><summary><div class="mx-row">'
            f'<div class="n">{escape(customer)}<span class="mx-chev">›</span>{chip}</div>'
            f'<div>{escape(money(sales.amount))}</div>'
            f'<div class="lft {tone(profit)}">{escape(money(profit.amount))}</div>'
            f'<div class="mg {_margin_tone(share, sales, profit, target)}">{escape(share)}</div></div>'
            f'{_sub(f)}</summary>'
            f'<div class="mx-break">{_breakdown(f)}{jobs}{lines_behind(figures, lines or {}, customer)}{wrong}'
            '</div></details>')
    legend = ("" if figures.jobs_on else '<div class="mx-legend">Profit is shown by customer: you haven\'t said that '
              "sub-customers are jobs.</div>")
    return (f'<div class="mx-card"><h3>Customers, by what they leave you</h3>{head}'
            f'{ui.top_rows(rows, "customers")}{legend}</div>')


def _margin_tone(share: str, sales: qf.Figure, profit: qf.Figure, target: Decimal | None) -> str:
    """A margin's colour: none for "—"; red below the owner's desired profit margin (exact); otherwise the profit's
    own colour."""
    if share == "—":
        return "none"  # no margin: never coloured (the PR #154 review, warning 5)
    return "neg" if ui.below_target(profit.amount, sales.amount, target) else tone(profit)


def _jobs(figures: qf.Figures, questions: tuple, lines: dict | None = None, target: Decimal | None = None) -> str:
    rows = []
    who = owners(figures)
    whose = attribution(figures, (lines or {}).values())
    for key, f in sorted(figures.jobs.items(), key=lambda item: (-item[1]["profit_after_job_costs"].amount, item[0])):
        sales, profit = f["sales"], f["profit_after_job_costs"]
        final = all(f[k].status == qp.COMPLETE for k in ("sales", "job_costs", "profit_after_job_costs"))
        _, share_final = margin(sales, profit)
        dot = ("loss" if profit.amount < 0 else "complete") if final else "provisional"
        tag = (f'<span class="mx-tag complete">{FINAL}</span>' if final else
               f'<span class="mx-tag provisional">{NOT_FINAL}</span><span class="mx-wrong">What\'s wrong?</span>')
        number = percent(profit.amount, sales.amount)
        share_html = ("" if number is None else
                      f'<span class="p{" below" if ui.below_target(profit.amount, sales.amount, target) else ""}">'
                      f'{number}% margin{"" if share_final else " so far"}</span>')
        rows.append(
            f'<details class="mx-d"><summary><div class="mx-job"><span class="mx-dot {dot}"></span>'
            f'<div class="w">{escape(key[1])}<span class="mx-chev">›</span> <small>· {escape(key[0])}</small></div>'
            f'<div class="tagc">{tag}</div>'
            f'<div class="a {tone(profit)}">{escape(money(profit.amount))}{share_html}</div></div>{_sub(f)}</summary>'
            f'<div class="mx-break">{_breakdown(f)}{lines_behind(figures, lines or {}, key[0], key[1])}'
            f'{"" if final else wrong_html(f, questions, who, whose)}</div></details>')
    return (f'<div class="mx-card"><h3>Jobs <span style="font-weight:400;font-size:.85rem;color:#5A6F66">'
            f'· click a job to see how it adds up</span></h3>{"".join(rows)}</div>')


def results_screen(report: qp.ProfitAndLossDetail, answers: qf.OwnerAnswers | None = None, cross_check=None, *,
                   questions_key: str | None = None) -> None:
    """The results, in layers, in MargenX's look: the headline, the key figures (each with its status beside it), what
    needs attention (folded away), customers and jobs, and the details. With questions_key (the questions' screen on
    the same page), "What needs your attention" has Fix it and Got it buttons."""
    figures = qf.figures(report, answers, cross_check=cross_check)
    # Which reasons the owner's own questions can clear: read only, nothing is answered here.
    questions = qq.open_questions(report, answers, cross_check).questions
    layout = report.layout
    profit = figures.company["profit_after_job_costs"]
    ui._html(f'<div class="mx-kicker">{escape(layout.company)} · {escape(layout.period)}</div>'
             '<div class="mx-title">Here\'s where your money was made</div>')
    target = ui.target_input()  # the desired profit margin: a margin below it shows in red, nothing else changes
    ok = profit.status == qp.COMPLETE
    ui._html(f'<div class="mx-status{" ok" if ok else ""}"><div class="mx-ico {"info" if ok else "warn"}">'
             f'{"✓" if ok else "!"}</div><div>{escape(headline(report, figures))}</div></div>')
    for warning in figures.warnings:
        st.warning(_md(warning))
    ui._html(_metric_cards(figures, target))
    if questions_key is None:
        ui._html(_attention(figures))
    else:
        _attention_box(report, figures, questions, cross_check, questions_key)
    st.caption(_md(qf.RELIANCE))
    st.caption(_md(qf.JOB_COSTS_RELIANCE))
    if figures.customers:
        ui._html(_customers(figures, questions, {line.row: line for line in report.lines}, target))
    if figures.jobs_on and figures.jobs:
        ui._html(_jobs(figures, questions, {line.row: line for line in report.lines}, target))

    with st.expander("Details: what these figures cover and how each line was counted"):
        # The same figures as tables, each with its status in the same cell (they can be saved as CSV).
        st.markdown("**Your business**")
        st.dataframe(pd.DataFrame(company_rows(figures)), hide_index=True, width="stretch")
        if figures.jobs_on and figures.jobs:
            st.markdown("**By job** (losing money first)")
            st.dataframe(pd.DataFrame(group_rows(figures.jobs, "Customer › Job")), hide_index=True, width="stretch")
        if figures.customers:
            st.markdown("**By customer** (losing money first)")
            st.dataframe(pd.DataFrame(group_rows(figures.customers, "Customer")), hide_index=True, width="stretch")
        st.caption(_md(figures.scope))
        st.dataframe(pd.DataFrame([{
            "Row": r.row, "Amount": money(r.amount), "Counted as": r.kind,
            "Customer": ji.safe_cell(r.customer or ""), "Job": ji.safe_cell(r.job or ""),
            "Why": ji.safe_cell(plain(r.reason)),
        } for r in figures.resolutions]), hide_index=True, width="stretch")
