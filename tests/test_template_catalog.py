import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, call, patch

import build.template_catalog as template_catalog


CONFIG = "tokenizer_config.json"
TOKENIZER = "tokenizer.json"
COMPAT_TOKENIZER = "tokenizer-compat/tokenizer.json"
TEMPLATE = "chat_template.jinja"
COMPAT_TEMPLATE = "tokenizer-compat/chat_template.jinja"
REVISION = "0123456789abcdef" * 2 + "01234567"
PINS = {
    CONFIG: "a" * 64,
    TOKENIZER: "b" * 64,
    COMPAT_TOKENIZER: "c" * 64,
    TEMPLATE: "d" * 64,
    COMPAT_TEMPLATE: "e" * 64,
    "modeling_custom.py": "f" * 64,
    "README.md": "0" * 64,
    "weights/model.safetensors": "1" * 64,
}
SECRET = "PRIVATE_TEMPLATE_AND_RENDERED_PROMPT_726419"
PRIVATE_PATH = "/private/cache/secret-model/tokenizer.json"
TOKEN_IDS = [987654321, 123457891]


def source(repo="example/model", paths=(CONFIG, TOKENIZER), revision=REVISION):
    return {
        "repo": repo,
        "revision": revision,
        "files": {path: PINS[path] for path in paths},
    }


def outcome(status, count=None, delta=None):
    return {"status": status, "count": count, "delta": delta}


def variant_result(variant, user_status="ok"):
    return {
        "user": (
            outcome("ok", 10 + variant, 0)
            if user_status == "ok"
            else outcome(user_status)
        ),
        "system": outcome("unavailable"),
        "multi": outcome("ok", 20 + variant, 10),
        "prefill": outcome("unstable"),
        "tools": outcome("ignored", None, None),
    }


def row(entry, status, variants=None):
    return {
        "repo": entry["repo"],
        "revision": entry["revision"],
        "status": status,
        "variants": [] if variants is None else variants,
    }


class CatalogTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cache = self.root / "private-cache"
        self.cache.mkdir()
        self.render = Mock(name="render", return_value=SECRET)
        self.encode = Mock(name="encode", return_value=TOKEN_IDS)
        self.load = self.enterContext(patch.object(template_catalog, "load"))
        self.profile = self.enterContext(patch.object(template_catalog, "profile"))
        self.load.return_value = (self.render, self.encode)
        self.profile.side_effect = (
            lambda render, encode, variant=0: variant_result(variant)
        )

    def catalog(self, sources):
        return template_catalog.catalog(sources, self.cache)

    def assert_redacted(self, text):
        for sensitive in (
            SECRET,
            PRIVATE_PATH,
            str(self.root),
            str(self.cache),
            str(TOKEN_IDS[0]),
            str(TOKEN_IDS[1]),
            "Traceback",
        ):
            self.assertNotIn(sensitive, text)

    def assert_invalid(self, sources):
        self.load.reset_mock()
        self.profile.reset_mock()
        with self.assertRaises(ValueError):
            self.catalog(sources)
        self.load.assert_not_called()
        self.profile.assert_not_called()


class ValidationTests(CatalogTestCase):
    def test_requires_nonempty_list(self):
        for value in (None, False, 0, "", "[]", {}, source(), (), (source(),), []):
            with self.subTest(value=value):
                self.assert_invalid(value)

    def test_malformed_entry_rejected_before_any_load(self):
        for value in (None, False, 1, "example/model", [], {}, ["repo", "files"]):
            with self.subTest(value=value):
                self.assert_invalid([source("a/valid"), value])

    def test_each_required_field_must_be_present(self):
        for key in ("repo", "revision", "files"):
            with self.subTest(key=key):
                entry = source("z/invalid")
                del entry[key]
                self.assert_invalid([source("a/valid"), entry])

    def test_invalid_repository_names(self):
        invalid = (
            None,
            True,
            1,
            [],
            {},
            "",
            "model",
            "/model",
            "namespace/",
            "/namespace/model",
            "namespace/model/",
            "namespace//model",
            "namespace/model/extra",
            ". /model",
            "../model",
            "namespace/..",
            ".hidden/model",
            "namespace/.hidden",
            "namespace/model\n",
            "namespace/model ",
            "name space/model",
            "namespace\\model",
            "namespace/model@revision",
            "https://example.org/model",
            "namespace/\x00model",
        )
        for repo in invalid:
            with self.subTest(repo=repo):
                self.assert_invalid([source("a/valid"), source(repo)])

    def test_valid_repository_characters_and_minimum_components(self):
        entries = [source("z_9/Model.v2-beta_1"), source("a/b")]
        self.assertEqual(
            self.catalog(entries),
            [
                row(entry, "ready", [variant_result(0), variant_result(1)])
                for entry in reversed(entries)
            ],
        )

    def test_revision_must_be_exactly_40_lowercase_hex_characters(self):
        invalid = (
            None,
            False,
            40,
            [],
            {},
            "",
            "0" * 39,
            "0" * 41,
            "A" * 40,
            "a" * 39 + "g",
            "a" * 40 + "\n",
            " " + "a" * 39,
            "０" * 40,
        )
        for revision in invalid:
            with self.subTest(revision=revision):
                self.assert_invalid(
                    [source("a/valid"), source("z/invalid", revision=revision)]
                )

    def test_files_must_be_a_mapping(self):
        for files in (None, False, 1, "", [], [(CONFIG, PINS[CONFIG])]):
            with self.subTest(files=files):
                entry = source("z/invalid")
                entry["files"] = files
                self.assert_invalid([source("a/valid"), entry])

    def test_invalid_relative_file_names(self):
        for name in (
            None,
            1,
            "",
            "/absolute/file.json",
            "../outside.json",
            "subdir/../../outside.json",
            "subdir/../file.json",
            "subdir/\x00file.json",
        ):
            with self.subTest(name=name):
                entry = source("z/invalid")
                entry["files"][name] = "a" * 64
                self.assert_invalid([source("a/valid"), entry])

    def test_all_digests_validated_even_when_not_projected(self):
        invalid = (
            None,
            True,
            64,
            [],
            {},
            "",
            "0" * 63,
            "0" * 65,
            "F" * 64,
            "a" * 63 + "g",
            "a" * 64 + "\n",
            " " + "a" * 63,
            "０" * 64,
        )
        for filename in PINS:
            for digest in invalid:
                with self.subTest(filename=filename, digest=digest):
                    entry = source("z/invalid", PINS)
                    entry["files"][filename] = digest
                    self.assert_invalid([source("a/valid"), entry])

    def test_unsupported_entries_are_also_validated_upfront(self):
        for paths in ((), (CONFIG,), (TOKENIZER,), ("README.md",)):
            with self.subTest(paths=paths):
                entry = source("z/invalid", paths)
                entry["files"]["irrelevant.py"] = "invalid"
                self.assert_invalid([source("a/valid"), entry])

    def test_duplicate_repository_rejected_regardless_of_revision_or_support(self):
        first = source("same/model")
        for second in (
            copy.deepcopy(first),
            source("same/model", revision="f" * 40),
            source("same/model", ()),
            source("same/model", (CONFIG, COMPAT_TOKENIZER)),
        ):
            with self.subTest(second=second):
                self.assert_invalid([source("a/valid"), first, second])


class ProjectionTests(CatalogTestCase):
    def test_exact_allowlisted_projection_and_matching_template(self):
        cases = (
            ((CONFIG, TOKENIZER), (CONFIG, TOKENIZER)),
            ((CONFIG, TOKENIZER, TEMPLATE), (CONFIG, TOKENIZER, TEMPLATE)),
            (
                (CONFIG, TOKENIZER, COMPAT_TEMPLATE),
                (CONFIG, TOKENIZER),
            ),
            (
                (CONFIG, COMPAT_TOKENIZER),
                (CONFIG, COMPAT_TOKENIZER),
            ),
            (
                (CONFIG, COMPAT_TOKENIZER, TEMPLATE),
                (CONFIG, COMPAT_TOKENIZER),
            ),
            (
                (CONFIG, COMPAT_TOKENIZER, COMPAT_TEMPLATE),
                (CONFIG, COMPAT_TOKENIZER, COMPAT_TEMPLATE),
            ),
            (
                (CONFIG, COMPAT_TOKENIZER, TEMPLATE, COMPAT_TEMPLATE),
                (CONFIG, COMPAT_TOKENIZER, COMPAT_TEMPLATE),
            ),
            (
                (CONFIG, COMPAT_TOKENIZER, TOKENIZER, COMPAT_TEMPLATE),
                (CONFIG, TOKENIZER),
            ),
            (
                (CONFIG, COMPAT_TOKENIZER, TOKENIZER, TEMPLATE, COMPAT_TEMPLATE),
                (CONFIG, TOKENIZER, TEMPLATE),
            ),
            (
                tuple(PINS),
                (CONFIG, TOKENIZER, TEMPLATE),
            ),
        )
        for available, projected in cases:
            with self.subTest(available=available):
                self.load.reset_mock()
                self.profile.reset_mock()
                entry = source(paths=available)
                entry.update(
                    {
                        "metadata": {"template": SECRET, "path": PRIVATE_PATH},
                        "auto_map": {"AutoTokenizer": "modeling_custom.Tokenizer"},
                        "trust_remote_code": True,
                        "token_ids": TOKEN_IDS,
                    }
                )
                entry["files"].update(
                    {
                        "modeling_custom.py": PINS["modeling_custom.py"],
                        "nested/tokenizer.json": "2" * 64,
                        "nested/chat_template.jinja": "3" * 64,
                        "tokenizer-compat/tokenizer_config.json": "4" * 64,
                        "tokenizer.json.bak": "5" * 64,
                        "chat_template.jinja.py": "6" * 64,
                    }
                )
                original = copy.deepcopy(entry)
                result = self.catalog([entry])
                self.load.assert_called_once_with(source(paths=projected), self.cache)
                manifest = self.load.call_args.args[0]
                self.assertIs(type(manifest), dict)
                self.assertIs(type(manifest["files"]), dict)
                self.assertEqual(entry, original)
                self.assertEqual(
                    result,
                    [row(entry, "ready", [variant_result(0), variant_result(1)])],
                )
                self.assert_redacted(json.dumps(result))

    def test_missing_config_or_tokenizer_is_unsupported_without_loading(self):
        cases = (
            (),
            (CONFIG,),
            (TOKENIZER,),
            (COMPAT_TOKENIZER,),
            (TOKENIZER, COMPAT_TOKENIZER, TEMPLATE, COMPAT_TEMPLATE),
            (CONFIG, TEMPLATE, COMPAT_TEMPLATE),
            ("README.md", "modeling_custom.py"),
        )
        entries = [source(f"org/model{i}", paths) for i, paths in enumerate(cases)]
        misleading = source("org/model9", (CONFIG,))
        misleading["files"].update(
            {
                "nested/tokenizer.json": "a" * 64,
                "tokenizer-compat/nested/tokenizer.json": "b" * 64,
                "Tokenizer.json": "c" * 64,
                "tokenizer.model": "d" * 64,
            }
        )
        entries.append(misleading)
        self.assertEqual(
            self.catalog(entries),
            [row(entry, "unsupported") for entry in entries],
        )
        self.load.assert_not_called()
        self.profile.assert_not_called()


class StatusAndFailureTests(CatalogTestCase):
    def test_profiles_both_variants_in_order_using_loaded_functions(self):
        entry = source()
        results = [variant_result(0), variant_result(1)]
        self.profile.side_effect = copy.deepcopy(results)
        self.assertEqual(self.catalog([entry]), [row(entry, "ready", results)])
        self.load.assert_called_once_with(entry, self.cache)
        self.assertEqual(
            self.profile.call_args_list,
            [
                call(self.render, self.encode, variant=0),
                call(self.render, self.encode, variant=1),
            ],
        )
        self.render.assert_not_called()
        self.encode.assert_not_called()

    def test_only_both_user_statuses_determine_readiness(self):
        statuses = ("ok", "unavailable", "unstable", "ignored")
        for first in statuses:
            for second in statuses:
                with self.subTest(first=first, second=second):
                    self.profile.reset_mock()
                    results = [variant_result(0, first), variant_result(1, second)]
                    self.profile.side_effect = copy.deepcopy(results)
                    expected = "ready" if first == second == "ok" else "incomplete"
                    entry = source()
                    self.assertEqual(
                        self.catalog([entry]),
                        [row(entry, expected, results)],
                    )
                    self.assertEqual(self.profile.call_count, 2)

    def test_preserves_zero_counts_negative_deltas_and_nulls(self):
        results = [variant_result(0), variant_result(1)]
        results[0]["user"] = outcome("ok", 0, 0)
        results[1]["multi"] = outcome("ok", 2, -8)
        results[1]["tools"] = outcome("ignored", None, None)
        self.profile.side_effect = copy.deepcopy(results)
        entry = source()
        self.assertEqual(self.catalog([entry]), [row(entry, "ready", results)])

    def test_load_value_error_is_redacted_and_skips_profiling(self):
        entry = source()
        self.load.side_effect = ValueError(f"{SECRET} {PRIVATE_PATH} {TOKEN_IDS}")
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = self.catalog([entry])
        self.assertEqual(result, [row(entry, "unavailable")])
        self.profile.assert_not_called()
        self.assert_redacted(json.dumps(result) + stdout.getvalue() + stderr.getvalue())

    def test_mixed_rows_sorted_by_repo_with_distinct_loaded_functions(self):
        entries = [
            source("z/ready", revision="0" * 40),
            source("b/unsupported", (CONFIG,), revision="1" * 40),
            source("a/unavailable", revision="2" * 40),
            source("c/incomplete", (CONFIG, COMPAT_TOKENIZER), "3" * 40),
            source("A/ready", revision="4" * 40),
        ]
        original = copy.deepcopy(entries)
        functions = {
            entry["repo"]: (Mock(name=entry["repo"] + ".render"), Mock())
            for entry in entries
        }

        def load_manifest(manifest, cache):
            self.assertEqual(cache, self.cache)
            repo = manifest["repo"]
            if repo == "a/unavailable":
                raise ValueError(SECRET)
            self.assertNotEqual(repo, "b/unsupported")
            return functions[repo]

        def profile_functions(render, encode, variant=0):
            repo = next(key for key, pair in functions.items() if pair[0] is render)
            self.assertIs(encode, functions[repo][1])
            status = "unstable" if repo == "c/incomplete" and variant == 1 else "ok"
            result = variant_result(variant, status)
            result["multi"]["count"] = 100 * (1 + list(functions).index(repo)) + variant
            return result

        self.load.side_effect = load_manifest
        self.profile.side_effect = profile_functions
        expected = []
        for entry in sorted(entries, key=lambda item: item["repo"]):
            repo = entry["repo"]
            if repo == "a/unavailable":
                expected.append(row(entry, "unavailable"))
            elif repo == "b/unsupported":
                expected.append(row(entry, "unsupported"))
            else:
                variants = [
                    profile_functions(*functions[repo], variant=i) for i in (0, 1)
                ]
                status = "incomplete" if repo == "c/incomplete" else "ready"
                expected.append(row(entry, status, variants))

        result = self.catalog(entries)
        self.assertIs(type(result), list)
        self.assertEqual(result, expected)
        self.assertEqual(entries, original)
        self.assertEqual(self.load.call_count, 4)
        self.assertEqual(self.profile.call_count, 6)
        for repo in ("z/ready", "A/ready", "c/incomplete"):
            render, encode = functions[repo]
            calls = [
                item for item in self.profile.call_args_list if item.args[0] is render
            ]
            self.assertEqual(
                calls,
                [call(render, encode, variant=0), call(render, encode, variant=1)],
            )
        self.assert_redacted(json.dumps(result))

    def test_unexpected_load_failure_aborts_build(self):
        for exception in (RuntimeError, OSError, TypeError):
            with self.subTest(exception=exception):
                self.load.side_effect = [
                    (self.render, self.encode),
                    exception(SECRET),
                ]
                with self.assertRaises(exception):
                    self.catalog([source("a/first"), source("b/second")])

    def test_profile_failures_are_never_treated_as_load_value_errors(self):
        for exception in (ValueError, RuntimeError, TypeError):
            for failed_variant in (0, 1):
                with self.subTest(exception=exception, failed_variant=failed_variant):
                    self.profile.reset_mock()
                    self.profile.side_effect = [
                        variant_result(i) for i in range(failed_variant)
                    ] + [exception(SECRET)]
                    with self.assertRaises(exception):
                        self.catalog([source()])
                    self.assertEqual(self.profile.call_count, failed_variant + 1)


class CatalogCliTests(CatalogTestCase):
    def setUp(self):
        super().setUp()
        self.sources_path = self.root / "sources.json"

    def write_sources(self, entries):
        self.sources_path.write_text(json.dumps(entries), encoding="utf-8")

    def run_cli(self, trusted=True, sources_path=None, cache=None, extra=()):
        args = [
            "--sources",
            str(self.sources_path if sources_path is None else sources_path),
            "--cache",
            str(self.cache if cache is None else cache),
        ]
        if trusted:
            args.append("--trusted-assets")
        args.extend(extra)
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch("sys.argv", ["build.template_catalog", *args]),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            try:
                status = template_catalog.main()
            except SystemExit as exc:
                status = exc.code
        if status is None:
            status = 0
        self.assertIsInstance(status, int)
        return status, stdout.getvalue(), stderr.getvalue()

    def assert_cli_failure(self, result):
        status, stdout, stderr = result
        self.assertNotEqual(status, 0)
        self.assertEqual(stdout, "")
        self.assertTrue(stderr.strip())
        self.assert_redacted(stderr)
        return stderr

    def test_explicit_trust_required_before_loading(self):
        self.write_sources([source()])
        self.assert_cli_failure(self.run_cli(trusted=False))
        self.load.assert_not_called()
        self.profile.assert_not_called()

    def test_abbreviated_flag_does_not_grant_trust(self):
        self.write_sources([source()])
        self.assert_cli_failure(self.run_cli(trusted=False, extra=("--trusted",)))
        self.load.assert_not_called()
        self.profile.assert_not_called()

    def test_success_is_compact_deterministic_json(self):
        entries = [source("z/model"), source("a/unsupported", (CONFIG,))]
        entries[0]["metadata"] = {"prompt": SECRET, "path": PRIVATE_PATH}
        self.write_sources(entries)
        first = self.run_cli()
        self.write_sources(list(reversed(entries)))
        second = self.run_cli()
        self.assertEqual(first, second)
        status, stdout, stderr = first
        self.assertEqual(status, 0)
        self.assertEqual(stderr, "")
        self.assert_redacted(stdout)
        decoded = json.loads(stdout)
        self.assertEqual(
            decoded,
            [
                row(entries[1], "unsupported"),
                row(entries[0], "ready", [variant_result(0), variant_result(1)]),
            ],
        )
        compact = json.dumps(decoded, separators=(",", ":"))
        self.assertIn(stdout, (compact, compact + "\n"))
        self.assertEqual(
            self.load.call_args_list,
            [call(source("z/model"), self.cache)] * 2,
        )

    def test_unavailable_is_successful_and_does_not_leak_loader_error(self):
        entry = source()
        self.write_sources([entry])
        self.load.side_effect = ValueError(f"{SECRET} {PRIVATE_PATH} {TOKEN_IDS}")
        status, stdout, stderr = self.run_cli()
        self.assertEqual(status, 0)
        self.assertEqual(stderr, "")
        self.assertEqual(json.loads(stdout), [row(entry, "unavailable")])
        self.assert_redacted(stdout)
        self.profile.assert_not_called()

    def test_missing_or_malformed_sources_fail_without_exposing_input(self):
        missing = self.root / (SECRET + ".json")
        self.assert_cli_failure(self.run_cli(sources_path=missing))
        for content in (
            "",
            '{"private":"' + SECRET + '"',
            "null",
            "{}",
            "[]",
            json.dumps([source(), source()]),
            json.dumps([source(), {"repo": SECRET, "files": {}}]),
        ):
            with self.subTest(content=content):
                self.sources_path.write_text(content, encoding="utf-8")
                self.assert_cli_failure(self.run_cli())
        self.sources_path.write_bytes(b"\xff\xfe\xff")
        self.assert_cli_failure(self.run_cli())
        self.load.assert_not_called()
        self.profile.assert_not_called()

    def test_unexpected_failure_has_static_stderr_and_no_partial_stdout(self):
        self.write_sources([source("a/first"), source("b/second")])
        errors = []
        for message in (SECRET, PRIVATE_PATH, str(TOKEN_IDS), "different failure"):
            with self.subTest(message=message):
                self.load.side_effect = [
                    (self.render, self.encode),
                    RuntimeError(message),
                ]
                errors.append(self.assert_cli_failure(self.run_cli()))
        self.assertEqual(len(set(errors)), 1)

    def test_profile_error_after_successful_variant_has_no_partial_output(self):
        self.write_sources([source("a/first"), source("b/second")])
        for exception in (ValueError, RuntimeError):
            with self.subTest(exception=exception):
                self.profile.side_effect = [
                    variant_result(0),
                    variant_result(1),
                    variant_result(0),
                    exception(f"{SECRET} {PRIVATE_PATH} {TOKEN_IDS}"),
                ]
                self.assert_cli_failure(self.run_cli())


if __name__ == "__main__":
    unittest.main()
