#!/usr/bin/env python3
"""Audit reachable Git history without checking out historical files."""
import ipaddress
import json
import posixpath
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args])


ROOT = re.compile(
    r"(?:(?:README|CHANGELOG|CONTRIBUTING|SECURITY|CODE_OF_CONDUCT|"
    r"THIRD-PARTY-NOTICES)\.md|LICENSE(?:\.md|\.txt)?|"
    r"requirements(?:-[a-z0-9_-]+)?\.txt|build\.sh|pyproject\.toml|\.gitignore)"
)
TREES = {"site", "build", "docs", "eval", "src", "tests", "research"}
EXT = set("md rst txt py sh js mjs cjs ts tsx jsx css html json csv tsv toml yaml yml svg".split())
BLOCK = re.compile(
    r"(?:^|[/.])(?:private|internal|cache|caches|logs?|__pycache__|node_modules|"
    r"dist|venv|coverage|credentials?|secrets?)(?:[./_-]|$)", re.I
)
EMAIL = re.compile(r"noreply@github[.]com|[^<>\s@]+@(?:users\.noreply\.github\.com|noreply\.github\.com)", re.I)
SENSITIVE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|"
    r"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[A-Z0-9]{16})|"
    r"(?:password|api[_-]?key|access[_-]?token|client[_-]?secret)[\"']?\s*[:=]\s*"
    r"[\"'][^\"'\s]{6,}[\"']|(?:ssh[:]/[/]|(?:[\w.-]+)@[\w.-]+:[\w~/]|"
    r"\bssh\s+(?:[\w.-]+@)?[\w.-]+)|(?:/(?:Users|home)/|[A-Z]:[\\/]Users[\\/])[\w.-]+",
    re.I,
)
IP = re.compile(r"(?<![\w:])(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F:]*:[0-9a-fA-F:.]*:[0-9a-fA-F:.]*)(?![\w:])")
LINK = re.compile(
    r"!?\[[^\]\n]*\]\(\s*(?:<([^>]+)>|([^\s)]+))|"
    r"^\s{0,3}\[[^\]\n]+\]:\s*(?:<([^>]+)>|(\S+))|"
    r"""\b(?:href|src)\s*=\s*["']([^"']+)["']""", re.I | re.M
)


def fail(reason):
    raise ValueError(reason)


def scan(text):
    import os
    if any(term and term.casefold() in text.casefold() for term in os.getenv("PUBLIC_EXCLUSIONS","").splitlines()):
        fail("private wording")
    if SENSITIVE.search(text):
        fail("sensitive content")
    for match in IP.finditer(text):
        try:
            ipaddress.ip_address(match[0].rstrip("."))
        except ValueError:
            continue
        fail("IP address")


def allowed(name):
    if name in {"site/inter-latin.woff2","site/LICENSE","docs/example.png"}: return True
    parts = name.split("/")
    if BLOCK.search(name) or any(not re.fullmatch(r"[\w.-]+", p, re.ASCII) for p in parts):
        return False
    if len(parts) == 1:
        return ROOT.fullmatch(name)
    if any(p.startswith(".") for p in parts if p != ".github"):
        return False
    if parts[0] == "data":
        return name in {"data/reference.json", "data/sources.json"}
    if parts[0] == ".github":
        return len(parts) == 3 and parts[1] == "workflows" and parts[2].endswith((".yml", ".yaml"))
    return parts[0] in TREES and PurePosixPath(name).suffix[1:].lower() in EXT


@lru_cache(maxsize=256)
def blob(oid):
    value = git("cat-file", "blob", oid).decode("utf-8")
    if any(ord(c) < 32 and c not in "\r\n\t" for c in value):
        fail("unexpected binary content")
    scan(value)
    return value


def links(name, content, names):
    content = re.sub(r"^(```|~~~).*?^\1[^\n]*", "", content, flags=re.M | re.S)
    content = re.sub(r"`[^`\n]*`", "", content)
    for match in LINK.finditer(content):
        url = urlsplit(next(v for v in match.groups() if v is not None))
        if url.scheme or url.netloc or not url.path:
            continue
        path = unquote(url.path)
        target = posixpath.normpath(posixpath.join(posixpath.dirname(name), path))
        if path.startswith("/"):
            target = posixpath.normpath(path.lstrip("/"))
        if name.startswith("site/"):
            if target == "docs" and name == "site/index.html" and path == "../docs/": continue
            if target == "site/reference.json": target = "data/reference.json"
            if target == "site/docs/sources.json": target = "data/sources.json"
        if target.endswith(".js") and target[:-3]+".mjs" in names:
            target = target[:-3]+".mjs"
        if target != "." and target not in names and not any(n.startswith(target + "/") for n in names):
            fail("broken documentation link in " + name)


def notices(files):
    notice = blob(files["THIRD-PARTY-NOTICES.md"]) if "THIRD-PARTY-NOTICES.md" in files else ""
    sources = json.loads(blob(files["data/sources.json"])) if "data/sources.json" in files else []
    def urls(obj):
        if isinstance(obj, dict):
            for value in obj.values():
                yield from urls(value)
        elif isinstance(obj, list):
            for value in obj:
                yield from urls(value)
        elif isinstance(obj, str) and obj.startswith(("https://", "http://")):
            yield obj
    for row in sources if isinstance(sources,list) else []:
        if not isinstance(row,dict) or "repo" not in row: continue
        if row["repo"] not in notice: fail("source missing from notices")
    for url in urls(sources):
        if not re.search(re.escape(url)+r"(?![\w/.-])",notice):
            fail("source missing from THIRD-PARTY-NOTICES.md")
    for name in files:
        if {"vendor", "vendored", "third_party", "third-party"} & set(name.lower().split("/")):
            if not re.search(re.escape(name)+r"(?![\w/.-])",notice):
                fail("vendored file missing from THIRD-PARTY-NOTICES.md")


@lru_cache(maxsize=1024)
def tree(oid):
    files = {}
    for entry in git("ls-tree", "-rz", "--full-tree", oid).split(b"\0"):
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        mode, kind, obj = meta.split()
        name = raw.decode("utf-8")
        if mode not in {b"100644", b"100755"} or kind != b"blob" or not allowed(name):
            fail("unexpected path or file mode")
        scan(name)
        files[name] = obj
    for name, obj in files.items():
        if name == "docs/example.png":
            import hashlib
            if hashlib.sha256(git("cat-file", "blob", obj)).hexdigest() != "134f42d916ba05db8b33904609983913327a052fc2d0d5ab10f92305862b32dc":
                fail("unreviewed example screenshot")
            continue
        if name == "site/inter-latin.woff2":
            import hashlib
            if hashlib.sha256(git("cat-file","blob",obj)).hexdigest() != "b7d69bafd0704aab5f420a560e89d7d1d9794670d298c0f9c643313cc15fbe38":
                fail("unreviewed font")
            continue
        content = blob(obj)
        if name.endswith((".md", ".html")):
            links(name, content, files)
    notices(files)


def main():
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        fail("full history required")
    for oid in git("rev-list", "HEAD").splitlines():
        header, message = git("cat-file", "commit", oid).split(b"\n\n", 1)
        for role in (b"author", b"committer"):
            identity = re.search(rb"^" + role + rb" ([^\n]*) <([^<>\n]+)> \d+ [+-]\d{4}$", header, re.M)
            if not identity or not EMAIL.fullmatch(identity[2].decode()):
                fail("non-noreply commit identity at " + oid.decode())
            scan(identity[1].decode())
        body = message.decode()
        scan(body)
        for address in re.findall(r"([\w.+-]+@[\w.-]+[.]\w+)", body):
            if not EMAIL.fullmatch(address):
                fail("non-noreply address in commit message")
        tree(header.splitlines()[0].removeprefix(b"tree "))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, subprocess.CalledProcessError) as error:
        sys.exit("Publication audit failed: " + str(error))
