import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from identify import run


class RunTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "data" / "reference.json"
        with path.open(encoding="utf-8") as stream:
            self.reference = json.load(stream)

        self.enterContext(patch.object(run, "reference", return_value=self.reference))
        self.endpoint = self.enterContext(patch.object(run, "Endpoint"))
        self.client = self.endpoint.return_value
        self.counts = [101, 105, 103, 110, 107, 120, 102, 115, 109, 108, 111, 106, 104]
        self.client.prompt_count.side_effect = self.counts
        self.fixture = self.enterContext(
            patch.object(run, "fixture", side_effect=self.make_fixture)
        )

    @staticmethod
    def make_fixture(kind, variant):
        return {"kind": kind, "variant": variant}

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = run.main(["run", *args])
        self.assertIs(type(status), int)
        return status, stdout.getvalue(), stderr.getvalue()

    def assert_success(self, args, index, templates=None):
        status, stdout, stderr = self.invoke(*args)
        self.assertEqual(status, 0)
        self.assertEqual(stderr, "")
        expected = {"version": 1, "reference": self.reference["version"], "set": index, "counts": self.counts}
        if templates is not None:
            expected["templates"] = templates
        result = json.loads(stdout)
        self.assertEqual(result, expected)
        self.assertEqual(stdout.rstrip("\n"), json.dumps(result, separators=(",", ":")))
        self.assertEqual(len(stdout.splitlines()), 1)

        ref = self.reference
        prefix, suffix = ref["prefix"], ref["suffix"]
        texts = [prefix + suffix]
        texts.extend(prefix + ref["probes"][i] + suffix for i in ref["sets"][index])
        self.assertEqual(len(texts), 13)
        self.endpoint.assert_called_once_with()
        self.assertEqual(self.client.prompt_count.call_args_list, [call(t) for t in texts])

    def test_default(self):
        self.assert_success([], 4)
        self.fixture.assert_not_called()
        self.client.template_count.assert_not_called()

    def test_set_boundaries(self):
        for index in (0, 49):
            with self.subTest(index=index):
                self.endpoint.reset_mock()
                self.client.prompt_count.side_effect = self.counts
                self.assert_success(["--set", str(index)], index)
                self.client.template_count.assert_not_called()

    def test_template_options(self):
        for options in ((), ("--tools",), ("--prefill",), ("--tools", "--prefill")):
            with self.subTest(options=options):
                self.endpoint.reset_mock()
                self.client.prompt_count.side_effect = self.counts
                calls = []
                rows = []
                values = []
                for variant in range(2):
                    row = {}
                    for kind in ("user", "system", "multi", "prefill", "tools", "repeat"):
                        if kind in ("tools", "prefill") and "--" + kind not in options:
                            row[kind] = None
                            continue
                        probe = self.make_fixture("user" if kind == "repeat" else kind, variant)
                        calls.append(call(probe))
                        values.append(200 + len(calls))
                        row[kind] = values[-1]
                    rows.append(row)
                self.client.template_count.side_effect = values
                self.assert_success(["--templates", *options], 4, rows)
                self.assertEqual(self.client.template_count.call_args_list, calls)
                self.assertEqual(len(calls), 8 + 2 * len(options))

    def assert_failure(self, args, *private):
        status, stdout, stderr = self.invoke(*args)
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertTrue(stderr.strip())
        for detail in ("Traceback", "RuntimeError", "ConnectionError", *private):
            self.assertNotIn(detail, stderr)

    def test_invalid_arguments(self):
        for args in (
            ("--set", "-1"),
            ("--set", "50"),
            ("--set", "1.5"),
            ("--set", "private-value"),
            ("--set",),
            ("--private-option",),
            ("private-value",),
        ):
            with self.subTest(args=args):
                self.assert_failure(args, "private-value", "--private-option")
                self.client.prompt_count.assert_not_called()
                self.client.template_count.assert_not_called()

    def test_endpoint_initialization_failure(self):
        self.endpoint.side_effect = RuntimeError("private-endpoint-detail")
        self.assert_failure([], "private-endpoint-detail")

    def test_prompt_transport_failure_after_partial_results(self):
        self.client.prompt_count.side_effect = [
            *self.counts[:12],
            ConnectionError("private-transport-detail"),
        ]
        self.assert_failure([], "private-transport-detail")
        self.assertEqual(self.client.prompt_count.call_count, 13)

    def test_template_transport_failure_after_partial_results(self):
        self.client.template_count.side_effect = [
            31, 42, 53, 31, 35, 46, 57, ConnectionError("private-template-detail")
        ]
        self.assert_failure(["--templates"], "private-template-detail")
        self.assertEqual(self.client.template_count.call_count, 8)


if __name__ == "__main__":
    unittest.main()
