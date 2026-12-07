"""MargenX: recognising a supported QuickBooks Online report, step 2 of the plan in issue #128.

Two reports, each exported from QuickBooks Online with "Export to Excel", on the accrual basis:
**Profit and Loss Detail** (the sales source, Alex's decisions of 2026-10-26 and 2026-11-04) and, from
step 5a, **Sales by Customer Detail** (the cross-check, S4). A file is recognised only when it is exactly
the layout seen on 2026-10-26 (issue #128, "Layouts seen"):

- Excel row 1: the company name, alone in column A.
- Row 2: the title "Profit and Loss Detail", alone in column A.
- Row 3: the period, such as "January 1-October 26, 2026", alone in column A. Sales by Customer
  Detail may also say "All Dates" (seen in its export); Profit and Loss Detail may not (not seen).
- Row 4: empty. Any other line there (a filter, a currency, an extra header detail) isn't in the
  layout seen, so the file isn't recognised.
- Row 5: the column names. Column A has no name; the others are only names from the layout seen.
- Then the report's own rows, and at the end a footer such as "Accrual Basis Monday, October 26,
  2026 07:04 PM GMTZ", which gives the basis. A cash-basis or missing basis isn't recognised.

Anything else fails closed: the file is refused with a plain reason, and nothing from it is used (S2).

Recognising a report never counts anything. A recognised report is read by its own flow on the upload
page (quickbooks_upload, the switch-on of issue #128); job_intake, the reader for plain lists, still
refuses it and every look-alike.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

import quickbooks_rules as qr

PROFIT_AND_LOSS_DETAIL = qr.PROFIT_AND_LOSS_DETAIL
SALES_BY_CUSTOMER_DETAIL = qr.SALES_BY_CUSTOMER_DETAIL
ALL_DATES = "All Dates"

# Column names of Profit and Loss Detail in the layout seen (after column A, which has no name).
# Required: the columns a line needs. Optional: columns seen in the layout that MargenX never uses
# for money; they may be left out of the export (for example Location or Class, which QuickBooks
# shows only for companies that track them). Any other column isn't in the layout seen.
PNL_REQUIRED_COLUMNS = ("Transaction date", "Transaction type", "Num", "Name", "Amount")
PNL_OPTIONAL_COLUMNS = ("Location", "Class full name", "Description", "Item split account", "Balance")
# Sales by Customer Detail, in the layout seen. Quantity and Sales price are optional: they are only ever
# checks on a line's Amount, never money themselves.
SBCD_REQUIRED_COLUMNS = ("Transaction date", "Transaction type", "Num", "Amount")
SBCD_OPTIONAL_COLUMNS = ("Product/Service full name", "Description", "Quantity", "Sales price", "Balance")
# What each report's checks need: its required and optional columns, and whether "All Dates" was seen.
REPORT_RULES = {
    PROFIT_AND_LOSS_DETAIL: (PNL_REQUIRED_COLUMNS, PNL_OPTIONAL_COLUMNS, False),
    SALES_BY_CUSTOMER_DETAIL: (SBCD_REQUIRED_COLUMNS, SBCD_OPTIONAL_COLUMNS, True),
}

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTH = "(" + "|".join(MONTHS) + ")"
# "January 1-October 26, 2026" (seen), and the same across two years: "November 1, 2025-October 31, 2026".
PERIOD_ONE_YEAR = re.compile(rf"{_MONTH} (\d{{1,2}})-{_MONTH} (\d{{1,2}}), (\d{{4}})")
PERIOD_TWO_YEARS = re.compile(rf"{_MONTH} (\d{{1,2}}), (\d{{4}})-{_MONTH} (\d{{1,2}}), (\d{{4}})")
# "Accrual Basis Monday, October 26, 2026 07:04 PM GMTZ" (seen). Only the time zone seen, "GMTZ", is
# accepted; any other form (an offset such as "GMT-04:00") isn't the layout seen and is refused. The date
# and time say when the report was run; only the basis is used, but every part must be real.
FOOTER = re.compile(rf"(Accrual|Cash) Basis ({'|'.join(WEEKDAYS)}), {_MONTH} (\d{{1,2}}), (\d{{4}}) "
                    r"(\d{1,2}):(\d{2}) (AM|PM) GMTZ")


@dataclass(frozen=True)
class ReportLayout:
    """A report whose layout passed every check. Nothing in it is counted yet."""
    company: str
    period: str  # as written in row 3
    period_start: date | None  # None only for "All Dates" (Sales by Customer Detail)
    period_end: date | None
    basis: str  # "Accrual": the only basis recognised for now
    footer: str  # as written
    footer_row: int  # Excel row number
    header_row: int  # Excel row number of the column names (5)
    columns: dict[str, int]  # column name -> position (0 = column A)
    body: tuple[tuple[int, tuple[str, ...]], ...]  # every non-empty row between the column names and the footer
    report: str = PROFIT_AND_LOSS_DETAIL  # which report it is

    def in_period(self, when: date) -> bool:
        """True when a date is inside the report's period ("All Dates" holds every date)."""
        if self.period_start is None or self.period_end is None:
            return True
        return self.period_start <= when <= self.period_end


ProfitAndLossDetailLayout = ReportLayout  # the name steps 2-4 used


@dataclass(frozen=True)
class Recognition:
    """What a file was recognised as. layout is set only when problems is empty."""
    report: str  # the report the file claims to be (its title)
    layout: ReportLayout | None
    problems: tuple[str, ...]  # plain reasons the file isn't exactly the layout MargenX knows


def _clean(text: str) -> str:
    """Repeated or odd spaces never change what a cell says ("Profit  and Loss Detail")."""
    return " ".join((text or "").split())


def _alone_in_column_a(cells: list[str] | tuple[str, ...]) -> str | None:
    """The text of a row that holds one filled cell, in column A; None for any other row."""
    filled = [i for i, c in enumerate(cells) if c and c.strip()]
    return _clean(cells[0]) if filled == [0] else None


def claimed_report(signs: list[str]) -> str | None:
    """The supported report a file's title claims to be (one of the QuickBooks signs found above its lines),
    or None: the file then gets that report's checks, and their plain reasons, rather than the general
    refusal."""
    for report in REPORT_RULES:
        if any(qr._text(sign) == qr._text(f"the title '{report}'") for sign in signs):
            return report
    return None


def claims_profit_and_loss_detail(signs: list[str]) -> bool:
    return claimed_report(signs) == PROFIT_AND_LOSS_DETAIL


def _date(year: str, month: str, day: str) -> date | None:
    try:
        return date(int(year), MONTHS.index(month) + 1, int(day))
    except ValueError:
        return None


def _period(text: str, all_dates_allowed: bool = False) -> tuple[date | None, date | None] | str:
    """The report's dates from row 3, or the plain reason they can't be read."""
    if all_dates_allowed and text == ALL_DATES:
        return None, None
    one, two = PERIOD_ONE_YEAR.fullmatch(text), PERIOD_TWO_YEARS.fullmatch(text)
    if one:
        start_month, start_day, end_month, end_day, year = one.groups()
        start, end = _date(year, start_month, start_day), _date(year, end_month, end_day)
    elif two:
        start_month, start_day, start_year, end_month, end_day, end_year = two.groups()
        start, end = _date(start_year, start_month, start_day), _date(end_year, end_month, end_day)
    else:
        return (f"row 3 says '{text}', which isn't a date range MargenX can read (the layout it knows says, for "
                "example, 'January 1-October 26, 2026')")
    if start is None or end is None:
        return f"row 3 says '{text}', which isn't a real date range"
    if start > end:
        return f"row 3 says '{text}', which starts after it ends"
    return start, end


# A cash-basis export (the trial names it to the owner with what to do: quickbooks_upload.is_cash_basis).
CASH_BASIS = "it's a cash-basis report, and MargenX knows only the accrual-basis layout"


def _footer(text: str) -> tuple[str, str | None]:
    """(basis, problem) for the report's last line."""
    found = FOOTER.fullmatch(text)
    if not found:
        return "", ("the last line isn't the basis line MargenX knows (for example 'Accrual Basis Monday, "
                    f"October 26, 2026 07:04 PM GMTZ'); it says '{qr._shown(text)}'")
    basis, weekday, month, day, year, hour, minute, _ = found.groups()
    run_on = _date(year, month, day)
    if run_on is None or WEEKDAYS[run_on.weekday()] != weekday or not (1 <= int(hour) <= 12 and int(minute) < 60):
        return "", f"the last line, '{qr._shown(text)}', doesn't hold a real date and time"
    if basis == "Cash":
        return "", CASH_BASIS
    return basis, None


def recognise_profit_and_loss_detail(table: list[tuple[int, list[str]]], *, is_xlsx: bool) -> Recognition:
    """Check a file against the Profit and Loss Detail layout seen (see the module docstring)."""
    return recognise(table, is_xlsx=is_xlsx, report=PROFIT_AND_LOSS_DETAIL)


def recognise_sales_by_customer_detail(table: list[tuple[int, list[str]]], *, is_xlsx: bool) -> Recognition:
    """Check a file against the Sales by Customer Detail layout seen (see the module docstring)."""
    return recognise(table, is_xlsx=is_xlsx, report=SALES_BY_CUSTOMER_DETAIL)


def recognise(table: list[tuple[int, list[str]]], *, is_xlsx: bool, report: str) -> Recognition:
    """Check a file against one supported report's layout seen.

    table: every non-empty row of the file with its row number, as job_intake reads it. Every
    problem found is listed, so the owner sees all of them at once.
    """
    required_columns, optional_columns, all_dates_allowed = REPORT_RULES[report]
    problems: list[str] = []
    if not is_xlsx:
        problems.append("it's a CSV file, and MargenX knows only the Excel version of this report")
    rows = dict(table)

    company = _alone_in_column_a(rows.get(1, ()))
    if not company:
        problems.append("row 1 should hold only the company name, in column A")
    if _alone_in_column_a(rows.get(2, ())) != report:
        problems.append(f"row 2 should hold only the title '{report}', in column A")
    period_text = _alone_in_column_a(rows.get(3, ()))
    period: tuple[date | None, date | None] | str = "row 3 should hold only the report's dates, in column A"
    if period_text:
        period = _period(period_text, all_dates_allowed)
    if isinstance(period, str):
        problems.append(period)
    if 4 in rows:
        problems.append(f"row 4 should be empty, but it holds '{qr._shown(' '.join(c for c in rows[4] if c.strip()))}'. "
                        "Extra lines above the column names (for example a filter or a currency) aren't in the "
                        "layout MargenX knows")

    columns: dict[str, int] = {}
    header = rows.get(5)
    if header is None:
        problems.append("row 5 should hold the column names")
    else:
        names = list(header)
        while names and not names[-1].strip():
            names.pop()
        if not names or names[0].strip():
            problems.append("column A of row 5 should have no name, as in the layout MargenX knows")
        known = required_columns + optional_columns
        for position, raw in enumerate(names[1:], start=1):
            name = _clean(raw)
            if not name:
                problems.append(f"the column in {_letter(position)} has no name")
            elif name not in known:
                problems.append(f"it has a column MargenX doesn't know: '{qr._shown(name)}'")
            elif name in columns:
                problems.append(f"the column '{name}' appears twice")
            else:
                columns[name] = position
        missing = [name for name in required_columns if name not in columns]
        if missing:
            problems.append("it's missing the column" + ("s " if len(missing) > 1 else " ")
                            + ", ".join(f"'{m}'" for m in missing))
        width = len(names)
        for number, cells in table:
            extra = [i for i, c in enumerate(cells) if i >= width and c.strip()]
            if number > 5 and extra:
                problems.append(f"row {number} has a value in column {_letter(extra[0])}, which has no name")
                break

    basis, footer_text, footer_row = "", "", 0
    after_header = [(n, cells) for n, cells in table if n > 5]
    if not after_header:
        problems.append("there is nothing below the column names")
    else:
        footer_row, last = after_header[-1]
        footer_text = _alone_in_column_a(last) or ""
        if not footer_text:
            problems.append("the last line should be the basis line (for example 'Accrual Basis Monday, October 26, "
                            "2026 07:04 PM GMTZ'), alone in column A, so MargenX can't tell whether it's accrual or cash")
        else:
            basis, problem = _footer(footer_text)
            if problem:
                problems.append(problem)
        for number, cells in after_header[:-1]:
            basis_line = next((_clean(c) for c in cells if qr.BASIS_FOOTER.match(_clean(c))), "")
            if basis_line:  # in any column, not only the first filled cell
                problems.append(f"row {number} looks like a second basis line ('{qr._shown(basis_line)}')")
        if len(after_header) < 2:
            problems.append("it has no rows between the column names and the basis line")

    if problems:
        return Recognition(report, None, tuple(dict.fromkeys(problems)))
    start, end = period  # type: ignore[misc]
    layout = ReportLayout(
        company=company, period=period_text, period_start=start, period_end=end, basis=basis, footer=footer_text,
        footer_row=footer_row, header_row=5, columns=columns,
        body=tuple((n, tuple(cells)) for n, cells in after_header[:-1]), report=report)
    return Recognition(report, layout, ())


def _letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


# QuickBooks reports in a layout MargenX knows are read by their own flow (quickbooks_upload, issue #128); this
# reason is for every other file that looks like a QuickBooks report, which the reader for plain lists refuses (S2).
# No refusal promises that exporting again will work (the PR #134 review): a layout MargenX doesn't know yet may come
# out the same way again.
NOT_USED = "nothing from this file was used."
PLAIN_LIST = ("You can upload a Profit and Loss Detail exported to Excel on the accrual basis, or a "
              "plain list with one row per sale or cost, with columns such as Date, Customer, Job and Amount.")


def quickbooks_refusal(table: list[tuple[int, list[str]]], title_lines: int, *, is_xlsx: bool) -> str | None:
    """The plain reason a QuickBooks file is refused, or None for any other file (S2).

    Says what made MargenX think the file came from QuickBooks, and what to upload instead.
    - A Profit and Loss Detail or Sales by Customer Detail file gets its own checks: it is either
      recognised, or told exactly how it differs from the layout MargenX knows. A recognised one is read
      by its own flow on the upload page (quickbooks_upload); this reader for plain lists still refuses it.
    - "Transaction List by Customer" mixes invoices with customer payments: never a sales file.
    - Any other QuickBooks look-alike is refused, naming the sign that was found.
    """
    signs = qr.quickbooks_signs(table, title_lines)
    if not signs:
        return None
    claimed = claimed_report(signs)
    if claimed:
        found = recognise(table, is_xlsx=is_xlsx, report=claimed)
        if found.layout:
            layout = found.layout
            return (f"This is the {claimed} report for {layout.company} ({layout.period}, "
                    f"{layout.basis.lower()} basis). MargenX reads it as a bookkeeping report, never as a list of "
                    f"sales or costs, so {NOT_USED}")
        shown = found.problems[:3]
        more = len(found.problems) - len(shown)
        return (f"This looks like a bookkeeping report (it has the title '{claimed}'), but it isn't "
                "exactly in the layout MargenX knows: " + "; ".join(shown) + (f" (and {more} more)" if more else "")
                + f", so {NOT_USED} If you changed this report's settings in your bookkeeping software (columns, "
                "filters or basis), "
                "export it again with its standard settings; otherwise MargenX can't read this version of the report "
                f"yet. {PLAIN_LIST}")
    if any(qr.TRANSACTION_LIST.match(sign.removeprefix("the title '")) for sign in signs if sign.startswith("the title")):
        return ("This looks like a \"Transaction List by Customer\" report. It mixes invoices with "
                "customer payments, and its totals add both together, so it can't be used as a sales file "
                "(and it has no costs). Nothing from this file was used. " + PLAIN_LIST)
    sign = signs[0]
    reason = (f"This looks like a bookkeeping report (it has {sign}), and MargenX can't read this kind of report "
              f"yet, so {NOT_USED} {PLAIN_LIST}")
    if not sign.startswith("the title"):
        # Says what to change without asking the owner to delete anything (the PR #134 review), and never
        # suggests relabelling a real subtotal (the PR #136 review).
        if sign.startswith("the column"):
            which = "those columns" if sign.startswith("the columns") else "that column"
            reason += (f" If this file isn't a bookkeeping report, rename {which} and upload it again: bookkeeping "
                       "software uses the same words.")
        else:
            reason += (" If this file isn't a bookkeeping report, upload a list of the sales or costs themselves, "
                       "one per row, without total or summary rows.")
    return reason
