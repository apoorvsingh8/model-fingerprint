import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import ExitStack
from pathlib import Path

from .lineage_metadata import extract


MANIFEST = Path("data/sources.json")
CACHE = Path("build/cache/lineage")
PUBLIC = Path("site/lineage.json")
FILENAMES = ("README.md", "config.json", "LICENSE")
PUBLIC_FIELDS = (
    "repo", "revision", "architecture", "context", "context_source",
    "modality_signals", "license", "parents", "relation",
)
COMPONENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_path(path, optional=False, directory=False):
    require(not path.is_absolute() and ".." not in path.parts, "unsafe path")
    for parent in reversed(path.parents):
        require(stat.S_ISDIR(parent.lstat().st_mode), f"unsafe directory: {parent}")
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        if optional:
            return False
        raise
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    require(expected(mode), f"unexpected file type: {path}")
    return True


def read_file(path):
    check_path(path)
    return path.read_bytes()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"invalid JSON number: {value}")


def read_rows(path):
    rows = json.loads(read_file(path).decode("utf-8"),
                      object_pairs_hook=unique_object, parse_constant=reject_constant)
    require(isinstance(rows, list) and len(rows) == 42, f"expected 42 rows: {path}")
    return rows


def identity(row):
    require(isinstance(row, dict) and "files" in row, "invalid catalog row")
    repo = row.get("repo")
    revision = row.get("revision")
    require(isinstance(repo, str) and isinstance(revision, str), "invalid identity")
    parts = repo.split("/")
    require(len(parts) == 2 and all(COMPONENT.fullmatch(part) for part in parts)
            and re.fullmatch(r"[a-f0-9]{40}", revision), "unsafe repo or revision")
    return repo, revision


def verify(repo, revision, records):
    require(isinstance(records, dict) and set(records) == set(FILENAMES),
            f"invalid status files for {repo}")
    files = {}
    hashes = {}
    for name in FILENAMES:
        path = CACHE / repo / revision / name
        record = records[name]
        if name == "LICENSE" and record == {"error": "http_404"}:
            require(not check_path(path, optional=True), f"unexpected cached file: {path}")
            continue
        require(isinstance(record, dict) and set(record) == {"sha256"}
                and isinstance(record["sha256"], str)
                and re.fullmatch(r"[0-9a-fA-F]{64}", record["sha256"]),
                f"invalid digest record: {path}")
        data = read_file(path)
        digest = hashlib.sha256(data).hexdigest()
        require(digest == record["sha256"].lower(), f"digest mismatch: {path}")
        files[name] = data
        hashes[name] = digest
    return files, hashes


def publish(outputs):
    staged = []
    with ExitStack() as cleanup:
        for path, data in outputs:
            exists = check_path(path, optional=True)
            mode = (path.stat().st_mode & 0o777) if exists else 0o644
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
                temporary = Path(temp.name)
                cleanup.callback(temporary.unlink, missing_ok=True)
                temp.write(data)
                os.fchmod(temp.fileno(), mode)
            staged.append((temporary, path))
        for temporary, path in staged:
            os.replace(temporary, path)


def main():
    sources = read_rows(MANIFEST)
    statuses = {}
    for row in read_rows(CACHE / "status.json"):
        key = identity(row)
        require(key not in statuses, f"duplicate status: {key}")
        statuses[key] = row["files"]

    lineage = []
    for source in sources:
        key = identity(source)
        require(key in statuses, f"missing status or duplicate source: {key}")
        repo, revision = key
        files, hashes = verify(repo, revision, statuses.pop(key))
        if "metadata_files" in source:
            require(source["metadata_files"] == hashes, f"metadata mismatch: {key}")
        else:
            source["metadata_files"] = hashes
        metadata = extract(repo, revision, files)
        require(isinstance(metadata, dict) and metadata.get("repo") == repo
                and metadata.get("revision") == revision, f"extract identity mismatch: {key}")
        lineage.append({field: metadata[field] for field in PUBLIC_FIELDS})

    require(not statuses, "unmatched status rows")
    options = {"ensure_ascii": False, "allow_nan": False}
    public = json.dumps(lineage, separators=(",", ":"), **options)
    manifest = json.dumps(sources, indent=2, **options)
    if not check_path(PUBLIC.parent, optional=True, directory=True):
        PUBLIC.parent.mkdir()
    publish(((PUBLIC, (public + "\n").encode("utf-8")),
             (MANIFEST, (manifest + "\n").encode("utf-8"))))


if __name__ == "__main__":
    main()
