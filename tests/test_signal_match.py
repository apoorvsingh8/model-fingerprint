import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import copy
import math
import unittest

from eval.matched import distances
from identify.signal_match import compare


SIGNAL_SCHEMA = "identify.signals.v1"
COMPARISON_SCHEMA = "identify.signal-comparison.v1"


def signal(row=None, bits=None):
    if row is None:
        row = [["00", math.log(0.75)], ["ff", math.log(0.25)]]
    return {
        "schema": SIGNAL_SCHEMA,
        "requests": 76,
        "length_stops": 0,
        "b": [0] * 12 if bits is None else list(bits),
        "p": [copy.deepcopy(row) for _ in range(64)],
    }


def decoded(value):
    return {
        "p": [
            [(bytes.fromhex(token), logprob) for token, logprob in row]
            for row in value["p"]
        ],
        "b": list(value["b"]),
    }


def result(used=0, probability=None, behavior=None, nearest=None, votes=0):
    combined = None
    if probability is not None:
        combined = [(p + b) / 2 for p, b in zip(probability, behavior)]
    return {
        "schema": COMPARISON_SCHEMA,
        "used": used,
        "probability": probability,
        "behavior": behavior,
        "combined": combined,
        "nearest": nearest,
        "votes": votes,
    }


def scores(p, b=(0.0, 0.0), used=8):
    return {"p": list(p), "b": list(b), "used": used}


class SignalMatchTests(unittest.TestCase):
    def run_compare(self, inputs, metric=distances):
        before = copy.deepcopy(inputs)
        try:
            return compare(*inputs, compatible=True, distances=metric)
        finally:
            self.assertEqual(inputs, before)

    def assert_invalid(self, inputs, compatible=True):
        before = copy.deepcopy(inputs)

        def unexpected(*args, **kwargs):
            self.fail("Invalid input reached distances")

        try:
            with self.assertRaises(ValueError):
                compare(*inputs, compatible=compatible, distances=unexpected)
        finally:
            self.assertEqual(inputs, before)

    def test_real_fixture_exact_bytes(self):
        first = [
            ["00", math.log(0.5)],
            ["0000", math.log(0.25)],
            ["ff80", math.log(0.125)],
            ["c3a9", math.log(0.0625)],
            ["65cc81", math.log(0.0625)],
        ]
        second = [
            ["00", math.log(0.25)],
            ["0000", math.log(0.5)],
            ["ff80", math.log(0.125)],
            ["c3a9", math.log(0.0625)],
            ["65cc81", math.log(0.0625)],
        ]
        target = signal(first)
        left = signal(first)
        right = signal(second, [1] * 12)
        actual = self.run_compare((target, left, right))
        js = 0.5 * math.log2(0.5 / 0.375) + 0.25 * math.log2(0.25 / 0.375)
        self.assertEqual(set(actual), set(result()))
        self.assertEqual(actual["schema"], COMPARISON_SCHEMA)
        self.assertEqual(actual["used"], 64)
        self.assertEqual(actual["behavior"], [0.0, 1.0])
        self.assertAlmostEqual(actual["probability"][0], 0.0, places=12)
        self.assertAlmostEqual(actual["probability"][1], js, places=12)
        self.assertAlmostEqual(actual["combined"][0], 0.0, places=12)
        self.assertAlmostEqual(actual["combined"][1], (js + 1.0) / 2, places=12)
        self.assertEqual(actual["nearest"], "A")
        self.assertEqual(actual["votes"], 8)

    def test_real_fixture_partial_overlap(self):
        target = signal()
        left = signal(
            [["00", math.log(0.5)], ["ff", math.log(0.25)], ["01", math.log(0.25)]],
            [1, 0] * 6,
        )
        right = signal()
        for i in range(0, 64, 8):
            left["p"][i] = [["abcd", 0.0]]
        inputs = (target, left, right)
        t, a, b = map(decoded, inputs)
        full = distances(t, [a, b], compatible=True)
        self.assertIsNotNone(full)
        self.assertGreater(full["used"], 0)
        self.assertLessEqual(full["used"], 64)
        self.assertEqual(full["b"], [0.5, 0.0])
        votes = 0
        for start in range(0, 64, 8):
            block = [
                {"p": item["p"][start:start + 8], "b": item["b"]}
                for item in (t, a, b)
            ]
            local = distances(block[0], block[1:], compatible=True)
            if local is not None:
                votes += int(
                    local["p"][1] + local["b"][1]
                    < local["p"][0] + local["b"][0]
                )
        self.assertEqual(
            self.run_compare(inputs),
            result(full["used"], full["p"], full["b"], "B" if votes >= 6 else None, votes),
        )

    def test_real_fixture_tie(self):
        self.assertEqual(
            self.run_compare((signal(), signal(), signal())),
            result(64, [0.0, 0.0], [0.0, 0.0]),
        )

    def test_real_fixture_behavior_breaks_probability_tie(self):
        inputs = (signal(), signal(bits=[1] + [0] * 11), signal())
        self.assertEqual(
            self.run_compare(inputs),
            result(64, [0.0, 0.0], [1 / 12, 0.0], "B", 8),
        )

    def test_conversion_order_and_consecutive_blocks(self):
        inputs = tuple(signal(bits=[int(i == k) for i in range(12)]) for k in range(3))
        for k, item in enumerate(inputs):
            item["length_stops"] = 6 * k
            for i in range(64):
                item["p"][i] = [
                    [f"00{k:02x}{i:02x}ff", -1.0],
                    ["80", -2.0],
                ]
        expected = list(map(decoded, inputs))
        calls = []

        def metric(target, candidates, *, compatible):
            self.assertIs(compatible, True)
            self.assertIs(type(candidates), list)
            self.assertEqual(len(candidates), 2)
            size = len(target["p"])
            self.assertIn(size, (8, 64))
            start = target["p"][0][0][0][2]
            calls.append((start, size))
            for got, original in zip([target] + candidates, expected):
                self.assertIs(type(got), dict)
                self.assertEqual(got["b"], original["b"])
                self.assertEqual(got["p"], original["p"][start:start + size])
                self.assertIs(type(got["p"]), list)
                for row in got["p"]:
                    self.assertIs(type(row), list)
                    for pair in row:
                        self.assertIs(type(pair), tuple)
                        self.assertIs(type(pair[0]), bytes)
                        self.assertIs(type(pair[1]), float)
            return scores((0.125, 0.375), (0.25, 0.5), size)

        self.assertEqual(
            self.run_compare(inputs, metric),
            result(64, [0.125, 0.375], [0.25, 0.5], "A", 8),
        )
        self.assertCountEqual(calls, [(0, 64)] + [(i, 8) for i in range(0, 64, 8)])

    def scripted(self, full, blocks):
        inputs = (signal(), signal(), signal())
        for i in range(64):
            inputs[0]["p"][i] = [[f"{i:02x}", 0.0]]

        def metric(target, candidates, *, compatible):
            self.assertIs(compatible, True)
            if len(target["p"]) == 64:
                return copy.deepcopy(full)
            self.assertEqual(len(target["p"]), 8)
            start = target["p"][0][0][0][0]
            self.assertEqual(start % 8, 0)
            return copy.deepcopy(blocks[start // 8])

        return self.run_compare(inputs, metric)

    def test_insufficient_full_result(self):
        self.assertEqual(self.scripted(None, [scores((0.0, 1.0))] * 8), result())

    def test_full_combined_tie_has_zero_votes(self):
        full = scores((0.125, 0.625), (0.75, 0.25), 53)
        self.assertEqual(
            self.scripted(full, [scores((0.0, 1.0))] * 8),
            result(53, full["p"], full["b"]),
        )

    def test_stability_threshold_and_missing_or_tied_blocks(self):
        full = scores((0.5, 0.25), (0.0, 0.75), 47)
        agree = scores((0.75, 0.5), (0.0, 0.5), 7)
        disagree = scores((0.0, 0.25), (1.0, 0.0))
        tie = scores((0.25, 0.5), (0.5, 0.25))
        cases = [
            ([agree] * 6 + [None, tie], "A", 6),
            ([agree] * 5 + [None, tie, disagree], None, 5),
            ([agree] * 5 + [None] * 3, None, 5),
            ([agree] * 6 + [disagree] * 2, "A", 6),
            ([disagree] * 8, None, 0),
            ([None] * 8, None, 0),
            ([tie] * 8, None, 0),
        ]
        for blocks, nearest, votes in cases:
            with self.subTest(nearest=nearest, votes=votes, blocks=blocks):
                actual = self.scripted(full, blocks)
                self.assertEqual(actual, result(47, full["p"], full["b"], nearest, votes))
                self.assertIs(type(actual["votes"]), int)
                self.assertIs(type(actual["used"]), int)

    def test_strict_winner_even_for_small_difference(self):
        full = scores((math.nextafter(0.5, 1.0), 0.5), used=64)
        self.assertEqual(
            self.scripted(full, [full] * 8),
            result(64, full["p"], full["b"], "B", 8),
        )

    def test_compatibility_requires_true(self):
        for value in (False, None, 0, 1, 1.0, "True", [True], {}):
            with self.subTest(value=value):
                self.assert_invalid((signal(), signal(), signal()), compatible=value)

    def test_missing_extra_and_non_dict_inputs(self):
        class DictSubclass(dict):
            pass

        for index in range(3):
            for key in signal():
                with self.subTest(index=index, missing=key):
                    inputs = [signal(), signal(), signal()]
                    del inputs[index][key]
                    self.assert_invalid(inputs)
            for bad in (None, [], (), "signal", DictSubclass(signal()), dict(signal(), extra=0)):
                with self.subTest(index=index, bad_type=type(bad)):
                    inputs = [signal(), signal(), signal()]
                    inputs[index] = bad
                    self.assert_invalid(inputs)

    def test_invalid_fields_in_each_argument(self):
        class IntSubclass(int):
            pass

        invalid = {
            "schema": [None, 1, "identify.signals.v2", SIGNAL_SCHEMA + " "],
            "requests": [True, 75, 77, 76.0, "76", IntSubclass(76)],
            "length_stops": [-1, 13, True, False, 0.0, "12", IntSubclass(1)],
            "b": [
                None, (), (0,) * 12, "0" * 12, [0] * 11, [0] * 13,
                *([0] * 11 + [x] for x in (-1, 2, True, False, 1.0, "0", IntSubclass(0))),
            ],
            "p": [None, {}, tuple(signal()["p"]), [], signal()["p"][:-1], signal()["p"] + [[]]],
        }
        for index in range(3):
            for field, values in invalid.items():
                for number, value in enumerate(values):
                    with self.subTest(index=index, field=field, case=number):
                        inputs = [signal(), signal(), signal()]
                        inputs[index][field] = value
                        self.assert_invalid(inputs)

    def test_invalid_rows_and_pairs(self):
        bad_rows = [
            None, {}, "00", [], (["00", 0.0],),
            [[f"{i:02x}", -3.0] for i in range(6)],
            [None], [{}], ["00"], [("00", 0.0)], [[]], [["00"]],
            [["00", 0.0, 1]], [["00", -2.0], ["00", -3.0]],
            [["00", -0.1], ["01", -0.1]],
            [["00", math.log(0.5)], ["01", math.log(0.5 + 2e-10)]],
        ]
        for index in range(3):
            for number, row in enumerate(bad_rows):
                with self.subTest(index=index, case=number):
                    inputs = [signal(), signal(), signal()]
                    inputs[index]["p"][-1] = row
                    self.assert_invalid(inputs)

    def test_invalid_hex(self):
        for token in (
            None, 0, False, b"00", [], "", "0", "000", "0A", "FF", "gg",
            "0x00", "00 ", " 00", "00 01", "00\n", "\t00", "００", "ab" * 4097,
        ):
            with self.subTest(token_type=type(token), prefix=str(token)[:16]):
                inputs = [signal(), signal(), signal()]
                inputs[1]["p"][32] = [[token, 0.0]]
                self.assert_invalid(inputs)

    def test_invalid_logprob(self):
        for value in (
            None, True, False, 0, -1, "0.0", [], {}, math.inf, -math.inf,
            math.nan, 0.1, math.nextafter(0.0, 1.0),
        ):
            with self.subTest(value=value):
                inputs = [signal(), signal(), signal()]
                inputs[2]["p"][63] = [["01", value]]
                self.assert_invalid(inputs)

    def test_valid_boundaries_and_mass_tolerance(self):
        inputs = [signal(), signal(), signal()]
        inputs[0]["length_stops"] = 0
        inputs[1]["length_stops"] = 12
        inputs[2]["b"] = [1] * 12
        inputs[0]["p"][0] = [["00", -0.0]]
        inputs[0]["p"][1] = [["ff" * 4096, -1000.0]]
        inputs[1]["p"][2] = [["00", math.log(0.5)], ["01", math.log(0.5 + 5e-11)]]
        inputs[2]["p"][3] = [[f"{i:02x}", math.log(0.2)] for i in range(5)]
        seen = []

        def metric(target, candidates, *, compatible):
            self.assertIs(compatible, True)
            if len(target["p"]) == 64:
                seen.append(True)
                self.assertEqual(target["p"][1], [(b"\xff" * 4096, -1000.0)])
                self.assertEqual(candidates[0]["p"][2], decoded(inputs[1])["p"][2])
                self.assertEqual(candidates[1]["p"][3], decoded(inputs[2])["p"][3])
            return None

        self.assertEqual(self.run_compare(inputs, metric), result())
        self.assertEqual(seen, [True])


if __name__ == "__main__":
    unittest.main()
