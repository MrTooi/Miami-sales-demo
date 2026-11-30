"""The uploads PR (issue #131, plan v7): the two findings from preparing PR #152's release run.

1. A QuickBooks report exported on the cash basis gets its own plain refusal in the trial, saying what to do (export it
   on the accrual basis), and nothing from it is read.
2. A file over 5,000,000 bytes is refused by the upload itself (before any of it is received when its request is over
   5,065,536 bytes; otherwise by the upload store, unstored), so it never reaches the page and the upload box shows its
   own error: the page says what the limit is and what to do, next to the boxes.

The page in trial mode with the trial state replaced, as in tests/test_trial_uploads.py. Every file is made up.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import quickbooks_fixtures as fx  # noqa: E402
import quickbooks_layouts as qlayouts  # noqa: E402
import quickbooks_upload as qflow  # noqa: E402
import tests.test_trial_uploads as up  # noqa: E402
import trial_access as ta  # noqa: E402
import upload_limits  # noqa: E402

CASH = "Cash Basis Monday, October 26, 2026 07:04 PM GMTZ"
GOOD_PNL = fx.xlsx(fx.pnl_rows(), formulas=fx.FORMULAS, stored=fx.STORED)
CASH_PNL = fx.xlsx(fx.pnl_rows(footer=CASH))
SALES = [("Coral Cafe (fictional)", [fx.sale(2, "Invoice", "1001", "Design", 1, 900)], [])]
CASH_SBCD = fx.xlsx(fx.sbcd_rows(SALES, footer=CASH))
CURRENCY_PNL = fx.xlsx(fx.pnl_rows(row4=["Currency: USD"]))  # another layout MargenX doesn't know: not cash basis
MARKER = "zqmadeupname"  # stands in for a shop's own file name


class CashBasisTests(unittest.TestCase):
    def test_only_a_cash_basis_quickbooks_report_counts(self):
        self.assertTrue(qflow.is_cash_basis("File in box 1.xlsx", CASH_PNL))
        self.assertTrue(qflow.is_cash_basis("File in box 2.xlsx", CASH_SBCD))
        for name, data in (("File in box 1.xlsx", GOOD_PNL), ("File in box 1.xlsx", CURRENCY_PNL),
                           ("File in box 1.xlsx", up.workbook()), ("File in box 1.xlsx", b"not a workbook"),
                           ("File in box 1.xlsx", CASH_PNL[: len(CASH_PNL) // 2]), ("report.csv", CASH_PNL)):
            with self.subTest(len(data)):
                self.assertFalse(qflow.is_cash_basis(name, data))

    def test_the_cash_basis_problem_is_the_layouts_own(self):
        found = qlayouts.recognise(qlayouts_table(CASH_PNL), is_xlsx=True, report="Profit and Loss Detail")
        self.assertIsNone(found.layout)
        self.assertIn(qlayouts.CASH_BASIS, found.problems)


def qlayouts_table(data):
    import job_intake as ji
    return ji._xlsx_sheet(data)[1]


def pieces(test):
    """The page helpers of tests/test_trial_uploads.py, used without re-running that class's own tests."""
    helper = up.TrialPagePieces()
    helper.addCleanup = test.addCleanup
    return helper


class TrialPageTests(unittest.TestCase):
    def page(self, box1=None, box2=None):
        self.pieces = pieces(self)
        state, consent = self.pieces.consented_state()
        uploads = tuple(up.FakeUpload(f"{MARKER}{i}.xlsx", data, f"f{i}") if data is not None else None
                        for i, data in enumerate((box1, box2)))
        with consent, mock.patch("quickbooks_upload.show", return_value=(False, set())) as show:
            at = self.pieces.run_page(state, uploads=uploads)
        self.assertFalse(at.exception, at.exception)
        page = " ".join([*(e.value for e in at.error), *(w.value for w in at.warning), *(c.value for c in at.caption),
                         *(m.value for m in at.markdown)])
        self.assertNotIn(MARKER, page)  # MargenX's own words never repeat the shop's file name
        return at, show, [e.value for e in at.error]

    def test_a_cash_basis_profit_and_loss_detail_is_named_with_what_to_do(self):
        at, show, errors = self.page(CASH_PNL)
        self.assertEqual([ta.CASH_BASIS.format(box="File in box 1")], errors)
        self.assertIn("**Accounting method: Accrual**", errors[0])
        show.assert_not_called()  # nothing from it is read
        self.assertEqual(["arm", "disarm"], self.pieces.pipe.read())  # inside the processing slot

    def test_a_cash_basis_sales_report_beside_a_good_report_stops_both(self):
        at, show, errors = self.page(GOOD_PNL, CASH_SBCD)
        self.assertEqual([ta.CASH_BASIS.format(box="File in box 2")], errors)
        show.assert_not_called()

    def test_another_unknown_layout_keeps_the_general_refusal(self):
        at, show, errors = self.page(CURRENCY_PNL)
        self.assertEqual([ta.QUICKBOOKS_ONLY], errors)
        show.assert_not_called()

    def test_a_cash_basis_report_with_a_file_that_isnt_one_gets_both_messages(self):
        at, show, errors = self.page(CASH_PNL, up.workbook())
        self.assertEqual([ta.CASH_BASIS.format(box="File in box 1"), ta.QUICKBOOKS_ONLY], errors)
        show.assert_not_called()

    def test_a_good_report_is_still_read(self):
        at, show, errors = self.page(GOOD_PNL)
        self.assertEqual([], errors)
        show.assert_called_once()


class SizeNoteTests(unittest.TestCase):
    def test_the_note_states_the_limit_the_checks_use(self):
        self.assertEqual(5_000_000, ta.MAX_UPLOAD_FILE)
        self.assertEqual(ta.MAX_UPLOAD_FILE, upload_limits.MAX_FILE_BYTES)
        self.assertIn("at most 5 MB (5,000,000 bytes)", ta.SIZE_NOTE)
        self.assertIn("export a shorter date range", ta.SIZE_NOTE)

    def captions(self, left):
        helper = pieces(self)
        state, consent = helper.consented_state()
        with consent, mock.patch.object(state, "addresses_left", return_value=left):
            at = helper.run_page(state)
        self.assertFalse(at.exception, at.exception)
        return [c.value for c in at.caption]

    def test_the_note_is_next_to_the_boxes_with_tries_left_and_when_none_are(self):
        for left in (ta.MAX_ADDRESSES, 0):
            with self.subTest(left=left):
                self.assertIn(ta.SIZE_NOTE, self.captions(left))


if __name__ == "__main__":
    unittest.main()
