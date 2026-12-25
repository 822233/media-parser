import unittest

from src.web.admin import _parse_batch_credits_amount


class BatchCreditsValidationTest(unittest.TestCase):
    def test_set_accepts_unlimited_and_valid_nonnegative_values(self):
        self.assertEqual(_parse_batch_credits_amount("-1", "set"), (-1, None))
        self.assertEqual(_parse_batch_credits_amount("1,000", "set"), (1000, None))
        self.assertEqual(_parse_batch_credits_amount("0", "set"), (0, None))

    def test_set_rejects_values_below_unlimited_sentinel_and_overflow(self):
        amount, error = _parse_batch_credits_amount("-2", "set")
        self.assertIsNone(amount)
        self.assertIsNotNone(error)
        amount, error = _parse_batch_credits_amount("100000000", "set")
        self.assertIsNone(amount)
        self.assertIsNotNone(error)

    def test_add_and_deduct_reject_negative_amounts(self):
        for mode in ("add", "deduct"):
            with self.subTest(mode=mode):
                amount, error = _parse_batch_credits_amount("-1", mode)
                self.assertIsNone(amount)
                self.assertIsNotNone(error)

    def test_add_and_deduct_accept_comma_separated_amounts(self):
        self.assertEqual(_parse_batch_credits_amount("1,000", "add"), (1000, None))
        self.assertEqual(_parse_batch_credits_amount("1,000", "deduct"), (1000, None))

    def test_rejects_invalid_input_and_mode(self):
        self.assertIsNotNone(_parse_batch_credits_amount("abc", "add")[1])
        self.assertIsNotNone(_parse_batch_credits_amount("1", "unknown")[1])


if __name__ == "__main__":
    unittest.main()
