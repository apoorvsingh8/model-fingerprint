import copy
import unittest

from robustness import summarize


SETS = [
    [117, 3, 89, 42, 0, 73, 18, 105, 56, 31, 94, 11],
    [61, 119, 7, 84, 26, 99, 14, 52, 38, 101, 65, 2],
]

ALPHA = [-7, 13, 0, 4, -2, 19, 8, 11, 3, -5, 17, 6]
BETA = [5, -3, 9, 12, 7, 1, -6, 2, 15, 10, 4, 18]
SECOND = [14, 0, -8, 3, 16, 5, 21, -1, 6, 9, 12, 2]


def make_reference():
    groups = []
    for position, (name, first, second) in enumerate([
        ("zeta", ALPHA, BETA),
        ("alpha", BETA, SECOND),
        ("middle", SECOND, ALPHA),
    ]):
        values = [(i * 7 + position * 11) % 37 - 9 for i in range(120)]
        for indices, deltas in zip(SETS, (first, second)):
            for index, delta in zip(indices, deltas):
                values[index] = delta
        groups.append({"name": name, "values": values})
    return {"version": "synthetic", "groups": groups, "sets": copy.deepcopy(SETS)}


def row(case, condition, deltas, base=100, truth="zeta", set_index=0):
    return {
        "case": case,
        "condition": condition,
        "truth": truth,
        "set": set_index,
        "counts": [base] + [base + delta for delta in deltas],
    }


def result(case, condition, group, correct, changed, offset, same_group):
    return {
        "case": case,
        "condition": condition,
        "group": group,
        "correct": correct,
        "changed": changed,
        "offset": offset,
        "same_group": same_group,
    }


class RobustnessTests(unittest.TestCase):
    def setUp(self):
        self.reference = make_reference()
        self.rows = [
            row("sample", "baseline", ALPHA),
            row("sample", "variant", ALPHA),
        ]

    def assert_summary(self, rows, expected):
        original_reference = copy.deepcopy(self.reference)
        original_rows = copy.deepcopy(rows)
        actual = summarize(self.reference, rows)
        self.assertIs(type(actual), list)
        self.assertEqual(actual, expected)
        for entry in actual:
            self.assertIs(type(entry), dict)
            for key in ("correct", "same_group"):
                self.assertIs(type(entry[key]), bool)
            for key in ("changed", "offset"):
                self.assertIs(type(entry[key]), int)
        self.assertEqual(self.reference, original_reference)
        self.assertEqual(rows, original_rows)

    def assert_invalid(self, rows):
        with self.assertRaises(ValueError):
            summarize(self.reference, rows)

    def test_fixed_offset_negative_deltas_sorting_and_multiple_sets(self):
        rows = [
            row("z-case", "shift", ALPHA, base=137),
            row("a-case", "switch", ALPHA, base=80, truth="alpha", set_index=1),
            row("z-case", "baseline", ALPHA),
            row("a-case", "baseline", SECOND, truth="alpha", set_index=1),
            row("a-case", "adjust", SECOND, base=93, truth="alpha", set_index=1),
        ]
        self.assert_summary(rows, [
            result("a-case", "adjust", "alpha", True, 0, -7, True),
            result("a-case", "baseline", "alpha", True, 0, 0, True),
            result("a-case", "switch", "middle", False, 12, -20, False),
            result("z-case", "baseline", "zeta", True, 0, 0, True),
            result("z-case", "shift", "zeta", True, 0, 37, True),
        ])

    def test_eight_abstains_nine_selects_and_changes_use_baseline(self):
        eight = ALPHA[:8] + [40, 41, 42, 43]
        nine = ALPHA[:9] + [41, 42, 43]
        rows = [
            row("edge", "nine", nine, base=120),
            row("edge", "baseline", eight),
            row("edge", "exact", ALPHA, base=90),
        ]
        self.assert_summary(rows, [
            result("edge", "baseline", None, False, 0, 0, True),
            result("edge", "exact", "zeta", True, 4, -10, False),
            result("edge", "nine", "zeta", True, 1, 20, False),
        ])

    def test_unknown_truth_and_abstention_stability(self):
        rows = [
            row("unknown", "baseline", [30] * 12, truth=None),
            row("unknown", "drift", [31] * 12, base=110, truth=None),
            row("unknown", "match", BETA, truth=None),
        ]
        self.assert_summary(rows, [
            result("unknown", "baseline", None, True, 0, 0, True),
            result("unknown", "drift", None, True, 12, 10, True),
            result("unknown", "match", "alpha", False, 12, 0, False),
        ])

    def test_known_baseline_can_switch_to_abstention(self):
        self.assert_summary([
            row("known", "baseline", BETA, truth="zeta"),
            row("known", "noise", [50] * 12, truth="zeta"),
        ], [
            result("known", "baseline", "alpha", False, 0, 0, True),
            result("known", "noise", None, False, 12, 0, False),
        ])

    def test_ranking_exact_count_then_l1_then_reference_order(self):
        for group, tail in zip(self.reference["groups"], [
            [0, 0, 20],
            [0, 2, 2],
            [0, 4, 0],
        ]):
            for index, value in zip(SETS[0], ALPHA[:9] + tail):
                group["values"][index] = value

        rows = [
            row("rank", "baseline", ALPHA[:9] + [0, 0, 1]),
            row("rank", "closer", ALPHA[:9] + [0, 1, 3]),
            row("rank", "tie", ALPHA[:9] + [0, 2, 10]),
        ]
        # For the tie, zeta and alpha must have equal scores and L1 errors.
        rows[2] = row("rank", "tie", ALPHA[:9] + [0, 1, 11])
        self.assert_summary(rows, [
            result("rank", "baseline", "zeta", True, 0, 0, True),
            result("rank", "closer", "alpha", False, 2, 0, False),
            result("rank", "tie", "zeta", True, 2, 0, True),
        ])

    def test_count_and_slug_limits(self):
        case = "a" + "9-" * 23 + "z"
        condition = "v" + "0" * 47
        rows = [
            row(case, "baseline", [0] * 12, base=0, truth=None),
            row(case, condition, [0] * 12, base=1_000_000_000, truth=None),
            row("x", "baseline", ALPHA, base=7),
            row("x", "a", ALPHA, base=999_999_981),
        ]
        self.assert_summary(rows, [
            result(case, "baseline", None, True, 0, 0, True),
            result(case, condition, None, True, 0, 1_000_000_000, True),
            result("x", "a", "zeta", True, 0, 999_999_974, True),
            result("x", "baseline", "zeta", True, 0, 0, True),
        ])

    def test_invalid_rows_container_and_entries(self):
        for invalid in (None, [], {}, "rows", tuple(self.rows), 1, True):
            with self.subTest(invalid=invalid):
                self.assert_invalid(invalid)
        for invalid in (None, [], "row", 0, True, {}):
            with self.subTest(entry=invalid):
                self.assert_invalid(self.rows + [invalid])

    def test_exact_row_keys(self):
        for key in self.rows[0]:
            with self.subTest(missing=key):
                rows = copy.deepcopy(self.rows)
                del rows[1][key]
                self.assert_invalid(rows)
        rows = copy.deepcopy(self.rows)
        rows[0]["extra"] = None
        self.assert_invalid(rows)

    def test_invalid_slugs(self):
        for field in ("case", "condition"):
            for invalid in (
                "", "a" * 49, "A", "aB", "1abc", "-abc", "a_b", "a.b",
                "a b", " a", "a ", "a\n", "é", "a١", None, True, 7, [],
            ):
                with self.subTest(field=field, invalid=invalid):
                    rows = copy.deepcopy(self.rows)
                    rows[1][field] = invalid
                    if field == "case":
                        rows[0][field] = invalid
                    self.assert_invalid(rows)

    def test_invalid_truth_and_set_even_when_consistent(self):
        for field, invalid_values in (
            ("truth", ["missing", "", "ZETA", 0, False, True, [], {}]),
            ("set", [-1, 2, 1.0, 0.0, "0", None, False, True, [], {}]),
        ):
            for invalid in invalid_values:
                with self.subTest(field=field, invalid=invalid):
                    rows = copy.deepcopy(self.rows)
                    for entry in rows:
                        entry[field] = invalid
                    self.assert_invalid(rows)

    def test_invalid_counts_container_and_length(self):
        counts = self.rows[0]["counts"]
        for invalid in (
            None, False, 13, "0" * 13, tuple(counts), {}, [], counts[:-1],
            counts + [0],
        ):
            with self.subTest(invalid=invalid):
                rows = copy.deepcopy(self.rows)
                rows[1]["counts"] = invalid
                self.assert_invalid(rows)

    def test_invalid_counts_at_base_and_probe_positions(self):
        for position in (0, 1, 12):
            for invalid in (-1, 1_000_000_001, False, True, 0.0, 1.5, "1", None, []):
                with self.subTest(position=position, invalid=invalid):
                    rows = copy.deepcopy(self.rows)
                    rows[0]["counts"][position] = invalid
                    self.assert_invalid(rows)

    def test_missing_baseline_or_variant_per_case(self):
        baseline, variant = self.rows
        for invalid in (
            [baseline],
            [variant],
            [variant, row("sample", "another", ALPHA)],
            self.rows + [row("other", "baseline", ALPHA)],
            self.rows + [row("other", "variant", ALPHA)],
        ):
            with self.subTest(rows=invalid):
                self.assert_invalid(invalid)

    def test_duplicate_conditions_even_with_different_counts(self):
        for condition in ("baseline", "variant"):
            for deltas in (ALPHA, BETA):
                with self.subTest(condition=condition, deltas=deltas):
                    self.assert_invalid(self.rows + [row("sample", condition, deltas)])

    def test_case_metadata_mismatch(self):
        for field, value in (("truth", "alpha"), ("truth", None), ("set", 1)):
            for position in (0, 1):
                with self.subTest(field=field, value=value, position=position):
                    rows = copy.deepcopy(self.rows)
                    rows[position][field] = value
                    self.assert_invalid(rows)


if __name__ == "__main__":
    unittest.main()
