import json
import unittest

from classes import summarize_classes


GROUPS = ["A", "B"]


def triplet(name, truth, split="blind"):
    return [
        dict(alias="private_alias_" + name + str(i), split=split,
             checkpoint="private_checkpoint_" + name, truth=truth, repeat=i)
        for i in range(3)
    ]


def rows(cases, decisions):
    assert len(cases) == len(decisions)
    return [
        dict(alias=case["alias"], counts=[2] * 13, requests=13, routes={},
             ranking=[] if decision == "-" else [decision])
        for case, decision in zip(cases, decisions) if decision != "."
    ]


def run_summary(cases, left, right):
    return summarize_classes(cases, "blind", left, right, GROUPS)


def transitions(cc=0, cw=0, wc=0, ww=0, missing=0):
    return dict(correct_correct=cc, correct_wrong=cw, wrong_correct=wc,
                wrong_wrong=ww, missing=missing)


def expected(scheduled, full, paired, base, cand, losses, gains,
             base_all, cand_all, inconsistent, by_repeat):
    return dict(
        scheduled_checkpoints=scheduled,
        fully_paired_checkpoints=full,
        paired_repeats=paired,
        baseline_correct_repeats=base,
        candidate_correct_repeats=cand,
        individual_losses=losses,
        individual_gains=gains,
        baseline_checkpoints_correct_all_3=base_all,
        candidate_checkpoints_correct_all_3=cand_all,
        candidate_inconsistent_first_decisions=inconsistent,
        by_repeat=by_repeat,
    )


class ClassSummaryTests(unittest.TestCase):
    def test_mixed_classes_and_repeat_order(self):
        cases = triplet("one", "A") + triplet("two", "B") + triplet("three", None)
        left = rows(cases, "ABA" "BBB" "-AB")
        right = rows(cases, "BAA" "BBB" "---")
        shuffled = [cases[i] for i in (8, 2, 4, 6, 1, 5, 0, 7, 3)]
        result = run_summary(shuffled + triplet("excluded", "A", "tune"),
                             list(reversed(left)), right[3:] + right[:3])
        self.assertEqual(result["classes"], {
            "known": expected(2, 2, 6, 5, 5, 1, 1, 1, 1, 1, [
                transitions(cc=1, cw=1),
                transitions(cc=1, wc=1),
                transitions(cc=2),
            ]),
            "unknown": expected(1, 1, 3, 1, 3, 0, 2, 0, 1, 0, [
                transitions(cc=1), transitions(wc=1), transitions(wc=1),
            ]),
        })
        self.assertTrue(result["comparison"])
        self.assertNotIn("eligible_for_review", result["comparison"])
        encoded = json.dumps(result, allow_nan=False)
        for secret in ("private_alias_", "private_checkpoint_", '"A"', '"B"'):
            self.assertNotIn(secret, encoded)

    def test_wrong_decisions_can_be_inconsistent(self):
        cases = triplet("unknown", None)
        result = run_summary(cases, rows(cases, "-AB"), rows(cases, "ABA"))
        self.assertEqual(result["classes"]["unknown"], expected(
            1, 1, 3, 1, 0, 1, 0, 0, 0, 1,
            [transitions(cw=1), transitions(ww=1), transitions(ww=1)]))
        self.assertEqual(result["classes"]["known"], expected(
            0, 0, 0, 0, 0, 0, 0, 0, 0, 0, [transitions()] * 3))

    def test_missing_either_or_both_excludes_unpaired_decisions(self):
        cases = triplet("partial", "A") + triplet("absent", "A")
        result = run_summary(cases, rows(cases, "AA..A."), rows(cases, "A-BA.."))
        self.assertEqual(result["classes"]["known"], expected(
            2, 0, 2, 2, 1, 1, 0, 0, 0, 0, [
                transitions(cc=1, missing=1),
                transitions(cw=1, missing=1),
                transitions(missing=2),
            ]))

    def test_invalid_repeats(self):
        for repeats in ((0, 1), (0, 1, 1), (False, 1, 2), (0, True, 2),
                        (-1, 1, 2), (0, 1, 3), (0, 1, 2.0), (0, 1, None)):
            with self.subTest(repeats=repeats):
                cases = triplet("invalid", "A")[:len(repeats)]
                for case, repeat in zip(cases, repeats):
                    case["repeat"] = repeat
                with self.assertRaises(ValueError):
                    run_summary(cases, rows(cases, "A" * len(cases)),
                                rows(cases, "A" * len(cases)))

    def test_comparison_validation(self):
        cases = triplet("validation", "A")
        for field, value in (("counts", [3] * 13), ("ranking", ["C"])):
            with self.subTest(field=field):
                right = rows(cases, "AAA")
                right[1][field] = value
                with self.assertRaises(ValueError):
                    run_summary(cases, rows(cases, "AAA"), right)


if __name__ == "__main__":
    unittest.main()
