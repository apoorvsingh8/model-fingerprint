import argparse
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import build.resolve_markers as resolver


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(repo):
    return sha256(json.dumps(repo).encode())


def marker_hash(content):
    return sha256(content.encode("utf-8"))


def tokenizer_bytes(contents):
    return json.dumps(
        {"added_tokens": [{"content": content} for content in contents]},
        ensure_ascii=False,
    ).encode("utf-8")


class ResolveMarkersTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.report_path = self.root / "report.json"
        self.sources_path = self.root / "sources.json"
        self.args = argparse.Namespace(
            report=str(self.report_path),
            sources=str(self.sources_path),
            cache=str(self.cache),
            group="0",
        )
        self.sources = []
        self.members = []
        self.paths = []
        self.add_repo("alpha/model-one", "a" * 40, ["<first>", "<shared>"])
        self.add_repo("beta/model_two", "b" * 40, ["<shared>", "雪", "<last>"])
        self.expected = ["<last>", "<first>", "雪", "<shared>"]
        self.group = {
            "members": self.members,
            "selected_count": len(self.expected),
            "selected_marker_hashes": [
                marker_hash(content) for content in self.expected
            ],
        }
        self.report = {"groups": [self.group]}
        self.write_manifests()

    def add_repo(self, repo, revision, contents):
        path = self.cache / repo / "tokenizer.json"
        path.parent.mkdir(parents=True)
        raw = tokenizer_bytes(contents)
        path.write_bytes(raw)
        digest = sha256(raw)
        self.paths.append(path)
        self.sources.append(
            {
                "repo": repo,
                "revision": revision,
                "files": {"tokenizer.json": digest},
            }
        )
        self.members.append(
            {
                "repo_hash": fingerprint(repo),
                "revision": revision,
                "pinned_sha256": digest,
            }
        )

    def write_manifests(self):
        self.report_path.write_text(json.dumps(self.report), encoding="utf-8")
        self.sources_path.write_text(json.dumps(self.sources), encoding="utf-8")

    def replace_tokenizer(self, index, raw):
        self.paths[index].write_bytes(raw)
        digest = sha256(raw)
        self.sources[index]["files"]["tokenizer.json"] = digest
        self.members[index]["pinned_sha256"] = digest
        self.write_manifests()

    def select(self, contents):
        self.group["selected_marker_hashes"] = [
            marker_hash(content) for content in contents
        ]
        self.group["selected_count"] = len(contents)
        self.write_manifests()

    def assert_resolved(self, expected):
        result = resolver.resolve(self.args)
        self.assertIsInstance(result, bytes)
        self.assertEqual(
            result,
            (json.dumps(expected, ensure_ascii=True, separators=(",", ":")) + "\n")
            .encode("ascii"),
        )
        self.assertEqual(
            [marker_hash(content) for content in json.loads(result)],
            self.report["groups"][int(self.args.group)]["selected_marker_hashes"],
        )

    def assert_rejected(self):
        with self.assertRaises((ValueError, KeyError, TypeError, OSError)):
            resolver.resolve(self.args)

    def run_main(self, extra=()):
        argv = [
            "--report", self.args.report,
            "--sources", self.args.sources,
            "--cache", self.args.cache,
            "--group", self.args.group,
            *extra,
        ]
        stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = resolver.main(argv)
        stdout.flush()
        return status, stdout.buffer.getvalue(), stderr.getvalue()

    def test_resolution_preserves_panel_order_and_utf8_hashes(self):
        self.assert_resolved(self.expected)
        self.assertEqual(
            resolver.resolve(self.args),
            b'["<last>","<first>","\\u96ea","<shared>"]\n',
        )

    def test_source_and_member_order_do_not_determine_output(self):
        self.sources.reverse()
        self.write_manifests()
        self.assert_resolved(self.expected)
        self.members.reverse()
        self.write_manifests()
        self.assert_resolved(self.expected)

    def test_nonzero_group_and_single_marker(self):
        self.report["groups"].append(
            {
                "members": [self.members[1]],
                "selected_count": 1,
                "selected_marker_hashes": [marker_hash("雪")],
            }
        )
        self.args.group = "1"
        self.write_manifests()
        self.assert_resolved(["雪"])

    def test_unlisted_assets_are_ignored(self):
        (self.paths[0].parent / "unlisted.json").write_bytes(b"invalid json")
        unrelated = self.cache / "other" / "unlisted" / "tokenizer.json"
        unrelated.parent.mkdir(parents=True)
        unrelated.write_bytes(tokenizer_bytes(["<unlisted>"]))
        self.assert_resolved(self.expected)
        self.select(["<unlisted>"])
        self.assert_rejected()

    def test_multiple_files_per_repository(self):
        for source, path in zip(self.sources, self.paths):
            config = b'{"model_type":"synthetic"}'
            vocab = b'{"synthetic":0}'
            (path.parent / "config.json").write_bytes(config)
            (path.parent / "vocab.json").write_bytes(vocab)
            source["files"] = {
                "config.json": sha256(config),
                "tokenizer.json": sha256(path.read_bytes()),
                "vocab.json": sha256(vocab),
            }
        self.write_manifests()
        self.assert_resolved(self.expected)

    def test_unselected_source_without_tokenizer_is_ignored(self):
        self.sources.append(
            {
                "repo": "unused/asset",
                "revision": "c" * 40,
                "files": {"config.json": sha256(b"{}")},
            }
        )
        self.write_manifests()
        self.assert_resolved(self.expected)

    def test_wrong_member_pin(self):
        self.members[0]["pinned_sha256"] = "0" * 64
        self.write_manifests()
        self.assert_rejected()

    def test_wrong_source_pin(self):
        self.sources[0]["files"]["tokenizer.json"] = "0" * 64
        self.write_manifests()
        self.assert_rejected()

    def test_matching_pins_do_not_bypass_file_verification(self):
        self.sources[0]["files"]["tokenizer.json"] = "0" * 64
        self.members[0]["pinned_sha256"] = "0" * 64
        self.write_manifests()
        self.assert_rejected()

    def test_modified_file_with_unchanged_tokens_is_rejected(self):
        path = self.paths[0]
        path.write_bytes(path.read_bytes() + b"\n")
        self.assert_rejected()

    def test_every_member_is_verified_even_after_all_markers_found(self):
        self.select(["<first>"])
        self.paths[1].write_bytes(b"{}")
        self.assert_rejected()

    def test_revision_mismatch(self):
        self.members[0]["revision"] = "c" * 40
        self.write_manifests()
        self.assert_rejected()

    def test_invalid_revision_even_when_member_matches(self):
        for revision in ("", "a" * 39, "a" * 41, "A" * 40, "g" * 40, None):
            with self.subTest(revision=revision):
                self.sources[0]["revision"] = revision
                self.members[0]["revision"] = revision
                self.write_manifests()
                self.assert_rejected()

    def test_repository_traversal_and_invalid_components(self):
        for repo in (
            "../outside",
            "alpha/..",
            "./model",
            "alpha/.",
            "/absolute",
            "alpha/model/extra",
            "alpha//model",
            "alpha/",
            "alpha/hidden\\model",
            "alpha/" + "x" * 256,
        ):
            with self.subTest(repo=repo):
                self.sources[0]["repo"] = repo
                self.members[0]["repo_hash"] = fingerprint(repo)
                self.write_manifests()
                with self.assertRaises(ValueError):
                    resolver.resolve(self.args)

    def test_local_path_traversal_is_rejected_even_when_target_exists(self):
        nested = self.root / "nested"
        nested.mkdir()
        for field in ("report", "sources", "cache"):
            with self.subTest(field=field):
                original = getattr(self.args, field)
                with patch.object(
                    self.args, field, str(nested / ".." / Path(original).name)
                ):
                    with self.assertRaises(ValueError):
                        resolver.resolve(self.args)

    def test_duplicate_selected_hash(self):
        self.select(["<first>", "<first>"])
        self.assert_rejected()

    def test_duplicate_member_hash(self):
        self.members.append(dict(self.members[0]))
        self.write_manifests()
        self.assert_rejected()

    def test_duplicate_source_repository(self):
        self.sources.append(dict(self.sources[0]))
        self.write_manifests()
        self.assert_rejected()

    def test_unknown_repository_hash(self):
        self.members[0]["repo_hash"] = fingerprint("unknown/repo")
        self.write_manifests()
        self.assert_rejected()

    def test_repository_hash_uses_json_encoded_name(self):
        repo = self.sources[0]["repo"]
        self.members[0]["repo_hash"] = sha256(repo.encode("utf-8"))
        self.write_manifests()
        self.assert_rejected()

    def test_malformed_hashes(self):
        for invalid in ("", "a" * 63, "a" * 65, "A" * 64, "z" * 64, None, 42):
            for target, key in (
                (self.group["selected_marker_hashes"], 0),
                (self.members[0], "repo_hash"),
                (self.members[0], "pinned_sha256"),
                (self.sources[0]["files"], "tokenizer.json"),
            ):
                with self.subTest(key=key, invalid=invalid):
                    original = target[key]
                    target[key] = invalid
                    self.write_manifests()
                    self.assert_rejected()
                    target[key] = original

    def test_missing_marker(self):
        self.select(["<first>", "<missing>"])
        self.assert_rejected()

    def test_missing_tokenizer_pin(self):
        del self.sources[0]["files"]["tokenizer.json"]
        self.write_manifests()
        self.assert_rejected()

    def test_missing_tokenizer_file(self):
        self.paths[0].unlink()
        self.assert_rejected()

    def test_missing_manifest(self):
        for path in (self.report_path, self.sources_path):
            with self.subTest(path=path.name):
                path.unlink()
                self.assert_rejected()
                self.write_manifests()

    def test_tokenizer_symlink_to_valid_local_file(self):
        path = self.paths[0]
        target = self.root / "real-tokenizer.json"
        path.rename(target)
        path.symlink_to(target)
        self.assert_rejected()

    def test_symlink_in_repository_directory(self):
        directory = self.paths[0].parent
        target = self.root / "real-model"
        directory.rename(target)
        directory.symlink_to(target, target_is_directory=True)
        self.assert_rejected()

    def test_symlink_in_cache_path(self):
        link = self.root / "cache-link"
        link.symlink_to(self.cache, target_is_directory=True)
        self.args.cache = str(link)
        self.assert_rejected()

    def test_manifest_symlinks(self):
        for field in ("report", "sources"):
            with self.subTest(field=field):
                link = self.root / (field + "-link")
                link.symlink_to(getattr(self.args, field))
                with patch.object(self.args, field, str(link)):
                    self.assert_rejected()

    def test_directory_in_place_of_tokenizer(self):
        self.paths[0].unlink()
        self.paths[0].mkdir()
        self.assert_rejected()

    def test_corrupt_token_data_with_correct_pins(self):
        self.select(["<last>"])
        for raw in (
            b"",
            b"\xff",
            b"{",
            b"null",
            b"{}",
            b'{"added_tokens":null}',
            b'{"added_tokens":{}}',
            b'{"added_tokens":[null]}',
            b'{"added_tokens":[{}]}',
            b'{"added_tokens":[{"content":123}]}',
            b'{"added_tokens":[{"content":false}]}',
            b'{"added_tokens":[{"content":null}]}',
            b'{"added_tokens":[{"content":"\\ud800"}]}',
            b'{"added_tokens":[],"added_tokens":[]}',
            b'{"added_tokens":[{"content":"a","content":"b"}]}',
            b'{"added_tokens":[],"value":NaN}',
            b'{"added_tokens":[],"value":Infinity}',
            tokenizer_bytes(["duplicate", "duplicate"]),
        ):
            with self.subTest(raw=raw):
                self.replace_tokenizer(0, raw)
                self.assert_rejected()

    def test_selected_empty_token_is_rejected(self):
        self.replace_tokenizer(0, tokenizer_bytes([""]))
        self.select([""])
        self.assert_rejected()

    def test_duplicate_manifest_keys(self):
        raw = self.report_path.read_bytes()
        self.report_path.write_bytes(b'{"groups":[],' + raw[1:])
        self.assert_rejected()

    def test_invalid_group_indexes(self):
        for index in (
            "",
            "-1",
            "+0",
            "00",
            "01",
            " 0",
            "0 ",
            "0\n",
            "0.0",
            "1",
            "9999999999",
            "10000000000",
            "０",
        ):
            with self.subTest(index=index):
                self.args.group = index
                with self.assertRaises(ValueError):
                    resolver.resolve(self.args)

    def test_invalid_selected_count(self):
        self.select(["<first>"])
        for count in (0, 2, -1, True, 1.0, "1", None):
            with self.subTest(count=count):
                self.group["selected_count"] = count
                self.write_manifests()
                self.assert_rejected()

    def test_panel_size_boundaries(self):
        contents = ["marker-" + str(i) for i in range(9)]
        self.replace_tokenizer(0, tokenizer_bytes(contents))
        self.select(contents[:8])
        self.assert_resolved(contents[:8])
        self.select(contents)
        self.assert_rejected()
        self.select([])
        self.assert_rejected()

    def test_empty_members_and_sources(self):
        self.group["members"] = []
        self.write_manifests()
        self.assert_rejected()
        self.group["members"] = self.members
        self.sources.clear()
        self.write_manifests()
        self.assert_rejected()

    def test_tokenizer_file_size_boundary(self):
        largest = max(path.stat().st_size for path in self.paths)
        with patch.object(resolver, "TOKENIZER_LIMIT", largest):
            self.assert_resolved(self.expected)
        with patch.object(resolver, "TOKENIZER_LIMIT", largest - 1):
            self.assert_rejected()

    def test_total_tokenizer_size_boundary(self):
        total = sum(path.stat().st_size for path in self.paths)
        with patch.object(resolver, "TOTAL_TOKENIZER_LIMIT", total):
            self.assert_resolved(self.expected)
        with patch.object(resolver, "TOTAL_TOKENIZER_LIMIT", total - 1):
            self.assert_rejected()

    def test_manifest_size_boundary(self):
        largest = max(
            self.report_path.stat().st_size, self.sources_path.stat().st_size
        )
        with patch.object(resolver, "MANIFEST_LIMIT", largest):
            self.assert_resolved(self.expected)
        with patch.object(resolver, "MANIFEST_LIMIT", largest - 1):
            self.assert_rejected()

    def test_output_limit_includes_json_escaping_and_newline(self):
        self.select(["雪"])
        size = len(b'["\\u96ea"]\n')
        with patch.object(resolver, "OUTPUT_LIMIT", size):
            self.assert_resolved(["雪"])
        with patch.object(resolver, "OUTPUT_LIMIT", size - 1):
            self.assert_rejected()

    def test_cli_success(self):
        self.assertEqual(
            self.run_main(),
            (0, b'["<last>","<first>","\\u96ea","<shared>"]\n', ""),
        )

    def test_cli_failure_has_no_partial_output(self):
        self.select(["<first>", "<missing>"])
        self.assertEqual(
            self.run_main(), (1, b"", "marker resolution failed\n")
        )

    def test_cli_rejects_duplicate_and_unknown_arguments(self):
        for extra in (["--group", "0"], ["--unknown", "value"]):
            with self.subTest(extra=extra):
                self.assertEqual(
                    self.run_main(extra), (1, b"", "marker resolution failed\n")
                )


if __name__ == "__main__":
    unittest.main()
