import copy
import math
import unittest

from eval.replay_audit import audit


class ReplayAuditTests(unittest.TestCase):
    @staticmethod
    def bundle(size=32):
        return {
            "p": [[["00", -0.25], ["ff", -2.5]] for _ in range(size)],
            "b": [0, 1] * 6,
            "requests": size,
            "length_stops": 0,
        }

    def assert_audit(self, left, right, **changes):
        size = len(left["p"])
        expected = {
            "prompts": size,
            "comparable": size,
            "identical": size,
            "same_support": size,
            "max_delta": 0.0,
            "bits_equal": 12,
            "replay": True,
        }
        expected.update(changes)
        for first, second in ((left, right), (right, left)):
            with self.subTest(reverse=first is right):
                result = audit(copy.deepcopy(first), copy.deepcopy(second))
                self.assertIsInstance(result, dict)
                self.assertEqual(result, expected)
                self.assertIs(result["replay"], expected["replay"])

    def test_exact_replay_at_both_valid_sizes(self):
        for size in (32, 64):
            with self.subTest(size=size):
                left = self.bundle(size)
                right = self.bundle(size)
                self.assert_audit(left, right)

    def test_request_and_stop_counts_do_not_affect_replay(self):
        left = self.bundle()
        right = self.bundle()
        right.update(requests=40, length_stops=7)
        self.assert_audit(left, right)

    def test_reordered_five_token_row_is_aligned_by_token(self):
        left = self.bundle(64)
        left["p"][-1] = [
            ["01", -0.125],
            ["ab", -3.0],
            ["10", -7.5],
            ["dead", -15.0],
            ["beef", -30.0],
        ]
        right = copy.deepcopy(left)
        right["p"][-1].reverse()
        self.assert_audit(left, right, identical=63)

    def test_equal_scores_do_not_make_reordered_rows_identical(self):
        left = self.bundle()
        left["p"][0] = [["aa", -1.0], ["bb", -1.0]]
        right = copy.deepcopy(left)
        right["p"][0].reverse()
        self.assert_audit(left, right, identical=31)

    def test_tolerance_includes_exact_boundary(self):
        for delta, replay in (
            (math.nextafter(1e-6, 0.0), True),
            (1e-6, True),
            (math.nextafter(1e-6, math.inf), False),
        ):
            with self.subTest(delta=delta):
                left = self.bundle()
                right = self.bundle()
                left["p"][0] = [["af", 0.0]]
                right["p"][0] = [["af", -delta]]
                self.assert_audit(
                    left, right, identical=31, max_delta=delta, replay=replay
                )

    def test_tolerance_is_absolute_even_for_large_magnitudes(self):
        left = self.bundle()
        right = self.bundle()
        left["p"][4] = [["aa", -1000000.0]]
        right["p"][4] = [["aa", -1000000.00001]]
        delta = abs(left["p"][4][0][1] - right["p"][4][0][1])
        self.assert_audit(left, right, identical=31, max_delta=delta, replay=False)

    def test_maximum_across_rows_and_reordered_tokens(self):
        left = self.bundle()
        right = self.bundle()
        right["p"][0][0][1] = -0.375
        right["p"][12] = [["ff", -1.75], ["00", -0.5]]
        right["p"][-1][1][1] = -3.0
        self.assert_audit(left, right, identical=29, max_delta=0.75, replay=False)

    def test_both_empty_rows_are_excluded_and_prevent_replay(self):
        left = self.bundle()
        right = self.bundle()
        left["p"][7] = []
        right["p"][7] = []
        self.assert_audit(
            left, right, comparable=31, identical=31, same_support=31, replay=False
        )

    def test_one_sided_empty_rows_are_excluded(self):
        left = self.bundle()
        right = self.bundle()
        left["p"][0] = []
        right["p"][-1] = []
        self.assert_audit(
            left, right, comparable=30, identical=30, same_support=30, replay=False
        )

    def test_no_comparable_rows(self):
        for both_empty in (False, True):
            with self.subTest(both_empty=both_empty):
                left = self.bundle()
                right = self.bundle()
                left["p"] = [[] for _ in range(32)]
                if both_empty:
                    right["p"] = [[] for _ in range(32)]
                self.assert_audit(
                    left,
                    right,
                    comparable=0,
                    identical=0,
                    same_support=0,
                    max_delta=None,
                    replay=False,
                )

    def test_different_support_excludes_even_shared_tokens_from_delta(self):
        left = self.bundle()
        right = self.bundle()
        right["p"][0] = [["00", -100.0], ["fe", -2.5]]
        right["p"][1] = [["ff", -200.0]]
        right["p"][2].append(["ab", -3.0])
        self.assert_audit(left, right, identical=29, same_support=29, replay=False)

    def test_all_comparable_but_no_matching_support(self):
        left = self.bundle(64)
        right = self.bundle(64)
        right["p"] = [[["00", -0.25], ["ab", -2.5]] for _ in range(64)]
        self.assert_audit(
            left, right, identical=0, same_support=0, max_delta=None, replay=False
        )

    def test_bit_mismatches_alone_prevent_replay(self):
        for positions in ((0,), (11,), (1, 4, 8), tuple(range(12))):
            with self.subTest(positions=positions):
                left = self.bundle()
                right = self.bundle()
                for index in positions:
                    right["b"][index] ^= 1
                self.assert_audit(
                    left, right, bits_equal=12 - len(positions), replay=False
                )

    def test_mixed_rows_and_bits_are_counted_independently(self):
        left = self.bundle()
        right = self.bundle()
        left["p"][0] = []
        right["p"][0] = []
        left["p"][1] = []
        right["p"][2] = []
        right["p"][3] = [["ff", -99.0]]
        right["p"][4].reverse()
        right["p"][5][1][1] = -2.625
        right["b"][3] = 0
        self.assert_audit(
            left,
            right,
            comparable=29,
            identical=26,
            same_support=28,
            max_delta=0.125,
            bits_equal=11,
            replay=False,
        )

    def test_unequal_prompt_lengths_even_when_both_sizes_are_valid(self):
        for first, second in ((32, 64), (64, 32), (32, 31), (33, 32)):
            with self.subTest(first=first, second=second):
                with self.assertRaises(ValueError):
                    audit(self.bundle(first), self.bundle(second))

    def test_equal_invalid_prompt_lengths(self):
        for size in (0, 1, 31, 33, 48, 63, 65):
            with self.subTest(size=size):
                with self.assertRaises(ValueError):
                    audit(self.bundle(size), self.bundle(size))

    def test_invalid_bit_lengths(self):
        for first, second in (
            (0, 0),
            (11, 11),
            (13, 13),
            (24, 24),
            (11, 12),
            (12, 11),
            (13, 12),
            (12, 13),
            (11, 13),
        ):
            with self.subTest(first=first, second=second):
                left = self.bundle()
                right = self.bundle()
                left["b"] = [0] * first
                right["b"] = [0] * second
                with self.assertRaises(ValueError):
                    audit(left, right)


if __name__ == "__main__":
    unittest.main()
