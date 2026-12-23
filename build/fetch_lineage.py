#!/usr/bin/env python3
"""Fetch pinned public metadata for review. Run from the repository root."""

import hashlib
import http.client
import json
import os
import re
import ssl
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

ROOT = Path("build/cache/lineage")
NAMES = ("README.md", "config.json", "LICENSE")
LIMIT = 2 * 1024 * 1024
PART = re.compile(r"[A-Za-z0-9_](?:[A-Za-z0-9._-]{0,94}[A-Za-z0-9_])?")
REVISION = re.compile(r"[0-9a-f]{40}")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*(?:huggingface\.co|hf\.co)")
TLS = ssl.create_default_context(cafile=None)


class Failure(Exception):
    """A fixed status code safe to include in the review file."""


def sources():
    rows = json.loads(Path("data/sources.json").read_bytes())
    if not isinstance(rows, list) or len(rows) != 42:
        raise Failure("invalid_manifest")
    result = []
    for row in rows:
        if not isinstance(row, dict):
            raise Failure("invalid_manifest")
        repo, revision = row.get("repo"), row.get("revision")
        if not isinstance(repo, str) or not isinstance(revision, str):
            raise Failure("invalid_source")
        parts = repo.split("/")
        if (len(parts) != 2 or not REVISION.fullmatch(revision)
                or any(not PART.fullmatch(p) or ".." in p or "--" in p for p in parts)
                or parts[0].lower() == "status.json"):
            raise Failure("invalid_source")
        result.append((repo, revision))
    if len(set(result)) != len(result):
        raise Failure("duplicate_source")
    return result


def write_atomic(path, data):
    directory = Path(".")
    for part in path.parent.parts:
        directory /= part
        if directory.is_symlink():
            raise Failure("unsafe_cache_path")
        directory.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def validate(data, name, content_type):
    start = data.removeprefix(b"\xef\xbb\xbf").lstrip()
    if not start:
        raise Failure("empty_file")
    if (content_type in ("text/html", "application/xhtml+xml")
            or re.match(rb"(?:<!--.*?-->\s*)*<(?:!doctype\s+html|html|head|body)\b",
                        start, re.I | re.S)):
        raise Failure("html_response")
    if start.startswith(b"version https://git-lfs.github.com/spec/"):
        raise Failure("lfs_pointer")
    if name == "config.json":
        try:
            if not isinstance(json.loads(data), dict):
                raise Failure("invalid_config")
        except (ValueError, UnicodeError, RecursionError):
            raise Failure("invalid_config") from None


def download(repo, revision, name):
    url = f"https://huggingface.co/{repo}/resolve/{revision}/{name}"
    retries = redirects = 0
    while True:
        try:
            if any(ord(c) <= 32 or ord(c) >= 127 for c in url):
                raise Failure("unsafe_url")
            target = urlsplit(url)
            host = target.hostname or ""
            if (target.scheme != "https" or not HOST.fullmatch(host)
                    or target.username is not None or target.port not in (None, 443)
                    or "\\" in url):
                raise Failure("unsafe_url")
            conn = http.client.HTTPSConnection(host, timeout=30, context=TLS)
            try:
                resource = (target.path or "/") + ("?" + target.query if target.query else "")
                conn.request("GET", resource, headers={"User-Agent": "lineage-fetch/1"})
                response = conn.getresponse()
                commits = response.headers.get_all("x-repo-commit", [])
                if any(value.strip() != revision for value in commits):
                    raise Failure("commit_mismatch")
                status = response.status
                if status in (301, 302, 303, 307, 308):
                    locations = response.headers.get_all("Location", [])
                    if redirects >= 5 or len(locations) != 1 or not locations[0]:
                        raise Failure("invalid_redirect")
                    url = urljoin(url, locations[0])
                    redirects += 1
                    continue
                if status in (429, 503):
                    delay = 2 ** (retries + 1)
                    hint = response.getheader("Retry-After")
                    if hint:
                        if not re.fullmatch(r"[0-9]{1,2}", hint) or int(hint) > 30:
                            raise Failure(f"stop_http_{status}")
                        delay = max(delay, int(hint))
                    if retries >= 3:
                        raise Failure(f"stop_http_{status}")
                    retries += 1
                elif status != 200:
                    raise Failure(f"http_{status}")
                else:
                    size = response.getheader("Content-Length")
                    if size is not None:
                        if not re.fullmatch(r"[0-9]{1,19}", size):
                            raise Failure("invalid_length")
                        if int(size) > LIMIT:
                            raise Failure("too_large")
                    if response.getheader("Content-Encoding", "identity").lower() != "identity":
                        raise Failure("unexpected_encoding")
                    data = response.read(LIMIT + 1)
                    if len(data) > LIMIT:
                        raise Failure("too_large")
                    if size is not None and len(data) != int(size):
                        raise Failure("length_mismatch")
                    validate(data, name, response.headers.get_content_type())
                    return data
            finally:
                conn.close()
            time.sleep(delay)
        except ssl.SSLError:
            raise Failure("tls_error") from None
        except (OSError, http.client.HTTPException):
            raise Failure("network_error") from None
        except ValueError:
            raise Failure("invalid_response") from None


def main():
    records = []
    failed = stopped = False
    for repo, revision in sources():
        files = {}
        for name in NAMES:
            if stopped:
                files[name] = {"error": "skipped_after_backoff"}
                continue
            try:
                data = download(repo, revision, name)
                write_atomic(ROOT / repo / revision / name, data)
                files[name] = {"sha256": hashlib.sha256(data).hexdigest()}
            except Failure as exc:
                code = str(exc)
                files[name] = {"error": code}
                failed |= not (name == "LICENSE" and code == "http_404")
                stopped = code.startswith("stop_http_")
            except OSError:
                files[name] = {"error": "cache_write_error"}
                failed = True
            time.sleep(0.25)
        records.append({"repo": repo, "revision": revision, "files": files})
        write_atomic(ROOT / "status.json", (json.dumps(records, indent=2) + "\n").encode())
    return int(failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Failure as error:
        sys.exit(str(error))
    except (OSError, ValueError, RecursionError):
        sys.exit("manifest_or_status_io_error")
