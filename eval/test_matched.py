import copy
import math
import unittest

from eval.matched import distances


def _prompt(*entries):
    return [(token, math.log(probability)) for token, probability in entries]


def _entropy(probabilities):
    return -math.fsum(p * math.log2(p) for p in probabilities if p > 0.0)


def _oracle_prompt(target, first, second):
    distributions = [
        {token: math.exp(logp) for token, logp in prompt}
        for prompt in (target, first, second)
    ]
    support = sorted(set(distributions[0]).intersection(*distributions[1:]))
    if not support:
        return None

    vectors = []
    for distribution in distributions:
        values = [distribution[token] for token in support]
        mass = math.fsum(values)
        if mass < 0.01:
            return None
        vectors.append(values + [max(0.0, 1.0 - mass)])

    left = vectors[0]
    result = []
    for right in vectors[1:]:
        midpoint = [(a + b) / 2.0 for a, b in zip(left, right)]
        result.append(
            _entropy(midpoint) - (_entropy(left) + _entropy(right)) / 2.0
        )
    return result


def _oracle(target, refs):
    rows = []
    for prompts in zip(target["p"], refs[0]["p"], refs[1]["p"]):
        row = _oracle_prompt(*prompts)
        if row is not None:
            rows.append(row)
    if len(rows) < (len(target["p"]) + 1) // 2:
        return None
    return {
        "p": [
            math.fsum(row[index] for row in rows) / len(rows)
            for index in range(2)
        ],
        "b": [
            math.fsum(a != b for a, b in zip(target["b"], ref["b"]))
            / len(target["b"])
            for ref in refs
        ],
        "used": len(rows),
    }


def _bundles():
    target = {
        "p": [
            _prompt((b"a", 0.35), (b"b", 0.15), (b"c", 0.25)),
            _prompt((b"x", 0.12), (b"y", 0.53), (b"z", 0.07)),
        ],
        "b": [0, 1, 1, 0, 1],
    }
    first = {
        "p": [
            _prompt((b"b", 0.38), (b"a", 0.17), (b"c", 0.11)),
            _prompt((b"z", 0.26), (b"y", 0.22), (b"x", 0.19)),
        ],
        "b": [1, 1, 0, 0, 1],
    }
    second = {
        "p": [
            _prompt((b"c", 0.16), (b"a", 0.52), (b"b", 0.10)),
            _prompt((b"y", 0.13), (b"x", 0.55), (b"z", 0.04)),
        ],
        "b": [0, 0, 1, 1, 0],
    }
    return target, [first, second]


def _repeated(count, binary_count=1):
    target, refs = _bundles()
    for bundle in (target, *refs):
        bundle["p"] = [list(bundle["p"][0]) for _ in range(count)]
        bundle["b"] = [bundle["b"][0]] * binary_count
    return target, refs


class _Dict(dict):
    pass


class _List(list):
    pass


class _Tuple(tuple):
    pass


class _Bytes(bytes):
    pass


class _Float(float):
    pass


class _Int(int):
    pass


class MatchedDistanceTests(unittest.TestCase):
    def assertResult(self, actual, expected):
        if expected is None:
            self.assertIsNone(actual)
            return
        self.assertIs(type(actual), dict)
        self.assertEqual(set(actual), {"p", "b", "used"})
        self.assertIs(type(actual["used"]), int)
        self.assertEqual(actual["used"], expected["used"])
        for channel in ("p", "b"):
            self.assertIs(type(actual[channel]), list)
            self.assertEqual(len(actual[channel]), 2)
            for index, (value, wanted) in enumerate(
                zip(actual[channel], expected[channel])
            ):
                with self.subTest(channel=channel, reference=index):
                    self.assertIs(type(value), float)
                    self.assertTrue(math.isfinite(value))
                    self.assertAlmostEqual(value, wanted, delta=2e-14)
        self.assertEqual(actual["b"], expected["b"])

    def checkBothOrders(self, target, refs):
        before = copy.deepcopy((target, refs))
        expected = _oracle(target, refs)
        actual = distances(target, refs, compatible=True)
        self.assertEqual((target, refs), before)
        self.assertResult(actual, expected)

        reversed_refs = [refs[1], refs[0]]
        swapped = distances(target, reversed_refs, compatible=True)
        self.assertEqual((target, refs), before)
        self.assertEqual(reversed_refs, [before[1][1], before[1][0]])
        if expected is None:
            self.assertIsNone(swapped)
        else:
            self.assertResult(
                swapped,
                {
                    "p": list(reversed(expected["p"])),
                    "b": list(reversed(expected["b"])),
                    "used": expected["used"],
                },
            )
            self.assertEqual(swapped["p"], list(reversed(actual["p"])))
            self.assertEqual(swapped["b"], list(reversed(actual["b"])))
        return actual

    def test_entropy_oracle_and_reference_order(self):
        target, refs = _bundles()
        result = self.checkBothOrders(target, refs)
        self.assertEqual(result["used"], 2)
        self.assertEqual(result["b"], [2 / 5, 3 / 5])
        self.assertNotAlmostEqual(result["p"][0], result["p"][1])

    def test_only_three_way_support_contributes(self):
        target, refs = _repeated(1)
        target["p"][0] = _prompt(
            (b"a", 0.12), (b"b", 0.08), (b"left", 0.52), (b"right", 0.17)
        )
        refs[0]["p"][0] = _prompt(
            (b"left", 0.02), (b"b", 0.28), (b"a", 0.42), (b"refs", 0.21)
        )
        refs[1]["p"][0] = _prompt(
            (b"refs", 0.08), (b"right", 0.61), (b"a", 0.04), (b"b", 0.19)
        )
        original = self.checkBothOrders(target, refs)
        for bundle in (target, *refs):
            bundle["p"][0] = [
                entry for entry in bundle["p"][0] if entry[0] in (b"a", b"b")
            ]
        stripped = self.checkBothOrders(target, refs)
        self.assertEqual(original, stripped)

    def test_pairwise_overlap_without_triple_overlap(self):
        target, refs = _repeated(1)
        target["p"][0] = _prompt(
            (b"a", 0.20), (b"b", 0.10), (b"c", 0.30), (b"d", 0.15)
        )
        refs[0]["p"][0] = _prompt((b"a", 0.40), (b"b", 0.22))
        refs[1]["p"][0] = _prompt((b"c", 0.11), (b"d", 0.52))
        self.assertIsNone(self.checkBothOrders(target, refs))

    def test_pooled_other_preserves_shared_mass(self):
        target, refs = _repeated(1)
        target["p"][0] = _prompt((b"a", 0.10), (b"b", 0.05))
        refs[0]["p"][0] = _prompt((b"a", 0.60), (b"b", 0.30))
        refs[1]["p"][0] = _prompt((b"a", 0.30), (b"b", 0.15))
        result = self.checkBothOrders(target, refs)
        self.assertGreater(result["p"][0], 0.4)
        self.assertGreater(result["p"][1], 0.05)

    def test_identical_full_mass_distributions(self):
        target, refs = _repeated(1)
        for bundle in (target, *refs):
            bundle["p"][0] = _prompt((b"a", 0.5), (b"b", 0.5))
        result = self.checkBothOrders(target, refs)
        self.assertEqual(result["p"], [0.0, 0.0])

    def test_exact_bytes_and_maximum_token_and_prompt_width(self):
        target, refs = _repeated(1)
        tokens = [b"\x00", b"\xff", b"A", b"a", b"\x80" * 4096]
        for index, bundle in enumerate((target, *refs)):
            weights = [0.05, 0.11, 0.17, 0.23, 0.29]
            weights = weights[index:] + weights[:index]
            bundle["p"][0] = _prompt(*zip(tokens, weights))
        self.checkBothOrders(target, refs)

    def test_minimum_width_and_zero_log_probability_are_valid(self):
        target, refs = _repeated(2)
        target["p"][1] = [(b"a", 0.0)]
        refs[0]["p"][1] = [(b"b", -0.0)]
        refs[1]["p"][1] = [(b"c", 0.0)]
        result = self.checkBothOrders(target, refs)
        self.assertEqual(result["used"], 1)

    def test_mass_threshold_applies_to_every_bundle_after_filtering(self):
        for position in range(3):
            with self.subTest(position=position):
                target, refs = _repeated(2)
                bundle = (target, *refs)[position]
                bundle["p"][1] = _prompt(
                    (b"a", 0.004), (b"b", 0.0059), (b"private", 0.91)
                )
                result = self.checkBothOrders(target, refs)
                self.assertEqual(result["used"], 1)

    def test_mass_threshold_is_inclusive(self):
        candidates = [
            (math.log(i / 10000), math.log((100 - i) / 10000))
            for i in range(1, 100)
        ]
        left, right = next(
            (a, b)
            for a, b in candidates
            if math.fsum((math.exp(a), math.exp(b))) == 0.01
        )
        for position in range(3):
            with self.subTest(position=position):
                target, refs = _repeated(1)
                (target, *refs)[position]["p"][0] = [(b"a", left), (b"b", right)]
                result = self.checkBothOrders(target, refs)
                self.assertEqual(result["used"], 1)

    def test_underflow_is_valid_but_insufficient_mass(self):
        target, refs = _repeated(1)
        refs[1]["p"][0] = [(b"a", -1000.0), (b"b", -1e300)]
        self.assertIsNone(self.checkBothOrders(target, refs))

    def test_coverage_ceiling_and_paired_selection(self):
        for count, surviving in (
            (1, 0),
            (1, 1),
            (2, 1),
            (3, 1),
            (3, 2),
            (4, 1),
            (4, 2),
            (5, 2),
            (5, 3),
            (95, 47),
            (95, 48),
            (96, 47),
            (96, 48),
            (96, 96),
        ):
            with self.subTest(count=count, surviving=surviving):
                target, refs = _repeated(count, 96)
                for index in range(count - surviving):
                    refs[index % 2]["p"][index] = _prompt(
                        (b"a", 0.001), (b"b", 0.002), (b"c", 0.003)
                    )
                result = self.checkBothOrders(target, refs)
                if surviving * 2 < count:
                    self.assertIsNone(result)
                else:
                    self.assertEqual(result["used"], surviving)

    def test_binary_channel_uses_every_score_even_when_prompts_drop(self):
        target, refs = _repeated(4, 4)
        target["b"] = [0, 1, 0, 1]
        refs[0]["b"] = [1, 0, 0, 1]
        refs[1]["b"] = [1, 1, 0, 1]
        refs[0]["p"][0] = _prompt((b"other", 0.8))
        refs[1]["p"][1] = _prompt((b"other", 0.8))
        result = self.checkBothOrders(target, refs)
        self.assertEqual(result["used"], 2)
        self.assertEqual(result["b"], [0.5, 0.25])

    def test_varied_probabilities_and_unequal_channel_lengths(self):
        target, refs = _repeated(96, 7)
        for position, bundle in enumerate((target, *refs)):
            bundle["b"] = [(i + position) % 2 for i in range(7)]
            for index in range(96):
                weights = [
                    ((index + 3) * (j + 2) + 7 * position) % 23 + 1
                    for j in range(5)
                ]
                scale = (0.15 + 0.008 * index) / sum(weights)
                entries = [
                    (bytes([j]), weight * scale)
                    for j, weight in enumerate(weights)
                ]
                offset = (index + position) % 5
                bundle["p"][index] = _prompt(
                    *(entries[offset:] + entries[:offset])
                )
        self.checkBothOrders(target, refs)

    def test_mass_within_tolerance_is_accepted(self):
        target, refs = _repeated(1)
        target["p"][0] = _prompt(
            (b"a", 0.4), (b"b", 0.3), (b"private", 0.30000000005)
        )
        self.checkBothOrders(target, refs)

    def test_incompatible_valid_inputs_return_none_without_mutation(self):
        target, refs = _bundles()
        before = copy.deepcopy((target, refs))
        self.assertIsNone(distances(target, refs, compatible=False))
        self.assertEqual((target, refs), before)

    def test_compatible_must_be_exact_bool(self):
        target, refs = _bundles()
        for value in (None, 0, 1, 0.0, 1.0, "true", [], {}, _Int(1)):
            with self.subTest(value=repr(value), kind=type(value)):
                with self.assertRaises(ValueError):
                    distances(target, refs, compatible=value)

    def test_compatible_is_required_and_keyword_only(self):
        target, refs = _bundles()
        with self.assertRaises(TypeError):
            distances(target, refs)
        with self.assertRaises(TypeError):
            distances(target, refs, True)

    def assertInvalid(self, target, refs):
        for compatible in (True, False):
            with self.subTest(compatible=compatible):
                before = copy.deepcopy((target, refs))
                with self.assertRaises(ValueError):
                    distances(target, refs, compatible=compatible)
                self.assertEqual((target, refs), before)

    def test_reference_container_and_count(self):
        target, refs = _bundles()
        for invalid in (
            None,
            {},
            (),
            tuple(refs),
            _List(refs),
            [],
            refs[:1],
            refs + [refs[0]],
            [refs[0], None],
        ):
            with self.subTest(value=repr(invalid)):
                self.assertInvalid(target, invalid)

    def test_bundle_shape_and_exact_dict(self):
        for position in range(3):
            target, refs = _bundles()
            valid = (target, *refs)[position]
            for invalid in (
                None,
                [],
                (),
                _Dict(valid),
                {},
                {"p": valid["p"]},
                {"b": valid["b"]},
                {"p": valid["p"], "b": valid["b"], "extra": None},
                {"p": valid["p"], "B": valid["b"]},
            ):
                with self.subTest(position=position, value=repr(invalid)):
                    bundles = [target, *refs]
                    bundles[position] = invalid
                    self.assertInvalid(bundles[0], bundles[1:])

    def test_channel_containers_and_alignment(self):
        for position in range(3):
            for channel in ("p", "b"):
                target, refs = _bundles()
                valid = (target, *refs)[position][channel]
                for invalid in (
                    None,
                    {},
                    tuple(valid),
                    _List(valid),
                    [],
                    valid[:-1],
                    valid + valid[:1],
                ):
                    with self.subTest(
                        position=position, channel=channel, value=repr(invalid)
                    ):
                        target, refs = _bundles()
                        (target, *refs)[position][channel] = invalid
                        self.assertInvalid(target, refs)

    def test_aligned_channel_length_limits(self):
        for channel in ("p", "b"):
            for count in (0, 97):
                with self.subTest(channel=channel, count=count):
                    target, refs = _repeated(1)
                    for bundle in (target, *refs):
                        bundle[channel] = bundle[channel] * count
                    self.assertInvalid(target, refs)

    def test_prompt_shape_and_width(self):
        prompt = _prompt((b"a", 0.2), (b"b", 0.3))
        for position in range(3):
            for invalid in (
                None,
                {},
                tuple(prompt),
                _List(prompt),
                [],
                _prompt(*[(bytes([i]), 0.1) for i in range(6)]),
            ):
                with self.subTest(position=position, value=repr(invalid)):
                    target, refs = _bundles()
                    (target, *refs)[position]["p"][-1] = invalid
                    self.assertInvalid(target, refs)

    def test_entry_shape_and_exact_types(self):
        for position in range(3):
            for invalid in (
                None,
                [],
                [b"a", -2.0],
                _Tuple((b"a", -2.0)),
                (),
                (b"a",),
                (b"a", -2.0, 0),
                ("a", -2.0),
                (bytearray(b"a"), -2.0),
                (_Bytes(b"a"), -2.0),
                (None, -2.0),
                (b"", -2.0),
                (b"a" * 4097, -2.0),
                (b"a", 0),
                (b"a", -1),
                (b"a", False),
                (b"a", True),
                (b"a", _Float(-2.0)),
                (b"a", "-2.0"),
                (b"a", None),
                (b"a", math.nan),
                (b"a", math.inf),
                (b"a", -math.inf),
                (b"a", math.nextafter(0.0, 1.0)),
                (b"a", 1000.0),
            ):
                with self.subTest(position=position, value=repr(invalid)[:100]):
                    target, refs = _bundles()
                    (target, *refs)[position]["p"][-1] = [invalid]
                    self.assertInvalid(target, refs)

    def test_duplicate_tokens_and_excess_probability_mass(self):
        for position in range(3):
            for invalid in (
                _prompt((b"a", 0.1), (b"b", 0.2), (b"a", 0.3)),
                _prompt((b"a", 0.5), (b"b", 0.5000000002)),
                [(b"a", 0.0), (b"b", 0.0)],
                _prompt((b"private", 0.95), (b"other", 0.2)),
            ):
                with self.subTest(position=position, value=invalid):
                    target, refs = _bundles()
                    (target, *refs)[position]["p"][-1] = invalid
                    self.assertInvalid(target, refs)

    def test_binary_scores_are_exact_int_zero_or_one(self):
        for position in range(3):
            for invalid in (
                -1,
                2,
                True,
                False,
                0.0,
                1.0,
                _Int(0),
                _Int(1),
                "0",
                b"1",
                None,
                [],
            ):
                with self.subTest(
                    position=position, value=repr(invalid), kind=type(invalid)
                ):
                    target, refs = _bundles()
                    (target, *refs)[position]["b"][-1] = invalid
                    self.assertInvalid(target, refs)

    def test_validate_late_entries_even_when_coverage_is_impossible(self):
        target, refs = _repeated(5)
        for index in range(4):
            refs[0]["p"][index] = _prompt((b"unshared", 0.4))
        refs[1]["p"][-1] = [(b"invalid", 1)]
        self.assertInvalid(target, refs)

    def test_validate_binary_scores_even_without_any_shared_support(self):
        target, refs = _repeated(1)
        refs[0]["p"][0] = _prompt((b"unshared", 0.4))
        refs[1]["b"][-1] = True
        self.assertInvalid(target, refs)


if __name__ == "__main__":
    unittest.main()
