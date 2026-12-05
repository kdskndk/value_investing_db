import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import universe as U  # noqa: E402


class ReceiptFilter(unittest.TestCase):
    def test_receipts_are_dropped(self):
        for t in ["MSFT01.BK", "AAPL19.BK", "WUXIAT80.BK", "ADBE34.SA", "P1DD34.SA", "AAPL35.SA", "XPBR31.SA"]:
            self.assertTrue(U.is_receipt(t), t)

    def test_local_shares_are_kept(self):
        for t in ["PETR4.SA", "VALE3.SA", "TAEE11.SA", "SANB11.SA", "PTT.BK", "AOT.BK", "KO", "SAP.DE", "7203.T"]:
            self.assertFalse(U.is_receipt(t), t)


if __name__ == "__main__":
    unittest.main()
