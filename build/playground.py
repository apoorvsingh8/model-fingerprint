import gzip
import hashlib
import io
import json
import re
from pathlib import Path

from compact_profile import compact_profile

ROOT = Path(__file__).resolve().parents[1]
PROFILES = (
    ("qwen", "Qwen/Qwen2.5-7B-Instruct", "apache-2.0"),
    ("phi", "microsoft/phi-4", "mit"),
    ("glimmer", "meta-models/Muse-Glimmer-1.5-30B", "apache-2.0"),
)

def require(condition, message):
    if not condition:
        raise ValueError(message)


def records(path):
    rows = json.loads((ROOT / path).read_bytes())
    require(isinstance(rows, list), "Expected manifest array")
    indexed = {row["repo"]: row for row in rows}
    require(len(rows) == len(indexed), "Duplicate manifest repository")
    return indexed


def verified(folder, name, hashes):
    expected = hashes[name]
    require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected),
            "Invalid SHA256 pin")
    data = (folder / name).read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, "Artifact hash mismatch")
    return data


def pack(profile, tokenizer):
    bpe = tokenizer["model"]
    require(bpe["type"] == "BPE", "Expected BPE")
    require(bool(bpe.get("ignore_merges")) == (profile == "glimmer") and not bpe.get("byte_fallback"), "Unexpected BPE settings")
    ids = bpe["vocab"]
    require(isinstance(ids, dict) and all(type(i) is int for i in ids.values())
            and set(ids.values()) == set(range(len(ids))), "Invalid vocabulary IDs")
    vocab = sorted(ids, key=ids.get)
    visible = set(range(33, 127)) | set(range(161, 173)) | set(range(174, 256))
    alphabet = {chr(b) for b in visible} | {chr(256 + i) for i in range(256 - len(visible))}
    require(alphabet <= ids.keys() and all(s and alphabet.issuperset(s) for s in vocab),
            "Invalid byte vocabulary")

    merges = []
    require(isinstance(bpe["merges"], list), "Invalid merges")
    for entry in bpe["merges"]:
        pair = entry.split(" ") if isinstance(entry, str) else entry
        require(isinstance(pair, list) and len(pair) == 2
                and all(isinstance(s, str) and s in ids for s in pair), "Invalid merge")
        left, right = pair
        require(left + right in ids, "Missing merge result")
        merges.extend((ids[left], ids[right], ids[left + right]))

    added = []
    seen = set()
    require(isinstance(tokenizer["added_tokens"], list), "Invalid added tokens")
    for t in tokenizer["added_tokens"]:
        literal, ident, left, right = (t[k] for k in ("content", "id", "lstrip", "rstrip"))
        require(t["normalized"] is False and t["single_word"] is False, "Unsupported added token rule")
        require(isinstance(literal, str) and literal and literal not in seen
                and type(ident) is int and 0 <= ident <= 2**53 - 1
                and type(left) is bool and type(right) is bool, "Invalid added token")
        seen.add(literal)
        added.append([literal, ident, left, right])
    return compact_profile(profile, vocab, merges, added)


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def main():
    sources = records("data/sources.json")
    lineage = records("site/lineage.json")
    cache = ROOT / "build/cache"
    artifacts = {}
    index = []
    for profile, repo, license_id in PROFILES:
        source = sources[repo]
        revision = source["revision"]
        require(isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{40}", revision),
                "Expected pinned commit")
        require(lineage[repo]["revision"] == revision and lineage[repo]["license"] == license_id,
                "Lineage mismatch")
        metadata = cache / "lineage" / repo / revision
        files = source["files"]
        pins = source["metadata_files"]
        require("tokenizer.json" in files and set(pins) == {"LICENSE", "README.md", "config.json"},
                "Unexpected artifact manifest")
        verified(metadata, "config.json", pins)
        data = verified(cache / repo, "tokenizer.json", files)
        license_text = verified(metadata, "LICENSE", pins)
        verified(metadata, "README.md", pins)
        raw = compact(pack(profile, json.loads(data)))
        buffer = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as stream:
            stream.write(raw)
        compressed = buffer.getvalue()
        artifacts[f"{profile}.json.gz"] = compressed
        artifacts[f"{profile}.txt"] = license_text
        index.append(dict(profile=profile, repo=repo, revision=revision, license=license_id,
                          size=len(compressed), sha256=hashlib.sha256(compressed).hexdigest(),
                          rawSize=len(raw)))

    artifacts["index.json"] = compact(index)
    output = ROOT / "dist/encoders"
    output.mkdir(parents=True, exist_ok=True)
    for name, data in artifacts.items():
        (output / name).write_bytes(data)
    for row in index:
        print(f"{row['profile']} {row['rawSize']} bytes raw, {row['size']} bytes gzip")


if __name__ == "__main__":
    main()
