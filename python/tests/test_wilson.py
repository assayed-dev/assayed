import math
import unittest

from assayed import wilson_interval


class WilsonIntervalTest(unittest.TestCase):
    def assertPair(self, got, want):
        for g, w in zip(got, want):
            self.assertTrue(math.isclose(g, w, rel_tol=1e-9, abs_tol=1e-12), (got, want))

    def test_reference_values(self):
        self.assertPair(wilson_interval(8, 10), (0.49016247153664183, 0.9433178485456247))
        self.assertPair(wilson_interval(481, 500), (0.9414152274693561, 0.9755398819441696))
        self.assertPair(wilson_interval(1, 1, 0.99), (0.1309775432801859, 1.0))

    def test_edges_are_exact(self):
        self.assertEqual(wilson_interval(0, 10)[0], 0.0)
        self.assertEqual(wilson_interval(10, 10)[1], 1.0)

    def test_rejects_bad_input(self):
        for args in [(1, 0), (-1, 5), (6, 5), (1, 5, 0), (1, 5, 1)]:
            with self.assertRaises(ValueError):
                wilson_interval(*args)
        for args in [(1.0, 5), (True, 5)]:
            with self.assertRaises(TypeError):
                wilson_interval(*args)


if __name__ == "__main__":
    unittest.main()
