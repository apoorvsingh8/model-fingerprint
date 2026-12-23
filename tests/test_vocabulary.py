import random
import unittest

from build.vocabulary import compare, parse_tokenizer


class ParseTokenizerTests(unittest.TestCase):
    def test_dictionary_vocab_preserves_explicit_ids(self):
        doc = {
            "model": {
                "type": "BPE",
                "vocab": {"last": 42, "first": 0, "middle": 7},
            }
        }
        self.assertEqual(
            parse_tokenizer(doc),
            ({"first": 0, "middle": 7, "last": 42}, set(), "BPE"),
        )

    def test_list_vocab_uses_position_not_score(self):
        doc = {
            "model": {
                "type": "Unigram",
                "vocab": [["z", -9.5], ["a", 100], ["m", -9.5]],
            }
        }
        self.assertEqual(
            parse_tokenizer(doc),
            ({"z": 0, "a": 1, "m": 2}, set(), "Unigram"),
        )

    def test_unicode_preserves_exact_token_strings(self):
        tokens = ["é", "e\u0301", "東京", "🙂", "👩‍💻", "▁word", "Ġword", "\n"]
        expected = {token: i for i, token in enumerate(tokens)}
        for kind, vocab in (
            ("BPE", dict(reversed(list(expected.items())))),
            ("Unigram", [[token, -0.25] for token in tokens]),
        ):
            with self.subTest(kind=kind):
                doc = {"model": {"type": kind, "vocab": vocab}}
                self.assertEqual(parse_tokenizer(doc), (expected, set(), kind))

    def test_added_tokens_include_special_and_regular_tokens(self):
        doc = {
            "model": {"type": "WordPiece", "vocab": {"base": 0, "[UNK]": 1}},
            "added_tokens": [
                {"content": "新", "id": 9, "special": False},
                {"content": "[UNK]", "id": 1, "special": True},
                {"content": "<end>", "id": 10, "special": True},
            ],
        }
        self.assertEqual(
            parse_tokenizer(doc),
            (
                {"base": 0, "[UNK]": 1},
                {"[UNK]", "新", "<end>"},
                "WordPiece",
            ),
        )

    def test_added_tokens_remain_separate_from_list_vocab(self):
        doc = {
            "model": {"type": "Unigram", "vocab": [["b", 3.0], ["a", 2.0]]},
            "added_tokens": [
                {"content": "extra", "id": 17, "special": False},
            ],
        }
        self.assertEqual(
            parse_tokenizer(doc),
            ({"b": 0, "a": 1}, {"extra"}, "Unigram"),
        )

    def test_empty_added_tokens_matches_omitted_field(self):
        model = {"type": "BPE", "vocab": {"x": 0}}
        expected = ({"x": 0}, set(), "BPE")
        self.assertEqual(parse_tokenizer({"model": model}), expected)
        self.assertEqual(
            parse_tokenizer({"model": model, "added_tokens": []}), expected
        )

    def test_missing_or_invalid_document_shapes(self):
        cases = [
            None,
            [],
            "tokenizer",
            42,
            {},
            {"model": None},
            {"model": []},
            {"model": "BPE"},
            {"model": {}},
            {"model": {"type": "BPE"}},
            {"model": {"vocab": {"a": 0}}},
            {"model": {"type": None, "vocab": {"a": 0}}},
            {"model": {"type": 7, "vocab": {"a": 0}}},
            {"model": {"type": "BPE", "vocab": None}},
            {"model": {"type": "BPE", "vocab": "abc"}},
            {"model": {"type": "BPE", "vocab": 5}},
            {"added_tokens": [{"content": "a", "id": 0, "special": True}]},
        ]
        for doc in cases:
            with self.subTest(doc=doc):
                self.assertIsNone(parse_tokenizer(doc))

    def test_rejects_non_integer_vocab_ids(self):
        for bad_id in (None, "1", 1.0, 1.5, True, False, [], {}):
            with self.subTest(bad_id=bad_id):
                doc = {
                    "model": {
                        "type": "BPE",
                        "vocab": {"valid": 0, "invalid": bad_id},
                    }
                }
                self.assertIsNone(parse_tokenizer(doc))

    def test_rejects_non_string_dictionary_tokens(self):
        for token in (None, 1, False, 2.5):
            with self.subTest(token=token):
                doc = {"model": {"type": "BPE", "vocab": {token: 0}}}
                self.assertIsNone(parse_tokenizer(doc))

    def test_rejects_malformed_list_entries(self):
        for entry in (
            None,
            1,
            "ab",
            {},
            [],
            ["token"],
            ["token", 0, 1],
            [None, -1.0],
            [42, -1.0],
            [[], -1.0],
        ):
            with self.subTest(entry=entry):
                doc = {
                    "model": {
                        "type": "Unigram",
                        "vocab": [["valid", 0.0], entry],
                    }
                }
                self.assertIsNone(parse_tokenizer(doc))

    def test_rejects_malformed_added_tokens(self):
        for added in (
            None,
            {},
            "token",
            3,
            [None],
            ["token"],
            [[]],
            [{}],
            [{"id": 1, "special": True}],
            [{"content": "extra", "special": False}],
            [{"content": None, "id": 1, "special": False}],
            [{"content": 12, "id": 1, "special": True}],
        ):
            with self.subTest(added=added):
                doc = {
                    "model": {"type": "BPE", "vocab": {"base": 0}},
                    "added_tokens": added,
                }
                self.assertIsNone(parse_tokenizer(doc))

    def test_rejects_non_integer_added_ids(self):
        for bad_id in (None, "2", 2.0, 2.5, True, False, [], {}):
            with self.subTest(bad_id=bad_id):
                doc = {
                    "model": {"type": "BPE", "vocab": {"base": 0}},
                    "added_tokens": [
                        {"content": "valid", "id": 1, "special": False},
                        {"content": "invalid", "id": bad_id, "special": True},
                    ],
                }
                self.assertIsNone(parse_tokenizer(doc))


class CompareTests(unittest.TestCase):
    def test_empty_vocabularies(self):
        empty = ({}, set(), "BPE")
        other = ({"a": 0, "b": 1}, {"b"}, "Unigram")
        self.assertEqual(compare(empty, empty), (0, 0, 0, 0))
        self.assertEqual(compare(empty, other), (0, 2, 0, 0))
        self.assertEqual(compare(other, empty), (0, 2, 0, 0))

    def test_identical_vocabularies(self):
        value = ({"a": 0, "b": 3, "c": 9}, {"a", "c"}, "BPE")
        self.assertEqual(compare(value, value), (3, 3, 3, 2))

    def test_disjoint_tokens_with_matching_numeric_ids(self):
        a = ({"a": 0, "b": 1}, {"a"}, "BPE")
        b = ({"x": 0, "y": 1}, {"x"}, "BPE")
        self.assertEqual(compare(a, b), (0, 4, 0, 0))

    def test_partial_overlap_and_added_membership(self):
        a = ({"a": 0, "b": 1, "c": 2, "left": 3}, {"b", "c", "left"}, "BPE")
        b = ({"right": 0, "c": 1, "b": 2, "a": 3}, {"a", "c", "right"}, "Unigram")
        self.assertEqual(compare(a, b), (3, 5, 0, 1))
        self.assertEqual(compare(b, a), (3, 5, 0, 1))

    def test_same_id_requires_matching_token_and_id(self):
        a = ({"zero": 0, "one": 1, "two": 2}, {"zero"}, "BPE")
        b = ({"two": 1, "one": 2, "zero": 0}, set(), "WordPiece")
        self.assertEqual(compare(a, b), (3, 3, 1, 0))

    def test_unicode_comparison_is_exact(self):
        a = ({"é": 0, "東京": 1, "🙂": 2}, {"é", "🙂"}, "BPE")
        b = ({"e\u0301": 0, "東京": 1, "🙂": 8}, {"e\u0301", "🙂"}, "BPE")
        self.assertEqual(compare(a, b), (2, 4, 1, 1))

    def test_parsed_dictionary_and_list_vocabularies(self):
        a = parse_tokenizer(
            {
                "model": {"type": "BPE", "vocab": {"b": 1, "a": 0}},
                "added_tokens": [{"content": "<x>", "id": 4, "special": True}],
            }
        )
        b = parse_tokenizer(
            {
                "model": {"type": "Unigram", "vocab": [["a", -2], ["c", -1]]},
                "added_tokens": [{"content": "<x>", "id": 2, "special": False}],
            }
        )
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        self.assertEqual(compare(a, b), (1, 3, 1, 1))

    def test_randomized_small_vocabularies(self):
        rng = random.Random(73129)
        pool = ["a", "b", "c", "d", "é", "e\u0301", "東京", "🙂", " ", "<x>"]

        def make_vocab():
            tokens = rng.sample(pool, rng.randrange(len(pool) + 1))
            ids = rng.sample(range(15), len(tokens))
            vocab = dict(zip(tokens, ids))
            added = {token for token in tokens if rng.randrange(2)}
            return vocab, added, rng.choice(["BPE", "Unigram", "WordPiece"])

        for trial in range(300):
            a = make_vocab()
            b = make_vocab()
            av, aa, _ = a
            bv, ba, _ = b
            shared = union = same_id = added_shared = 0
            for token in pool:
                if token in av or token in bv:
                    union += 1
                if token in av and token in bv:
                    shared += 1
                    if av[token] == bv[token]:
                        same_id += 1
                if token in aa and token in ba:
                    added_shared += 1
            expected = (shared, union, same_id, added_shared)
            with self.subTest(trial=trial, a=a, b=b):
                self.assertEqual(compare(a, b), expected)
                self.assertEqual(compare(b, a), expected)
                self.assertEqual(compare(a, a), (len(av), len(av), len(av), len(aa)))


if __name__ == "__main__":
    unittest.main()
