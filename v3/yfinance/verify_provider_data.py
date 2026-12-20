"""Offline installed-provider regression checks. No external credentials or network."""
import asyncio
import unittest
from datetime import date
from io import BytesIO
from unittest.mock import patch

import pandas as pd
from openpyxl import Workbook
from openbb_yfinance.models.equity_profile import YFinanceEquityProfileFetcher as Profile
from openbb_yfinance.models.key_metrics import YFinanceKeyMetricsFetcher as Metrics
from openbb_yfinance.models.calendar_splits import YFinanceCalendarSplitsFetcher as Splits
from openbb_yfinance.models.calendar_earnings import YFinanceCalendarEarningsFetcher as Earnings
from openbb_nasdaq.models.calendar_ipo import NasdaqCalendarIpoFetcher as Nasdaq
from openbb_government_us.treasury.models.treasury_auctions import UsTreasuryAuctionsFetcher as Treasury
from openbb_federal_reserve.models.regional.new_york_mct import FederalReserveNewYorkCoreTrendInflationFetcher as Trend
from openbb_federal_reserve.models.regional.richmond_service_sector import FederalReserveRichmondServiceSectorFetcher as Survey


class ProviderData(unittest.TestCase):
    def test_yield_units(self):
        for model in (Profile, Metrics):
            for points in (0.32, 0, None):
                with self.subTest(model=model, points=points), patch("yfinance.Ticker") as ticker:
                    ticker.return_value.get_info.return_value = {
                        "symbol": "AAPL", "dividendYield": points, "52WeekChange": 0.12,
                        "fiveYearAvgDividendYield": 0.46,
                    }
                    row = asyncio.run(model.fetch_data({"symbol": "AAPL"}))[0]
                    self.assertEqual(row.dividend_yield, None if points is None else points / 100)
                    if model == Metrics:
                        self.assertAlmostEqual(row.dividend_yield_5y_avg, 0.0046)

    def test_reported_earnings(self):
        row = Earnings.transform_data(None, [
            {"Symbol": "ABC", "Event Start Date": "2026-11-01", "Reported EPS": 2.5}
        ])[0]
        self.assertIsNone(row.eps_previous)
        self.assertEqual(row.eps_actual, 2.5)

    def test_split_pages_and_index(self):
        page = pd.DataFrame({
            "Symbol": [f"X{i}" for i in range(100)], "Payable On": "2026-11-01",
            "Share Worth": 2, "Old Share Worth": 1,
        }).set_index("Symbol")
        last = page.iloc[:1].rename(index={"X0": "LAST"}).assign(**{"Share Worth": 0})
        with patch("yfinance.Calendars.get_splits_calendar", side_effect=[page, last]):
            rows = asyncio.run(Splits.fetch_data({}))
        self.assertEqual(len(rows), 101)
        self.assertEqual((rows[0].symbol, rows[-1].symbol), ("X0", "LAST"))
        self.assertEqual((rows[-1].numerator, rows[-1].denominator), (None, None))
        with patch("yfinance.Calendars.get_splits_calendar", side_effect=[page, page]):
            with self.assertRaisesRegex(ValueError, "Repeated"):
                asyncio.run(Splits.fetch_data({}))

    def test_nasdaq_before_limit(self):
        params = dict(symbol="divz", limit=1, status="priced",
                      start_date="2026-11-12", end_date="2026-11-13")
        rows = Nasdaq.transform_data(Nasdaq.transform_query(params), [
            {"proposedTickerSymbol": symbol, "pricedDate": day}
            for symbol, day in [("DIVZ", "11/02/2026"), ("OTHER", "11/12/2026"),
                                ("DIVZ", "11/13/2026"), ("DIVZ", "11/12/2026")]
        ])
        self.assertEqual([(r.symbol, r.ipo_date) for r in rows], [("DIVZ", date(2026, 11, 12))])

    def test_competitive_close(self):
        record = dict(cusip="912797TM9", issueDate="2026-12-10", securityType="Bill",
                      securityTerm="4-Week", maturityDate="2027-01-07")
        self.assertIsNone(Treasury.transform_data(None, [record])[0].auction_date)
        record["competitiveAuctionCloseDate"] = "2026-12-08T23:00:00-05:00"
        self.assertEqual(Treasury.transform_data(None, [record])[0].auction_date, date(2026, 12, 8))
        with self.assertRaises(ValueError):
            Treasury.transform_data(None, [dict(record, auctionDate="2026-12-09")])

    def test_mct_publisher_order(self):
        raw = "\n\n\n" + ",".join(map(str, range(17))) + "\n,2026-10-01,2.96,3.34,3.73,1.51" + ",0" * 11
        row = Trend.transform_data(Trend.transform_query({}), [{"_raw": raw}])[0]
        self.assertEqual((row.mct_lower, row.mct, row.mct_upper), (2.96, 3.34, 3.73))
        self.assertEqual(row.mct_normalized, 1.51)
        self.assertIsNone(row.mct_upper_2)

    def test_richmond_sheet(self):
        for names in (["Non-Mfg Series"], ["Non-Mfg Historical Series", "Non-Mfg Series"]):
            book = Workbook()
            book.active.title = names[0]
            for title in names[1:]:
                book.create_sheet(title)
            stream = BytesIO()
            book.save(stream)
            book.close()
            with patch("openbb_federal_reserve.utils.richmond_surveys.parse_survey_wide",
                       return_value=[]) as parse:
                Survey.transform_data(Survey.transform_query({}), [{"_raw": stream.getvalue()}])
                self.assertEqual(parse.call_args.args[1], names[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
