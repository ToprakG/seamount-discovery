import unittest

from server.confidence import RefitConfidence


class RefitConfidenceTests(unittest.TestCase):
    def test_model_loads_and_scores(self):
        model = RefitConfidence()
        self.assertTrue(model.ok)
        score = model.score(
            snr=6.0, aspect=1.2, jaccard=0.8, r2=0.6,
            center_fraction=0.8, coherence=0.3, area=200.0,
            circularity=0.8, n_peaks=1,
        )
        self.assertIsNotNone(score)
        self.assertGreaterEqual(score, 0.0)
        self.assertLessEqual(score, 1.0)


if __name__ == "__main__":
    unittest.main()
