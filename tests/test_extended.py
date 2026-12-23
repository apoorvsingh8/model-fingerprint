import hashlib
import itertools
import json
import random
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from build import extended


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def marker_hash(marker):
    return sha256(marker.encode("utf-8"))


def canonical_hash(value):
    return sha256(
        json.dumps(
            value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ).encode("ascii")
    )


def exhaustive_cover(masks):
    goal = 0
    for mask in masks.values():
        goal |= mask
    keys = sorted(masks)
    for size in range(len(keys) + 1):
        for chosen in itertools.combinations(keys, size):
            covered = 0
            for key in chosen:
                covered |= masks[key]
            if covered == goal:
                return chosen
    raise AssertionError("No cover found")


class SyntheticTokenizer:
    carriers = (("Repeat after me: «", "»"), ("\n", "\n"))

    def __init__(self, config):
        self.config = config
        self.padding_disabled = False
        self.truncation_disabled = False
        self.calls = []

    @classmethod
    def from_str(cls, raw):
        config = json.loads(raw)["synthetic"]
        if config.get("load_error"):
            raise ValueError("Synthetic load failure")
        return cls(config)

    def no_padding(self):
        self.padding_disabled = True

    def no_truncation(self):
        self.truncation_disabled = True

    def encode(self, text, *, add_special_tokens):
        if not self.padding_disabled or not self.truncation_disabled:
            raise AssertionError("Padding and truncation must be disabled")
        if add_special_tokens is not False:
            raise AssertionError("Unexpected special tokens")
        self.calls.append(text)
        for index, (left, right) in enumerate(self.carriers):
            if text.startswith(left) and text.endswith(right):
                marker = text[len(left):len(text) - len(right)]
                if marker and self.config.get("measurement_error"):
                    raise RuntimeError("Synthetic measurement failure")
                count = self.config["baselines"][index]
                if marker:
                    count += self.config["deltas"][marker][index]
                if count < 0:
                    raise AssertionError("Invalid synthetic token count")
                return SimpleNamespace(ids=list(range(count)))
        raise AssertionError("Unexpected carrier")


class MinimumCoverTests(unittest.TestCase):
    def check_cover(self, masks):
        expected = exhaustive_cover(masks)
        self.assertEqual(extended.minimum_cover(masks), expected)
        reversed_masks = dict(reversed(list(masks.items())))
        self.assertEqual(extended.minimum_cover(reversed_masks), expected)

    def test_empty_zero_duplicate_and_sparse_masks(self):
        for masks in (
            {},
            {"a": 0, "b": 0},
            {"z": 7, "a": 7, "b": 0},
            {"c": 1 << 130, "a": 1, "b": 1 << 65},
            {"a": 1, "b": 2, "c": 3, "d": 3},
            {"a": 3, "b": 12, "c": 5, "d": 10},
        ):
            with self.subTest(masks=masks):
                self.check_cover(masks)

    def test_greedy_trap(self):
        masks = {"a": 0b001111, "b": 0b010011, "c": 0b101100}
        self.assertEqual(extended.minimum_cover(masks), ("b", "c"))

    def test_lexicographic_tie_with_repeated_coverage(self):
        masks = {"z": 3, "d": 10, "c": 5, "b": 12, "a": 3}
        self.assertEqual(extended.minimum_cover(masks), ("a", "b"))

    def test_all_small_masks_against_exhaustive_search(self):
        for values in itertools.product(range(8), repeat=4):
            masks = dict(zip(("d", "b", "a", "c"), values))
            with self.subTest(values=values):
                self.check_cover(masks)

    def test_seeded_larger_instances_against_exhaustive_search(self):
        rng = random.Random(19073)
        for trial in range(100):
            keys = [marker_hash(str(i)) for i in range(rng.randrange(1, 11))]
            rng.shuffle(keys)
            masks = {key: rng.getrandbits(9) for key in keys}
            with self.subTest(trial=trial):
                self.check_cover(masks)


class ReportTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cache = self.root / "cache"
        self.sources = {}

    def asset(
        self,
        repo,
        markers=(),
        deltas=None,
        baselines=(10, 20),
        entries=None,
        postprocessor=None,
        **flags,
    ):
        if entries is None:
            entries = [
                {"id": index, "content": marker, "special": True}
                for index, marker in enumerate(markers)
            ]
        asset = {
            "added_tokens": entries,
            "post_processor": postprocessor,
            "synthetic": {
                "baselines": list(baselines),
                "deltas": {} if deltas is None else deltas,
                **flags,
            },
        }
        raw = json.dumps(asset, ensure_ascii=False).encode("utf-8")
        path = self.cache / repo / "tokenizer.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        source = {
            "repo": repo,
            "revision": "synthetic-revision",
            "files": {"tokenizer.json": sha256(raw)},
        }
        self.sources[repo] = source
        return source

    def compare(self, *repos, tokenizer_class=SyntheticTokenizer):
        return extended.compare_group(
            list(repos), self.sources, self.cache, tokenizer_class
        )

    def build(self, groups, records=None, runtime=SyntheticTokenizer):
        reference = {
            "version": "fixture-v1",
            "groups": [
                {"models": [{"repo": repo} for repo in group]}
                for group in groups
            ],
        }
        reference_path = self.root / "reference.json"
        sources_path = self.root / "sources.json"
        reference_path.write_text(json.dumps(reference), encoding="utf-8")
        if records is None:
            records = list(self.sources.values())
        sources_path.write_text(json.dumps(records), encoding="utf-8")
        module = (
            None if runtime is None
            else SimpleNamespace(__version__="0.22.2", Tokenizer=runtime)
        )
        with patch.dict(sys.modules, {"tokenizers": module}):
            return extended.build(reference_path, sources_path, self.cache)

    def test_measure_uses_independent_baselines_and_signed_deltas(self):
        encoder = SyntheticTokenizer({
            "baselines": [8, 13],
            "deltas": {"α": [-2, 3], "β": [0, -1]},
        })
        encoder.no_padding()
        encoder.no_truncation()
        self.assertEqual(
            extended.measure(encoder, ["α", "β"]),
            ([8, 13], {"α": [-2, 3], "β": [0, -1]}),
        )
        self.assertEqual(
            encoder.calls,
            [
                "Repeat after me: «»",
                "Repeat after me: «α»",
                "Repeat after me: «β»",
                "\n\n",
                "\nα\n",
                "\nβ\n",
            ],
        )

    def test_measure_empty_panel(self):
        encoder = SyntheticTokenizer({"baselines": [3, 0], "deltas": {}})
        encoder.no_padding()
        encoder.no_truncation()
        self.assertEqual(extended.measure(encoder, []), ([3, 0], {}))

    def test_witnesses_and_selected_deltas_align_across_members(self):
        x, y, z = "α-marker", "β-marker", "γ-marker"
        repos = ["org/a", "org/b", "org/c", "org/d"]
        inventories = [[x, z], [y], [], [x, y, z]]
        readings = [
            {x: [1, 2], y: [0, 0], z: [3, 4]},
            {x: [0, 0], y: [5, 6], z: [0, 0]},
            {x: [0, 0], y: [0, 0], z: [0, 0]},
            {x: [1, 2], y: [5, 6], z: [3, 4]},
        ]
        for i, repo in enumerate(repos):
            self.asset(repo, inventories[i], readings[i], (10 + i, 20 + i))
        report = self.compare(*repos)
        chosen_x = min((x, z), key=marker_hash)
        selected = sorted([chosen_x, y], key=marker_hash)
        selected_hashes = [marker_hash(marker) for marker in selected]
        self.assertEqual(report["selected_marker_hashes"], selected_hashes)
        self.assertEqual(report["selected_count"], 2)
        for i, member in enumerate(report["members"]):
            self.assertEqual(member["encoder_status"], "available")
            self.assertEqual(member["baseline_counts"], [10 + i, 20 + i])
            self.assertEqual(
                member["selected_deltas"],
                [readings[i][marker] for marker in selected],
            )
        pairs = list(itertools.combinations(range(4), 2))
        self.assertEqual(len(report["pairs"]), len(pairs))
        for pair, (i, j) in zip(report["pairs"], pairs):
            panel = set(inventories[i]) ^ set(inventories[j])
            expected_witnesses = [
                marker_hash(marker) for marker in selected if marker in panel
            ]
            self.assertEqual(pair["members"], [i, j])
            self.assertEqual(pair["candidate_count"], len(panel))
            self.assertEqual(pair["per_carrier_counts"], [len(panel)] * 2)
            self.assertEqual(pair["both_count"], len(panel))
            self.assertTrue(pair["separated"])
            self.assertEqual(pair["witness_hashes"], expected_witnesses)
            self.assertNotIn("reason", pair)
        serialized = json.dumps(report, ensure_ascii=False)
        for value in repos + [x, y, z]:
            self.assertNotIn(value, serialized)

    def test_equal_inventory_ignores_ids_order_and_postprocessor(self):
        first = [
            {"content": "x", "id": 1, "special": True},
            {"content": "y", "id": 2, "special": False},
        ]
        second = [
            {"content": "y", "id": 101, "special": False},
            {"content": "x", "id": 102, "special": True},
        ]
        self.asset("org/a", entries=first, postprocessor={"type": "first"})
        self.asset("org/b", entries=second, postprocessor={"type": "second"})
        report = self.compare("org/a", "org/b")
        a, b = report["members"]
        self.assertEqual(a["added_count"], 2)
        self.assertEqual(a["special_count"], 1)
        self.assertEqual(a["added_hash"], b["added_hash"])
        self.assertEqual(a["special_hash"], b["special_hash"])
        self.assertNotEqual(a["postprocessor_hash"], b["postprocessor_hash"])
        self.assertEqual(a["special_hash"], canonical_hash({"x": {"special": True}}))
        self.assertEqual(report["selected_marker_hashes"], [])
        for member in (a, b):
            self.assertEqual(member["selected_deltas"], [])
            self.assertNotIn("baseline_counts", member)
        self.assertEqual(report["pairs"], [{
            "members": [0, 1],
            "separated": False,
            "candidate_count": 0,
            "per_carrier_counts": [0, 0],
            "both_count": 0,
            "reason": "no_differing_added_markers",
            "witness_hashes": [],
        }])

    def test_empty_inventories_and_small_groups(self):
        self.asset("org/a")
        self.asset("org/b")
        for repos in ((), ("org/a",), ("org/a", "org/b")):
            with self.subTest(repos=repos):
                report = self.compare(*repos)
                self.assertEqual(report["selected_count"], 0)
                self.assertEqual(report["selected_marker_hashes"], [])
                self.assertEqual(len(report["members"]), len(repos))
                self.assertEqual(len(report["pairs"]), int(len(repos) == 2))
                for member in report["members"]:
                    self.assertEqual(member["selected_deltas"], [])
                if report["pairs"]:
                    self.assertEqual(
                        report["pairs"][0]["reason"], "no_differing_added_markers"
                    )

    def test_missing_marker_with_empty_properties_is_a_candidate(self):
        self.asset(
            "org/a", entries=[{"content": "x", "id": 42}], deltas={"x": [1, 1]}
        )
        self.asset("org/b", deltas={"x": [2, 2]})
        report = self.compare("org/a", "org/b")
        self.assertEqual(report["pairs"][0]["candidate_count"], 1)
        self.assertEqual(report["selected_marker_hashes"], [marker_hash("x")])

    def test_property_change_with_equal_deltas_and_different_baselines(self):
        for i, repo in enumerate(("org/a", "org/b")):
            self.asset(
                repo,
                entries=[{"content": "x", "special": True, "lstrip": bool(i)}],
                deltas={"x": [-1, 2]},
                baselines=(5 + i, 20 + 3 * i),
            )
        report = self.compare("org/a", "org/b")
        pair = report["pairs"][0]
        self.assertEqual(pair["candidate_count"], 1)
        self.assertEqual(pair["per_carrier_counts"], [0, 0])
        self.assertEqual(pair["both_count"], 0)
        self.assertEqual(pair["reason"], "equal_baseline_deltas")
        self.assertFalse(pair["separated"])
        self.assertEqual(pair["witness_hashes"], [])
        self.assertEqual(report["selected_count"], 0)
        self.assertNotEqual(
            report["members"][0]["special_hash"],
            report["members"][1]["special_hash"],
        )

    def test_carrier_only_disagreement_requires_same_marker_on_both(self):
        for deltas, counts in (
            ({"x": [1, 0]}, [1, 0]),
            ({"x": [0, 1]}, [0, 1]),
            ({"x": [1, 0], "y": [0, 1]}, [1, 1]),
        ):
            with self.subTest(deltas=deltas):
                self.asset("org/a", list(deltas), deltas)
                self.asset("org/b", deltas={key: [0, 0] for key in deltas})
                report = self.compare("org/a", "org/b")
                pair = report["pairs"][0]
                self.assertFalse(pair["separated"])
                self.assertEqual(pair["reason"], "carrier_dependent")
                self.assertEqual(pair["per_carrier_counts"], counts)
                self.assertEqual(pair["both_count"], 0)
                self.assertEqual(pair["witness_hashes"], [])
                self.assertEqual(report["selected_marker_hashes"], [])

    def test_same_inventory_pair_cannot_use_another_pairs_marker(self):
        self.asset("org/a", ["x"], {"x": [1, 1]})
        self.asset("org/b", ["x"], {"x": [2, 2]})
        self.asset("org/c", [], {"x": [3, 3]})
        report = self.compare("org/a", "org/b", "org/c")
        first, second, third = report["pairs"]
        self.assertEqual(first["reason"], "no_differing_added_markers")
        self.assertEqual(first["witness_hashes"], [])
        self.assertFalse(first["separated"])
        for pair in (second, third):
            self.assertEqual(pair["witness_hashes"], [marker_hash("x")])

    def test_malformed_pins_rejected_before_asset_lookup(self):
        for pin in (
            None, False, 123, [], {}, "", "a" * 63, "a" * 65,
            "g" * 64, "0" * 64 + "\n", " " + "a" * 63, "１２" * 32,
        ):
            with self.subTest(pin=pin):
                source = {"revision": "r", "files": {"tokenizer.json": pin}}
                with self.assertRaisesRegex(ValueError, "invalid SHA256 pin"):
                    extended.load_member("org/a", source, self.cache, None)

    def test_uppercase_pin_normalized_and_verified(self):
        source = self.asset("org/a", ["é"])
        expected = source["files"]["tokenizer.json"]
        source["files"]["tokenizer.json"] = expected.upper()
        member, entries, encoder = extended.load_member(
            "org/a", source, self.cache, SyntheticTokenizer
        )
        self.assertEqual(member["pinned_sha256"], expected)
        self.assertEqual(member["repo_hash"], canonical_hash("org/a"))
        self.assertEqual(entries, {"é": {"special": True}})
        self.assertIsInstance(encoder, SyntheticTokenizer)

    def test_hash_mismatch_precedes_parsing_and_encoder_construction(self):
        source = self.asset("org/a")
        (self.cache / "org/a" / "tokenizer.json").write_bytes(b"invalid JSON")
        runtime = Mock()
        with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
            extended.load_member("org/a", source, self.cache, runtime)
        runtime.from_str.assert_not_called()

    def test_unsafe_repository_names(self):
        source = {"revision": "r", "files": {}}
        for repo in (
            "", "org", "org/", "/repo", "/org/repo", "org//repo",
            "org/repo/sub", "../repo", "org/..", "./repo", "org/.",
            "org/.hidden", ".org/repo", "org\\repo", "org/a\\b",
            "org/a b", "org/a\n", "org/%2e%2e", "org/é", "C:/repo",
            "org/\x00bad", "https://example.invalid/repo",
        ):
            with self.subTest(repo=repo):
                with self.assertRaisesRegex(ValueError, "invalid repository name"):
                    extended.load_member(repo, source, self.cache, None)

    def test_invalid_inventory(self):
        for entries in (
            [{"content": "x", "id": 1}, {"content": "x", "id": 2}],
            [{"content": None}],
            [{"content": 5}],
            [{"content": []}],
        ):
            with self.subTest(entries=entries):
                source = self.asset("org/a", entries=entries)
                with self.assertRaisesRegex(ValueError, "invalid added-token inventory"):
                    extended.load_member("org/a", source, self.cache, None)

    def test_unlisted_missing_and_failed_encoders(self):
        self.sources["org/a"] = {"revision": "r", "files": {}}
        self.sources["org/b"] = {
            "revision": "r",
            "files": {"tokenizer.json": "A" * 64},
        }
        self.asset("org/c", ["x"], load_error=True)
        self.asset("org/d", ["y"])
        report = self.compare("org/a", "org/b", "org/c", "org/d")
        members = report["members"]
        self.assertEqual(
            [m["encoder_status"] for m in members],
            ["asset_unlisted", "asset_missing", "encoder_load_failed", "available"],
        )
        self.assertNotIn("pinned_sha256", members[0])
        self.assertEqual(members[1]["pinned_sha256"], "a" * 64)
        self.assertEqual(members[2]["added_count"], 1)
        self.assertEqual([m["selected_deltas"] for m in members], [None, None, None, []])
        self.assertEqual(report["selected_count"], 0)
        self.assertEqual(len(report["pairs"]), 6)
        for pair in report["pairs"]:
            self.assertEqual(pair["reason"], "encoder_unavailable")
            self.assertFalse(pair["separated"])
            self.assertEqual(pair["witness_hashes"], [])
            self.assertNotIn("candidate_count", pair)

    def test_measurement_failure_preserves_other_pairs_and_bit_positions(self):
        self.asset("org/a", ["x"], {"x": [3, 4]}, measurement_error=True)
        self.asset("org/b", ["x"], {"x": [1, 2]})
        self.asset("org/c", [], {"x": [0, 0]})
        report = self.compare("org/a", "org/b", "org/c")
        failed, b, c = report["members"]
        self.assertEqual(failed["encoder_status"], "measurement_failed")
        self.assertIsNone(failed["selected_deltas"])
        self.assertNotIn("baseline_counts", failed)
        self.assertEqual(b["selected_deltas"], [[1, 2]])
        self.assertEqual(c["selected_deltas"], [[0, 0]])
        self.assertEqual(report["selected_marker_hashes"], [marker_hash("x")])
        for pair in report["pairs"][:2]:
            self.assertEqual(pair["reason"], "encoder_unavailable")
            self.assertEqual(pair["witness_hashes"], [])
        surviving = report["pairs"][2]
        self.assertEqual(surviving["members"], [1, 2])
        self.assertTrue(surviving["separated"])
        self.assertEqual(surviving["witness_hashes"], [marker_hash("x")])

    def test_build_without_runtime_preserves_inventory_metadata(self):
        self.asset("org/a", ["x"])
        self.asset("org/b")
        result = self.build([["org/b", "org/a"]], runtime=None)
        self.assertIsNone(result["runtime_revision"])
        group = result["groups"][0]
        self.assertEqual([m["added_count"] for m in group["members"]], [1, 0])
        for member in group["members"]:
            self.assertEqual(member["encoder_status"], "runtime_unavailable")
            self.assertIsNone(member["selected_deltas"])
        self.assertEqual(group["pairs"][0]["reason"], "encoder_unavailable")
        self.assertEqual(group["selected_count"], 0)

    def test_build_is_deterministic_under_input_permutations(self):
        for repo in ("org/a", "org/b", "org/c"):
            self.asset(repo)
        groups = [["org/c", "org/b"], ["org/a"], ["org/b", "org/a"], []]
        first = self.build(groups)
        second = self.build(
            [list(reversed(group)) for group in reversed(groups)],
            records=list(reversed(list(self.sources.values()))),
        )
        self.assertEqual(first, second)
        self.assertEqual(first["reference_revision"], "fixture-v1")
        self.assertEqual(first["runtime_revision"], "0.22.2")
        self.assertEqual(
            first["carrier_hashes"],
            [canonical_hash(carrier) for carrier in SyntheticTokenizer.carriers],
        )
        self.assertEqual(
            [[m["repo_hash"] for m in group["members"]] for group in first["groups"]],
            [
                [canonical_hash("org/a"), canonical_hash("org/b")],
                [canonical_hash("org/b"), canonical_hash("org/c")],
            ],
        )

    def test_build_rejects_duplicate_sources_and_group_members(self):
        source = self.asset("org/a")
        with self.assertRaisesRegex(ValueError, "duplicate source repository"):
            self.build([], records=[source, dict(source)])
        with self.assertRaisesRegex(ValueError, "duplicate repository within group"):
            self.build([["org/a", "org/a"]])

    def test_build_rejects_runtime_version_mismatch(self):
        self.build([])
        runtime = SimpleNamespace(__version__="9.9.9", Tokenizer=SyntheticTokenizer)
        with patch.dict(sys.modules, {"tokenizers": runtime}):
            with self.assertRaisesRegex(
                ValueError, r"expected tokenizers 0\.22\.2, found 9\.9\.9"
            ):
                extended.build(
                    self.root / "reference.json",
                    self.root / "sources.json",
                    self.cache,
                )


if __name__ == "__main__":
    unittest.main()
