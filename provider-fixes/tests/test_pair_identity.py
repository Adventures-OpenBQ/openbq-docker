"""Offline checks of which prints a left-out record removes from a pair's market."""
import unittest

from openbb_cftc.utils import fx_vol
from test_own_fallback import AS_OF, forward, market


class PairIdentity(unittest.TestCase):
    def test_equal_ids_in_usd_cross_legs_are_independent(self):
        own = forward(" same ", "EUR", "CHF", .85)
        own["UPI FISN"] = "NA/Fwd CHF EUR"
        eur = forward("same", "EUR", "USD", 1.20)
        chf = forward("same", "CHF", "USD", 1.50)
        self.assertAlmostEqual(market(own, [eur, chf])["spot"], .8)

    def test_record_of_another_pair_does_not_exclude_the_raw_pair(self):
        observed = forward("unique", "EUR", "USD", 1.10)
        own = forward("unique", "EUR", "CHF", .85)
        curve = fx_vol.pair_curve([observed], "EURUSD", AS_OF)
        spot = fx_vol.market_spot(curve, [own], "EUR", "CHF", AS_OF, record=observed)[0]
        self.assertAlmostEqual(spot, .85)

    def test_only_print_is_left_out_of_curve_and_fallback(self):
        own = forward("  unique  ", "EUR", "USD", 1.15)
        curve = fx_vol.pair_curve([own], "EURUSD", AS_OF)
        spot = fx_vol.market_spot(curve.without(own), [own], "EUR", "USD", AS_OF, record=own)[0]
        self.assertIsNone(spot)

    def test_unrecognized_orientation_only_print_is_unpriceable(self):
        # EURCHF's observation FISN is CHF EUR. A print with the opposite FISN
        # is still left out of the fallback pool, so it cannot price itself.
        own = forward("unique", "EUR", "CHF", .85)
        self.assertIsNone(market(own, []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
