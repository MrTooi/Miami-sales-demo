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


# -- The results screen, in MargenX's look (the demo's cards and rows), with this shop's own figures. ---------------
# Every value from a file (company, customer and job names, reasons) is HTML-escaped here before it reaches the page,
# and goes out through ui._html (one line, HTML only), never through Markdown.

QUESTIONS_ANCHOR = "mx-questions"  # the questions' place on the page (quickbooks_upload.show puts it there)
FIX_HERE = "You can fix this here:"
FIX_QUICKBOOKS = "Fix it in QuickBooks and export the report again."
FIX_SECOND_REPORT = ("Add the Sales by Customer Detail for the same dates, next to your Profit and Loss Detail, so "
                     "MargenX can check the sales.")
HERE, QUICKBOOKS, SECOND_REPORT = "here", "quickbooks", "second report"
ATTENTION_NOTE = ("Each figure marked \"Needs a check\" waits on one of these. Answer the questions, or fix the report "
                  "in QuickBooks and export it again.")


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


def fix_for(hold: qf.Hold, questions: tuple) -> str:
    """Where a hold can be cleared: HERE (an open question in MargenX's own questions can clear it), SECOND_REPORT (the
    one-report rule: add the Sales by Customer Detail) or QUICKBOOKS (only a change in QuickBooks can). Nothing is
    answered or cleared here: this only points the owner at the question that already exists."""
    kinds = {q.kind for q in questions}
    if hold.kind == qf.COVERAGE_HOLD:
        return HERE if qq.COVERAGE in kinds else QUICKBOOKS
    if hold.kind == qf.JOB_COSTS_HOLD:
        return HERE if qq.JOB_COSTS in kinds else QUICKBOOKS
    if hold.kind == qf.NO_JOB_COSTS_HOLD:
        # Costs not sorted yet (an account's use, or a line's job) are counted once those questions are answered.
        return HERE if kinds & {qq.ACCOUNT, qq.LINE, qq.JOBS} else QUICKBOOKS
    if hold.row is None:
        if hold.reason == qf.NO_FILTER_YET:
            return HERE if qq.NO_FILTER in kinds else QUICKBOOKS
        if hold.reason == qf.ONE_REPORT:
            return SECOND_REPORT
        return QUICKBOOKS
    if hold.report == "Profit and Loss Detail":
        for q in questions:
            if (q.kind == qq.LINE and q.row == hold.row) or (
                    q.kind == qq.ACCOUNT and any(entry[0] == hold.row for entry in q.entries)):
                return HERE
        if qq.JOBS in kinds:
            return HERE  # whose line it is waits on the sub-customers question
    return QUICKBOOKS


def own_reasons(figs: dict, questions: tuple = ()) -> list[tuple[str, str]]:
    """One job's (or customer's) own reasons, from the holds on its own figures: each in plain words, once, with the
    held amount in front as "What's missing" shows it, lines first, then what applies to the whole report; each with
    where it can be fixed (fix_for)."""
    lines: dict[str, str] = {}
    report_wide: dict[str, str] = {}
    for key in ("sales", "job_costs", "profit_after_job_costs"):
        for hold in figs[key].holds:
            text = plain(hold.reason)
            if hold.row is not None:
                shown = money(hold.amount)
                text = text.replace(f" ({shown})", "")
                prefix = "" if hold.report == "Profit and Loss Detail" else f"{hold.report}: "
                text = f"{shown} held · {prefix}{text}"
                lines.setdefault(text, fix_for(hold, questions))
            else:
                report_wide.setdefault(text, fix_for(hold, questions))
    return [*lines.items(), *report_wide.items()]


def wrong_html(figs: dict, questions: tuple = ()) -> str:
    """The "What's wrong?" panel: this job's (or customer's) own reasons, then how to fix each kind."""
    reasons = own_reasons(figs, questions)
    if not reasons:
        return ""
    groups = [(HERE, f'<b class="fixh">{FIX_HERE}</b> answer the questions about it above, in MargenX. '
                     f'<a href="#{QUESTIONS_ANCHOR}">Go to the questions ↑</a>'),
              (SECOND_REPORT, escape(FIX_SECOND_REPORT)), (QUICKBOOKS, escape(FIX_QUICKBOOKS))]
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


def _metric_cards(figures: qf.Figures) -> str:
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
    share_cls = "" if share == "—" else tone(profit)  # no margin, no colour
    if share == "—":
        share_note = f"Sales add up to {money(sales.amount)}, so there's no margin to show"
    else:
        share_note = "After job costs, before overhead" + ("" if final else " · sales or job costs still need a check")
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
        ui.metric_card("Profit margin", escape(share), share_note, share_cls),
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


def _attention(figures: qf.Figures) -> str:
    """"What needs your attention (N)": the two confirmations, the Complete losses and every reason in What's missing.
    N counts the losses and the reasons; a confirmation already given isn't something to do."""
    reasons = missing(figures)
    held_kinds = {hold.kind for hold in _holds(figures)}
    statuses = []
    for line, done, kind in ((_coverage_line(figures), figures.coverage == qf.CONFIRMED, qf.COVERAGE_HOLD),
                             (_job_costs_line(figures), figures.job_costs == qf.JOB_COSTS_ON_JOBS, qf.JOB_COSTS_HOLD)):
        # A confirmation not given yet holds the figures, and that hold's reason (below) already says so: each is
        # said once. A line with nothing behind it in the list is still shown.
        if done:
            statuses.append(_item("ok", line))
        elif line not in reasons and kind not in held_kinds:
            statuses.append(_item("warn", line))
    unit, groups, lost, _ = losing(figures)
    losses = [_item("loss", f"{_name(k)} lost {money(-groups[k]['profit_after_job_costs'].amount)} after job costs",
                    f"Sales {money(groups[k]['sales'].amount)}, job costs {money(groups[k]['job_costs'].amount)}.")
              for k in sorted(lost, key=lambda k: groups[k]["profit_after_job_costs"].amount)]
    held = [_item("warn", reason) for reason in reasons]
    count = len(losses) + len(held) + sum('"mx-ico warn"' in item for item in statuses)
    note = escape(ATTENTION_NOTE) if held else escape(CHECKS_DONE)
    return ui.attention_card([*statuses, *losses, *held], count, note)


def _customers(figures: qf.Figures, questions: tuple) -> str:
    groups = figures.customers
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
        wrong = "" if checked else wrong_html(f, questions)
        rows.append(
            f'<details class="mx-d"><summary><div class="mx-row">'
            f'<div class="n">{escape(customer)}<span class="mx-chev">›</span>{chip}</div>'
            f'<div>{escape(money(sales.amount))}</div>'
            f'<div class="lft {tone(profit)}">{escape(money(profit.amount))}</div>'
            f'<div class="mg {"" if share == "—" else tone(profit)}">{escape(share)}</div></div>{_sub(f)}</summary>'
            f'<div class="mx-break">{_breakdown(f)}{jobs}{wrong}</div></details>')
    legend = ("" if figures.jobs_on else '<div class="mx-legend">Profit is shown by customer: you haven\'t said that '
              "sub-customers are jobs.</div>")
    return (f'<div class="mx-card"><h3>Customers, by what they leave you</h3>{head}'
            f'{ui.top_rows(rows, "customers")}{legend}</div>')


def _jobs(figures: qf.Figures, questions: tuple) -> str:
    rows = []
    for key, f in sorted(figures.jobs.items(), key=lambda item: (-item[1]["profit_after_job_costs"].amount, item[0])):
        sales, profit = f["sales"], f["profit_after_job_costs"]
        final = all(f[k].status == qp.COMPLETE for k in ("sales", "job_costs", "profit_after_job_costs"))
        _, share_final = margin(sales, profit)
        dot = ("loss" if profit.amount < 0 else "complete") if final else "provisional"
        tag = (f'<span class="mx-tag complete">{FINAL}</span>' if final else
               f'<span class="mx-tag provisional">{NOT_FINAL}</span><span class="mx-wrong">What\'s wrong?</span>')
        number = percent(profit.amount, sales.amount)
        share_html = ("" if number is None else
                      f'<span class="p">{number}% margin{"" if share_final else " so far"}</span>')
        rows.append(
            f'<details class="mx-d"><summary><div class="mx-job"><span class="mx-dot {dot}"></span>'
            f'<div class="w">{escape(key[1])}<span class="mx-chev">›</span> <small>· {escape(key[0])}</small></div>'
            f'<div class="tagc">{tag}</div>'
            f'<div class="a {tone(profit)}">{escape(money(profit.amount))}{share_html}</div></div>{_sub(f)}</summary>'
            f'<div class="mx-break">{_breakdown(f)}{"" if final else wrong_html(f, questions)}</div></details>')
    return (f'<div class="mx-card"><h3>Jobs <span style="font-weight:400;font-size:.85rem;color:#5A6F66">'
            f'· click a job to see how it adds up</span></h3>{"".join(rows)}</div>')


def results_screen(report: qp.ProfitAndLossDetail, answers: qf.OwnerAnswers | None = None, cross_check=None) -> None:
    """The results, in layers, in MargenX's look: the headline, the key figures (each with its status beside it), what
    needs attention (folded away), customers and jobs, and the details."""
    figures = qf.figures(report, answers, cross_check=cross_check)
    # Which reasons the owner's own questions can clear: read only, nothing is answered here.
    questions = qq.open_questions(report, answers, cross_check).questions
    layout = report.layout
    profit = figures.company["profit_after_job_costs"]
    ui._html(f'<div class="mx-kicker">{escape(layout.company)} · {escape(layout.period)}</div>'
             '<div class="mx-title">Here\'s where your money was made</div>')
    ok = profit.status == qp.COMPLETE
    ui._html(f'<div class="mx-status{" ok" if ok else ""}"><div class="mx-ico {"info" if ok else "warn"}">'
             f'{"✓" if ok else "!"}</div><div>{escape(headline(report, figures))}</div></div>')
    for warning in figures.warnings:
        st.warning(_md(warning))
    ui._html(_metric_cards(figures))
    ui._html(_attention(figures))
    st.caption(_md(qf.RELIANCE))
    st.caption(_md(qf.JOB_COSTS_RELIANCE))
    if figures.customers:
        ui._html(_customers(figures, questions))
    if figures.jobs_on and figures.jobs:
        ui._html(_jobs(figures, questions))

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
