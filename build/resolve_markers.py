"""Resolve an ordered marker panel from verified local tokenizer files."""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from contextlib import contextmanager

from build.extended import fingerprint


MANIFEST_LIMIT = 16 * 1024 * 1024
TOKENIZER_LIMIT = 128 * 1024 * 1024
TOTAL_TOKENIZER_LIMIT = 512 * 1024 * 1024
OUTPUT_LIMIT = 65536
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
SHA256 = re.compile(r"[0-9a-f]{64}")
REVISION = re.compile(r"[0-9a-f]{40}")
COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,254}")


def require(condition):
    if not condition:
        raise ValueError("invalid input")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result)
        result[key] = value
    return result


def reject_constant(_):
    raise ValueError("invalid number")


def decode(raw):
    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )


def checked_hash(value):
    require(isinstance(value, str) and SHA256.fullmatch(value))
    return value


def local_parts(path):
    require(path and len(os.fsencode(path)) <= 4096)
    parts = path.split("/")
    require(".." not in parts)
    return [part for part in parts if part not in ("", ".")]


@contextmanager
def directory(path, parts, parent=None):
    if parent is None:
        fd = os.open("/" if os.path.isabs(path) else ".", DIRECTORY)
    else:
        fd = os.dup(parent)
    try:
        for part in parts:
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def read_file(parent, name, limit):
    fd = os.open(name, FILE, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit)
        raw = stream.read(info.st_size + 1)
        require(len(raw) == info.st_size)
        return raw


def manifest(path):
    parts = local_parts(path)
    require(parts and path.split("/")[-1] == parts[-1])
    with directory(path, parts[:-1]) as parent:
        return decode(read_file(parent, parts[-1], MANIFEST_LIMIT))


def source_index(entries):
    require(isinstance(entries, list) and 0 < len(entries) <= 32768)
    index = {}
    for entry in entries:
        repo = entry["repo"]
        require(isinstance(repo, str) and len(repo) <= 1024)
        parts = repo.split("/")
        require(len(parts) == 2 and all(COMPONENT.fullmatch(part) for part in parts))
        revision = entry["revision"]
        require(isinstance(revision, str) and REVISION.fullmatch(revision))
        files = entry["files"]
        require(isinstance(files, dict))
        digest = checked_hash(files["tokenizer.json"]) if "tokenizer.json" in files else None
        key = checked_hash(fingerprint(repo))
        require(key not in index)
        index[key] = (parts, revision, digest)
    return index


def collect(raw, wanted, found):
    tokens = decode(raw)["added_tokens"]
    require(isinstance(tokens, list) and len(tokens) <= 1000000)
    seen = set()
    for token in tokens:
        content = token["content"]
        require(isinstance(content, str) and content not in seen)
        seen.add(content)
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if digest in wanted:
            require(content and found.get(digest, content) == content)
            found[digest] = content


def resolve(args):
    require(re.fullmatch(r"(?:0|[1-9][0-9]{0,9})", args.group))
    index = int(args.group)
    groups = manifest(args.report)["groups"]
    require(isinstance(groups, list) and index < len(groups))
    group = groups[index]
    ordered = group["selected_marker_hashes"]
    require(isinstance(ordered, list) and 1 <= len(ordered) <= 8)
    require(type(group["selected_count"]) is int and group["selected_count"] == len(ordered))
    wanted = {checked_hash(item) for item in ordered}
    require(len(wanted) == len(ordered))
    members = group["members"]
    require(isinstance(members, list) and 0 < len(members) <= 4096)
    sources = source_index(manifest(args.sources))
    seen = set()
    found = {}
    remaining = TOTAL_TOKENIZER_LIMIT
    with directory(args.cache, local_parts(args.cache)) as cache:
        for member in members:
            key = checked_hash(member["repo_hash"])
            require(key not in seen)
            seen.add(key)
            parts, revision, digest = sources[key]
            require(digest is not None and member["revision"] == revision)
            require(checked_hash(member["pinned_sha256"]) == digest)
            with directory("", parts, cache) as parent:
                raw = read_file(parent, "tokenizer.json", min(remaining, TOKENIZER_LIMIT))
            remaining -= len(raw)
            require(hashlib.sha256(raw).hexdigest() == digest)
            collect(raw, wanted, found)
            del raw
    require(found.keys() == wanted)
    markers = [found[item] for item in ordered]
    require(sum(map(len, markers)) <= OUTPUT_LIMIT)
    output = (json.dumps(markers, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
    require(len(output) <= OUTPUT_LIMIT)
    return output


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid arguments")


def main(argv=None):
    parser = Parser(add_help=False, allow_abbrev=False)
    for name in ("report", "group", "sources", "cache"):
        parser.add_argument("--" + name, action="append", required=True)
    try:
        args = parser.parse_args(argv)
        for name, values in vars(args).items():
            require(len(values) == 1)
            setattr(args, name, values[0])
        output = resolve(args)
        sys.stdout.buffer.write(output)
        sys.stdout.buffer.flush()
    except Exception:
        sys.stderr.write("marker resolution failed\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
