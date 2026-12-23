import json
import unittest

from paired import compare


GROUPS = ["A", "B", "C", "D"]


def case(alias, truth="A", split="blind", checkpoint=None):
    return dict(alias=alias, truth=truth, split=split,
                checkpoint=checkpoint or "checkpoint_" + alias)


def row(alias, ranking=("A",), extended=False):
    routes = {}
    if extended:
        for route in ("chat", "raw"):
            carriers = [[dict(base=1, control=2, probe=3)
                         for _ in range(2)] for _ in range(2)]
            routes[route] = dict(
                parity=True,
                observations=[dict(hash="a" * 64, carriers=carriers)])
    return dict(alias=alias, counts=[2] * 13, requests=37 if extended else 13,
                routes=routes, ranking=list(ranking))


class PairedTests(unittest.TestCase):
    def setUp(self):
        self.cases = [case("known_secret"), case("unknown_secret", None)]
        self.base = [row("known_secret"), row("unknown_secret", ())]
        self.cand = [row("known_secret", extended=True),
                     row("unknown_secret", (), True)]

    def check(self, cases=None, base=None, cand=None, split="blind", groups=None):
        return compare(self.cases if cases is None else cases, split,
                       self.base if base is None else base,
                       self.cand if cand is None else cand,
                       GROUPS if groups is None else groups)

    def test_complete(self):
        result = self.check(cand=list(reversed(self.cand)))
        for key in ("scheduled", "paired", "distinct_checkpoints",
                    "complete_checkpoints"):
            self.assertEqual(result[key], 2)
        for key in ("missing_baseline", "missing_candidate",
                    "top1_improvements", "top1_losses"):
            self.assertEqual(result[key], 0)
        self.assertTrue(result["eligible_for_review"])
        for arm, cost in (("baseline", 13), ("candidate", 37)):
            self.assertEqual(result["paired_" + arm], dict(
                top1=1, top3=1, abstention=.5, unknown_correctness=1,
                requests_per_paired_case=cost))

    def test_partial_shared_checkpoint(self):
        cases = self.cases + [case("repeat", checkpoint="checkpoint_known_secret")]
        result = self.check(cases)
        self.assertEqual(result["scheduled"], 3)
        self.assertEqual(result["distinct_checkpoints"], 2)
        self.assertEqual(result["complete_checkpoints"], 1)
        self.assertEqual(result["paired"], 2)
        self.assertFalse(result["eligible_for_review"])

    def test_empty(self):
        for cases in ([], [case("other", split="tune")], self.cases):
            with self.subTest(cases=cases):
                result = self.check(cases, [], [])
                scheduled = 2 if cases == self.cases else 0
                self.assertEqual(result["scheduled"], scheduled)
                self.assertEqual(result["paired"], 0)
                self.assertFalse(result["eligible_for_review"])
                for arm in ("baseline", "candidate"):
                    accounting = result[arm + "_accounting"]
                    self.assertEqual(accounting["scheduled_runs"], scheduled)
                    self.assertEqual(accounting["missing_runs"], scheduled)
                    self.assertTrue(all(v is None for v in
                                        result["paired_" + arm].values()))

    def test_split_and_leakage(self):
        with self.assertRaises(ValueError):
            self.check(split="train")
        with self.assertRaises(ValueError):
            self.check(self.cases + [case("other", split="tune")],
                       [row("other")], [])
        for other in (case("b", split="tune", checkpoint="shared"),
                      case("b", "B", checkpoint="shared")):
            with self.assertRaises(ValueError):
                self.check([case("a", checkpoint="shared"), other], [], [])
        tune = [dict(c, split="tune") for c in self.cases]
        self.assertFalse(self.check(tune, split="tune")["eligible_for_review"])

    def test_duplicates_and_counts(self):
        with self.assertRaises(ValueError):
            self.check(self.cases * 2, [], [])
        for arm in ("base", "cand"):
            with self.assertRaises(ValueError):
                self.check(**{arm: [row("known_secret")] * 2})
        self.cand[0]["counts"][12] = 3
        with self.assertRaises(ValueError):
            self.check()

    def test_validation(self):
        for ranking in (None, "A", ["A", "A"], ["X"], [None], [" "]):
            with self.subTest(ranking=ranking), self.assertRaises(ValueError):
                self.check(cand=[dict(self.cand[0], ranking=ranking)])
        for groups in (["A"], ["A", "A"], ["A", " "], ("A", "B")):
            with self.assertRaises(ValueError):
                self.check(groups=groups)
        with self.assertRaises(ValueError):
            self.check([case("a", "X")], [], [])
        with self.assertRaises(ValueError):
            self.check(base=self.cand)

    def test_unknown_and_top_three(self):
        result = self.check(cand=[row("known_secret", "BCA"),
                                  row("unknown_secret", "B")])
        scores = result["paired_candidate"]
        self.assertEqual(scores["unknown_correctness"], 0)
        self.assertEqual(scores["top1"], 0)
        self.assertEqual(scores["top3"], .5)
        self.assertEqual(scores["abstention"], 0)
        for truth in ("A", None):
            r = self.check([case("a", truth)], [row("a")], [row("a", "BCDA")])
            self.assertFalse(r["eligible_for_review"])
            self.assertEqual(r["paired_candidate"]["top3"], 0)
            if truth:
                self.assertIsNone(r["paired_candidate"]["unknown_correctness"])

    def test_asymmetric_coverage(self):
        result = self.check(self.cases + [case("extra")], self.base,
                            [self.cand[1], row("extra", "B")])
        self.assertEqual(result["paired"], 1)
        self.assertEqual(result["missing_baseline"], 1)
        self.assertEqual(result["missing_candidate"], 1)
        self.assertEqual(result["paired_candidate"]["top1"], 1)
        self.assertEqual(result["paired_baseline"]["abstention"], 1)
        self.assertEqual(result["paired_candidate"]["requests_per_paired_case"], 37)
        self.assertFalse(result["eligible_for_review"])

    def test_anonymous_json(self):
        data = json.dumps(self.check(), allow_nan=False)
        for secret in ("known_secret", "unknown_secret", "checkpoint_known_secret",
                       "a" * 64, '"A"', '"ranking"', '"alias"'):
            self.assertNotIn(secret, data)

    def test_net_gain_with_loss(self):
        cases = [case("a"), case("b"), case("c"), case("u", None)]
        base = [row("a"), row("b", "B"), row("c", "B"), row("u", ())]
        cand = [row("a", "B"), row("b"), row("c"), row("u", ())]
        result = self.check(cases, base, cand)
        self.assertEqual(result["top1_improvements"], 2)
        self.assertEqual(result["top1_losses"], 1)
        self.assertFalse(result["eligible_for_review"])

    def test_invalid_control_and_quarantine(self):
        for route in ("chat", "raw"):
            for field in ("invalid_control", "quarantined_runs"):
                with self.subTest(route=route, field=field):
                    candidate = row("known_secret", extended=True)
                    data = candidate["routes"][route]
                    if field == "invalid_control":
                        data["observations"][0]["carriers"][0][0]["control"] = None
                    else:
                        data["parity"] = False
                    result = self.check(cand=[candidate, self.cand[1]])
                    self.assertGreater(result["candidate_accounting"][route][field], 0)
                    self.assertFalse(result["eligible_for_review"])
