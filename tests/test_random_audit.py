import unittest

from server.random_audit import _band_label, allocate, wilson


class RandomAuditTests(unittest.TestCase):
    def test_allocation_sums_and_honours_floor(self):
        counts = {"a": 100, "b": 50, "c": 1, "d": 4}
        alloc = allocate(counts, 30, minimum=2)
        self.assertEqual(sum(alloc.values()), 30)
        self.assertGreaterEqual(alloc["a"], 2)
        self.assertGreaterEqual(alloc["c"], 1)
        self.assertLessEqual(alloc["c"], counts["c"])
        self.assertLessEqual(alloc["d"], counts["d"])

    def test_allocation_with_more_than_population(self):
        counts = {"a": 3, "b": 2}
        self.assertEqual(allocate(counts, 10), counts)

    def test_wilson_interval(self):
        w = wilson(1, 7)
        self.assertAlmostEqual(w["rate"], 0.1429, places=3)
        self.assertLess(w["low"], w["rate"])
        self.assertGreater(w["high"], w["rate"])
        self.assertIsNone(wilson(0, 0))

    def test_band_labels(self):
        self.assertEqual(_band_label(-65), "90S-60S")
        self.assertEqual(_band_label(-20), "30S-0")
        self.assertEqual(_band_label(10), "0-30N")
        self.assertEqual(_band_label(70), "60N-90N")


if __name__ == "__main__":
    unittest.main()
