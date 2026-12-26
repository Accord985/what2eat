import unittest

from sampling_probe import sample


class SamplingTest(unittest.TestCase):
    def test_irregular_times(self):
        shots = [(t, str(t)) for t in (0, 1, 2, 3, 30)]
        chosen = sample(shots, 4)
        self.assertEqual(chosen, sorted(set(chosen)))
        self.assertEqual(len(chosen), 4)

    def test_focus_and_bookends(self):
        shots = [(t, str(t)) for t in range(101)]
        chosen = sample(shots, 12, [.25, 3, .25])
        self.assertEqual((chosen[0], chosen[-1]), (shots[0], shots[-1]))
        self.assertGreater(sum(34 <= t <= 66 for t, _ in chosen), 6)
        self.assertEqual(len(set(chosen)), 12)

    def test_not_enough_frames(self):
        with self.assertRaises(ValueError):
            sample([(0, "a"), (1, "b")], 3)
