import json
import re
import unittest
from fractions import Fraction
from itertools import combinations
from pathlib import Path


ROOT = next(
    (
        directory
        for directory in Path(__file__).resolve().parents
        if (directory / "data" / "sources.json").is_file()
    ),
    Path.cwd(),
)

SHA256 = re.compile(r"[0-9a-f]{64}")
REVISION = re.compile(r"[0-9a-f]{40}")
CONTEXT_FIELDS = {
    "max_position_embeddings",
    "text_config.max_position_embeddings",
    "seq_length",
}
LINEAGE_FIELDS = {
    "repo",
    "revision",
    "architecture",
    "context",
    "context_source",
    "modality_signals",
    "license",
    "parents",
    "relation",
}
VOCABULARY_FIELDS = {"repo", "size", "added", "kind"}


def reject_duplicate_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate JSON key {key!r}")
        result[key] = value
    return result


def reject_nonfinite(value):
    raise ValueError(f"Invalid JSON number {value}")


def load_json(relative_path):
    with (ROOT / relative_path).open(encoding="utf-8") as stream:
        return json.load(
            stream,
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_nonfinite,
        )


def file_names(files):
    if isinstance(files, dict):
        return set(files)
    if not isinstance(files, list):
        raise ValueError("Expected a file map or list")
    names = set()
    for entry in files:
        if isinstance(entry, str):
            name = entry
        elif isinstance(entry, dict):
            name = entry.get("path", entry.get("name", entry.get("filename")))
        else:
            raise ValueError("Invalid file entry")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("Invalid or duplicate file name")
        names.add(name)
    return names


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = load_json("data/sources.json")
        cls.lineage = load_json("site/lineage.json")
        cls.vocabulary = load_json("site/vocabulary.json")

    def assert_nonempty_string(self, value):
        self.assertIsInstance(value, str)
        self.assertTrue(value.strip())

    def assert_count(self, value, minimum=0):
        self.assertIs(type(value), int)
        self.assertGreaterEqual(value, minimum)

    def assert_context(self, context, source):
        if context is None:
            self.assertIsNone(source)
        else:
            self.assert_count(context, minimum=1)
            self.assertIn(source, CONTEXT_FIELDS)

    def assert_pair(self, pair, sources):
        self.assertIsInstance(pair, list)
        self.assertEqual(len(pair), 6)
        for value in pair:
            self.assert_count(value)

        left, right, shared, union, same_id, added_shared = pair
        self.assertLess(left, right)
        self.assertLess(right, len(sources))
        a, b = sources[left], sources[right]
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)

        self.assertLessEqual(shared, min(a["size"], b["size"]))
        self.assertGreaterEqual(union, max(a["size"], b["size"]))
        self.assertLessEqual(union, a["size"] + b["size"])
        self.assertEqual(union, a["size"] + b["size"] - shared)
        self.assertGreater(union, 0)
        self.assertLessEqual(same_id, shared)
        self.assertLessEqual(added_shared, min(a["added"], b["added"]))

        jaccard = Fraction(shared, union)
        self.assertGreaterEqual(jaccard, 0)
        self.assertLessEqual(jaccard, 1)
        symmetric_difference = (a["size"] - shared) + (b["size"] - shared)
        self.assertEqual(jaccard, 1 - Fraction(symmetric_difference, union))
        return jaccard

    def test_source_pins(self):
        self.assertIsInstance(self.sources, list)
        self.assertEqual(len(self.sources), 42)
        pins = set()
        for index, source in enumerate(self.sources):
            with self.subTest(index=index):
                self.assertIsInstance(source, dict)
                self.assertTrue(
                    {"repo", "revision", "metadata_files", "files"} <= source.keys()
                )
                self.assert_nonempty_string(source["repo"])
                self.assertRegex(source["revision"], r"\A[0-9a-f]{40}\Z")
                pin = (source["repo"], source["revision"])
                self.assertNotIn(pin, pins)
                pins.add(pin)
                names = file_names(source["files"])
                for name in names:
                    self.assert_nonempty_string(name)
        self.assertEqual(len(pins), 42)

    def test_metadata_hashes(self):
        total = 0
        for index, source in enumerate(self.sources):
            with self.subTest(index=index):
                metadata = source["metadata_files"]
                self.assertIsInstance(metadata, dict)
                self.assertIn(
                    set(metadata),
                    (
                        {"README.md", "config.json"},
                        {"README.md", "config.json", "LICENSE"},
                    ),
                )
                for name, digest in metadata.items():
                    with self.subTest(file=name):
                        self.assertIsInstance(digest, str)
                        self.assertIsNotNone(SHA256.fullmatch(digest))
                total += len(metadata)
        self.assertEqual(total, 99)

    def test_lineage_alignment_and_structure(self):
        self.assertIsInstance(self.lineage, list)
        self.assertEqual(len(self.lineage), 42)
        self.assertEqual(len(self.lineage), len(self.sources))
        for index, (source, row) in enumerate(zip(self.sources, self.lineage)):
            with self.subTest(index=index):
                self.assertIsInstance(row, dict)
                self.assertEqual(set(row), LINEAGE_FIELDS)
                self.assertEqual(row["repo"], source["repo"])
                self.assertEqual(row["revision"], source["revision"])
                if row["architecture"] is not None:
                    self.assert_nonempty_string(row["architecture"])
                self.assertIsInstance(row["modality_signals"], list)
                for signal in row["modality_signals"]:
                    self.assert_nonempty_string(signal)
                self.assertIsInstance(row["parents"], list)
                for parent in row["parents"]:
                    self.assert_nonempty_string(parent)
                if row["relation"] is not None:
                    self.assert_nonempty_string(row["relation"])
                if row["license"] is not None:
                    self.assert_nonempty_string(row["license"])

    def test_declared_parents_and_licenses(self):
        self.assertEqual(sum(len(row["parents"]) for row in self.lineage), 17)
        self.assertEqual(sum(row["license"] is not None for row in self.lineage), 39)

    def test_context_values_and_provenance(self):
        self.assertEqual(sum(row["context"] is not None for row in self.lineage), 41)
        for index, row in enumerate(self.lineage):
            with self.subTest(index=index):
                self.assert_context(row["context"], row["context_source"])

    def test_vocabulary_coverage_and_aggregate_only_schema(self):
        self.assertIsInstance(self.vocabulary, dict)
        self.assertEqual(set(self.vocabulary), {"sources", "pairs"})
        entries = self.vocabulary["sources"]
        self.assertIsInstance(entries, list)
        self.assertEqual(len(entries), 42)
        self.assertEqual(len(entries), len(self.sources))

        covered = set()
        expected = set()
        for index, (source, entry) in enumerate(zip(self.sources, entries)):
            with self.subTest(index=index):
                if any(Path(name).name == "tokenizer.json" for name in file_names(source["files"])):
                    expected.add(index)
                if entry is None:
                    continue
                covered.add(index)
                self.assertIsInstance(entry, dict)
                self.assertEqual(set(entry), VOCABULARY_FIELDS)
                self.assertEqual(entry["repo"], source["repo"])
                self.assert_count(entry["size"], minimum=1)
                self.assert_count(entry["added"])
                self.assert_nonempty_string(entry["kind"])
                self.assertRegex(entry["kind"], r"\A[A-Za-z0-9_.+-]+\Z")

        self.assertEqual(len(expected), 39)
        self.assertEqual(covered, expected)

    def test_all_vocabulary_pairs_and_jaccard(self):
        entries = self.vocabulary["sources"]
        pairs = self.vocabulary["pairs"]
        self.assertIsInstance(pairs, list)
        self.assertEqual(len(pairs), 741)
        covered = [i for i, entry in enumerate(entries) if entry is not None]
        expected = set(combinations(covered, 2))
        self.assertEqual(len(expected), 741)
        seen = set()

        for position, pair in enumerate(pairs):
            with self.subTest(position=position):
                self.assert_pair(pair, entries)
                key = tuple(pair[:2])
                self.assertNotIn(key, seen)
                seen.add(key)

        self.assertEqual(seen, expected)

    def test_glimmer_scout_spark_overlaps(self):
        entries = self.vocabulary["sources"]
        for index, pattern in (
            (1, r"glimmer"),
            (9, r"llama.*scout"),
            (41, r"spark"),
        ):
            with self.subTest(index=index):
                self.assertIsNotNone(entries[index])
                self.assertRegex(entries[index]["repo"].lower(), pattern)

        pairs = {tuple(pair[:2]): pair for pair in self.vocabulary["pairs"]}
        for key, expected_added in (
            ((1, 9), 9),
            ((1, 41), 15),
            ((9, 41), 9),
        ):
            with self.subTest(pair=key):
                self.assertIn(key, pairs)
                self.assertEqual(pairs[key][4], 200000)
                self.assertEqual(pairs[key][5], expected_added)

    def test_context_boundaries_and_failures(self):
        self.assert_context(None, None)
        for field in CONTEXT_FIELDS:
            self.assert_context(1, field)

        for context, source in (
            (0, "seq_length"),
            (-1, "max_position_embeddings"),
            (True, "seq_length"),
            (1.0, "text_config.max_position_embeddings"),
            ("4096", "seq_length"),
            (None, "seq_length"),
            (4096, None),
            (4096, "model_max_length"),
        ):
            with self.subTest(context=context, source=source):
                with self.assertRaises(AssertionError):
                    self.assert_context(context, source)

    def test_pair_boundaries(self):
        entries = [{"size": 4, "added": 2}, {"size": 4, "added": 2}]
        self.assertEqual(self.assert_pair([0, 1, 0, 8, 0, 0], entries), 0)
        self.assertEqual(self.assert_pair([0, 1, 4, 4, 4, 2], entries), 1)
        self.assertEqual(
            self.assert_pair([0, 1, 2, 6, 1, 1], entries), Fraction(1, 3)
        )
        entries[1] = {"size": 8, "added": 0}
        self.assertEqual(
            self.assert_pair([0, 1, 4, 8, 0, 0], entries), Fraction(1, 2)
        )

    def test_invalid_pairs_are_rejected(self):
        entries = [{"size": 4, "added": 2}, {"size": 6, "added": 1}, None]
        invalid = {
            "missing count": [0, 1, 3, 7, 2],
            "extra vocabulary text": [0, 1, 3, 7, 2, 1, "token"],
            "negative index": [-1, 1, 3, 7, 2, 1],
            "self pair": [0, 0, 3, 5, 2, 1],
            "reversed pair": [1, 0, 3, 7, 2, 1],
            "uncovered source": [0, 2, 3, 7, 2, 1],
            "out of range": [0, 3, 3, 7, 2, 1],
            "boolean index": [False, 1, 3, 7, 2, 1],
            "negative overlap": [0, 1, -1, 11, 0, 0],
            "oversized overlap": [0, 1, 5, 5, 2, 1],
            "wrong union": [0, 1, 3, 8, 2, 1],
            "zero union": [0, 1, 3, 0, 2, 1],
            "too many equal IDs": [0, 1, 3, 7, 4, 1],
            "too many added": [0, 1, 3, 7, 2, 2],
            "negative equal IDs": [0, 1, 3, 7, -1, 1],
            "negative added": [0, 1, 3, 7, 2, -1],
            "fractional count": [0, 1, 3.0, 7, 2, 1],
            "boolean count": [0, 1, 3, 7, 2, True],
            "vocabulary text": [0, 1, 3, 7, "token", 1],
        }
        for case, pair in invalid.items():
            with self.subTest(case=case):
                with self.assertRaises(AssertionError):
                    self.assert_pair(pair, entries)

    def test_digest_and_revision_boundaries(self):
        for pattern, length in ((SHA256, 64), (REVISION, 40)):
            with self.subTest(length=length):
                self.assertIsNotNone(pattern.fullmatch("a" * length))
                for invalid in (
                    "a" * (length - 1),
                    "a" * (length + 1),
                    "A" * length,
                    "g" * length,
                    "a" * length + "\n",
                ):
                    self.assertIsNone(pattern.fullmatch(invalid))


if __name__ == "__main__":
    unittest.main()
