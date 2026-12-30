import unittest

from helpers import time_formatter


class TimeFormatterTests(unittest.TestCase):
    def test_supported_units(self):
        self.assertEqual(time_formatter("2h"), 7200)
        self.assertEqual(time_formatter("3m"), 180)
        self.assertEqual(time_formatter("4s"), 4)
        self.assertEqual(time_formatter("0s"), 0)

    def test_rejects_malformed_or_negative_durations(self):
        for value in ("", "abc", "1d", "-1s", "1.5m"):
            with self.subTest(value=value):
                self.assertIsNone(time_formatter(value))


if __name__ == "__main__":
    unittest.main()
