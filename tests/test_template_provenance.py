"""Offline integrity checks for the source manifest."""

import hashlib
import json
import re
import unittest
from collections import Counter
from pathlib import Path


MANIFEST = next(
    parent / "data" / "sources.json"
    for parent in Path(__file__).resolve().parents
    if (parent / "data" / "sources.json").is_file()
)
SHA256 = re.compile(r"[0-9a-f]{64}")
EXPECTED_TEMPLATES = Counter({
    "chat_template.jinja": 16,
    "tokenizer-compat/chat_template.jinja": 1,
})


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def structure_digest(files):
    assets = {
        name: digest
        for name, digest in files.items()
        if not name.endswith(".jinja")
    }
    return hashlib.sha256(json.dumps(assets, sort_keys=True).encode()).hexdigest()


class SourceManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = json.loads(
            MANIFEST.read_text(encoding="utf-8"),
            object_pairs_hook=reject_duplicate_keys,
        )

    def assert_sha256(self, value):
        self.assertIsInstance(value, str)
        self.assertIsNotNone(SHA256.fullmatch(value), repr(value))

    def test_42_unique_sources(self):
        self.assertIsInstance(self.sources, list)
        self.assertEqual(len(self.sources), 42)
        repos = []
        for index, row in enumerate(self.sources):
            with self.subTest(index=index):
                self.assertIsInstance(row, dict)
                repo = row["repo"]
                self.assertIsInstance(repo, str)
                self.assertTrue(repo.strip())
                self.assertEqual(repo, repo.strip())
                repos.append(repo)
                self.assertIsInstance(row["revision"], str)
                self.assertTrue(row["revision"].strip())
                self.assertIsInstance(row["files"], dict)
                self.assertTrue(row["files"])
        self.assertEqual(len(set(repos)), 42)

    def test_all_file_and_structure_hashes_are_lowercase_sha256(self):
        for row in self.sources:
            with self.subTest(repo=row["repo"], field="structure"):
                self.assert_sha256(row["structure"])
            for name, digest in row["files"].items():
                with self.subTest(repo=row["repo"], file=name):
                    self.assertIsInstance(name, str)
                    self.assertTrue(name.strip())
                    self.assert_sha256(digest)

    def test_standalone_template_inventory(self):
        templates = Counter()
        for row in self.sources:
            for name, digest in row["files"].items():
                if name.lower().endswith(".jinja"):
                    with self.subTest(repo=row["repo"], file=name):
                        self.assertIn(name, EXPECTED_TEMPLATES)
                        self.assert_sha256(digest)
                    templates[name] += 1
        self.assertEqual(sum(templates.values()), 17)
        self.assertEqual(templates, EXPECTED_TEMPLATES)

    def test_non_tokenizer_json_structure_excludes_templates(self):
        checked = 0
        for row in self.sources:
            files = row["files"]
            if any(name.endswith("tokenizer.json") for name in files):
                continue
            checked += 1
            with self.subTest(repo=row["repo"]):
                self.assertTrue(any(not name.endswith(".jinja") for name in files))
                self.assertEqual(row["structure"], structure_digest(files))
        self.assertGreater(checked, 0)


class ManifestBoundaryTests(unittest.TestCase):
    def test_duplicate_file_keys_are_rejected(self):
        with self.assertRaises(ValueError):
            json.loads(
                '{"files":{"chat_template.jinja":"a","chat_template.jinja":"b"}}',
                object_pairs_hook=reject_duplicate_keys,
            )

    def test_sha256_format_boundaries(self):
        valid = "0123456789abcdef" * 4
        self.assertIsNotNone(SHA256.fullmatch(valid))
        for invalid in (
            "",
            valid[:-1],
            valid + "0",
            valid.upper(),
            "g" + valid[1:],
            valid + "\n",
            " " + valid,
        ):
            with self.subTest(value=invalid):
                self.assertIsNone(SHA256.fullmatch(invalid))

    def test_structure_preserves_original_serialization(self):
        files = {"z.model": "a" * 64, "a.py": "b" * 64}
        expected = hashlib.sha256(
            json.dumps(files, sort_keys=True).encode()
        ).hexdigest()
        self.assertEqual(structure_digest(files), expected)
        self.assertEqual(structure_digest(dict(reversed(files.items()))), expected)
        for name in (*EXPECTED_TEMPLATES, "nested/other.jinja"):
            with self.subTest(file=name):
                augmented = {**files, name: "c" * 64}
                self.assertEqual(structure_digest(augmented), expected)
                augmented[name] = "d" * 64
                self.assertEqual(structure_digest(augmented), expected)

    def test_structure_retains_non_template_assets(self):
        files = {"tokenizer.model": "a" * 64}
        original = structure_digest(files)
        self.assertNotEqual(structure_digest({"tokenizer.model": "b" * 64}), original)
        for name in ("tokenizer_config.json", "chat_template.jinja.json", "model.py"):
            with self.subTest(file=name):
                augmented = {**files, name: "c" * 64}
                self.assertNotEqual(structure_digest(augmented), original)
                self.assertEqual(
                    structure_digest(augmented),
                    hashlib.sha256(json.dumps(augmented, sort_keys=True).encode()).hexdigest(),
                )


if __name__ == "__main__":
    unittest.main()
