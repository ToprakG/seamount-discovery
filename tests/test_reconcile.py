import unittest

from server.reconcile import ExistingIndex, _fresh


class ReconcileTests(unittest.TestCase):
    def test_fresh_requires_new_stack(self):
        old = {"verification": {"radius_km": 6.0}}
        new = {"verification": {"radius_km": 6.0, "status": "no_public_sonar", "layers": {
            "dcdb": {"status": "ok"}, "tid": {"points": 5}}}}
        self.assertFalse(_fresh(old))
        self.assertTrue(_fresh(new))

    def test_existing_index_reuses_a_row_once(self):
        rows = [{"lat": 0.0, "lng": 0.0, "status": "novel_candidate"}]
        idx = ExistingIndex(rows)
        first = idx.nearest(0.01, 0.01, 5.0)
        second = idx.nearest(0.01, 0.01, 5.0)
        self.assertIsNotNone(first)
        self.assertIsNone(second)

    def test_existing_index_respects_radius(self):
        idx = ExistingIndex([{"lat": 0.0, "lng": 0.0}])
        self.assertIsNone(idx.nearest(1.0, 1.0, 5.0))
        self.assertIsNotNone(idx.nearest(0.01, 0.01, 5.0))


if __name__ == "__main__":
    unittest.main()
