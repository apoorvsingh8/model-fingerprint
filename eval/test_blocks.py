import copy
import math
import unittest

from eval.blocks import extract
from eval.matched import distances
from eval.study import features


def make_inputs(size=32):
    records = []
    for model in range(3):
        rows = []
        for index in range(size):
            probability = 0.20 + 0.01 * ((index * (model + 1) + model * 7) % 30)
            rows.append([
                [f"{index:02x}", math.log(probability)],
                [f"{index + 64:02x}", math.log(0.85 - probability)],
            ])
        records.append({
            "p": rows,
            "b": [int((index + model) % 3 == 0) for index in range(12)],
            "requests": size + 12,
            "length_stops": 0,
        })
    return records[0], records[1:]


def expected_distances(target, refs, indices):
    reduced = []
    for record in [target, *refs]:
        reduced.append({
            "p": [
                [(bytes.fromhex(token), logprob) for token, logprob in record["p"][index]]
                for index in indices
            ],
            "b": list(record["b"]),
        })
    return distances(reduced[0], reduced[1:], compatible=True)


def exclude_prompt(target, refs, index, low_mass=False):
    for model, record in enumerate([target, *refs]):
        row = [[f"{192 + model:02x}", math.log(0.80)]]
        if low_mass:
            row.append(["ff", math.log(0.005)])
        record["p"][index] = row


class ExtractTests(unittest.TestCase):
    def assert_extraction(self, target, refs, expected_indices):
        original = copy.deepcopy((target, refs))
        full = features(*copy.deepcopy(original))
        self.assertIsNotNone(full)
        result = extract(target, refs)
        self.assertEqual((target, refs), original)
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 2)
        feature, blocks = result
        self.assertEqual(feature, full)
        self.assertIsInstance(blocks, list)
        self.assertEqual(len(blocks), len(expected_indices))
        for number, indices in enumerate(expected_indices):
            with self.subTest(block=number):
                if indices is None:
                    self.assertIsNone(blocks[number])
                else:
                    expected = expected_distances(target, refs, indices)
                    self.assertIsNotNone(expected)
                    self.assertGreaterEqual(expected["used"], 4)
                    self.assertEqual(blocks[number], expected)
        return blocks

    def test_consecutive_blocks_preserve_order_and_binary_responses(self):
        for size in (32, 64):
            with self.subTest(size=size):
                target, refs = make_inputs(size)
                self.assert_extraction(
                    target, refs,
                    [range(start, start + 8) for start in range(0, size, 8)],
                )

    def test_unequal_empty_positions_preserve_alignment_and_boundaries(self):
        target, refs = make_inputs()
        for record, missing in zip(
            [target, *refs],
            [(0, 7, 9), (2, 8, 12), (5, 10, 15)],
        ):
            for index in missing:
                record["p"][index] = []
        blocks = self.assert_extraction(target, refs, [
            [1, 3, 4, 6],
            None,
            range(16, 24),
            range(24, 32),
        ])
        self.assertEqual(blocks[0]["used"], 4)

    def test_same_empty_position_is_removed_only_once(self):
        target, refs = make_inputs()
        for record in [target, *refs]:
            for index in (1, 3, 5, 7):
                record["p"][index] = []
        blocks = self.assert_extraction(target, refs, [
            [0, 2, 4, 6],
            range(8, 16),
            range(16, 24),
            range(24, 32),
        ])
        self.assertEqual(blocks[0]["used"], 4)

    def test_half_coverage_after_overlap_filtering(self):
        for low_mass in (False, True):
            with self.subTest(low_mass=low_mass):
                target, refs = make_inputs()
                for index in (0, 2, 4, 6, 8, 9, 11, 13, 15):
                    exclude_prompt(target, refs, index, low_mass)
                blocks = self.assert_extraction(target, refs, [
                    [1, 3, 5, 7],
                    None,
                    range(16, 24),
                    range(24, 32),
                ])
                self.assertEqual(blocks[0]["used"], 4)

    def test_empty_and_incompatible_rows_count_toward_same_cutoff(self):
        target, refs = make_inputs()
        target["p"][0] = []
        refs[0]["p"][3] = []
        refs[1]["p"][6] = []
        exclude_prompt(target, refs, 7)
        target["p"][8] = []
        refs[0]["p"][10] = []
        refs[1]["p"][12] = []
        exclude_prompt(target, refs, 13, low_mass=True)
        exclude_prompt(target, refs, 15)
        blocks = self.assert_extraction(target, refs, [
            [1, 2, 4, 5],
            None,
            range(16, 24),
            range(24, 32),
        ])
        self.assertEqual(blocks[0]["used"], 4)

    def test_no_overlap_in_one_block(self):
        target, refs = make_inputs()
        for index in range(8, 16):
            exclude_prompt(target, refs, index)
        self.assert_extraction(target, refs, [
            range(8),
            None,
            range(16, 24),
            range(24, 32),
        ])

    def test_insufficient_full_overlap_suppresses_even_valid_blocks(self):
        for size in (32, 64):
            with self.subTest(size=size):
                target, refs = make_inputs(size)
                for index in range(8, size):
                    exclude_prompt(target, refs, index, low_mass=index % 2 == 0)
                original = copy.deepcopy((target, refs))
                self.assertIsNone(features(*copy.deepcopy(original)))
                self.assertEqual(expected_distances(target, refs, range(8))["used"], 8)
                self.assertEqual(extract(target, refs), (None, [None] * (size // 8)))
                self.assertEqual((target, refs), original)

    def test_all_empty_rows(self):
        target, refs = make_inputs()
        for record in [target, *refs]:
            record["p"] = [[] for _ in range(32)]
        original = copy.deepcopy((target, refs))
        self.assertIsNone(features(*copy.deepcopy(original)))
        self.assertEqual(extract(target, refs), (None, [None] * 4))
        self.assertEqual((target, refs), original)


if __name__ == "__main__":
    unittest.main()
