"""Offline checks for censored token probability comparisons.

Pooling unshared outcomes gives a Jensen-Shannon lower bound only for
compatible vocabulary partitions under matching conditioning and sampling
parameters. The result establishes neither model identity nor confidence.
"""

import math
import random
import sys
import unittest

from probability import compare


def _logs(probabilities):
    return [(token, math.log(p)) for token, p in probabilities.items()]


def _entropy(probabilities):
    return math.fsum(-p * math.log2(p) for p in probabilities if p > 0.0)


def _entropy_js(left, right):
    mixture = [(p + q) / 2.0 for p, q in zip(left, right, strict=True)]
    return _entropy(mixture) - (_entropy(left) + _entropy(right)) / 2.0


def _oracle(left, right):
    """Use known linear probabilities and the entropy identity independently."""
    shared = sorted(left.keys() & right.keys())
    p = [left[token] for token in shared]
    q = [right[token] for token in shared]
    left_mass = math.fsum(p)
    right_mass = math.fsum(q)
    p.append(max(0.0, 1.0 - left_mass))
    q.append(max(0.0, 1.0 - right_mass))
    return _entropy_js(p, q), len(shared), left_mass, right_mass


class ProbabilityTests(unittest.TestCase):
    def assert_result(self, result, expected, *, tolerance=2e-14):
        self.assertIs(type(result), dict)
        self.assertEqual(
            set(result), {"js_bits", "shared", "left_mass", "right_mass"}
        )
        self.assertIs(type(result["shared"]), int)
        self.assertEqual(result["shared"], expected[1])
        for key, value in zip(
            ("js_bits", "left_mass", "right_mass"),
            (expected[0], expected[2], expected[3]),
            strict=True,
        ):
            self.assertIs(type(result[key]), float)
            self.assertTrue(math.isfinite(result[key]))
            self.assertGreaterEqual(result[key], 0.0)
            self.assertLessEqual(result[key], 1.0)
            self.assertAlmostEqual(result[key], value, delta=tolerance)

    def check_pair(self, left, right):
        expected = _oracle(left, right)
        a, b = _logs(left), _logs(right)
        forward = compare(a, b, compatible=True)
        reverse = compare(b, a, compatible=True)
        self.assert_result(forward, expected)
        self.assert_result(
            reverse, (expected[0], expected[1], expected[3], expected[2])
        )
        self.assertAlmostEqual(
            forward["js_bits"], reverse["js_bits"], delta=2e-15
        )
        return forward

    def test_unavailable(self):
        valid = [(b"a", -1.0)]
        for missing in (None, []):
            for other in (None, [], valid):
                with self.subTest(missing=missing, other=other):
                    self.assertIsNone(compare(missing, other, compatible=True))
                    self.assertIsNone(compare(other, missing, compatible=True))

    def test_incompatible(self):
        self.assertIsNone(
            compare([(b"a", -1.0)], [(b"a", -2.0)], compatible=False)
        )

    def test_disjoint_support(self):
        self.assertIsNone(
            compare(
                _logs({b"a": 0.4, b"ab": 0.3}),
                _logs({b"b": 0.5, b"abc": 0.2}),
                compatible=True,
            )
        )

    def test_single_shared_unit_mass(self):
        self.assertIsNone(compare([(b"a", 0.0)], [(b"a", -0.0)], compatible=True))

    def test_single_shared_with_tail(self):
        self.check_pair({b"a": 1.0}, {b"a": 0.5})
        self.check_pair({b"a": 0.75}, {b"a": 0.25})
        result = self.check_pair({b"a": 0.5}, {b"a": 0.5})
        self.assertEqual(result["js_bits"], 0.0)

    def test_multiple_shared_identical_full_distribution(self):
        result = self.check_pair(
            {b"a": 0.5, b"b": 0.5}, {b"b": 0.5, b"a": 0.5}
        )
        self.assertEqual(result["js_bits"], 0.0)

    def test_known_binary_divergence(self):
        result = self.check_pair(
            {b"a": 0.75, b"b": 0.25}, {b"a": 0.25, b"b": 0.75}
        )
        self.assertAlmostEqual(result["js_bits"], 0.18872187554086717, places=14)

    def test_unique_alternatives_and_residual_share_one_bucket(self):
        left = {b"a": 0.3, b"b": 0.2, b"left": 0.45}
        right = {b"a": 0.1, b"b": 0.6, b"right": 0.1}
        pooled = self.check_pair(left, right)
        truncated = self.check_pair(
            {b"a": 0.3, b"b": 0.2}, {b"a": 0.1, b"b": 0.6}
        )
        for key in ("js_bits", "left_mass", "right_mass"):
            self.assertAlmostEqual(pooled[key], truncated[key], places=14)

    def test_censored_outcomes_are_not_measured_zeros(self):
        result = self.check_pair(
            {b"shared": 0.25, b"x": 0.75},
            {b"shared": 0.25, b"y": 0.75},
        )
        self.assertEqual(result["js_bits"], 0.0)
        self.assertEqual(result["shared"], 1)

    def test_coarsening_lower_bound(self):
        left = {b"a": 0.4, b"b": 0.1, b"c": 0.45, b"d": 0.05}
        right = {b"a": 0.2, b"b": 0.3, b"c": 0.05, b"d": 0.45}
        full = self.check_pair(left, right)
        coarse = self.check_pair(
            {k: left[k] for k in (b"a", b"b", b"c")},
            {k: right[k] for k in (b"a", b"b", b"d")},
        )
        self.assertLess(coarse["js_bits"], full["js_bits"])
        self.assertAlmostEqual(coarse["left_mass"], 0.5)
        self.assertAlmostEqual(coarse["right_mass"], 0.5)

    def test_raw_bytes_and_other_label_are_ordinary_tokens(self):
        self.check_pair(
            {b"\x00": 0.1, b"\xff": 0.2, b"OTHER": 0.3, b"\xfe": 0.1},
            {b"OTHER": 0.1, b"\xff": 0.4, b"\x00": 0.2, b"\xfd": 0.2},
        )

    def test_inclusive_size_limits(self):
        tokens = [i.to_bytes(2, "big") for i in range(99)] + [b"x" * 4096]
        left = {token: 0.008 for token in tokens}
        right = {token: 0.006 for token in reversed(tokens)}
        result = self.check_pair(left, right)
        self.assertEqual(result["shared"], 100)

    def test_order_does_not_matter(self):
        left = _logs({b"x": 0.3, b"y": 0.4, b"z": 0.1})
        right = _logs({b"z": 0.2, b"x": 0.6, b"w": 0.1})
        expected = compare(left, right, compatible=True)
        actual = compare(list(reversed(left)), list(reversed(right)), compatible=True)
        self.assert_result(
            actual,
            (
                expected["js_bits"],
                expected["shared"],
                expected["left_mass"],
                expected["right_mass"],
            ),
        )

    def test_roundoff_excess_is_accepted(self):
        left = [(b"a", math.log(0.6)), (b"b", math.log(0.4000005))]
        right = _logs({b"a": 0.25, b"b": 0.75})
        result = compare(left, right, compatible=True)
        p = [0.6 / 1.0000005, 0.4000005 / 1.0000005]
        self.assert_result(result, (_entropy_js(p, [0.25, 0.75]), 2, 1.0, 1.0),
                           tolerance=1e-6)

    def test_small_positive_residual_is_preserved(self):
        tail = 2.0 ** -24
        result = self.check_pair({b"a": 1.0 - tail}, {b"a": 1.0})
        self.assertLess(result["left_mass"], 1.0)
        self.assertGreater(result["js_bits"], 0.0)

    def test_no_representable_shared_mass(self):
        for tiny in (-1000.0, -sys.float_info.max):
            left = [(b"a", tiny), (b"left", -1.0)]
            right = [(b"a", -1.0), (b"right", -1.0)]
            with self.subTest(tiny=tiny):
                self.assertIsNone(compare(left, right, compatible=True))
                self.assertIsNone(compare(right, left, compatible=True))
                self.assertIsNone(compare(left, left[:1], compatible=True))

    def test_extreme_logs_with_usable_shared_mass(self):
        tiny = -sys.float_info.max
        left = [(b"a", 0.0), (b"b", tiny)]
        right = [(b"a", tiny), (b"b", 0.0)]
        self.assert_result(compare(left, right, compatible=True), (1.0, 2, 1.0, 1.0))

    def test_subnormal_shared_mass(self):
        smallest = math.ulp(0.0)
        left = [(b"a", math.log(smallest))]
        right = [(b"a", math.log(0.5))]
        result = compare(left, right, compatible=True)
        expected = _entropy_js([smallest, 1.0], [0.5, 0.5])
        self.assert_result(result, (expected, 1, smallest, 0.5))
        self.assertEqual(result["left_mass"], smallest)

    def test_tiny_probabilities_do_not_disappear(self):
        p = 1e-200
        result = compare(
            [(b"a", math.log(p))], [(b"a", math.log(2.0 * p))], compatible=True
        )
        self.assertIsNotNone(result)
        self.assertTrue(math.isclose(result["left_mass"], p, rel_tol=1e-12))
        self.assertTrue(math.isclose(result["right_mass"], 2.0 * p, rel_tol=1e-12))
        expected = 0.5 * p * (math.log2(2.0 / 3.0) + 2.0 * math.log2(4.0 / 3.0))
        self.assertTrue(math.isclose(result["js_bits"], expected, rel_tol=1e-10))

    def test_randomized_entropy_oracle_and_coarsening(self):
        rng = random.Random(0xC0A25E)
        for case in range(150):
            count = rng.randint(4, 40)
            tokens = [i.to_bytes(2, "little") for i in range(count)]

            def distribution():
                weights = [rng.randint(1, 10000) for _ in tokens]
                total = sum(weights)
                return {k: w / total for k, w in zip(tokens, weights, strict=True)}

            left, right = distribution(), distribution()
            left_keys = [tokens[0], tokens[1]]
            right_keys = [tokens[0], tokens[2]]
            for token in tokens[3:]:
                if rng.random() < 0.7:
                    left_keys.append(token)
                if rng.random() < 0.7:
                    right_keys.append(token)
            rng.shuffle(left_keys)
            rng.shuffle(right_keys)
            with self.subTest(case=case):
                result = self.check_pair(
                    {k: left[k] for k in left_keys},
                    {k: right[k] for k in right_keys},
                )
                full_js = _entropy_js(list(left.values()), list(right.values()))
                self.assertLessEqual(result["js_bits"], full_js + 2e-14)


class ValidationTests(unittest.TestCase):
    valid = [(b"private-token-7821", -1.0)]

    def assert_invalid(self, left, right, *, compatible=True):
        with self.assertRaises(ValueError) as caught:
            compare(left, right, compatible=compatible)
        message = str(caught.exception)
        for marker in ("private-token-7821", "private-input-9342", "812345.6789"):
            self.assertNotIn(marker, message)

    def test_compatible_requires_boolean(self):
        for value in (None, 0, 1, 0.0, 1.0, "true", b"false", [], {}, object()):
            with self.subTest(kind=type(value).__name__):
                self.assert_invalid(self.valid, self.valid, compatible=value)
                self.assert_invalid(None, None, compatible=value)

    def test_compatible_is_required_and_keyword_only(self):
        with self.assertRaises(TypeError):
            compare(self.valid, self.valid)
        with self.assertRaises(TypeError):
            compare(self.valid, self.valid, True)

    def test_malformed_structure_and_values_on_either_side(self):
        token = b"private-input-9342"
        invalid = [
            False,
            True,
            0,
            1.0,
            "private-input-9342",
            token,
            {},
            {token: -1.0},
            (),
            ((token, -1.0),),
            [None],
            [False],
            [token],
            [[token, -1.0]],
            [()],
            [(token,)],
            [(token, -1.0, -2.0)],
            [(b"", -1.0)],
            [("private-input-9342", -1.0)],
            [(bytearray(token), -1.0)],
            [(memoryview(token), -1.0)],
            [(None, -1.0)],
            [(False, -1.0)],
            [(1, -1.0)],
            [(token, None)],
            [(token, False)],
            [(token, True)],
            [(token, 0)],
            [(token, -1)],
            [(token, "-1.0")],
            [(token, b"-1.0")],
            [(token, complex(-1.0, 0.0))],
            [(token, math.nan)],
            [(token, math.inf)],
            [(token, -math.inf)],
            [(token, math.ulp(0.0))],
            [(token, 812345.6789)],
            [(token, -2.0), (token, -3.0)],
            [(token, -1000.0), (token, -1000.0)],
            [(b"x" * 4097, -1.0)],
            [(i.to_bytes(2, "big"), -10.0) for i in range(101)],
            [(token, math.log(0.6)), (b"other", math.log(0.400002))],
            [(token, 0.0), (b"other", 0.0)],
        ]
        for index, bad in enumerate(invalid):
            with self.subTest(index=index, side="left"):
                self.assert_invalid(bad, self.valid)
            with self.subTest(index=index, side="right"):
                self.assert_invalid(self.valid, bad)

    def test_invalid_unshared_entry_is_rejected(self):
        bad = self.valid + [(b"private-input-9342", math.nan)]
        self.assert_invalid(bad, self.valid)
        self.assert_invalid(self.valid, bad)

    def test_excess_mass_in_unshared_entries_is_rejected(self):
        bad = self.valid + [(b"private-input-9342", math.log(0.9))]
        self.assert_invalid(bad, self.valid)
        self.assert_invalid(self.valid, bad)


if __name__ == "__main__":
    unittest.main()
