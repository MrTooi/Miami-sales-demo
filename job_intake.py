"""MargenX step 1: job-level CSV intake with a "what's missing" report.

One CSV at a time (invoices or costs). MargenX works out the file type, column
mapping and date format, applies them only when they are unambiguous, and asks the
owner otherwise; every row is then either accepted or rejected with a plain reason.
Nothing is silently dropped, repaired, coerced or guessed, and cell text is
always data (spreadsheet formulas are never evaluated). This step reports gaps
only; it does not calculate profit (build step 3, docs/MVP_SPEC.md).
"""
from __future__ import annotations

import csv
import functools
import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

import quickbooks_layouts as qlayouts
from finance_engine import MAX_MONEY, money

KINDS = ("invoices", "costs")

# field -> (label, required)
FIELDS: dict[str, dict[str, tuple[str, bool]]] = {
    "invoices": {
        "invoice_id": ("Invoice number", True),
        "date": ("Invoice date", True),
        "customer": ("Customer", True),
        "amount": ("Amount", True),
        "job_id": ("Job number", False),
        "description": ("Description", False),
    },
    "costs": {
        "date": ("Date", True),
        "vendor": ("Vendor / payee", True),
        "amount": ("Amount", True),
        "cost_id": ("Bill / reference number", False),
        "job_id": ("Job number", False),
        "cost_type": ("Cost type (materials, labor, outsourced...)", False),
        "memo": ("Memo / description", False),
    },
}

# Normalized header words that suggest a field. A unique match is applied (and shown,
# and changeable); two plausible columns for the same field are always asked about.
SYNONYMS: dict[str, tuple[str, ...]] = {
    "invoice_id": ("invoice id", "invoice", "invoice no", "invoice number", "invoice num", "num", "no", "number", "doc number"),
    "cost_id": ("bill id", "bill", "bill no", "bill number", "reference", "ref", "ref no", "num", "number"),
    "date": ("date", "invoice date", "bill date", "txn date", "transaction date"),
    "customer": ("customer", "customer name", "client", "client name", "name", "bill to"),
    "vendor": ("vendor", "vendor name", "payee", "supplier", "name"),
    # Never balances: an open/outstanding balance is what's still owed, not what was billed.
    # Line-level and document-level amounts both count, so a file with "Line Amount" and
    # "Invoice Total" has two candidates and the owner is asked which one each row uses.
    "amount": ("amount", "total", "amt", "amount usd", "amt usd", "total amount", "invoice total", "bill total",
               "line amount", "line total", "item amount", "item total", "line amt", "extended amount"),
    "job_id": ("job", "job id", "job no", "job number", "job num", "project", "project id", "work order", "wo"),
    "description": ("description", "memo", "item", "service", "product service"),
    "cost_type": ("cost type", "type", "category", "account", "expense type"),
    "memo": ("memo", "description", "note", "notes"),
}

DATE_FORMATS = {
    "YYYY-MM-DD": "%Y-%m-%d",
    "MM/DD/YYYY": "%m/%d/%Y",
    "DD/MM/YYYY": "%d/%m/%Y",
}

# Whole cost types (after any "Parent:" account prefix) that are labor. Only an exact match
# counts, so "Non-labor", "No labor" or "Labor fees" never confirm labor. Shared with job_profit.
LABOR_TYPES = {
    "labor", "labour", "wages", "payroll", "direct labor", "direct labour", "contract labor", "contract labour",
    "labor costs", "labour costs", "job labor", "shop labor", "production labor", "installation labor",
    "install labor", "design labor", "salaries and wages", "wages and salaries", "payroll expenses",
}


def cost_type_name(cost_type: str | None) -> str:
    """A cost type reduced to its own name: the part after any "Parent:" account prefix, in
    lower case, punctuation as spaces ("Cost of Goods Sold:Job Labor" -> "job labor")."""
    return re.sub(r"[^a-z0-9]+", " ", (cost_type or "").split(":")[-1].lower()).strip()


def is_labor(cost_type: str | None) -> bool:
    """True only when the whole type is a recognized labor name."""
    return cost_type_name(cost_type) in LABOR_TYPES


# Header words that point to one kind of file. "bill to" (an invoice field) is
# removed before looking for the cost word "bill".
INVOICE_WORDS = {"invoice", "invoices", "customer", "client", "sales", "sold"}
COST_WORDS = {"vendor", "payee", "supplier", "expense", "expenses", "purchase", "bill", "bills"}
# Evidence that a file really is bills/expenses; "payee" alone also fits bank statements.
STRONG_COST_WORDS = (COST_WORDS - {"payee"}) | {"cost", "costs"}
# Words typical of bank or card statements, whose rows are cash movements, not costs.
BANK_WORDS = {"deposit", "deposits", "withdrawal", "withdrawals", "debit", "debits", "credit", "credits",
              "transfer", "transfers", "balance", "posted", "statement", "check", "cheque"}
# Words that make an invoice-shaped file plausibly a payments/deposits export, where
# "Amount" may be money received rather than the amount billed. ("Payment terms" is
# an ordinary invoice field and is removed before checking.)
PAYMENT_WORDS = {"deposit", "deposits", "payment", "payments", "payout", "payouts", "settlement", "settlements",
                 "transfer", "transfers", "withdrawal", "withdrawals", "debit", "debits", "received", "receipt"}
# Any of these in an invoice- or cost-shaped file means it may be a payments, payouts
# or bank export, so the owner is asked what it is.
CASH_MOVEMENT_WORDS = PAYMENT_WORDS | BANK_WORDS
# Headers describing what's still owed, never the amount billed.
BALANCE_WORDS = {"balance", "due", "outstanding", "owed", "unpaid", "remaining", "open"}
# Headers describing money paid, received or moved ("Payment Amount", "Amount Paid"),
# never the amount billed.
# "Credit" columns are bank credits (money in); credit or refund lines on invoices are
# negative amounts in the ordinary amount column, which stays accepted.
PAID_WORDS = PAYMENT_WORDS | {"paid", "credit", "credits"}
# Headers holding a whole invoice's or bill's total. Repeated on every line of a
# multi-line document, they can't be counted per line.
# Headers that say the amount belongs to one line of an invoice or bill.
LINE_AMOUNTS = {"line amount", "line total", "item amount", "item total", "line amt", "extended amount"}
# The owner's answers when an amount column's name doesn't say which it is.
AMOUNT_SCOPES = ("line", "document")
DOCUMENT_TOTALS = {"invoice total", "bill total", "invoice amount", "bill amount", "invoice total amount",
                   "bill total amount", "total invoice", "total bill"}

# Columns whose cells say what kind of transaction a row is ("Type: Payment").
TYPE_HEADERS = {"type", "transaction type", "txn type", "trans type", "entry type", "document type", "doc type"}
# Words that signal money moving. A row type containing one is never guessed at: it must be
# exactly a known cash-movement type (not a line) or exactly a known fee type (a cost);
# anything else ("Payout net of fees") is unclear and rejected as possibly missing money.
ROW_CASH_WORDS = {"payment", "payments", "deposit", "deposits", "transfer", "transfers", "payout", "payouts",
                  "settlement", "settlements", "withdrawal", "withdrawals", "receipt", "received"}
# Whole row types that are cash movements, not sales or costs. ("Check" is an ordinary way to
# pay an expense, and credit memos are legitimate negative invoice lines, so neither is here.)
CASH_MOVEMENT_TYPES = {
    "payment", "payments", "deposit", "deposits", "bank deposit", "transfer", "transfers", "bank transfer",
    "funds transfer", "payout", "payouts", "settlement", "settlements", "withdrawal", "withdrawals", "receipt",
    "received", "receive payment", "received payment", "payment received", "customer payment", "invoice payment",
    "bill payment", "bill payment check", "bill payment credit card", "bill pmt check", "bill pmt cc",
    "bank credit", "credit card payment", "loan payment",
}
# Whole row types that are fees for moving money: ordinary costs.
FEE_TYPES = {
    "bank service charge", "bank service charges", "payment processing fee", "payment processing fees", "processing fee", "processing fees", "merchant fee",
    "merchant fees", "transfer fee", "transfer fees", "payout fee", "payout fees", "wire fee", "wire fees",
    "bank fee", "bank fees", "bank charges", "service charge", "service charges", "transaction fee",
    "transaction fees", "credit card fees", "card processing fees", "deposit fee", "deposit fees",
}
# Whole row types that are sales lines. In a sales file, a "Type" column value must be one of
# these (or a known cash movement, which is left out): anything else, such as a fee, a bank
# credit or an estimate, is never counted as a sale.
# Whole credit-memo types: allowed sales lines, but only with a negative amount (see intake).
CREDIT_MEMO_TYPES = {"credit memo", "credit memos", "credit note", "credit notes"}
INVOICE_LINE_TYPES = {"invoice", "invoices", "sale", "sales", "sales receipt", "sales receipts"} | CREDIT_MEMO_TYPES
# Account parents that hold sales or income, never costs ("Income:Revenue").
SALES_ACCOUNT_PARENTS = {"income", "revenue", "sales", "other income", "sales income", "operating income"}
# Words that make an account name an expense even when it mentions sales, revenue or income
# ("Sales commissions", "Income tax", "Cost of sales", "Sales tax expense").
EXPENSE_ACCOUNT_WORDS = {"tax", "taxes", "expense", "expenses", "cost", "costs", "commission", "commissions",
                         "marketing", "promotion", "promotions", "travel", "salaries", "wages"}
# Words of balance-sheet accounts: buying stock, owing money or holding cash is not spending it
# on a job ("Inventory Asset", "Sales Tax Payable", "Accounts Payable", "Undeposited Funds",
# "Cash", "Checking", "Savings", "Petty Cash").
BALANCE_SHEET_WORDS = {"asset", "assets", "payable", "payables", "receivable", "receivables", "undeposited",
                       "liability", "liabilities", "equity", "loan", "loans", "prepaid", "accrued", "deferred",
                       "accumulated", "cash", "checking", "savings", "petty"}
# Inventory names, and the parent-account words that make them a cost ("Cost of Goods Sold:Inventory").
INVENTORY_TYPES = {"inventory", "inventory purchases", "stock", "stock purchases"}
COST_PARENT_WORDS = {"cost", "costs", "cogs", "expense", "expenses"}


def _is_income_account(name: str) -> bool:
    """An income account name ("Sales of Product Income", "Product Sales", "Sales Revenue",
    "Services Income"), never a cost; names with an expense word ("Sales commissions", "Income
    tax", "Cost of sales") are expenses."""
    words = set(name.split())
    if name in SALES_ACCOUNT_PARENTS:
        return True
    return bool(words & {"income", "revenue", "revenues", "sales"}) and not words & EXPENSE_ACCOUNT_WORDS


# Columns naming the account a sales line is posted to. When a sales file has one, a line counts as a
# sale only when that account is plainly income: an invoice posted to Cost of Goods Sold or to an
# expense, a balance-sheet account, unapplied cash or other income is never a sale (issue #128, S1).
# ("Split" columns name the other side of the entry, so they are never read as the line's account.)
ACCOUNT_HEADERS = {"account", "account name", "income account", "gl account", "ledger account"}
NOT_SALES_ACCOUNT_WORDS = EXPENSE_ACCOUNT_WORDS | COST_PARENT_WORDS | BALANCE_SHEET_WORDS | {"unapplied", "other"}


def _not_a_sales_account(cells: tuple[str, ...], headers: list[str]) -> str | None:
    """The account text (or "(blank)") when a sales line's account column doesn't show plain income."""
    for i, h in enumerate(headers):
        if _norm(h) not in ACCOUNT_HEADERS:
            continue
        parts = [_norm(part) for part in cells[i].split(":")]
        if not any(parts) or any(set(part.split()) & NOT_SALES_ACCOUNT_WORDS for part in parts) \
                or not any(_is_income_account(part) for part in parts):
            return cells[i].strip() or "(blank)"
    return None


# Sales-document names that don't establish an incurred cost when used as a cost category.
SALES_DOCUMENT_TYPES = INVOICE_LINE_TYPES | {"income", "revenue", "sales income", "estimate", "estimates"}
# Whole cost types for card purchases: ordinary expenses, though they mention "credit"/"debit".
# A bare "Credit Card" or "Debit Card" is the card's account (a balance), not a purchase.
CARD_CHARGE_TYPES = {
    "credit card charge", "credit card charges", "credit card expense", "credit card purchase",
    "debit card charge", "debit card purchase",
}
# Whole transaction types that are posted costs. In a costs file, a "Type"-style column that is
# not the cost category must hold one of these (or a fee, card charge or known cash movement):
# anything else, such as an estimate or a purchase order, is not an incurred cost.
COST_LINE_TYPES = {
    "bill", "bills", "vendor bill", "expense", "expenses", "check", "checks", "cheque", "cheques", "purchase",
    "purchases", "cash expense", "cash purchase",
}
# Words that make any cost type a document that isn't a posted cost (an estimate, a quote, an order).
NON_POSTING_WORDS = {"estimate", "estimates", "quote", "quotes", "quotation", "proposal", "po", "order", "orders",
                     "draft"}
# Words that, in a cost file's type, mean money moving, a bank or a credit. Such a type must be
# exactly a known cash movement, fee or card charge; otherwise it is never guessed at.
SUSPECT_COST_TYPE_WORDS = ROW_CASH_WORDS | {"credit", "credits", "bank", "ach", "wire", "refund", "refunds",
                                            "debit", "debits"}
# Description/memo/type text marking a summary row rather than a line of its own.
SUMMARY_LABELS = {"subtotal", "sub total", "total", "invoice total", "bill total", "grand total", "total due",
                  "amount due", "balance due", "total amount"}

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
MAX_FILE_BYTES = 5_000_000
# Excel files are zip archives: their unpacked size is limited too, so a small file can't hide a huge one.
MAX_XLSX_UNPACKED_BYTES = 50_000_000
MAX_ROWS = 50_000
MAX_COLUMNS = 100
# An Excel number is written out in full only up to this many digits before or after the decimal point.
MAX_NUMBER_DIGITS = 20
# Report exports put title lines above the column names. The column names are looked for within this
# many non-empty lines at the top. (A QuickBooks report is refused before that: _refuse_quickbooks.)
MAX_TITLE_LINES = 12


class IntakeError(ValueError):
    """The file as a whole can't be read; nothing was imported."""


@dataclass
class IntakeResult:
    kind: str
    total_rows: int
    accepted: list[dict] = field(default_factory=list)
    # {"row": n, "reasons": [...], "values": {field: value}, "cells": original cells}
    rejected: list[dict] = field(default_factory=list)
    mapped_fields: tuple[str, ...] = ()
    headers: tuple[str, ...] = ()
    # Report layout lines proven not to be a sale or cost (_layout_rows): a total row that equals
    # the rows above it, a heading closed by its own total, and the report's footer. Listed with
    # their reason, never counted, and never treated as missing money.
    # {"row": n, "cells": original cells, "reason": ...}
    skipped: list[dict] = field(default_factory=list)


def _norm(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", header.lower()).strip()


@dataclass(frozen=True)
class Record:
    """One CSV record exactly as it appears in the file. Metadata never mixes with cells."""
    row: int  # spreadsheet row number (header = row 1)
    cells: tuple[str, ...]


def _is_blank_line(cells: list[str]) -> bool:
    # Only a truly empty line parses to no cells. Anything else, including "",
    # spaces or a line of separators (",,"), is a record and gets validated.
    return not cells


def read_csv(data: bytes) -> tuple[list[str], list[Record]]:
    """Parse CSV bytes into headers and records, refusing anything ambiguous."""
    table = _csv_rows(data)
    _refuse_quickbooks(table, is_xlsx=False)
    headers = list(table[0][1])  # kept exactly as written, so exports round-trip
    _check_headers(headers)
    return headers, [Record(number, tuple(cells)) for number, cells in table[1:]]


def _check_headers(headers: list[str]) -> None:
    if len(headers) < 2:
        raise IntakeError("Only one column was found. The file may use a separator other than commas.")
    if any(not h.strip() for h in headers):
        raise IntakeError("A column has no header name. Every column needs a header.")
    if len({h.strip().lower() for h in headers}) != len(headers):
        raise IntakeError("Two columns have the same header name.")


def _csv_rows(data: bytes) -> list[tuple[int, list[str]]]:
    """Every non-empty CSV record with its spreadsheet row number."""
    if len(data) > MAX_FILE_BYTES:
        raise IntakeError(f"File is larger than {MAX_FILE_BYTES // 1_000_000} MB; split it or contact us.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise IntakeError("File isn't UTF-8 text. Re-export it as 'CSV UTF-8' and upload again.") from exc
    if not text.strip():
        raise IntakeError("File is empty.")
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        # Row numbers are record numbers as a spreadsheet shows them (header = row 1),
        # counted before empty lines are skipped. A quoted cell spanning several text
        # lines is still one row, so this can differ from a text editor's line number.
        table = [(number, row) for number, row in enumerate(reader, start=1) if not _is_blank_line(row)]
    except csv.Error as exc:
        raise IntakeError(f"File isn't valid CSV ({exc}). Check for unbalanced quotes.") from exc
    if not table:
        raise IntakeError("File is empty.")
    return table


def read_file(name: str, data: bytes) -> tuple[list[str], list[Record], list[str]]:
    """Read a CSV or Excel (.xlsx) file into headers, records and plain notes on how it was read.

    A file that looks like a QuickBooks report is refused first (issue #128, S2). Other report
    exports may have title lines above the column names: these are found and skipped, and a note
    says which lines were skipped. A column whose name is blank in such a report gets a visible
    placeholder name. Anything else unclear is refused.
    """
    is_xlsx = name.lower().endswith(".xlsx")
    if not (is_xlsx or name.lower().endswith(".csv")) or is_xlsx != data.startswith(b"PK\x03\x04"):
        raise IntakeError("The file's name and contents don't match (an Excel file must end in .xlsx, a CSV file "
                          "in .csv). Export it again as CSV or Excel (.xlsx).")
    table = _xlsx_rows(data) if is_xlsx else _csv_rows(data)
    _refuse_quickbooks(table, is_xlsx=is_xlsx)
    start = _header_row(table)
    notes = []
    if start:
        # A line of only separators (",,,,") above the column names holds nothing, so it is skipped
        # like an empty line; the note counts it.
        titles = [next(c.strip() for c in cells if c.strip()) for _, cells in table[:start] if any(c.strip() for c in cells)]
        empty = start - len(titles)
        skipped = [f"{n} {what} line{'s' if n != 1 else ''}" for n, what in ((len(titles), "title"), (empty, "empty")) if n]
        notes.append(f"Skipped {' and '.join(skipped)} above the column names"
                     + (f": {' / '.join(titles)}." if titles else "."))
    headers = list(table[start][1])  # kept exactly as written, as read_csv does
    while headers and not headers[-1].strip():  # empty trailing columns (common in Excel)
        headers.pop()
    unnamed = [i for i, h in enumerate(headers) if not h.strip()]
    if unnamed and start:
        # Reports leave some column names blank (for example the column holding customer names
        # and "Total for" rows). It gets a placeholder so it can still be chosen by hand.
        for i in unnamed:
            headers[i] = f"(no name, column {_column_letter(i)})"
        notes.append("Columns without a name got a placeholder name: "
                     + ", ".join(headers[i] for i in unnamed) + ".")
    _check_headers(headers)
    width = len(headers)
    records = []
    for number, cells in table[start + 1:]:
        if len(cells) > width and not any(c.strip() for c in cells[width:]):
            cells = cells[:width]  # only empty cells past the last named column
        records.append(Record(number, tuple(cells)))
    return headers, records, notes


def _refuse_quickbooks(table: list[tuple[int, list[str]]], *, is_xlsx: bool) -> None:
    """A file that looks like a QuickBooks report is refused before anything is read from it: this
    reader can't tell an invoice under Cost of Goods Sold from a sale (issue #128, S2). A recognised
    Profit and Loss Detail or Sales by Customer Detail is refused here too: the upload page sends it to
    its own reader first (quickbooks_upload), so it never reaches this one."""
    refusal = qlayouts.quickbooks_refusal(table, MAX_TITLE_LINES, is_xlsx=is_xlsx)
    if refusal:
        raise IntakeError(refusal)


def _column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _header_row(table: list[tuple[int, list[str]]]) -> int:
    """Where the column names are: the first line with two or more filled cells, none of them a
    number or a date, when every line above it is a title (one filled cell at most). If the lines
    above don't look like titles, the first line is taken, as in a plain export. A line above the
    column names that holds an amount or a date may be money, so it refuses the file instead of
    being skipped as a title."""
    for position, (_, cells) in enumerate(table[:MAX_TITLE_LINES + 1]):
        filled = [c.strip() for c in cells if c.strip()]
        if len(filled) >= 2:
            if position and all(not _looks_like_data(c) for c in filled):
                for number, above in table[:position]:
                    title = next((c.strip() for c in above if c.strip()), None)
                    if title is not None and _looks_like_data(title):
                        raise IntakeError(f"Row {number}, above the column names, holds '{title}', which looks like "
                                          "an amount or a date, not a title. Remove it or export the file again.")
                return position
            return 0
    return 0


# Anything written like a number, valid money or not: 12.345, .50, (45.00), 1.2E3, 15%, $ 1 250.
NUMBER_LIKE = re.compile(r"(?i)^[\s$+\-(]*[\d.][\d\s.,]*(e[+-]?\d+)?\)?\s*%?$")
# An amount inside text: "$500", "Paid 12.50".
AMOUNT_IN_TEXT = re.compile(r"\$\s*\d|\d\.\d")


def _looks_like_data(text: str) -> bool:
    """True unless the text is plainly words: no letters at all, a number (valid money or not), a
    date, or an amount inside the text. Such a cell may be money, so it is never taken for a
    title, a column name or a heading."""
    text = text.strip()
    return (not any(c.isalpha() for c in text) or bool(NUMBER_LIKE.match(text)) or bool(AMOUNT_IN_TEXT.search(text))
            or any(_parse_date(text, fmt) for fmt in DATE_FORMATS.values()))


def _xlsx_rows(data: bytes) -> list[tuple[int, list[str]]]:
    """Every non-empty row of an Excel file's only sheet (see _xlsx_sheet)."""
    return _xlsx_sheet(data)[1]


def _xlsx_sheet(data: bytes) -> tuple[str, list[tuple[int, list[str]]]]:
    """The name of an Excel file's only sheet, and every non-empty row of it, as text, with its Excel
    row number.

    Every number MargenX uses is rebuilt from the exact text stored in the file (openpyxl's own
    intermediate float is discarded), then checked by the same strict money and date rules as a CSV. A
    value with more than two decimals is refused, never rounded. A formula with no saved result,
    or a cell showing an error (#REF!, #N/A ...), refuses the whole file: its value isn't known,
    so it is never read as blank.
    """
    if len(data) > MAX_FILE_BYTES:
        raise IntakeError(f"File is larger than {MAX_FILE_BYTES // 1_000_000} MB; split it or contact us.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            # Python's zip reader also stops at each part's stated size, so a part can't unpack
            # to more than this by under-stating its size.
            if sum(info.file_size for info in archive.infolist()) > MAX_XLSX_UNPACKED_BYTES:
                raise IntakeError("This Excel file unpacks to more than 50 MB. Export a shorter date range.")
        from openpyxl import load_workbook

        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except IntakeError:
        raise
    except Exception as exc:
        raise IntakeError("This Excel file can't be opened. Export it again as Excel (.xlsx) or as CSV.") from exc
    try:
        filled = []
        for sheet in book.worksheets:
            rows = []
            with sheet._get_source() as source:
                parser = _exact_cell_parser()(source, sheet._shared_strings, data_only=True, epoch=book.epoch,
                                              date_formats=book._date_formats, timedelta_formats=book._timedelta_formats)
                last_row = 0
                for number, row in parser.parse():
                    if number > MAX_ROWS:
                        raise IntakeError(f"This Excel file has more than {MAX_ROWS:,} rows. Export a shorter date range.")
                    # Excel writes rows, and cells within a row, in order, each once. A file that
                    # repeats or reorders them could hide one value behind another, so it is refused.
                    if number <= last_row:
                        raise IntakeError(f"Row {number} appears twice or out of order in this Excel file, so which "
                                          "values belong to it can't be told. Export it again from the program it came from.")
                    last_row, last_column = number, 0
                    values = {}
                    for cell in row:
                        if cell["row"] != number or cell["column"] <= last_column:
                            raise IntakeError(f"A cell in row {number} appears twice, out of order or outside its row in "
                                              "this Excel file, so its value can't be trusted. Export it again from the "
                                              "program it came from.")
                        last_column = cell["column"]
                        if cell["value"] in (None, ""):
                            continue
                        if cell["column"] > MAX_COLUMNS:
                            raise IntakeError(f"This Excel file has more than {MAX_COLUMNS} columns.")
                        values[cell["column"]] = _cell_text(cell["value"], f"{_column_letter(cell['column'] - 1)}{number}")
                    cells = [values.get(column, "") for column in range(1, max(values, default=0) + 1)]
                    while cells and not cells[-1].strip():
                        cells.pop()
                    if cells:
                        rows.append((number, cells))
            if rows:
                filled.append((sheet.title, rows))
    except IntakeError:
        raise
    except Exception as exc:
        raise IntakeError("This Excel file can't be opened. Export it again as Excel (.xlsx) or as CSV.") from exc
    finally:
        book.close()
    if not filled:
        raise IntakeError("File is empty.")
    if len(filled) > 1:
        raise IntakeError("This Excel file has data on more than one sheet. Export one report per file, or save "
                          "the sheet you need as CSV.")
    title, rows = filled[0]
    width = max(len(cells) for _, cells in rows)
    return title, [(number, cells + [""] * (width - len(cells))) for number, cells in rows]


# The time part of an ISO date that is exactly midnight: 00:00, 00:00:00, 00:00:00.000, Z or +00:00.
MIDNIGHT = re.compile(r"00:00(?::00(?:\.0+)?)?(?:Z|[+-]00:?00)?")


class _Unavailable(str):
    """A cell whose value isn't in the file: a formula never calculated, or an error like #REF!."""


@functools.cache
def _exact_cell_parser():
    from openpyxl.worksheet._reader import WorkSheetParser
    from openpyxl.xml.constants import SHEET_MAIN_NS

    formula_tag, value_tag = f"{{{SHEET_MAIN_NS}}}f", f"{{{SHEET_MAIN_NS}}}v"

    class ExactCellParser(WorkSheetParser):
        """openpyxl's sheet reader, except that a number is rebuilt from the exact text stored in
        the file: openpyxl still makes its own float inside super().parse_cell, but that result is
        discarded, so MargenX never uses it. A missing formula result or an error is kept visible
        instead of reading as blank. Relies on openpyxl's private reader: recheck on any upgrade
        (openpyxl is pinned in requirements.txt) and rerun tests/test_file_reading.py."""

        def parse_cell(self, element):
            cell = super().parse_cell(element)
            # A formula's saved result is its <v>. An empty one is a real result only for text ("str":
            # =IF(..., "")); for a number, true/false or error it means no result was saved.
            saved = element.find(value_tag)
            if element.find(formula_tag) is not None and (saved is None or not saved.text and element.get("t") != "str"):
                cell["value"] = _Unavailable("a formula with no saved result")
            elif cell["data_type"] == "e":
                cell["value"] = _Unavailable(f"an error ({cell['value']})")
            elif cell["data_type"] == "n" and cell["value"] is not None:
                cell["value"] = Decimal(element.findtext(value_tag).strip())
            elif cell["data_type"] == "d" and element.get("t", "n") == "n":
                # A date stored as a day count: openpyxl converts it through a float, which could round
                # a tiny time of day away. Only a whole day is a date; anything else keeps its stored
                # number, which no date check accepts.
                stored = Decimal(element.findtext(value_tag).strip())
                if stored != stored.to_integral_value():
                    cell["value"] = stored
            elif cell["data_type"] == "d" and cell["value"] is not None:
                # A date written as text (t="d"): openpyxl drops part of a fraction of a second, so the
                # stored text is checked. Any time of day other than midnight keeps the stored text,
                # which no date check accepts.
                stored = element.findtext(value_tag).strip()
                time = stored.partition("T")[2]
                if time and not MIDNIGHT.fullmatch(time):
                    cell["value"] = stored
            return cell

    return ExactCellParser


def _cell_text(value, where: str = "") -> str:
    """One Excel cell as text, without rounding. Dates become YYYY-MM-DD (never ambiguous)."""
    if isinstance(value, _Unavailable):
        raise IntakeError(f"Cell {where} holds {value}, so its value isn't known. Open the file in Excel, check "
                          "that cell and save it again (Excel saves every formula's result), or export it as CSV.")
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise IntakeError(f"Cell {where} holds '{value}', which isn't a number Excel can show.")
        if value.adjusted() > MAX_NUMBER_DIGITS or value.as_tuple().exponent < -MAX_NUMBER_DIGITS:
            # Written out in full, 1E1000000000 would be a billion characters. Kept in its short stored
            # form instead, which no money or date check accepts, so the row is rejected with a reason.
            return str(value)
        return format(value, "f")  # the stored digits exactly: 1.2345E3 -> "1234.5", 12.50 stays "12.50"
    if isinstance(value, float):
        # Numbers are read as Decimal above; a float here would already be rounded, so it is refused.
        raise IntakeError(f"Cell {where} couldn't be read exactly. Export the file as CSV instead.")
    if isinstance(value, datetime):
        if (value.hour, value.minute, value.second, value.microsecond) != (0, 0, 0, 0):
            return value.isoformat(sep=" ")  # a time of day isn't a date: refused by the date check
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _suggest(headers: list[str], kind: str) -> tuple[dict[str, str | None], dict[str, list[str]]]:
    if kind not in KINDS:
        raise ValueError(f"Unknown file type: {kind}")
    normalized = {h: _norm(h) for h in headers}
    used: set[str] = set()
    mapping: dict[str, str | None] = {}
    ambiguous: dict[str, list[str]] = {}
    for fld in FIELDS[kind]:
        candidates = [_norm(fld.replace("_", " ")), *SYNONYMS.get(fld, ())]
        matches = [h for h, n in normalized.items() if n in candidates and h not in used]
        if len(matches) > 1:
            # Two plausible columns for any field (e.g. "Customer" and "Client", "Job" and
            # "Project", "Amount" and "Total"): never pick one silently; the owner is asked.
            mapping[fld] = None
            ambiguous[fld] = matches
            continue
        mapping[fld] = matches[0] if matches else None
        if matches:
            used.add(matches[0])
    return mapping, ambiguous


def suggest_mapping(headers: list[str], kind: str) -> dict[str, str | None]:
    """Field -> header where exactly one column fits; None where none or several do."""
    return _suggest(headers, kind)[0]


def ambiguous_columns(headers: list[str], kind: str) -> dict[str, list[str]]:
    """Field -> the competing columns, for every field left unmapped because several columns fit."""
    return _suggest(headers, kind)[1]


def validate_mapping(mapping: dict[str, str | None], headers: list[str], kind: str) -> list[str]:
    """Problems with the confirmed mapping; an empty list means it can be used."""
    problems = []
    for fld, (label, required) in FIELDS[kind].items():
        header = mapping.get(fld)
        if required and not header:
            problems.append(f"Choose which column is the {label}.")
        if header and header not in headers:
            problems.append(f"Column '{header}' for {label} isn't in the file.")
    chosen = [h for h in mapping.values() if h]
    for header in {h for h in chosen if chosen.count(h) > 1}:
        problems.append(f"Column '{header}' is used for more than one field.")
    unknown = set(mapping) - set(FIELDS[kind])
    if unknown:
        problems.append("Unknown fields: " + ", ".join(sorted(unknown)))
    amount = mapping.get("amount")
    if amount and is_balance_column(amount):
        # Refused even when chosen by hand: what's still owed isn't what was billed.
        what = "invoice" if kind == "invoices" else "bill"
        problems.append(f"'{amount}' looks like a balance still owed, not the amount billed. "
                        f"Choose the column with the {what} or line total.")
    elif amount and is_paid_column(amount):
        # Also refused when chosen by hand: money paid or received is a cash movement,
        # not a sale or a cost (MVP spec), whatever the file was said to be.
        what = "invoice" if kind == "invoices" else "bill"
        problems.append(f"'{amount}' looks like money paid or received, not the amount billed. "
                        f"Choose the column with the {what} or line total.")
    if kind == "costs" and amount and is_document_total(amount) and not mapping.get("cost_id"):
        # Without bill numbers, a bill total repeated on each line of a bill can't be caught.
        problems.append(f"'{amount}' is a whole bill's total. Choose the bill number column too, "
                        "so a total repeated on several lines isn't counted more than once.")
    return problems


def is_balance_column(header: str) -> bool:
    """Headers like "Open Balance", "Amount Due" or "Outstanding" describe what's still owed."""
    return bool(set(_norm(header).split()) & BALANCE_WORDS)


def is_paid_column(header: str) -> bool:
    """Headers like "Payment Amount", "Amount Paid" or "Payout" describe money moved, not billed."""
    return bool(set(_norm(header).split()) & PAID_WORDS)


def is_document_total(header: str) -> bool:
    """Headers like "Invoice Total" hold the whole document's total, not one line's amount."""
    return _norm(header) in DOCUMENT_TOTALS


def suggest_date_format(values: list[str]) -> str | None:
    """The format that reads the most dates, if no other format reads as many; else None.

    For example, a file with "10/31/2026" can only be month-first. When two formats
    read the dates equally well (every date is like "10/01/2026"), the meaning is
    truly ambiguous and the owner is asked. Dates the chosen format can't read are
    rejected with a reason, never reinterpreted.
    """
    tied = _tied_formats(values)
    if not tied:
        return None
    if len(tied) > 1:
        # Formats that read every date as the same day (e.g. only "01/01/2026") make
        # no difference; otherwise the owner is asked.
        readings = [[_parse_date(v, DATE_FORMATS[name]) for v in _clean(values)] for name in tied]
        if any(r != readings[0] for r in readings):
            return None
    # Only when no date is readable solely by another format: a file mixing two
    # conventions (e.g. some dates ISO, some month-first) is asked about, because its
    # ambiguous dates could belong to either.
    chosen = DATE_FORMATS[tied[0]]
    mixed = any(not _parse_date(v, chosen) and any(_parse_date(v, f) for f in DATE_FORMATS.values())
                for v in _clean(values))
    return None if mixed else tied[0]


def _clean(values: list[str]) -> list[str]:
    return [v.strip() for v in values if v and v.strip()]


def _tied_formats(values: list[str]) -> list[str]:
    """The formats that read the most dates (none if no format reads any)."""
    values = _clean(values)
    counts = {name: sum(1 for v in values if _parse_date(v, fmt)) for name, fmt in DATE_FORMATS.items()}
    best = max(counts.values(), default=0)
    return [name for name, n in counts.items() if n == best] if best > 0 else []


def date_question(values: list[str]) -> dict | None:
    """When the date format is ambiguous: one example date and what it means in every tied format.

    Returns {"example": "10/01/2026", "options": {"MM/DD/YYYY": "October 1, 2026", ...}},
    or None when no single date can show every tied format a different meaning
    (the caller then asks for the main format directly).
    """
    tied = _tied_formats(values)
    if len(tied) < 2:
        return None  # nothing to choose between
    for example in _clean(values):
        dates = [_parse_date(example, DATE_FORMATS[name]) for name in tied]
        if all(dates) and len(set(dates)) == len(dates):
            return {"example": example,
                    "options": {name: f"{d:%B} {d.day}, {d.year}" for name, d in zip(tied, dates)}}
    return None


def detect_kind(headers: list[str]) -> str | None:
    """Invoices or costs, worked out from the headers; None when it can't be told apart.

    A kind whose required columns are all recognised wins. If both or neither are
    complete, distinctive header words decide, and a tie returns None.
    """
    def complete(kind: str) -> bool:
        mapping = suggest_mapping(headers, kind)
        return all(mapping[f] for f, (_, required) in FIELDS[kind].items() if required)

    # Ordinary invoice/bill-list phrases are removed first, so they don't look like
    # cash-movement or cost signals: "bill to", "payment terms", "open balance".
    phrases = ("bill to", "payment terms", "open balance")
    normalized = []
    for h in headers:
        text = _norm(h)
        for phrase in phrases:
            text = text.replace(phrase, "")
        normalized.append(text)
    tokens = set(" ".join(normalized).split())
    score = {"invoices": len(tokens & INVOICE_WORDS), "costs": len(tokens & COST_WORDS)}
    full = [k for k in KINDS if complete(k)]
    if len(full) == 2:
        return None  # the headers fit both kinds of file: ask, never guess
    if len(full) == 1 and score[full[0]] >= max(score.values()):
        found = full[0]
    else:
        candidates = full or list(KINDS)
        ranked = sorted(candidates, key=lambda k: score[k], reverse=True)
        if (len(ranked) > 1 and score[ranked[0]] == score[ranked[1]]) or score[ranked[0]] == 0:
            return None
        found = ranked[0]
    if tokens & CASH_MOVEMENT_WORDS:
        # One guard for both file types: payouts, payments, deposits, settlements and
        # transfers are cash movements, not sales or costs (MVP spec), so a file showing
        # those signs is asked about before anything is imported.
        return None
    if found == "costs" and not tokens & STRONG_COST_WORDS:
        # "Date, Payee, Amount" is also what a bank or card statement looks like.
        # Without bill/expense evidence, the owner is asked.
        return None
    return found


def _parse_date(value: str, fmt: str) -> date | None:
    try:
        return datetime.strptime(value.strip(), fmt).date()
    except ValueError:
        return None


def column_values(headers: list[str], records: list[Record], header: str) -> list[str]:
    """The cells of one column, from records whose cell count matches the header."""
    index = headers.index(header)
    return [r.cells[index] for r in records if len(r.cells) == len(headers)]


def _document_key(values: dict[str, str], kind: str) -> tuple[str, ...] | None:
    """Which invoice or bill a line belongs to. Bill numbers are only unique per vendor."""
    if kind == "invoices":
        return (values["invoice_id"],) if values.get("invoice_id") else None
    return (values.get("vendor", ""), values["cost_id"]) if values.get("cost_id") else None


def _possible_document_key(values: dict[str, str], kind: str) -> tuple[str, ...] | None:
    """Like _document_key, but a cost line without a bill number may belong to a bill with the
    same vendor and date, so those lines are grouped for the amount-meaning question."""
    key = _document_key(values, kind)
    if key or kind == "invoices":
        return key
    return (values.get("vendor", ""), _day(values.get("date", "")), "") if values.get("vendor") else None


def _day(text: str) -> str:
    """A date's text without leading zeros, so "10/1/2026" and "10/01/2026" group as one day."""
    return re.sub(r"(?<!\d)0+(?=\d)", "", text.strip())


def _label(key: tuple[str, ...], kind: str) -> str:
    if kind == "invoices":
        return f"invoice {key[0]}"
    return f"bill {key[1]} from {key[0]}" if len(key) == 2 else f"{key[0]} on {key[1]} (no bill number)"


def _lines_per_vendor_day(headers: list[str], records: list[Record], mapping: dict[str, str | None]) -> Counter:
    """Cost lines per (vendor, date), numbered or not, without exact duplicate rows."""
    index = {f: headers.index(h) for f, h in mapping.items() if h and h in headers}
    rows = {r.cells for r in records if len(r.cells) == len(headers) and _is_line(r.cells, headers, mapping)}
    return Counter((cells[index["vendor"]].strip(), _day(cells[index["date"]])) for cells in rows
                   if "vendor" in index and "date" in index and cells[index["vendor"]].strip())


def _lines_per_document(headers: list[str], records: list[Record], mapping: dict[str, str | None],
                        kind: str, key_of=_document_key) -> Counter:
    index = {f: headers.index(h) for f, h in mapping.items() if h and h in headers}
    keys = (key_of({f: r.cells[i].strip() for f, i in index.items()}, kind)
            for r in records if len(r.cells) == len(headers) and _is_line(r.cells, headers, mapping))
    return Counter(k for k in keys if k)


def amount_scope_question(headers: list[str], records: list[Record], mapping: dict[str, str | None],
                          kind: str) -> dict | None:
    """When invoices or bills have several lines and nothing shows whether the amount column is
    each line's amount or the whole document's total, the owner is asked.

    Returns {"label": "invoice INV-1", "lines": 2} for the question's example, or None when no
    question is needed: the column is clearly per line ("Line Amount") or per document ("Invoice
    Total"), or every invoice or bill has one line. The amounts themselves are never taken as
    proof either way (lines of 40 and 60 may sit beside a 100 summary line). Cost lines without
    a bill number are grouped by vendor and date, since they may be lines of one bill.
    """
    amount = mapping.get("amount")
    if not amount or _norm(amount) in LINE_AMOUNTS or is_document_total(amount):
        return None
    records = _without_layout(headers, records, mapping)
    index = {f: headers.index(h) for f, h in mapping.items() if h and h in headers}
    # Exact duplicate rows are rejected anyway, so they don't make a document multi-line.
    amounts: dict[tuple[str, ...], list] = {}
    seen: set[tuple[str, ...]] = set()
    for r in records:
        if len(r.cells) != len(headers) or r.cells in seen or not _is_line(r.cells, headers, mapping):
            continue
        seen.add(r.cells)
        values = {f: r.cells[i].strip() for f, i in index.items()}
        key = _possible_document_key(values, kind)
        if key:
            amounts.setdefault(key, []).append(values.get("amount", ""))
    multi = [(k, v) for k, v in amounts.items() if len(v) > 1]
    if not multi and kind == "costs":
        # A line without a bill number, beside other lines from the same vendor on the same
        # day, may belong to one of their bills: still unresolved, so still asked.
        per_day = _lines_per_vendor_day(headers, records, mapping)
        unresolved = [(k, per_day[k[:2]]) for k in amounts if len(k) == 3 and per_day[k[:2]] > 1]
        if unresolved:
            (vendor, day, _), lines = unresolved[0]
            return {"label": f"{vendor} on {day} (some lines have no bill number)", "lines": lines}
    if not multi:
        return None
    # The example shown is one whose lines repeat one amount, if any: the clearest case.
    key, lines = next(((k, v) for k, v in multi if len(set(v)) == 1), multi[0])
    return {"label": _label(key, kind), "lines": len(lines)}


def _type_columns(headers: list[str], mapping: dict[str, str | None]) -> list[int]:
    """Columns that classify rows: any "Type"-style column, plus the mapped cost type."""
    found = [i for i, h in enumerate(headers) if _norm(h) in TYPE_HEADERS]
    if mapping.get("cost_type") in headers and headers.index(mapping["cost_type"]) not in found:
        found.append(headers.index(mapping["cost_type"]))
    return found


def _cash_movement_type(cells: tuple[str, ...], headers: list[str], mapping: dict[str, str | None]) -> str | None:
    """The row's type text when it is plainly money moving, not a line: at least one type value
    is exactly a known cash movement ("Payment", "Transfer", "Bill Payment (Check)", "Bank
    Credit"), every transaction-type column is filled in and agrees, and the cost category, if
    any, is blank or agrees. Otherwise _unrecognized_type decides ("Invoice" + "Payment", or
    "Payment" with a blank transaction type, is unresolved)."""
    category = headers.index(mapping["cost_type"]) if mapping.get("cost_type") in headers else None
    transaction = [_norm(cells[i]) for i, h in enumerate(headers) if _norm(h) in TYPE_HEADERS and i != category]
    values = transaction + ([_norm(cells[category])] if category is not None and _norm(cells[category]) else [])
    if values and all(v in CASH_MOVEMENT_TYPES for v in values):
        return next(cells[i].strip() for i in _type_columns(headers, mapping) if _norm(cells[i]))
    return None


def _unrecognized_type(cells: tuple[str, ...], headers: list[str], mapping: dict[str, str | None],
                       kind: str) -> str | None:
    """The row's type text (or "(blank)") when it can't be trusted as a line, failing closed.
    Called only for rows that aren't plainly a cash movement, so any cash-movement value found
    here conflicts with another type column ("Invoice" + "Payment") and is unresolved.

    - sales file, any "Type"-style column: must be a recognized sale type; blank is unresolved;
    - costs file, transaction-type column (a "Type"-style column that isn't the cost category):
      must be a posted cost (Bill, Expense, Check...), fee or card charge; blank is unresolved;
    - costs file, cost category: any real category or a blank is fine, unless it names an
      estimate, quote or order, is a cash movement or a sales document ("Invoice", "Sale"), or
      mentions money moving, a bank or a credit without being exactly a known fee or card charge.
    """
    category = headers.index(mapping["cost_type"]) if kind == "costs" and mapping.get("cost_type") in headers else None
    allowed = INVOICE_LINE_TYPES if kind == "invoices" else COST_LINE_TYPES | FEE_TYPES | CARD_CHARGE_TYPES
    for i, h in enumerate(headers):
        text = _norm(cells[i])
        if i == category:
            # Read as an account path ("Parent:Category"): the category's own name decides, and
            # a sales/income parent ("Income:Revenue") is never a cost.
            name = cost_type_name(cells[i])
            parts = [_norm(part) for part in cells[i].split(":")]
            # Every part of the path is checked: an income or balance-sheet account, or an
            # estimate/order, anywhere in it ("Purchase Order:Materials") is never a cost.
            # A part that is exactly a posted-cost type ("Cash Expense", "Cash Purchase") is a cost,
            # though it mentions cash; bare "Cash" or "Checking" is still a bank account.
            if any(_is_income_account(part) or (set(part.split()) & (BALANCE_SHEET_WORDS | NON_POSTING_WORDS)
                                                and part not in COST_LINE_TYPES)
                   for part in parts):
                return cells[i].strip()
            # Money-moving, bank or credit words are checked in every part too ("Transfer:Materials"),
            # except a part that is itself a known fee or card charge ("Operating Expenses:Bank fees").
            if any(part in CASH_MOVEMENT_TYPES or (set(part.split()) & SUSPECT_COST_TYPE_WORDS
                                                   and part not in FEE_TYPES and part not in CARD_CHARGE_TYPES)
                   for part in parts):
                return cells[i].strip()
            if name in SALES_DOCUMENT_TYPES:
                return cells[i].strip()
            # "Inventory" anywhere in the path may be stock still on the shelf (an asset), not used on
            # a job ("Inventory", "Inventory:Materials"): it counts only when another part of the path
            # is a cost account ("Cost of Goods Sold:Inventory").
            inventory = [k for k, part in enumerate(parts) if part in INVENTORY_TYPES]
            if inventory and not any(set(part.split()) & COST_PARENT_WORDS
                                     for k, part in enumerate(parts) if k not in inventory):
                return cells[i].strip()
        elif _norm(h) in TYPE_HEADERS and text not in allowed:
            return cells[i].strip() or "(blank)"
    return None


def sales_file_refusal(headers: list[str], records: list[Record]) -> str | None:
    """The plain reason a file can't be a sales file because it holds payments or deposits, else None.

    A report that mixes sales with payments (QuickBooks' "Transaction List by Customer", an invoice
    list with payment rows) adds the same money in twice, and a payment's type alone never proves it
    can be left out (issue #128, S1 and S9). So the whole file is refused as a sales file instead of
    leaving its payment rows out.
    """
    columns = [i for i, h in enumerate(headers) if _norm(h) in TYPE_HEADERS]
    for rec in records:
        for i in columns:
            if i < len(rec.cells) and _norm(rec.cells[i]) in CASH_MOVEMENT_TYPES:
                return (f"This file mixes sales with payments or deposits (row {rec.row} is "
                        f"'{rec.cells[i].strip()}'). A payment is money received for an invoice, not a new sale, "
                        "so this file can't be used as a sales file and nothing from it was used. Export only "
                        "invoices, sales receipts and credit memos, and upload that file.")
    return None


def _credit_memo(cells: tuple[str, ...], type_columns: list[int]) -> str | None:
    """The row's type text when it is a credit memo or note (singular or plural)."""
    for i in type_columns:
        if _norm(cells[i]) in CREDIT_MEMO_TYPES:
            return cells[i].strip()
    return None


def _summary_label(cells: tuple[str, ...], headers: list[str], mapping: dict[str, str | None]) -> str | None:
    """The row's label when its description, memo, type or cost category says it is a subtotal
    or total (a category is read by its own name, so "Totals:Grand Total" counts too)."""
    columns = [headers.index(mapping[f]) for f in ("description", "memo", "cost_type") if mapping.get(f) in headers]
    category = headers.index(mapping["cost_type"]) if mapping.get("cost_type") in headers else None
    for i in [*columns, *(i for i, h in enumerate(headers) if _norm(h) in TYPE_HEADERS)]:
        # Only the cost category is an account path; "Service: Total" in a description is text.
        name = cost_type_name(cells[i]) if i == category else _norm(cells[i])
        if name in SUMMARY_LABELS:
            return cells[i].strip()
    return None


# A report's total row says "TOTAL", "Total", or "Total for Coastal Bakery" in its first filled cell.
TOTAL_ROW = re.compile(r"(?i)^total(?:\s+for\s+(?P<group>.+?))?:?$")
# The footer accounting reports end with, in full: "Accrual basis Tuesday, October 20, 2026 10:00 AM
# GMT-04:00" (time and time zone optional). Anything else after "Accrual basis" is not a footer.
FOOTER_ROW = re.compile(r"(?i)^(?:accrual|cash) basis (?:mon|tues|wednes|thurs|fri|satur|sun)day,? [a-z]+ \d{1,2},? "
                        r"\d{4}(?: \d{1,2}:\d{2}(?::\d{2})?(?: ?[ap]m)?)?(?: (?:gmt|utc)[+-]\d{1,2}(?::?\d{2})?)?$")


def _total_row(cells: tuple[str, ...], headers: list[str], mapping: dict[str, str | None]):
    """(label, group, amount) when the row is shaped like a report's total row, else None.

    The shape alone is never enough to skip it: its first filled cell says "Total" or "Total for
    ...", in a column nobody chose (a report's unnamed first column, like a heading); its amount
    is filled; every chosen column but the amount (date, customer, job, invoice, ...) is blank,
    even with a number such as job 456; and any other filled cell is a number in a column nobody
    chose. _layout_rows then checks that the amount equals the rows above it.
    """
    filled = [(i, c.strip()) for i, c in enumerate(cells) if c.strip()]
    label = TOTAL_ROW.match(filled[0][1]) if filled else None
    if not label or len(cells) != len(headers) or mapping.get("amount") not in headers:
        return None
    amount_at = headers.index(mapping["amount"])
    chosen = {headers.index(h) for h in mapping.values() if h in headers}
    if filled[0][0] in chosen:
        return None
    try:
        amount = money(cells[amount_at].strip())
        for i, other in filled[1:]:
            if i != amount_at and i in chosen:
                return None
            money(other)
    except ValueError:
        return None
    return filled[0][1], label.group("group"), amount


def _layout_rows(headers: list[str], records: list[Record], mapping: dict[str, str | None]) -> dict[int, str]:
    """Rows of a report's layout that are not a sale or cost, by row number, with the reason.

    A row is skipped only with proof that it holds no line of its own:
    - a total row (see _total_row) whose amount equals the sum of one or more rows directly above it.
      "Total for X" needs a heading "X" above it and must equal exactly the rows under that
      heading; a plain "Total" may go back to the start of the file or to a heading or total row.
    - a heading: a row whose only filled cell is text (not a number or date) in a column nobody
      chose, closed by such a "Total for <its text>". One that is never closed is rejected.
    - the report's footer, in full ("Accrual basis Tuesday, October 20, 2026 10:00 AM"), alone
      in a column nobody chose on the file's last row.
    Every other row, including one that only looks like a total or heading, is checked as usual,
    so anything unclear is rejected and counted as possibly missing money, never skipped.
    """
    if mapping.get("amount") not in headers:
        return {}
    amount_at = headers.index(mapping["amount"])
    chosen = {headers.index(h) for h in mapping.values() if h in headers}
    layout: dict[int, str] = {}
    running = Decimal(0)  # the sum of every row's amount so far (layout rows aren't added)
    seen = 0  # rows counted so far: a total must add up at least one row, so an empty one proves nothing
    # Where a total may start from: the file's start, and just after each heading or total row, as
    # running sum -> the fewest rows seen at a start with that sum. Cleared by a row whose amount
    # can't be read, since a total spanning that row can't be checked.
    starts = {running: seen}
    headings: dict[str, tuple[int, Decimal, int]] = {}  # open heading text -> (row, running sum, rows seen)
    for position, rec in enumerate(records):
        cells = rec.cells
        total = _total_row(cells, headers, mapping)
        if total:
            label, group, amount = total
            # "Total for X" is proven only by the rows under its own heading "X"; a plain "Total" by
            # the rows back to the file's start or to any heading or total row.
            heading = headings.pop(group, None) if group else None
            if group:
                proven = heading is not None and running - heading[1] == amount and seen > heading[2]
            else:
                proven = starts.get(running - amount, seen) < seen
            if proven:
                layout[rec.row] = f"A total row ('{label}'): it equals the rows above it, which are counted instead."
                if heading:
                    layout[heading[0]] = f"A heading ('{group}'), closed by the total row on row {rec.row}."
                starts.setdefault(running, seen)
                continue
        filled = [(i, c.strip()) for i, c in enumerate(cells) if c.strip()]
        # A heading or footer is one cell of text in a column nobody chose (in a report, the column
        # with no name): text in an invoice, customer or other chosen column may be part of a record.
        if len(cells) == len(headers) and len(filled) == 1 and filled[0][0] not in chosen \
                and not _looks_like_data(filled[0][1]):
            text = filled[0][1]
            if FOOTER_ROW.match(text) and position == len(records) - 1:
                layout[rec.row] = f"The report's footer ('{text}'), not a sale or cost."
            else:
                headings[text] = (rec.row, running, seen)
                starts.setdefault(running, seen)
            continue
        seen += 1
        try:
            if len(cells) != len(headers):
                raise ValueError("a row of the wrong width")
            running += money(cells[amount_at].strip()) if cells[amount_at].strip() else Decimal(0)
        except ValueError:
            starts.clear()
            headings.clear()
    return layout


def _without_layout(headers: list[str], records: list[Record], mapping: dict[str, str | None]) -> list[Record]:
    layout = _layout_rows(headers, records, mapping)
    return [r for r in records if r.row not in layout]


def _is_line(cells: tuple[str, ...], headers: list[str], mapping: dict[str, str | None]) -> bool:
    """False for rows rejected on their own (payments/transfers, labeled subtotals), which
    therefore don't make a document multi-line. A report's total and heading rows are taken
    out before this is asked (_without_layout)."""
    return not (_cash_movement_type(cells, headers, mapping) or _summary_label(cells, headers, mapping))


def _per_document_amounts(mapping: dict[str, str | None], question: dict | None, amount_scope: str | None) -> bool:
    return is_document_total(mapping["amount"]) or (question is not None and amount_scope == "document")


def subtotal_questions(headers: list[str], records: list[Record], mapping: dict[str, str | None],
                       kind: str, amount_scope: str | None = None) -> list[dict]:
    """Lines that may be a subtotal: in a document with 3+ lines, a non-zero amount equal to the
    sum of the document's other lines. That can be a summary line (counting it would double the
    document) or a real line that adds up by coincidence, so the owner is asked about each one.
    Rows labeled "Subtotal"/"Total" are not asked about: intake rejects them with a reason.

    Returns [{"row": 4, "label": "invoice INV-1", "amount": "100.00"}, ...]. Applies whenever
    amounts are per line, whether the header says so ("Line Amount") or the owner did.
    """
    if _per_document_amounts(mapping, amount_scope_question(headers, records, mapping, kind), amount_scope):
        return []
    records = _without_layout(headers, records, mapping)
    return [{"row": row, "label": _label(key, kind), "amount": text}
            for row, (key, text) in _subtotal_rows(headers, records, mapping, kind).items()]


def _subtotal_rows(headers: list[str], records: list[Record], mapping: dict[str, str | None],
                   kind: str) -> dict[int, tuple[tuple[str, ...], str]]:
    index = {f: headers.index(h) for f, h in mapping.items() if h and h in headers}
    types = _type_columns(headers, mapping)
    lines: dict[tuple[str, ...], list[tuple[int, object]]] = {}
    seen: set[tuple[str, ...]] = set()
    for r in records:
        if len(r.cells) != len(headers) or r.cells in seen:
            continue
        seen.add(r.cells)
        # Labeled summary rows and cash movements are rejected on their own, so they are
        # neither asked about nor counted among a document's lines.
        if _summary_label(r.cells, headers, mapping) or _cash_movement_type(r.cells, headers, mapping):
            continue
        values = {f: r.cells[i].strip() for f, i in index.items()}
        key = _possible_document_key(values, kind)
        try:
            amount = money(values.get("amount", ""))
        except ValueError:
            continue
        if key:
            lines.setdefault(key, []).append((r.row, amount, values["amount"]))
    found = {}
    for key, rows in lines.items():
        if len(rows) >= 3:
            total = sum(a for _, a, _ in rows)
            found.update({row: (key, text) for row, a, text in rows if a != 0 and a == total - a})
    return found


def intake(headers: list[str], records: list[Record], mapping: dict[str, str | None], kind: str,
           date_format: str, amount_scope: str | None = None,
           subtotals: dict[int, bool] | None = None) -> IntakeResult:
    """Accept or reject every record with a reason. Raises IntakeError if the mapping is unusable.

    amount_scope is the owner's answer to amount_scope_question: "line" (each line's own
    amount) or "document" (the whole invoice's or bill's total, repeated on each line).
    subtotals answers subtotal_questions: row -> True if that line is a subtotal.
    """
    if kind not in KINDS:
        raise IntakeError(f"Unknown file type: {kind}")
    if date_format not in DATE_FORMATS:
        raise IntakeError("Choose the date format used in the file.")
    problems = validate_mapping(mapping, headers, kind)
    if problems:
        raise IntakeError(" ".join(problems))
    if amount_scope not in (None, *AMOUNT_SCOPES):
        raise IntakeError(f"Unknown amount meaning: {amount_scope}")
    refusal = sales_file_refusal(headers, records) if kind == "invoices" else None
    if refusal:
        raise IntakeError(refusal)
    question = amount_scope_question(headers, records, mapping, kind)
    if question and amount_scope is None:
        raise IntakeError(f"Say whether '{mapping['amount']}' is each line's amount or the whole "
                          f"{'invoice' if kind == 'invoices' else 'bill'}'s total.")
    fmt = DATE_FORMATS[date_format]
    index = {f: headers.index(h) for f, h in mapping.items() if h}
    result = IntakeResult(kind=kind, total_rows=len(records), mapped_fields=tuple(index), headers=tuple(headers))
    seen_rows: dict[tuple[str, ...], int] = {}
    # A report's proven total, heading and footer rows are listed as skipped; everything below
    # works on the other rows only.
    if len({r.row for r in records}) != len(records):
        raise IntakeError("Two rows in the file have the same row number, so they can't be told apart.")
    layout = _layout_rows(headers, records, mapping)
    lines = [r for r in records if r.row not in layout]
    # A whole-document total on a document with several lines would be counted once
    # per line, so those lines are rejected until a line amount column is chosen.
    # A column named as a document total groups by invoice or bill number; the owner's
    # "whole total" answer groups the same way the question did.
    total_header = is_document_total(mapping["amount"])
    answered_total = question is not None and amount_scope == "document"
    key_of = _possible_document_key if answered_total and not total_header else _document_key
    per_document = total_header or answered_total
    lines_per_document = _lines_per_document(headers, lines, mapping, kind, key_of) if per_document else Counter()
    types = _type_columns(headers, mapping)
    all_lines = _lines_per_document(headers, lines, mapping, kind, _possible_document_key)
    summaries = Counter(_possible_document_key({f: r.cells[i].strip() for f, i in index.items()}, kind)
                        for r in lines if len(r.cells) == len(headers) and _summary_label(r.cells, headers, mapping))
    per_day = _lines_per_vendor_day(headers, lines, mapping) if answered_total and kind == "costs" else Counter()
    entity = "Invoice" if kind == "invoices" else "Bill"
    candidates = {} if _per_document_amounts(mapping, question, amount_scope) else _subtotal_rows(headers, lines, mapping, kind)
    subtotals = subtotals or {}
    unanswered = [row for row in candidates if row not in subtotals]
    if unanswered:
        raise IntakeError(f"Say whether row {unanswered[0]} is a subtotal or a real line.")

    for rec in records:
        number = rec.row
        if number in layout:
            result.skipped.append({"row": number, "cells": rec.cells, "reason": layout[number]})
            continue
        if len(rec.cells) != len(headers):
            result.rejected.append({"row": number, "cells": rec.cells, "values": {}, "money_missing": True,
                                    "reasons": [f"Row has {len(rec.cells)} cells, header has {len(headers)}."]})
            continue
        values = {f: rec.cells[i].strip() for f, i in index.items()}
        reasons = []
        for fld, (label, required) in FIELDS[kind].items():
            if required and not values.get(fld):
                reasons.append(f"{label} is blank.")
        parsed_date = _parse_date(values["date"], fmt) if values.get("date") else None
        if values.get("date") and parsed_date is None:
            reasons.append(f"Date '{values['date']}' doesn't match {date_format}.")
        amount = None
        if values.get("amount"):
            try:
                amount = money(values["amount"])
            except ValueError as exc:
                if getattr(exc, "too_large", False):  # finance_engine.AmountTooLarge (see its note on reloading)
                    reasons.append(f"Amount '{values['amount'][:40]}' is larger than ${MAX_MONEY:,}, more than MargenX "
                                   "can add up exactly, so it isn't imported. Check it where the data comes from.")
                else:
                    reasons.append(f"Amount '{values['amount']}' isn't a valid dollar amount (written like 1,234.56: "
                                   "commas only between thousands, max 2 decimals). '12,50' isn't read as 12.50 or 1,250.")
        total = _total_row(rec.cells, headers, mapping)
        if total:
            reasons.append(f"Looks like a total row ('{total[0]}'), but its amount doesn't equal the rows above "
                           "it, so it can't safely be left out. Check the rows it adds up.")
        if kind == "costs" and amount is not None and amount < 0:
            reasons.append("Cost is negative; record refunds or credits separately.")
        document = key_of(values, kind)
        if per_document and document is None:
            # Without its invoice or bill number, a line's whole-document total can't be
            # checked against the document's other lines.
            reasons.append(f"No {entity.lower()} number, and '{mapping['amount']}' is a whole "
                           f"{entity.lower()}'s total, so it can't be checked against other lines.")
        # Reasons that mean the row isn't a line at all (a payment, a summary, a duplicate):
        # nothing is missing when it is left out. Any other reason means real money is.
        not_a_line = 0
        movement = _cash_movement_type(rec.cells, headers, mapping)
        if movement:
            not_a_line += 1
            what = "sale" if kind == "invoices" else "cost"
            reasons.append(f"Type '{movement}' is a payment, transfer or deposit (money moving), not a {what}; "
                           "not imported.")
        unrecognized = None if movement else _unrecognized_type(rec.cells, headers, mapping, kind)
        if unrecognized == "(blank)":
            # Real money may be missing here, so this is not counted as "not a line".
            what = "sale" if kind == "invoices" else "posted cost"
            reasons.append(f"The transaction type is blank, so whether this row is a {what} can't be told; "
                           "not imported. Fill in its type where the data comes from.")
        elif unrecognized and kind == "invoices":
            reasons.append(f"Type '{unrecognized}' isn't a sale type MargenX recognizes (Invoice, Sales Receipt, "
                           "Credit Memo), or the row's type columns disagree, so it isn't counted as a sale. If it "
                           "is one, fix its type where the data comes from.")
        elif unrecognized:
            reasons.append(f"Type '{unrecognized}' isn't a recognized posted cost (a bill, expense, check, card "
                           "charge or fee), or the row's type columns disagree: it may be money moving, a credit, "
                           "an estimate or an order, so it isn't imported.")
        account = _not_a_sales_account(rec.cells, headers) if kind == "invoices" else None
        if account == "(blank)":
            reasons.append("This line's account is blank, so whether it is a sale can't be told; not imported.")
        elif account:
            # Wording from the #129 review: Other Income is an income account, and an invoice posted to Cost
            # of Goods Sold isn't proven to be a cost either.
            reasons.append(f"Account '{account}' doesn't prove this line is a sale, so MargenX hasn't counted it. "
                           "Check how the transaction was posted where the data comes from.")
        memo = _credit_memo(rec.cells, types)
        if memo and amount is not None and amount > 0:
            # A credit lowers what was billed; a positive one would raise it. Which sign is
            # right can't be told, so it is never imported.
            reasons.append(f"Type '{memo}' has a positive amount ({values['amount']}); a credit should reduce "
                           "the total, so it isn't imported. Check the sign where the data comes from.")
        summary = _summary_label(rec.cells, headers, mapping)
        key = _possible_document_key(values, kind)
        if summary and key and not all_lines[key] and summaries[key] > 1:
            # Only summary rows (e.g. "Subtotal" and "Total"): which one is the amount can't be told.
            reasons.append(f"{_label(key, kind).capitalize()} has only summary rows ({summaries[key]}), "
                           "so which one is its amount can't be told; none is counted.")
        elif summary and key and all_lines[key] >= 1:
            # Only when the document has other lines (summary rows aren't counted among them):
            # a one-line invoice described "Total" is its own amount.
            not_a_line += 1
            reasons.append(f"Row is labeled '{summary}': a summary of {_label(key, kind)}'s other lines, "
                           "not a line of its own; not counted again.")
        elif summary and kind == "costs" and mapping.get("cost_type") in headers and \
                cost_type_name(rec.cells[headers.index(mapping["cost_type"])]) in SUMMARY_LABELS:
            # A cost categorized "Grand Total" with nothing to summarize: what it is can't be told,
            # so it is never counted and money may be missing.
            reasons.append(f"Category '{summary}' is a summary label, not a cost, so what this row is can't be "
                           "told; not imported.")
        if number in candidates and subtotals[number]:
            not_a_line += 1
            reasons.append(f"Subtotal of {_label(candidates[number][0], kind)} (the owner said so); "
                           "its lines are already counted.")
        unnumbered = document is not None and len(document) == 3
        if unnumbered and lines_per_document[document] <= 1 and per_day[document[:2]] > 1:
            reasons.append(f"No bill number, and {document[0]} has other lines on {document[1]}; with "
                           f"'{mapping['amount']}' being a whole bill's total, this line may repeat one of "
                           "those bills, so it isn't counted. Add the bill number and export again.")
        if document and lines_per_document[document] > 1:
            reasons.append(f"{_label(document, kind).capitalize()} has {lines_per_document[document]} lines and "
                           f"'{mapping['amount']}' is the whole {entity.lower()}'s total, so it can't be "
                           "counted on each line. Choose a line amount column, or export one row per "
                           f"{entity.lower()}.")
        # A repeated invoice/bill number is normal (one line per item); a row that is
        # identical cell for cell, including unmapped columns, is rejected rather than
        # double-counted.
        if rec.cells in seen_rows:
            # Counted once, but two real identical lines can't be told from an accidental copy,
            # so money may be missing: this is not counted as "not a line".
            reasons.append(f"Identical to row {seen_rows[rec.cells]}, so it is counted once. If both are real "
                           "(e.g. two identical items), the total is low: add a line number where the data comes from.")
        else:
            seen_rows[rec.cells] = number
        if reasons:
            result.rejected.append({"row": number, "cells": rec.cells, "values": values, "reasons": reasons,
                                    "money_missing": len(reasons) > not_a_line})
            continue
        # Working values are trimmed (so "J-501 " matches "J-501"); the untouched
        # original cells are kept alongside for provenance.
        record = {**values, "row": number, "date": parsed_date.isoformat(), "amount": amount,
                  "original": {f: rec.cells[i] for f, i in index.items()}, "cells": rec.cells}
        result.accepted.append(record)
    return result


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def missing_report(result: IntakeResult) -> list[dict]:
    """Plain-language gaps: [{"level": "problem"|"gap"|"info", "text": ...}]. Counts only, no profit."""
    items: list[dict] = []
    total, accepted = result.total_rows, result.accepted
    # Each accepted record is one line of a file; one invoice or bill can span several lines.
    noun = "invoice line" if result.kind == "invoices" else "cost line"
    entity = "invoice" if result.kind == "invoices" else "bill"
    if result.skipped:
        items.append({"level": "info", "text": f"{_count(len(result.skipped), 'total or heading row')} from the "
                      "report's layout were skipped: they aren't sales or costs. Each one is listed below."})
    if result.rejected:
        items.append({"level": "problem", "text": f"{_count(len(result.rejected), 'row')} of {total} couldn't be imported. "
                      "Each one is listed below with the reason. Fix them where the data comes from "
                      "(for example your bookkeeping software) and export the file again."})
    if not accepted:
        items.append({"level": "problem", "text": f"No {noun}s were imported."})
        return items
    if "job_id" not in result.mapped_fields:
        items.append({"level": "gap", "text": f"No job number column was chosen, so these {noun}s can't be linked to jobs. "
                      "Profit by job will need a job number."})
    else:
        unlinked = sum(1 for r in accepted if not r.get("job_id"))
        if unlinked:
            what = "have no job number" if result.kind == "invoices" else "aren't linked to a job"
            items.append({"level": "gap", "text": f"{unlinked} of {len(accepted)} imported {noun}s {what}."})
    # The same grouping as intake: an invoice number, or a vendor plus bill number.
    keys = [_document_key(r, result.kind) for r in accepted]
    counts = Counter(k for k in keys if k)
    multi = {k for k, n in counts.items() if n > 1}
    if multi:
        verb = "spans" if len(multi) == 1 else "span"
        items.append({"level": "info", "text": f"{_count(len(multi), entity)} {verb} more than one line "
                      f"(for example {sorted(multi)[0][-1]}); each line was imported once."})
    if result.kind == "invoices":
        credits = sum(1 for r in accepted if r["amount"] < 0)
        if credits:
            items.append({"level": "info", "text": f"{_count(credits, 'credit or refund line')} "
                          "were imported as negative amounts."})
    else:
        if "cost_type" not in result.mapped_fields:
            items.append({"level": "gap", "text": "No cost type column was chosen, so materials, labor and outsourced "
                          "work can't be told apart."})
        else:
            untyped = sum(1 for r in accepted if not r.get("cost_type"))
            if untyped:
                items.append({"level": "gap", "text": f"{untyped} of {len(accepted)} imported cost lines have no cost type."})
            if not any(is_labor(r.get("cost_type", "")) for r in accepted):
                items.append({"level": "gap", "text": "No labor costs were found. If staff time goes into jobs, "
                              "profit will look higher than it really is until labor is added."})
    # Trimming is visible, never silent: e.g. " J-5" and "J-5" are matched as the same job.
    spaced = [(r, f) for r in accepted for f, v in r["original"].items() if v != v.strip()]
    if spaced:
        r, f = spaced[0]
        items.append({"level": "info", "text": f"{_count(len(spaced), 'value')} had extra spaces at the start or end, "
                      f"which MargenX ignores (for example row {r['row']}: {r['original'][f]!r})."})
    dates = sorted(r["date"] for r in accepted)
    distinct = f" ({_count(len(counts), entity)})" if counts and all(keys) else ""
    items.append({"level": "info", "text": f"{_count(len(accepted), noun)} imported{distinct}, dated {dates[0]} to {dates[-1]}."})
    return items


def upload_allowed(use_sample: bool, has_upload: bool, confirmed_made_up: bool) -> bool:
    """Pilot gate (D-003): an own file is processed only after the owner confirms it is made-up."""
    return use_sample or (has_upload and confirmed_made_up)


def safe_cell(value: str) -> str:
    """Spreadsheet-safe display policy: prefix an apostrophe when a cell could be read as a formula.

    That is when it starts with = + - @ or a tab, carriage return or line feed, or
    when it reaches one of = + - @ after leading spaces or control characters.
    Used for on-screen tables, whose toolbar can export CSV. MargenX offers no
    repair-file download: owners fix data where it lives and export again.
    """
    text = "" if value is None else str(value)
    stripped = text.lstrip("".join(chr(c) for c in range(33)))
    risky = text.startswith(FORMULA_PREFIXES) or stripped.startswith(FORMULA_PREFIXES[:4])
    return "'" + text if risky else text

