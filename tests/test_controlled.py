import hashlib
import unittest
from unittest.mock import call, patch

from build.controlled import controlled_group


def marker_hash(marker):
    return hashlib.sha256(marker.encode("utf-8")).hexdigest()


def control(marker):
    return marker[:1] + " " + marker[1:]


class ControlledGroupTests(unittest.TestCase):
    def setUp(self):
        load_patch = patch('build.controlled.load_member')
        measure_patch = patch('build.controlled.measure')
        self.load_member = load_patch.start()
        self.measure = measure_patch.start()
        self.addCleanup(load_patch.stop)
        self.addCleanup(measure_patch.stop)
        self.cache = object()
        self.tokenizer_class = object()

    def run_group(self, entries, readings, statuses=None):
        repos = [f"org/member-{i}" for i in range(len(entries))]
        sources = {repo: {"revision": str(i)} for i, repo in enumerate(repos)}
        if statuses is None:
            statuses = ["available"] * len(entries)

        members = {}
        measurements = {}
        self.encoders = []
        for i, repo in enumerate(repos):
            encoder = object() if statuses[i] == "available" else None
            self.encoders.append(encoder)
            metadata = {"encoder_status": statuses[i], "revision": str(i)}
            members[repo] = (metadata, entries[i], encoder)
            if encoder is not None:
                measurements[encoder] = (i, readings[i])

        def fake_load(repo, source, cache, tokenizer_class):
            return members[repo]

        def fake_measure(encoder, probes):
            i, values = measurements[encoder]
            if isinstance(values, Exception):
                raise values
            return [10 + i, 20 + i], {
                literal: values[literal] for literal in probes
            }

        self.load_member.reset_mock()
        self.measure.reset_mock()
        self.load_member.side_effect = fake_load
        self.measure.side_effect = fake_measure
        result = controlled_group(repos, sources, self.cache, self.tokenizer_class)
        self.assertEqual(
            self.load_member.call_args_list,
            [
                call(repo, sources[repo], self.cache, self.tokenizer_class)
                for repo in repos
            ],
        )
        return result

    def assert_no_witnesses(self, pair):
        self.assertFalse(pair["separated"])
        self.assertEqual(pair["witness_hashes"], [])
        self.assertEqual(pair["directional_witness_hashes"], [[], []])

    def assert_selection(self, result, markers):
        expected = sorted(marker_hash(marker) for marker in markers)
        self.assertEqual(result["selected_marker_hashes"], expected)
        self.assertEqual(result["selected_count"], len(expected))

    def test_complementary_directions_require_both_markers(self):
        left, right = "<left>", "<right>"
        readings = [
            {
                left: [-3, -2],
                control(left): [0, 0],
                right: [1, 2],
                control(right): [1, 2],
            },
            {
                left: [2, 3],
                control(left): [2, 3],
                right: [-2, -4],
                control(right): [0, 0],
            },
        ]
        result = self.run_group(
            [{left: {"special": True}}, {right: {"special": True}}],
            readings,
        )
        self.assert_selection(result, [left, right])
        self.assertEqual(len(result["pairs"]), 1)
        pair = result["pairs"][0]
        self.assertEqual(pair["members"], [0, 1])
        self.assertTrue(pair["separated"])
        self.assertNotIn("reason", pair)
        self.assertEqual(pair["candidate_count"], 2)
        self.assertEqual(pair["per_carrier_counts"], [2, 2])
        self.assertEqual(pair["both_count"], 2)
        self.assertEqual(pair["witness_hashes"], result["selected_marker_hashes"])
        self.assertEqual(
            pair["directional_witness_hashes"],
            [[marker_hash(left)], [marker_hash(right)]],
        )
        ordered = sorted([left, right], key=marker_hash)
        for i, member in enumerate(result["members"]):
            self.assertEqual(member["baseline_counts"], [10 + i, 20 + i])
            self.assertEqual(
                member["selected_deltas"], [readings[i][m] for m in ordered]
            )
            self.assertEqual(
                member["selected_control_deltas"],
                [readings[i][control(m)] for m in ordered],
            )

    def test_missing_origin_does_not_discard_available_direction(self):
        marker = "<one>"
        key = marker_hash(marker)
        for origin in (0, 1):
            with self.subTest(origin=origin):
                readings = [
                    {marker: [-2, -1], control(marker): [-2, -1]},
                    {marker: [3, 4], control(marker): [3, 4]},
                ]
                readings[origin][control(marker)] = [0, 0]
                result = self.run_group([{marker: {}}, {}], readings)
                self.assert_selection(result, [marker])
                pair = result["pairs"][0]
                self.assertTrue(pair["separated"])
                self.assertEqual(pair["witness_hashes"], [key])
                expected = [[], []]
                expected[origin] = [key]
                self.assertEqual(pair["directional_witness_hashes"], expected)

    def test_repeated_equivalent_masks_choose_one_deterministically(self):
        markers = ["<z>", "<a>", "<é>", "<b>"]
        readings = [{}, {}]
        for i, marker in enumerate(markers):
            readings[0][marker] = [-i - 1, -i - 2]
            readings[1][marker] = [i + 1, i + 2]
            for values in readings:
                values[control(marker)] = [0, 0]

        first = self.run_group([{m: {} for m in markers}, {}], readings)
        second = self.run_group(
            [{m: {} for m in reversed(markers)}, {}],
            [dict(reversed(list(values.items()))) for values in readings],
        )
        self.assertEqual(first, second)
        self.assertEqual(first["selected_count"], 1)
        selected = first["selected_marker_hashes"]
        self.assertEqual(len(selected), 1)
        self.assertIn(selected[0], {marker_hash(m) for m in markers})
        pair = first["pairs"][0]
        self.assertEqual(pair["candidate_count"], len(markers))
        self.assertEqual(pair["both_count"], len(markers))
        self.assertEqual(pair["witness_hashes"], selected)
        self.assertEqual(pair["directional_witness_hashes"], [selected, selected])
        chosen = next(m for m in markers if marker_hash(m) == selected[0])
        for i, member in enumerate(first["members"]):
            self.assertEqual(member["selected_deltas"], [readings[i][chosen]])
            self.assertEqual(member["selected_control_deltas"], [[0, 0]])

    def test_empty_group_and_single_member_do_not_measure(self):
        for entries in ([], [{"<solo>": {}}]):
            with self.subTest(size=len(entries)):
                result = self.run_group(entries, [{} for _ in entries])
                self.measure.assert_not_called()
                self.assert_selection(result, [])
                self.assertEqual(result["pairs"], [])
                self.assertEqual(len(result["members"]), len(entries))
                for member in result["members"]:
                    self.assertEqual(member["selected_deltas"], [])
                    self.assertEqual(member["selected_control_deltas"], [])
                    self.assertNotIn("baseline_counts", member)

    def test_identical_inventories_have_empty_panel(self):
        entries = [{"<same>": {"special": True}} for _ in range(2)]
        result = self.run_group(entries, [{}, {}])
        self.measure.assert_not_called()
        self.assert_selection(result, [])
        pair = result["pairs"][0]
        self.assert_no_witnesses(pair)
        self.assertEqual(pair["reason"], "no_differing_added_markers")
        self.assertEqual(pair["candidate_count"], 0)
        self.assertEqual(pair["per_carrier_counts"], [0, 0])
        self.assertEqual(pair["both_count"], 0)
        for member in result["members"]:
            self.assertEqual(member["selected_deltas"], [])
            self.assertEqual(member["selected_control_deltas"], [])

    def test_empty_panel_stays_empty_when_other_pairs_supply_probes(self):
        marker = "<shared>"
        entries = [{marker: {}}, {marker: {}}, {}]
        readings = [
            {marker: [-1, -1], control(marker): [0, 0]},
            {marker: [1, 1], control(marker): [0, 0]},
            {marker: [2, 2], control(marker): [0, 0]},
        ]
        result = self.run_group(entries, readings)
        self.assert_selection(result, [marker])
        first, second, third = result["pairs"]
        self.assert_no_witnesses(first)
        self.assertEqual(first["reason"], "no_differing_added_markers")
        self.assertEqual(first["candidate_count"], 0)
        for pair in (second, third):
            self.assertTrue(pair["separated"])
            self.assertEqual(pair["witness_hashes"], [marker_hash(marker)])
        self.assertEqual(self.measure.call_count, 3)

    def test_unavailable_encoder_is_excluded_from_panels_and_measurements(self):
        marker = "<valid>"
        readings = [
            {marker: [-2, -3], control(marker): [0, 0]},
            None,
            {marker: [1, 2], control(marker): [0, 0]},
        ]
        result = self.run_group(
            [{marker: {}}, None, {}],
            readings,
            ["available", "asset_missing", "available"],
        )
        self.assert_selection(result, [marker])
        probes = sorted([marker, control(marker)])
        self.assertEqual(
            self.measure.call_args_list,
            [call(self.encoders[0], probes), call(self.encoders[2], probes)],
        )
        self.assertEqual(
            [pair["members"] for pair in result["pairs"]],
            [[0, 1], [0, 2], [1, 2]],
        )
        for index in (0, 2):
            pair = result["pairs"][index]
            self.assert_no_witnesses(pair)
            self.assertEqual(pair["reason"], "encoder_unavailable")
        valid = result["pairs"][1]
        self.assertTrue(valid["separated"])
        self.assertEqual(
            valid["directional_witness_hashes"],
            [[marker_hash(marker)], [marker_hash(marker)]],
        )
        unavailable = result["members"][1]
        self.assertEqual(unavailable["encoder_status"], "asset_missing")
        self.assertIsNone(unavailable["selected_deltas"])
        self.assertIsNone(unavailable["selected_control_deltas"])
        self.assertNotIn("baseline_counts", unavailable)

    def test_no_available_pair_requires_no_probes(self):
        result = self.run_group(
            [{"<only>": {}}, None, None],
            [{}, None, None],
            ["available", "asset_unlisted", "asset_missing"],
        )
        self.measure.assert_not_called()
        self.assert_selection(result, [])
        self.assertEqual(len(result["pairs"]), 3)
        for pair in result["pairs"]:
            self.assert_no_witnesses(pair)
            self.assertEqual(pair["reason"], "encoder_unavailable")
        self.assertEqual(result["members"][0]["selected_deltas"], [])
        for member in result["members"][1:]:
            self.assertIsNone(member["selected_deltas"])
            self.assertIsNone(member["selected_control_deltas"])

    def test_measurement_failure_is_isolated_to_affected_pairs(self):
        marker = "<probe>"
        result = self.run_group(
            [{marker: {"id": 1}}, {marker: {"id": 2}}, {}],
            [
                RuntimeError("encoder failed"),
                {marker: [-1, -2], control(marker): [0, 0]},
                {marker: [1, 2], control(marker): [0, 0]},
            ],
        )
        self.assertEqual(self.measure.call_count, 3)
        self.assert_selection(result, [marker])
        failed = result["members"][0]
        self.assertEqual(failed["encoder_status"], "measurement_failed")
        self.assertNotIn("baseline_counts", failed)
        self.assertIsNone(failed["selected_deltas"])
        self.assertIsNone(failed["selected_control_deltas"])
        for pair in result["pairs"][:2]:
            self.assert_no_witnesses(pair)
            self.assertEqual(pair["reason"], "encoder_unavailable")
        remaining = result["pairs"][2]
        self.assertEqual(remaining["members"], [1, 2])
        self.assertTrue(remaining["separated"])
        self.assertEqual(remaining["witness_hashes"], [marker_hash(marker)])
        self.assertEqual(
            remaining["directional_witness_hashes"],
            [[marker_hash(marker)], [marker_hash(marker)]],
        )

    def test_control_matching_on_one_carrier_blocks_that_direction(self):
        marker = "<partial>"
        key = marker_hash(marker)
        for origin in (0, 1):
            for carrier in (0, 1):
                with self.subTest(origin=origin, carrier=carrier):
                    readings = [
                        {marker: [-2, -3], control(marker): [0, 0]},
                        {marker: [4, 5], control(marker): [0, 0]},
                    ]
                    readings[origin][control(marker)][carrier] = (
                        readings[origin][marker][carrier]
                    )
                    result = self.run_group([{marker: {}}, {}], readings)
                    self.assert_selection(result, [marker])
                    pair = result["pairs"][0]
                    self.assertTrue(pair["separated"])
                    self.assertEqual(pair["both_count"], 1)
                    self.assertEqual(pair["witness_hashes"], [key])
                    expected = [[key], [key]]
                    expected[origin] = []
                    self.assertEqual(pair["directional_witness_hashes"], expected)

    def test_undirected_only_witness_is_preserved(self):
        marker = "<undirected>"
        result = self.run_group(
            [{marker: {}}, {}],
            [
                {marker: [-1, -2], control(marker): [-1, 0]},
                {marker: [3, 4], control(marker): [0, 4]},
            ],
        )
        self.assert_selection(result, [marker])
        pair = result["pairs"][0]
        self.assertTrue(pair["separated"])
        self.assertEqual(pair["per_carrier_counts"], [1, 1])
        self.assertEqual(pair["both_count"], 1)
        self.assertEqual(pair["witness_hashes"], [marker_hash(marker)])
        self.assertEqual(pair["directional_witness_hashes"], [[], []])
        self.assertNotIn("reason", pair)

    def test_undirected_only_pair_survives_alongside_directional_pairs(self):
        x, y = "<x>", "<y>"
        result = self.run_group(
            [{x: {}}, {}, {y: {}}],
            [
                {x: [-1, -2], control(x): [-1, -2],
                 y: [1, 1], control(y): [0, 0]},
                {x: [2, 3], control(x): [2, 3],
                 y: [1, 1], control(y): [0, 0]},
                {x: [2, 3], control(x): [2, 3],
                 y: [-3, -4], control(y): [0, 0]},
            ],
        )
        self.assert_selection(result, [x, y])
        ab, ac, bc = result["pairs"]
        self.assertTrue(ab["separated"])
        self.assertEqual(ab["witness_hashes"], [marker_hash(x)])
        self.assertEqual(ab["directional_witness_hashes"], [[], []])
        self.assertEqual(ac["witness_hashes"], result["selected_marker_hashes"])
        self.assertEqual(bc["witness_hashes"], [marker_hash(y)])
        for pair in (ac, bc):
            self.assertTrue(pair["separated"])
            self.assertEqual(
                pair["directional_witness_hashes"],
                [[marker_hash(y)], [marker_hash(y)]],
            )

    def test_different_markers_on_different_carriers_do_not_separate(self):
        x, y = "<first>", "<second>"
        result = self.run_group(
            [{x: {}, y: {}}, {}],
            [
                {x: [-1, 0], control(x): [2, 2],
                 y: [0, -1], control(y): [2, 2]},
                {x: [0, 0], control(x): [2, 2],
                 y: [0, 0], control(y): [2, 2]},
            ],
        )
        self.assert_selection(result, [])
        pair = result["pairs"][0]
        self.assert_no_witnesses(pair)
        self.assertEqual(pair["reason"], "carrier_dependent")
        self.assertEqual(pair["candidate_count"], 2)
        self.assertEqual(pair["per_carrier_counts"], [1, 1])
        self.assertEqual(pair["both_count"], 0)

    def test_equal_signed_deltas_ignore_different_baselines_and_controls(self):
        marker = "<same-deltas>"
        result = self.run_group(
            [{marker: {"special": True}}, {marker: {"special": False}}],
            [
                {marker: [-2, 1], control(marker): [0, 0]},
                {marker: [-2, 1], control(marker): [3, -4]},
            ],
        )
        self.assert_selection(result, [])
        pair = result["pairs"][0]
        self.assert_no_witnesses(pair)
        self.assertEqual(pair["reason"], "equal_baseline_deltas")
        self.assertEqual(pair["candidate_count"], 1)
        self.assertEqual(pair["per_carrier_counts"], [0, 0])
        self.assertEqual(pair["both_count"], 0)
        self.assertEqual(result["members"][0]["baseline_counts"], [10, 20])
        self.assertEqual(result["members"][1]["baseline_counts"], [11, 21])

    def test_probe_order_deduplication_and_selected_delta_alignment(self):
        x, y = "éabc", "é abc"
        self.assertEqual(control(x), y)
        readings = [
            {x: [-3, -4], y: [1, 2], control(y): [1, 2]},
            {x: [3, 4], y: [3, 4], control(y): [0, 0]},
        ]
        first = self.run_group([{y: {}, x: {}}, {}], readings)
        probes = sorted([x, y, control(y)])
        self.assertEqual(
            self.measure.call_args_list,
            [call(encoder, probes) for encoder in self.encoders],
        )
        second = self.run_group([{x: {}, y: {}}, {}], readings)
        self.assertEqual(first, second)
        self.assert_selection(first, [x, y])
        pair = first["pairs"][0]
        self.assertEqual(
            pair["directional_witness_hashes"],
            [[marker_hash(x)], [marker_hash(y)]],
        )
        ordered = sorted([x, y], key=marker_hash)
        for i, member in enumerate(first["members"]):
            self.assertEqual(
                member["selected_deltas"], [readings[i][m] for m in ordered]
            )
            self.assertEqual(
                member["selected_control_deltas"],
                [readings[i][control(m)] for m in ordered],
            )


if __name__ == "__main__":
    unittest.main()
