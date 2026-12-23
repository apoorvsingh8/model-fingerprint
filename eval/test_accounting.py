import unittest
from copy import deepcopy

from accounting import summarize


class SummarizeTests(unittest.TestCase):
    MAX_SAFE = (1 << 53) - 1

    @staticmethod
    def sample():
        return {"base": 17, "control": 23, "probe": 29}

    @classmethod
    def observation(cls, index):
        return {
            "hash": f"{index:064x}",
            "carriers": [
                [cls.sample(), cls.sample()],
                [cls.sample(), cls.sample()],
            ],
        }

    @classmethod
    def route(cls, markers):
        return {
            "parity": True,
            "observations": [
                cls.observation(index) for index in range(markers)
            ],
        }

    @classmethod
    def row(cls, alias="private-alias", markers=0):
        return {
            "alias": alias,
            "counts": [41, 83, 12, 97, 56, 24, 68, 31, 75, 19, 62, 44, 90],
            "requests": 13 + 24 * markers,
            "routes": (
                {"chat": cls.route(markers), "raw": cls.route(markers)}
                if markers else {}
            ),
        }

    @staticmethod
    def totals(**overrides):
        result = {
            "invalid_baseline": 0,
            "invalid_control": 0,
            "invalid_probe": 0,
            "explicit_rejections": 0,
            "quarantined_runs": 0,
        }
        result.update(overrides)
        return result

    def assert_invalid(self, rows, scheduled=1):
        original = deepcopy(rows)
        with self.assertRaises(ValueError) as caught:
            summarize(rows, scheduled)
        self.assertEqual(caught.exception.args, ("Invalid record",))
        self.assertEqual(rows, original)

    def test_fifteen_scheduled_twelve_completed_six_paired(self):
        rows = [
            self.row(f"private-run-{index}", markers=int(index < 6))
            for index in range(12)
        ]
        original = deepcopy(rows)
        self.assertEqual(
            summarize(rows, 15),
            {
                "scheduled_runs": 15,
                "completed_runs": 12,
                "missing_runs": 3,
                "ordinary_requests": 156,
                "chat_requests": 72,
                "raw_requests": 72,
                "recorded_requests": 300,
                "chat": self.totals(),
                "raw": self.totals(),
            },
        )
        self.assertEqual(rows, original)

    def test_no_completed_runs(self):
        self.assertEqual(
            summarize([], 1),
            {
                "scheduled_runs": 1,
                "completed_runs": 0,
                "missing_runs": 1,
                "ordinary_requests": 0,
                "chat_requests": 0,
                "raw_requests": 0,
                "recorded_requests": 0,
                "chat": self.totals(),
                "raw": self.totals(),
            },
        )

    def test_token_lengths_do_not_change_request_counts(self):
        for length in (0, 1, 1000, self.MAX_SAFE):
            with self.subTest(length=length):
                row = self.row()
                row["counts"] = [length] * 13
                result = summarize([row], 1)
                self.assertEqual(result["ordinary_requests"], 13)
                self.assertEqual(result["recorded_requests"], 13)
                self.assertEqual(result["chat_requests"], 0)
                self.assertEqual(result["raw_requests"], 0)
                self.assertEqual(result["missing_runs"], 0)

    def test_marker_boundaries_and_multiple_markers(self):
        for markers, per_route, recorded in (
            (1, 12, 37),
            (2, 24, 61),
            (8, 96, 205),
        ):
            with self.subTest(markers=markers):
                result = summarize([self.row(markers=markers)], 1)
                self.assertEqual(result["ordinary_requests"], 13)
                self.assertEqual(result["chat_requests"], per_route)
                self.assertEqual(result["raw_requests"], per_route)
                self.assertEqual(result["recorded_requests"], recorded)

    def test_nulls_rejections_and_quarantine_preserve_requests(self):
        row = self.row(markers=2)
        chat = row["routes"]["chat"]
        raw = row["routes"]["raw"]
        chat["parity"] = False
        chat_samples = chat["observations"][0]["carriers"]
        chat_samples[0][0].update(base=None, control=None, probe=None)
        chat_samples[0][1].update(base=None, probe="rejected")
        chat_samples[1][0]["probe"] = "rejected"
        chat["observations"][1]["carriers"][1][1]["control"] = None
        raw_samples = raw["observations"][1]["carriers"]
        raw_samples[0][1]["probe"] = None
        raw_samples[1][0]["probe"] = None
        raw_samples[1][1]["probe"] = "rejected"
        original = deepcopy(row)

        result = summarize([row], 1)

        self.assertEqual(
            result["chat"],
            self.totals(
                invalid_baseline=2,
                invalid_control=2,
                invalid_probe=1,
                explicit_rejections=2,
                quarantined_runs=1,
            ),
        )
        self.assertEqual(
            result["raw"],
            self.totals(invalid_probe=2, explicit_rejections=1),
        )
        self.assertEqual(result["ordinary_requests"], 13)
        self.assertEqual(result["chat_requests"], 24)
        self.assertEqual(result["raw_requests"], 24)
        self.assertEqual(result["recorded_requests"], 61)
        self.assertEqual(row, original)

    def test_quarantine_counts_runs_per_route(self):
        rows = [self.row("a", 2), self.row("b", 1), self.row("c")]
        rows[0]["routes"]["chat"]["parity"] = False
        rows[0]["routes"]["raw"]["parity"] = False
        rows[1]["routes"]["raw"]["parity"] = False
        result = summarize(rows, 3)
        self.assertEqual(result["chat"], self.totals(quarantined_runs=1))
        self.assertEqual(result["raw"], self.totals(quarantined_runs=2))
        self.assertEqual(result["recorded_requests"], 111)

    def test_sample_count_inclusive_boundaries(self):
        row = self.row(markers=1)
        for name in ("chat", "raw"):
            carriers = row["routes"][name]["observations"][0]["carriers"]
            for pair in carriers:
                pair[0].update(base=0, control=self.MAX_SAFE, probe=0)
                pair[1].update(base=self.MAX_SAFE, control=0, probe=self.MAX_SAFE)
        result = summarize([row], 1)
        self.assertEqual(result["chat"], self.totals())
        self.assertEqual(result["raw"], self.totals())
        self.assertEqual(result["recorded_requests"], 37)

    def test_invalid_schedule_and_rows(self):
        for scheduled in (0, -1, True, False, 1.0, "1", None):
            with self.subTest(scheduled=scheduled):
                self.assert_invalid([], scheduled)
        for rows in (None, {}, (), "rows", [None], [[]], [42]):
            with self.subTest(rows=rows):
                self.assert_invalid(rows)
        self.assert_invalid([self.row("a"), self.row("b")], 1)

    def test_missing_row_fields(self):
        for field in ("alias", "counts", "requests", "routes"):
            with self.subTest(field=field):
                row = self.row()
                del row[field]
                self.assert_invalid([row])

    def test_invalid_and_duplicate_aliases(self):
        for alias in ("", " \t\n", None, 1, True, [], {}):
            with self.subTest(alias=alias):
                self.assert_invalid([self.row(alias)])
        self.assert_invalid(
            [self.row("private-duplicate", 1), self.row("private-duplicate")],
            2,
        )

    def test_malformed_ordinary_count_collections(self):
        for counts in (None, {}, (), (7,) * 13, "7" * 13, [], [7] * 12, [7] * 14):
            with self.subTest(counts=counts):
                row = self.row()
                row["counts"] = counts
                self.assert_invalid([row])

    def test_invalid_ordinary_token_lengths(self):
        for value in (
            -1, self.MAX_SAFE + 1, True, False, 2.0, "2", None,
            "rejected", float("inf"), [], {},
        ):
            with self.subTest(value=value):
                row = self.row()
                row["counts"][12] = value
                self.assert_invalid([row])

    def test_invalid_recorded_request_types_and_mismatches(self):
        for markers, values in (
            (0, (-1, 0, 12, 14, True, False, 13.0, "13", None)),
            (1, (13, 25, 36, 38, 37.0, "37")),
            (2, (37, 49, 60, 62)),
        ):
            for value in values:
                with self.subTest(markers=markers, value=value):
                    row = self.row(markers=markers)
                    row["requests"] = value
                    self.assert_invalid([row])
        row = self.row()
        row["requests"] = sum(row["counts"])
        self.assert_invalid([row])

    def test_request_mismatches_cannot_cancel_across_rows(self):
        rows = [self.row("a", 1), self.row("b", 1)]
        rows[0]["requests"] -= 1
        rows[1]["requests"] += 1
        self.assert_invalid(rows, 2)

    def test_routes_must_be_empty_or_exactly_paired(self):
        for routes in (
            None,
            [],
            (),
            {"chat": self.route(1)},
            {"raw": self.route(1)},
            {"chat": self.route(1), "other": self.route(1)},
            {"chat": self.route(1), "raw": self.route(1), "extra": {}},
            {"chat": None, "raw": self.route(1)},
            {"chat": self.route(1), "raw": []},
        ):
            with self.subTest(routes=routes):
                row = self.row(markers=1)
                row["routes"] = routes
                self.assert_invalid([row])

    def test_required_route_fields_and_boolean_parity(self):
        for field in ("parity", "observations"):
            with self.subTest(missing=field):
                row = self.row(markers=1)
                del row["routes"]["raw"][field]
                self.assert_invalid([row])
        for value in (0, 1, None, "true", [], {}):
            with self.subTest(parity=value):
                row = self.row(markers=1)
                row["routes"]["chat"]["parity"] = value
                self.assert_invalid([row])

    def test_invalid_observation_collections(self):
        for observations in (None, {}, (), (self.observation(0),), [], [None]):
            with self.subTest(observations=observations):
                row = self.row(markers=1)
                row["routes"]["chat"]["observations"] = observations
                self.assert_invalid([row])
        row = self.row()
        row["routes"] = {"chat": self.route(0), "raw": self.route(0)}
        self.assert_invalid([row])
        self.assert_invalid([self.row(markers=9)])

    def test_invalid_hashes_even_when_routes_match(self):
        for digest in (
            None, 123, "", "a" * 63, "a" * 65, "A" * 64,
            "g" * 64, "a" * 64 + "\n", " " + "a" * 63,
        ):
            with self.subTest(digest=digest):
                row = self.row(markers=1)
                for route in row["routes"].values():
                    route["observations"][0]["hash"] = digest
                self.assert_invalid([row])

    def test_duplicate_hashes_within_both_routes(self):
        row = self.row(markers=2)
        for route in row["routes"].values():
            observations = route["observations"]
            observations[1]["hash"] = observations[0]["hash"]
        self.assert_invalid([row])

    def test_route_hash_value_order_and_length_mismatches(self):
        for mismatch in ("value", "order", "length"):
            with self.subTest(mismatch=mismatch):
                row = self.row(markers=2)
                observations = row["routes"]["raw"]["observations"]
                if mismatch == "value":
                    observations[1]["hash"] = "f" * 64
                elif mismatch == "order":
                    observations.reverse()
                else:
                    observations.pop()
                    row["requests"] = 49
                self.assert_invalid([row])

    def test_missing_observation_fields(self):
        for field in ("hash", "carriers"):
            with self.subTest(field=field):
                row = self.row(markers=1)
                del row["routes"]["chat"]["observations"][0][field]
                self.assert_invalid([row])

    def test_malformed_carriers_and_pairs(self):
        pair = [self.sample(), self.sample()]
        for carriers in (
            None, {}, [], [pair], [pair, pair, pair], (pair, pair),
            [pair, None], [pair, []], [pair, [self.sample()]],
            [pair, pair + [self.sample()]], [pair, tuple(pair)],
            [pair, [self.sample(), None]], [pair, [self.sample(), []]],
        ):
            with self.subTest(carriers=carriers):
                row = self.row(markers=1)
                row["routes"]["raw"]["observations"][0]["carriers"] = carriers
                self.assert_invalid([row])

    def test_missing_sample_fields_are_not_null_measurements(self):
        for field in ("base", "control", "probe"):
            with self.subTest(field=field):
                row = self.row(markers=1)
                sample = row["routes"]["raw"]["observations"][0]["carriers"][1][1]
                del sample[field]
                self.assert_invalid([row])

    def test_malformed_sample_counts_and_rejection_values(self):
        for field in ("base", "control", "probe"):
            values = [
                -1, self.MAX_SAFE + 1, True, False, 1.0, "1",
                "Rejected", "rejected ", "", [], {},
            ]
            if field != "probe":
                values.append("rejected")
            for value in values:
                with self.subTest(field=field, value=value):
                    row = self.row(markers=1)
                    sample = row["routes"]["chat"]["observations"][0]["carriers"][1][1]
                    sample[field] = value
                    self.assert_invalid([row])

    def test_private_data_is_absent_from_results_and_errors(self):
        row = self.row("private-alias-987654321", 1)
        row["counts"][0] = 987654321
        row["private_note"] = "private-row-note"
        for route in row["routes"].values():
            observation = route["observations"][0]
            observation["hash"] = "abcdef01" * 8
            observation["private_note"] = "private-marker-note"
            observation["carriers"][0][0]["probe"] = 123456789
        original = deepcopy(row)
        result = summarize([row], 1)
        self.assertEqual(
            result,
            {
                "scheduled_runs": 1,
                "completed_runs": 1,
                "missing_runs": 0,
                "ordinary_requests": 13,
                "chat_requests": 12,
                "raw_requests": 12,
                "recorded_requests": 37,
                "chat": self.totals(),
                "raw": self.totals(),
            },
        )
        self.assertEqual(row, original)
        row["routes"]["raw"]["observations"][0]["hash"] = "private-invalid-hash"
        self.assert_invalid([row])

    def test_results_are_independent_and_do_not_mutate_inputs(self):
        rows = [self.row(markers=1)]
        original = deepcopy(rows)
        first = summarize(rows, 1)
        second = summarize(rows, 1)
        self.assertEqual(first, second)
        self.assertIsNot(first, second)
        self.assertIsNot(first["chat"], first["raw"])
        self.assertIsNot(first["chat"], second["chat"])
        self.assertIsNot(first["raw"], second["raw"])
        first["chat"]["invalid_probe"] = 999
        first["recorded_requests"] = 0
        self.assertEqual(first["raw"], self.totals())
        self.assertEqual(second["chat"], self.totals())
        self.assertEqual(second["recorded_requests"], 37)
        self.assertEqual(summarize(rows, 1), second)
        self.assertEqual(rows, original)
