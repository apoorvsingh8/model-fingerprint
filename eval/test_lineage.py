import unittest
from copy import deepcopy
from types import MappingProxyType

from lineage import audit


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.cases = [
            self.case("tk", "tune", "cp1", "ln1", "tok1", "A", [0, 2]),
            self.case("tu", "tune", "cp2", "ln2", "tok2", None, []),
            self.case("bk", "blind", "cp3", "ln3", "tok1", "A", [0, 2]),
            self.case("bu", "blind", "cp4", "ln4", "tok4", None, []),
        ]
        self.expected = {
            "tune": {
                "distinct_checkpoints": 2,
                "known_groups": 1,
                "unknown_tokenizer_lineages": 1,
            },
            "blind": {
                "distinct_checkpoints": 2,
                "known_groups": 1,
                "unknown_tokenizer_lineages": 1,
            },
        }

    @staticmethod
    def case(alias, split, checkpoint, lineage, tokenizer, truth, members):
        return {
            "alias": alias,
            "split": split,
            "checkpoint": checkpoint,
            "lineage": lineage,
            "tokenizer_lineage": tokenizer,
            "truth": truth,
            "provenance": "verified",
            "compatible_members": members,
        }

    def assert_invalid_change(self, index, **changes):
        cases = deepcopy(self.cases)
        cases[index].update(changes)
        with self.assertRaises(ValueError):
            audit(cases)

    def test_minimal_valid_controls_and_shared_known_tokenizer(self):
        self.assertEqual(audit(self.cases), self.expected)

    def test_distinct_grouping_and_repeat_accounting(self):
        cases = self.cases + [
            dict(self.cases[0], alias="tk-repeat", compatible_members=[2, 0]),
            dict(self.cases[1], alias="tu-repeat"),
            self.case("tk2", "tune", "cp5", "ln1", "tok5", "A", [1]),
            self.case("tk3", "tune", "cp6", "ln6", "tok6", "B", [3]),
            self.case("tu2", "tune", "cp7", "ln7", "tok2", None, []),
            self.case("bu2", "blind", "cp8", "ln8", "tok8", None, []),
            self.case("bk2", "blind", "cp9", "ln3", "tok1", "A", [4]),
        ]
        expected = {
            "tune": {
                "distinct_checkpoints": 5,
                "known_groups": 2,
                "unknown_tokenizer_lineages": 1,
            },
            "blind": {
                "distinct_checkpoints": 4,
                "known_groups": 1,
                "unknown_tokenizer_lineages": 2,
            },
        }
        self.assertEqual(audit(cases), expected)
        self.assertEqual(audit(reversed(cases)), expected)

    def test_single_pass_iterable(self):
        self.assertEqual(audit(case for case in self.cases), self.expected)

    def test_extra_fields_are_allowed(self):
        cases = [dict(case, metadata={"notes": ["extra"]}) for case in self.cases]
        self.assertEqual(audit(cases), self.expected)

    def test_printable_internal_spaces_and_unicode(self):
        cases = deepcopy(self.cases)
        cases[0].update(
            alias="α model",
            checkpoint="checkpoint 1",
            lineage="family α",
            tokenizer_lineage="tokenizer α",
            truth="group α",
        )
        self.assertEqual(audit(cases), self.expected)

    def test_zero_and_large_member_indices(self):
        cases = deepcopy(self.cases)
        cases[0]["compatible_members"] = [0, 10**100]
        self.assertEqual(audit(cases), self.expected)

    def test_invalid_outer_inputs(self):
        for value in (None, 42, False, 1.5, "cases", b"cases", {}, self.cases[0],
                      MappingProxyType(self.cases[0]), [], (), iter(())):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    audit(value)

    def test_malformed_records(self):
        for record in (None, False, 1, "case", b"case", [], (), {},
                       MappingProxyType(self.cases[0])):
            with self.subTest(record=record):
                with self.assertRaises(ValueError):
                    audit(self.cases + [record])

    def test_each_required_field_is_mandatory(self):
        for field in self.cases[0]:
            with self.subTest(field=field):
                cases = deepcopy(self.cases)
                del cases[0][field]
                with self.assertRaises(ValueError):
                    audit(cases)

    def test_invalid_names_and_truth(self):
        for field in ("alias", "checkpoint", "lineage", "tokenizer_lineage", "truth"):
            for value in ("", " ", " leading", "trailing ", "\tname", "name\n",
                          "a\tb", "a\nb", "a\x00b", "a\u200bb", "\u00a0name",
                          "name\u00a0", 0, False, True, [], {}, b"name"):
                with self.subTest(field=field, value=value):
                    self.assert_invalid_change(0, **{field: value})
            if field != "truth":
                with self.subTest(field=field, value=None):
                    self.assert_invalid_change(0, **{field: None})

    def test_invalid_splits(self):
        for value in ("", "train", "test", "Tune", "BLIND", " tune", "blind ",
                      None, False, 0, [], {}):
            with self.subTest(value=value):
                self.assert_invalid_change(0, split=value)

    def test_unverified_provenance_for_known_and_unknown(self):
        for index in (0, 1):
            for value in (None, False, True, "", "unverified", "inferred",
                          "Verified", " verified", "verified ", [], {}):
                with self.subTest(index=index, value=value):
                    self.assert_invalid_change(index, provenance=value)

    def test_truth_and_members_must_agree(self):
        self.assert_invalid_change(0, compatible_members=[])
        self.assert_invalid_change(1, compatible_members=[0])
        self.assert_invalid_change(0, truth=None)
        self.assert_invalid_change(1, truth="B")

    def test_members_must_be_lists(self):
        for index, values in (
            (0, (None, 0, "0", (0,), {0}, {"member": 0}, iter([0]))),
            (1, (None, False, "", (), set(), {}, iter(()))),
        ):
            for value in values:
                with self.subTest(index=index, value=value):
                    self.assert_invalid_change(index, compatible_members=value)

    def test_invalid_member_indices(self):
        class IntegerSubclass(int):
            pass

        for member in (-1, -10**100, 0.0, 1.0, "0", None, [], {}, IntegerSubclass(1)):
            with self.subTest(member=member):
                self.assert_invalid_change(0, compatible_members=[member])

    def test_boolean_indices_are_rejected_even_without_duplicates(self):
        for members in ([False], [True], [2, False], [2, True]):
            with self.subTest(members=members):
                self.assert_invalid_change(0, compatible_members=members)

    def test_duplicate_member_indices(self):
        for members in ([0, 0], [1, 2, 1], [3, 3, 3]):
            with self.subTest(members=members):
                self.assert_invalid_change(0, compatible_members=members)

    def test_each_split_requires_known_and_unknown_controls(self):
        for index, case in enumerate(self.cases):
            with self.subTest(split=case["split"], truth=case["truth"]):
                with self.assertRaises(ValueError):
                    audit(self.cases[:index] + self.cases[index + 1:])

    def test_missing_entire_split(self):
        for split in ("tune", "blind"):
            with self.subTest(split=split):
                with self.assertRaises(ValueError):
                    audit([case for case in self.cases if case["split"] == split])

    def test_alias_reuse_within_and_across_splits(self):
        self.assert_invalid_change(1, alias="tk")
        self.assert_invalid_change(2, alias="tk")
        with self.assertRaises(ValueError):
            audit(self.cases + [deepcopy(self.cases[0])])

    def test_checkpoint_reuse_requires_consistent_signature(self):
        for changes in (
            {"split": "blind"},
            {"lineage": "different-lineage"},
            {"tokenizer_lineage": "different-tokenizer"},
            {"truth": "B"},
            {"compatible_members": [0]},
            {"compatible_members": [0, 1]},
            {"compatible_members": [0, 2, 3]},
            {"truth": None, "compatible_members": []},
        ):
            with self.subTest(changes=changes):
                repeat = dict(self.cases[0], alias="repeat", **changes)
                with self.assertRaises(ValueError):
                    audit(self.cases + [repeat])

    def test_checkpoint_reuse_across_otherwise_disjoint_splits(self):
        self.assert_invalid_change(2, checkpoint="cp1")

    def test_unknown_checkpoint_reuse_with_different_tokenizer(self):
        repeat = dict(self.cases[1], alias="repeat", tokenizer_lineage="new-tokenizer")
        with self.assertRaises(ValueError):
            audit(self.cases + [repeat])

    def test_checkpoint_lineages_cannot_overlap_across_splits(self):
        for tune_index in (0, 1):
            for blind_index in (2, 3):
                with self.subTest(tune_index=tune_index, blind_index=blind_index):
                    self.assert_invalid_change(
                        blind_index, lineage=self.cases[tune_index]["lineage"]
                    )

    def test_conflicting_known_labels_for_one_tokenizer(self):
        for split in ("tune", "blind"):
            with self.subTest(split=split):
                extra = self.case("extra", split, "cp5", "ln5", "tok1", "B", [1])
                with self.assertRaises(ValueError):
                    audit(self.cases + [extra])

    def test_known_and_unknown_labels_conflict_in_either_order(self):
        cases = deepcopy(self.cases)
        cases[1]["tokenizer_lineage"] = "tok1"
        for records in (cases, list(reversed(cases))):
            with self.subTest(first=records[0]["alias"]):
                with self.assertRaises(ValueError):
                    audit(records)

    def test_unknown_tokenizer_leakage_across_splits(self):
        cases = deepcopy(self.cases)
        cases[3]["tokenizer_lineage"] = "tok2"
        for records in (cases, list(reversed(cases))):
            with self.subTest(first=records[0]["alias"]):
                with self.assertRaises(ValueError):
                    audit(records)

    def test_success_does_not_mutate_inputs(self):
        cases = deepcopy(self.cases)
        cases[0]["compatible_members"] = [2, 0]
        cases[0]["metadata"] = {"nested": [1, 2]}
        cases.append(dict(cases[0], alias="repeat", compatible_members=[0, 2]))
        original = deepcopy(cases)
        self.assertEqual(audit(cases), self.expected)
        self.assertEqual(cases, original)

    def test_failure_does_not_mutate_inputs(self):
        cases = deepcopy(self.cases)
        cases[0]["compatible_members"] = [2, 0]
        cases.append(dict(cases[0], alias="repeat", compatible_members=[2, 2]))
        original = deepcopy(cases)
        with self.assertRaises(ValueError):
            audit(cases)
        self.assertEqual(cases, original)

    def test_results_are_independent_across_calls_and_splits(self):
        result = audit(self.cases)
        result["tune"]["known_groups"] = 999
        self.assertEqual(result["blind"], self.expected["blind"])
        result.clear()
        self.assertEqual(audit(self.cases), self.expected)


if __name__ == "__main__":
    unittest.main()
