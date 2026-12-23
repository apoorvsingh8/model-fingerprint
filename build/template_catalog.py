"""Build a catalog of chat-template profiles from trusted local assets."""

import argparse
import json
import re
import sys
from contextlib import redirect_stderr, redirect_stdout
from os import devnull
from pathlib import Path, PureWindowsPath

from build.template_assets import load
from build.templates import profile


_REPO = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*/[A-Za-z0-9_-][A-Za-z0-9._-]*")
_REVISION = re.compile(r"[0-9a-f]{40}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_CONFIG = "tokenizer_config.json"
_PROBES = ("user", "system", "multi", "prefill", "tools")
_STATUSES = ("ok", "unavailable", "unstable", "ignored")


def _valid_path(path):
    return (
        type(path) is str
        and "\\" not in path
        and "\0" not in path
        and not PureWindowsPath(path).drive
        and all(part not in ("", ".", "..") for part in path.split("/"))
    )


def _prepare(sources):
    if type(sources) is not list or not sources:
        raise ValueError("Expected a nonempty source list")

    manifests = {}
    for source in sources:
        if type(source) is not dict:
            raise ValueError("Invalid source")
        repo = source.get("repo")
        revision = source.get("revision")
        files = source.get("files")
        if type(repo) is not str or not _REPO.fullmatch(repo):
            raise ValueError("Invalid repository")
        if repo in manifests:
            raise ValueError("Duplicate repository")
        if type(revision) is not str or not _REVISION.fullmatch(revision):
            raise ValueError("Invalid revision")
        if type(files) is not dict:
            raise ValueError("Invalid file pins")
        for path, digest in files.items():
            if not _valid_path(path):
                raise ValueError("Invalid file path")
            if type(digest) is not str or not _DIGEST.fullmatch(digest):
                raise ValueError("Invalid file digest")

        pins = {}
        if _CONFIG in files:
            for prefix in ("", "tokenizer-compat/"):
                tokenizer = prefix + "tokenizer.json"
                if tokenizer in files:
                    pins = {_CONFIG: files[_CONFIG], tokenizer: files[tokenizer]}
                    template = prefix + "chat_template.jinja"
                    if template in files:
                        pins[template] = files[template]
                    break
        manifests[repo] = {"repo": repo, "revision": revision, "files": pins}
    return [manifests[repo] for repo in sorted(manifests)]


def _variant(result):
    if type(result) is not dict or result.keys() != set(_PROBES):
        raise ValueError("Invalid profile")
    variant = {}
    for probe in _PROBES:
        outcome = result[probe]
        if type(outcome) is not dict or outcome.keys() != {"status", "count", "delta"}:
            raise ValueError("Invalid profile outcome")
        status = outcome["status"]
        if type(status) is not str or status not in _STATUSES:
            raise ValueError("Invalid profile status")
        for key in ("count", "delta"):
            if outcome[key] is not None and type(outcome[key]) is not int:
                raise ValueError("Invalid profile measurement")
        variant[probe] = outcome.copy()
    return variant


def catalog(sources, cache: Path) -> list:
    """Profile each supported source after validating the entire manifest list."""
    rows = []
    for manifest in _prepare(sources):
        row = {
            "repo": manifest["repo"],
            "revision": manifest["revision"],
            "status": "unsupported",
            "variants": [],
        }
        if manifest["files"]:
            try:
                adapter = load(manifest, cache)
            except ValueError:
                row["status"] = "unavailable"
            else:
                render, encode = adapter
                variants = [
                    _variant(profile(render, encode, variant=index)) for index in (0, 1)
                ]
                ready = all(item["user"]["status"] == "ok" for item in variants)
                row.update(status="ready" if ready else "incomplete", variants=variants)
        rows.append(row)
    return rows


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Invalid arguments")


def main(argv=None):
    parser = _Parser(prog="python -m build.template_catalog", allow_abbrev=False)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument(
        "--trusted-assets",
        action="store_true",
        required=True,
        help="confirm the local assets and executable templates have been reviewed",
    )
    try:
        args = parser.parse_args(argv)
        with args.sources.open(encoding="utf-8") as stream:
            sources = json.load(stream)
        with open(devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            rows = catalog(sources, args.cache)
        output = json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False)
        sys.stdout.write(output + "\n")
        sys.stdout.flush()
    except Exception:
        sys.stderr.write("Template catalog build failed.\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
