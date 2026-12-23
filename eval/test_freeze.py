import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import run


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class FreezeVerifiedTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plan = self.root / "plan.json"
        self.reference = self.root / "reference.json"
        self.manifest = self.root / "manifest.json"
        self.source_manifest = self.root / "sources.json"
        self.controlled_report = self.root / "report.json"

        self.ref = {
            "version": "v1",
            "groups": [
                {
                    "name": "alpha",
                    "models": [{"repo": "abc/def"}],
                    "values": list(range(1, 13)),
                },
                {
                    "name": "bravo",
                    "models": [{"repo": "ghi/jkl"}],
                    "values": list(range(13, 25)),
                },
            ],
            "probes": ["probe%d" % i for i in range(12)],
            "prefix": "prefix",
            "suffix": "suffix",
            "sets": [list(range(12))],
        }

        self.cases = []
        self.sources = {"sources": []}
        for i, (split, truth) in enumerate([
            ("tune", "alpha"),
            ("tune", None),
            ("blind", "bravo"),
            ("blind", None),
        ]):
            repo = "lab/source%d" % i
            source_file = self.root / ("source%d" % i) / "tokenizer.json"
            source_file.parent.mkdir()
            source_file.write_bytes(
                json.dumps({"synthetic": i}, sort_keys=True).encode()
            )
            self.sources["sources"].append({
                "repo": repo,
                "revision": "%040x" % (i + 1),
                "files": {
                    "tokenizer.json": sha256(source_file.read_bytes()),
                },
            })
            self.cases.append({
                "alias": "Q%03d" % (i + 1),
                "checkpoint": "checkpoint%d" % i,
                "split": split,
                "truth": truth,
                "source_repo": repo,
                "lineage": "lineage%d" % i,
                "tokenizer_lineage": "tokenizer%d" % i,
                "provenance": "verified",
                "compatible_members": [0] if truth is not None else [],
                "set": list(range(12)),
                "model_id": "M%03d" % (i + 1),
                "system": "S%03d" % (i + 1),
                "template": "T%03d" % (i + 1),
                "repeat": 0,
                "quantization": "4bit",
                "sampling": {"temperature": 0},
            })

        self.write_json(self.reference, self.ref)
        self.report = {
            "reference_revision": self.ref["version"],
            "reference_sha256": sha256(self.reference.read_bytes()),
        }
        self.write_inputs()

    @staticmethod
    def write_json(path, document):
        path.write_bytes(
            (json.dumps(document, indent=2, allow_nan=False) + "\n").encode()
        )

    def write_inputs(self):
        self.write_json(self.plan, self.cases)
        self.write_json(self.source_manifest, self.sources)
        self.write_json(self.controlled_report, self.report)

    def freeze(self, manifest=None):
        return run.freeze_verified(
            self.plan,
            self.reference,
            self.manifest if manifest is None else manifest,
            self.source_manifest,
            self.controlled_report,
        )

    def assert_rejected(self):
        self.write_inputs()
        with self.assertRaises(ValueError):
            self.freeze()
        self.assertFalse(self.manifest.exists())

    def test_freeze_binds_exact_input_bytes_and_preserves_cases(self):
        result = self.freeze()
        raw = self.manifest.read_bytes()
        frozen = json.loads(raw)

        self.assertEqual(result, sha256(raw))
        self.assertEqual(frozen["version"], 2)
        self.assertEqual(frozen["cases"], self.cases)
        self.assertEqual(
            frozen["reference_sha256"], sha256(self.reference.read_bytes())
        )
        self.assertEqual(
            frozen["source_manifest_sha256"],
            sha256(self.source_manifest.read_bytes()),
        )
        self.assertEqual(
            frozen["controlled_report_sha256"],
            sha256(self.controlled_report.read_bytes()),
        )
        self.assertIn("lineage_audit", frozen)
        self.assertIsInstance(frozen["lineage_audit"], dict)
        self.assertEqual(
            raw, json.dumps(frozen, sort_keys=True, allow_nan=False).encode()
        )

    def test_source_and_report_bindings_change_independently(self):
        self.freeze()
        original = json.loads(self.manifest.read_bytes())

        for path, field in [
            (self.source_manifest, "source_manifest_sha256"),
            (self.controlled_report, "controlled_report_sha256"),
        ]:
            with self.subTest(field=field):
                before = path.read_bytes()
                try:
                    path.write_bytes(before + b" \n")
                    output = self.root / (field + ".json")
                    self.freeze(output)
                    changed = json.loads(output.read_bytes())
                    self.assertNotEqual(changed[field], original[field])
                    self.assertEqual(changed[field], sha256(path.read_bytes()))
                    expected = dict(original)
                    expected[field] = sha256(path.read_bytes())
                    self.assertEqual(changed, expected)
                finally:
                    path.write_bytes(before)

    def test_exclusive_creation_preserves_existing_manifest(self):
        sentinel = b"existing manifest\n"
        self.manifest.write_bytes(sentinel)
        with self.assertRaises(FileExistsError):
            self.freeze()
        self.assertEqual(self.manifest.read_bytes(), sentinel)

    def test_second_freeze_cannot_overwrite_first(self):
        self.freeze()
        original = self.manifest.read_bytes()
        self.sources["sources"][0]["revision"] = "f" * 40
        self.write_inputs()
        with self.assertRaises(FileExistsError):
            self.freeze()
        self.assertEqual(self.manifest.read_bytes(), original)

    def test_known_and_unknown_support_in_each_split(self):
        self.freeze()
        frozen = json.loads(self.manifest.read_bytes())
        for split in ("tune", "blind"):
            with self.subTest(split=split):
                cases = [c for c in frozen["cases"] if c["split"] == split]
                known = [c for c in cases if c["truth"] is not None]
                unknown = [c for c in cases if c["truth"] is None]
                self.assertEqual(len(known), 1)
                self.assertEqual(len(unknown), 1)
                self.assertEqual(known[0]["compatible_members"], [0])
                self.assertEqual(unknown[0]["compatible_members"], [])

    def test_missing_known_or_unknown_support(self):
        original = self.cases
        for i, case in enumerate(original):
            with self.subTest(split=case["split"], truth=case["truth"]):
                self.cases = original[:i] + original[i + 1:]
                self.assert_rejected()

    def test_bad_controlled_reference_sha256(self):
        self.report["reference_sha256"] = "0" * 64
        self.assert_rejected()

    def test_changed_reference_bytes_invalidate_report(self):
        self.reference.write_bytes(self.reference.read_bytes() + b"\n")
        self.assert_rejected()

    def test_bad_controlled_reference_revision(self):
        self.report["reference_revision"] = "v2"
        self.assert_rejected()

    def test_missing_controlled_reference_revision(self):
        del self.report["reference_revision"]
        self.assert_rejected()

    def test_revision_only_controlled_report(self):
        del self.report["reference_sha256"]
        self.write_inputs()
        self.freeze()
        frozen = json.loads(self.manifest.read_bytes())
        self.assertEqual(
            frozen["controlled_report_sha256"],
            sha256(self.controlled_report.read_bytes()),
        )

    def test_bad_source_revision(self):
        for revision in ("", "main", "a" * 39, "a" * 41, "g" * 40, None, 123):
            with self.subTest(revision=revision):
                self.sources["sources"][0]["revision"] = revision
                self.assert_rejected()

    def test_uppercase_hex_source_pins(self):
        source = self.sources["sources"][0]
        source["revision"] = "ABCDEF12" * 5
        source["files"]["tokenizer.json"] = (
            source["files"]["tokenizer.json"].upper()
        )
        self.write_inputs()
        self.freeze()
        self.assertTrue(self.manifest.is_file())

    def test_invalid_source_file_sha256(self):
        for checksum in ("", "a" * 63, "a" * 65, "z" * 64, None, 42):
            with self.subTest(checksum=checksum):
                self.sources["sources"][0]["files"]["tokenizer.json"] = checksum
                self.assert_rejected()

    def test_missing_source_file_pins(self):
        for files in ({}, [], None):
            with self.subTest(files=files):
                self.sources["sources"][0]["files"] = files
                self.assert_rejected()

    def test_duplicate_source_repo(self):
        self.sources["sources"].append(dict(self.sources["sources"][0]))
        self.assert_rejected()

    def test_unregistered_source_repo(self):
        self.cases[0]["source_repo"] = "lab/unregistered"
        self.assert_rejected()

    def test_source_repo_overlap_across_splits(self):
        self.cases[2]["source_repo"] = self.cases[0]["source_repo"]
        self.assert_rejected()

    def test_source_repo_overlap_within_split_across_checkpoints(self):
        self.cases[1]["source_repo"] = self.cases[0]["source_repo"]
        self.assert_rejected()

    def test_checkpoint_overlap_across_splits(self):
        self.cases[3]["checkpoint"] = self.cases[1]["checkpoint"]
        self.cases[3]["lineage"] = self.cases[1]["lineage"]
        self.assert_rejected()

    def test_lineage_overlap_across_splits(self):
        self.cases[2]["lineage"] = self.cases[0]["lineage"]
        self.assert_rejected()

    def test_unknown_tokenizer_lineage_overlap_across_splits(self):
        self.cases[3]["tokenizer_lineage"] = self.cases[1]["tokenizer_lineage"]
        self.assert_rejected()

    def test_unknown_cannot_have_compatible_members(self):
        for i in (1, 3):
            with self.subTest(split=self.cases[i]["split"]):
                self.cases[i]["compatible_members"] = [0]
                self.assert_rejected()
                self.cases[i]["compatible_members"] = []

    def test_invalid_known_compatible_member_indices(self):
        for indices in (
            [], [-1], [1], [0, 1], [0, 0], [True], [False],
            [0.0], ["0"], [None], None, 0, "0",
        ):
            with self.subTest(indices=indices):
                self.cases[0]["compatible_members"] = indices
                self.assert_rejected()

    def test_missing_compatible_members(self):
        for i in (0, 1):
            with self.subTest(truth=self.cases[i]["truth"]):
                indices = self.cases[i].pop("compatible_members")
                self.assert_rejected()
                self.cases[i]["compatible_members"] = indices

    def test_last_valid_member_index(self):
        self.ref["groups"][0]["models"].append({"repo": "abc/xyz"})
        self.write_json(self.reference, self.ref)
        self.report["reference_sha256"] = sha256(self.reference.read_bytes())
        self.cases[0]["compatible_members"] = [1]
        self.write_inputs()
        self.freeze()
        frozen = json.loads(self.manifest.read_bytes())
        self.assertEqual(frozen["cases"][0]["compatible_members"], [1])

    def test_malformed_source_paths(self):
        source = self.sources["sources"][0]
        checksum = source["files"]["tokenizer.json"]
        for name in (
            "", ".", "..", "/tokenizer.json", "tokenizer.json/",
            "../tokenizer.json", "dir/../tokenizer.json",
            "./tokenizer.json", "dir/./tokenizer.json",
            "dir//tokenizer.json", "dir\\tokenizer.json",
            "dir/file name.json", "C:/tokenizer.json",
            "dir/\x00file", "dir/file\n",
        ):
            with self.subTest(name=name):
                source["files"] = {name: checksum}
                self.assert_rejected()

    def test_valid_nested_source_path(self):
        source = self.sources["sources"][0]
        original = self.root / "source0" / "tokenizer.json"
        nested = original.parent / "assets_v1" / "tokenizer-2.json"
        nested.parent.mkdir()
        nested.write_bytes(original.read_bytes())
        source["files"] = {"assets_v1/tokenizer-2.json": sha256(nested.read_bytes())}
        self.write_inputs()
        self.freeze()
        self.assertTrue(self.manifest.is_file())

    def test_alias_leaks_truth(self):
        self.cases[0]["alias"] = self.cases[0]["truth"]
        self.assert_rejected()

    def test_alias_leaks_other_label_with_case_change(self):
        self.cases[1]["alias"] = "BRAVO"
        self.assert_rejected()

    def test_duplicate_alias_across_splits(self):
        self.cases[2]["alias"] = self.cases[0]["alias"]
        self.assert_rejected()


if __name__ == "__main__":
    unittest.main()
