#!/usr/bin/env python3
"""Offline differential and boundary tests for site/bpe.mjs."""

import hashlib
import hmac
import json
import random
import re
import subprocess
import sys
from pathlib import Path

PROFILES = {
    "qwen": "Qwen/Qwen2.5-7B-Instruct",
    "phi": "microsoft/phi-4",
    "glimmer": "meta-models/Muse-Glimmer-1.5-30B",
}

MAX_UNITS = 4096
MAX_INDICES = 8
RANDOM_CASES = 512
ADDED_SAMPLES = 64
SEED = 0xB5E2026

NODE = r"""
import {expandProfile} from './site/expand.mjs';
import {compile} from './site/bpe.mjs';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';

const input = JSON.parse(readFileSync(0, 'utf8'));
const encoder = new TextEncoder();
const utf8 = s => Array.from(encoder.encode(s));
const equal = (a, b) =>
    a.length === b.length && a.every((v, i) => v === b[i]);

function validToken(t) {
    return t !== null && typeof t === 'object' &&
        Number.isSafeInteger(t.id) && t.id >= 0 &&
        typeof t.added === 'boolean' &&
        Array.isArray(t.bytes) && t.bytes.length > 0 &&
        t.bytes.every(b => Number.isInteger(b) && b >= 0 && b <= 255);
}

function alphabet() {
    const visible = [];
    for (let i = 0; i < 256; ++i) {
        if ((i >= 33 && i <= 126) || (i >= 161 && i <= 172) || i >= 174)
            visible.push(i);
    }
    const chars = new Array(256);
    let extra = 256;
    for (let i = 0; i < 256; ++i)
        chars[i] = String.fromCodePoint(visible.includes(i) ? i : extra++);
    return chars;
}

const chars = alphabet();
const inverse = new Map(chars.map((c, i) => [c, i]));

function decodeKey(key) {
    return Array.from(key, c => {
        if (!inverse.has(c)) throw new Error();
        return inverse.get(c);
    });
}

function fixture(profile) {
    const vocab = chars.slice();
    const key = s => utf8(s).map(b => chars[b]).join('');
    const append = s => vocab.push(key(s)) - 1;
    const ab = append('ab');
    const bc = append('bc');
    const abc = append('abc');
    const aa = append('aa');
    const aaa = append('aaa');
    const xy = append('xy');
    const xyz = append('xyz');
    const added = [
        ['<x>', 300, false, false],
        ['<x>!', 301, false, false],
        ['<s>', 302, true, true],
        ['e\u0301!', 303, false, false],
        ['a+b[0]', 304, false, false],
        ['<x>!long', 305, false, false],
        ['!longer', 306, false, false],
    ];
    return {
        model: {
            version: 1, profile, vocab,
            merges: [
                98, 99, bc,
                97, 98, ab,
                97, bc, abc,
                97, 97, aa,
                aa, 97, aaa,
                120, 121, xy,
            ],
            added,
        },
        ab, bc, abc, aa, aaa, xy, xyz,
    };
}

function independentChecks() {
    let count = 0;
    const failures = [];
    function check(fn) {
        const index = count++;
        try {
            if (!fn()) failures.push(index);
        } catch {
            failures.push(index);
        }
    }
    for (const profile of ['qwen', 'phi', 'glimmer']) {
        const f = fixture(profile);
        const tokenize = compile(f.model);
        const base = (id, bytes) => ({id, bytes, added: false});
        const literal = (id, s) => ({id, bytes: utf8(s), added: true});
        const singles = s => utf8(s).map(b => base(b, [b]));
        function expect(text, expected) {
            check(() => {
                const result = tokenize(text);
                return Array.isArray(result) &&
                    result.length === expected.length &&
                    result.every((t, i) => validToken(t) &&
                        t.id === expected[i].id &&
                        t.added === expected[i].added &&
                        equal(t.bytes, expected[i].bytes));
            });
        }
        expect('', []);
        expect('a', singles('a'));
        expect('\0', singles('\0'));
        expect('ab', [base(f.ab, utf8('ab'))]);
        expect('bc', [base(f.bc, utf8('bc'))]);
        expect('abc', [base(f.abc, utf8('abc'))]);
        expect('aaa', [base(f.aaa, utf8('aaa'))]);
        expect('aaaa', [base(f.aa, utf8('aa')), base(f.aa, utf8('aa'))]);
        expect('xyz', profile === 'glimmer'
            ? [base(f.xyz, utf8('xyz'))]
            : [base(f.xy, utf8('xy')), ...singles('z')]);
        expect('🙂', singles('🙂'));
        expect('漢', singles('漢'));
        expect('e\u0301', singles(profile === 'qwen' ? 'é' : 'e\u0301'));
        expect('e\u0301!', [literal(303, 'e\u0301!')]);
        expect('<x>!', [literal(301, '<x>!')]);
        expect('<x>!longer', [literal(305, '<x>!long'), ...singles('er')]);
        expect('<x><x>!', [literal(300, '<x>'), literal(301, '<x>!')]);
        expect('a+b[0]', [literal(304, 'a+b[0]')]);
        expect('a<x>b', [...singles('a'), literal(300, '<x>'), ...singles('b')]);
        expect('e<x>\u0301', [
            ...singles('e'), literal(300, '<x>'), ...singles('\u0301'),
        ]);
        if (profile === 'phi') {
            check(() => {
                const result = tokenize('u \t\u2003<s>\u00a0\r\nv');
                return result.length === 3 && result.every(validToken) &&
                    equal(result.map(t => t.id), [117, 302, 118]) &&
                    !result[0].added && result[1].added && !result[2].added;
            });
        }
        for (const text of ['q'.repeat(4096), '🙂'.repeat(2048),
                            'q'.repeat(4094) + '🙂']) {
            check(() => {
                const result = tokenize(text);
                return Array.isArray(result) && result.every(validToken) &&
                    equal(result.flatMap(t => t.bytes), utf8(text));
            });
        }
        for (const text of ['q'.repeat(4097), '🙂'.repeat(2048) + 'q',
                            '🙂'.repeat(2049)]) {
            check(() => {
                try {
                    tokenize(text);
                    return false;
                } catch {
                    return true;
                }
            });
        }
        check(() => {
            const first = tokenize('ab<x>🙂');
            const snapshot = JSON.stringify(first);
            tokenize('xyz');
            return JSON.stringify(first) === snapshot &&
                JSON.stringify(tokenize('ab<x>🙂')) === snapshot;
        });
    }
    return {count, failures};
}

function compare() {
    if (!['qwen', 'phi', 'glimmer'].includes(input.profile))
        throw new Error();
    const model = expandProfile(JSON.parse(gunzipSync(
        readFileSync(`dist/encoders/${input.profile}.json.gz`),
        {maxOutputLength: 256 * 1024 * 1024},
    ).toString('utf8')));
    if (model.version !== 1 || model.profile !== input.profile ||
        !Array.isArray(model.vocab) || !Array.isArray(model.added) ||
        !Array.isArray(model.merges) || model.merges.length % 3 !== 0)
        throw new Error();

    const added = new Map();
    for (const [literal, id, left, right] of model.added) {
        if (typeof literal !== 'string' || !literal.length ||
            !Number.isSafeInteger(id) || id < 0 ||
            typeof left !== 'boolean' || typeof right !== 'boolean')
            throw new Error();
        if (!added.has(id)) added.set(id, []);
        added.get(id).push({literal, left, right, bytes: utf8(literal)});
    }
    const baseBytes = new Map();
    function bytesFor(id) {
        if (!baseBytes.has(id)) {
            const key = model.vocab[id];
            if (typeof key !== 'string') throw new Error();
            baseBytes.set(id, decodeKey(key));
        }
        return baseBytes.get(id);
    }
    const decoder = new TextDecoder('utf-8', {fatal: true, ignoreBOM: true});
    function validAdded(t, text) {
        const entries = added.get(t.id);
        if (!entries) return false;
        return entries.some(entry => {
            if (!text.includes(entry.literal)) return false;
            if (equal(t.bytes, entry.bytes)) return true;
            if (input.profile !== 'phi' || !(entry.left || entry.right))
                return false;
            const raw = decoder.decode(Uint8Array.from(t.bytes));
            const pos = raw.indexOf(entry.literal);
            if (pos < 0 || !text.includes(raw)) return false;
            const before = raw.slice(0, pos);
            const after = raw.slice(pos + entry.literal.length);
            return (!before || (entry.left && /^\p{White_Space}+$/u.test(before))) &&
                (!after || (entry.right && /^\p{White_Space}+$/u.test(after)));
        });
    }
    const tokenize = compile(model);
    if (typeof tokenize !== 'function') throw new Error();
    const failures = [];
    let tokens = 0;
    for (let i = 0; i < input.cases.length; ++i) {
        try {
            const [text, ids, flags] = input.cases[i];
            const result = tokenize(text);
            if (!Array.isArray(result) || result.length !== ids.length ||
                !result.every((t, j) => validToken(t) &&
                    t.id === ids[j] &&
                    (flags[j] === null || t.added === flags[j]) &&
                    (t.added ? validAdded(t, text) : equal(t.bytes, bytesFor(t.id)))))
                failures.push(i);
            else tokens += result.length;
        } catch {
            failures.push(i);
        }
    }
    return {count: input.cases.length, failures, tokens};
}

try {
    const result = input.mode === 'fixtures' ? independentChecks() : compare();
    process.stdout.write(JSON.stringify(result));
} catch {
    process.exitCode = 1;
}
"""


def require(condition):
    if not condition:
        raise ValueError()


def utf16_units(text):
    return len(text.encode("utf-16-le")) // 2


def read_json(path):
    return json.loads(Path(path).read_bytes())


def verified_sources():
    records = read_json("data/sources.json")
    require(isinstance(records, list))
    result = {}
    for profile, repo in PROFILES.items():
        matches = [item for item in records if item.get("repo") == repo]
        require(len(matches) == 1)
        digest = matches[0]["files"]["tokenizer.json"]
        require(isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest))
        path = Path("build/cache") / repo / "tokenizer.json"
        raw = path.read_bytes()
        require(hmac.compare_digest(hashlib.sha256(raw).hexdigest(), digest.lower()))
        result[profile] = (path, digest.lower())
    return result


def reference_probes():
    data = read_json("data/reference.json")
    probes = data["probes"] if isinstance(data, dict) else data
    require(isinstance(probes, list) and probes)
    result = []
    for probe in probes:
        if isinstance(probe, str):
            text = probe
        elif isinstance(probe, dict):
            text = next(
                (probe[key] for key in ("text", "input", "prompt", "probe")
                 if isinstance(probe.get(key), str)),
                None,
            )
        else:
            raise ValueError()
        require(isinstance(text, str) and utf16_units(text) <= MAX_UNITS)
        result.append(text)
    return result


def edge_cases():
    return [
        "", " ", "  ", "\t", "\n", "\r", "\r\n", "\n\r", "\r\n\r\n",
        " \t \n  \r\n\t", "a  b   c ", "a\n\nb", "a \r\n b",
        "\0", "\0a\0b", "\x01\x1f\x7f", "\u0085\u00a0\u1680\u2003",
        "\u2028\u2029\u202f\u205f\u3000", "\ufeffa\ufeff", "\u200b\u200c\u200d",
        "Hello, world!", " hello", "hello ", "Hello...?!", "!!??!!",
        "a.b,c:d;e/f\\g|h", "a---b___c", "1+2=3", "foo_bar42",
        "a!!\n\nb", "...\r\n", " \t!?!\n", "‘quotes’ “quotes” «»",
        "'s 't 're 've 'm 'll 'd", "'S 'T 'RE 'VE 'M 'LL 'D",
        "I'm you're we've they'll he'd can't won't shouldn't",
        "I'M You'Re WE've THEY'LL He'D CaN'T", "don’t I’m we’re",
        "rock'n'roll", "a''b", "'re", " 're", "a's123", "foo’s—bar",
        "0", "12", "123", "1234", "12345", "123456", "1234567",
        "01234567890123456789", " 123 4567 89012", "-12.345,678.90",
        "abc123def4567", "١٢٣٤٥٦٧٨٩", "१२३४५६७", "１２３４５６７",
        "1٢३４5", "Ⅷ²½①", "e\u0301", "é", "cafe\u0301", "café",
        "A\u030a\u0301", "\u01fa", "a\u0315\u0300", "\u0301\u0308",
        "n\u0303o\u0308", "\u1100\u1161\u11a8", "각", "ÅÅA\u030a",
        "ﬁ ﬂ ① Ａ", "İıßẞ", "Καλημέρα κόσμε", "Привет, мир!",
        "中文分词测试。你好，世界！", "日本語のテストです。", "안녕하세요 세계",
        "ภาษาไทยไม่มีเว้นวรรค", "हिन्दी नमस्ते दुनिया", "বাংলা ভাষা",
        "العَرَبِيَّة ١٢٣", "שָׁלוֹם עולם", "አማርኛ", "မြန်မာစာ",
        "abc中文123かなカナ한글", "a\u200db\u200cc", "a\u2066b\u2069c",
        "😀", "🙂🙃", "👍🏽", "👩🏽‍💻", "👨‍👩‍👧‍👦", "🏳️‍🌈",
        "🇺🇸🇯🇵🇮🇳", "1️⃣2️⃣#️⃣", "❤❤️♥︎", "🧑🏿‍🚀🚀", "𐐀𐐨𠀀",
        "\ufffd", "\U0010ffff", "\ue000\uf8ff", "\ufffe\uffff",
        "<|endoftext|>", "<|im_start|>user\nHello<|im_end|>\n",
        "<|begin_of_text|><|end_of_text|>", "<s></s>", "[MASK]",
        ".*+?^${}()|[]\\", "a+b[0]", "${process.env}", "__proto__",
        "a" * 4095, "a" * 4096, " " * 4096, "\n" * 4096,
        "🙂" * 2048, "a" * 4094 + "🙂", "e\u0301" * 2048,
        "1234567890" * 409 + "123456", "中" * 4096,
    ]


def sampled_added(entries, rng):
    require(isinstance(entries, list))
    by_literal = {}
    for entry in entries:
        literal = entry["content"]
        require(isinstance(literal, str) and literal)
        require(type(entry["id"]) is int and entry["id"] >= 0)
        by_literal[literal] = entry
    require(by_literal)
    literals = sorted(by_literal)
    selected = {}

    def select(literal):
        if utf16_units(literal) <= MAX_UNITS:
            selected[literal] = None

    for literal in (literals[0], literals[-1], min(literals, key=len),
                    max(literals, key=len)):
        select(literal)
    for field in ("lstrip", "rstrip", "special", "normalized", "single_word"):
        for value in (True, False):
            group = [s for s in literals if by_literal[s].get(field, False) is value]
            for literal in rng.sample(group, min(3, len(group))):
                select(literal)
    for literal in rng.sample(literals, min(ADDED_SAMPLES, len(literals))):
        select(literal)
    overlaps = []
    for left, right in zip(literals, literals[1:]):
        if right.startswith(left):
            overlaps.append((left, right))
    for left, right in rng.sample(overlaps, min(12, len(overlaps))):
        select(left)
        select(right)
    return list(selected), overlaps


def build_cases(probes, entries, profile):
    rng = random.Random(SEED + list(PROFILES).index(profile))
    samples, overlaps = sampled_added(entries, rng)
    cases = list(probes)
    seen = set(cases)

    def add(text):
        if text not in seen and utf16_units(text) <= MAX_UNITS:
            cases.append(text)
            seen.add(text)

    for text in edge_cases():
        add(text)
    for i, literal in enumerate(samples):
        other = samples[(i + 1) % len(samples)]
        for text in (
            literal, literal + literal, literal + other,
            "a" + literal + "b", " " + literal + " ",
            "x\t\u2003" + literal + "\u00a0\r\ny",
            "\n" + literal + "\n", "e\u0301" + literal + "e\u0301",
            "e" + literal + "\u0301", "🙂" + literal + "中",
            literal[:-1], literal[1:],
        ):
            add(text)
    for left, right in rng.sample(overlaps, min(24, len(overlaps))):
        add(left + right + left)
        add(right + left + right)
    for literal in samples[:4]:
        n = MAX_UNITS - utf16_units(literal)
        add("q" * n + literal)
        add(literal + " " * n)

    groups = [
        ["a", "b", "Z", "HELLO", "word", "FooBar", "é", "ß", "İ"],
        [" ", "  ", "\t", "\n", "\r\n", "\n\n", "\u00a0", "\u2003", "\u2028"],
        ["!", "...", "?!", "'s", "'RE", "'Ll", "’t", "—", "_", "\\", "[]", "。\n"],
        ["0", "12", "123", "4567", "123456789", "١٢", "३४", "５６７"],
        ["中", "日本語", "한국", "नमस्ते", "العربية", "Ж", "שלום", "ก", "𠀀"],
        ["🙂", "👩‍💻", "🏽", "🇫🇷", "❤️", "\ufe0f", "\u200d", "1️⃣"],
        ["e\u0301", "a\u0315\u0300", "\u0301", "\u1100\u1161", "\0", "\ufffd"],
        samples,
    ]
    for _ in range(RANDOM_CASES):
        fragments = []
        for _ in range(rng.randint(2, 40)):
            group = rng.choice(groups)
            fragments.append(rng.choice(group))
        add("".join(fragments))
    return cases


def oracle_cases(path, digest, probes, profile):
    from tokenizers import Tokenizer

    raw = path.read_bytes()
    require(hmac.compare_digest(hashlib.sha256(raw).hexdigest(), digest))
    source = json.loads(raw)
    entries = source.get("added_tokens", [])
    cases = build_cases(probes, entries, profile)
    added_ids = {entry["id"] for entry in entries}
    base_ids = set(source["model"]["vocab"].values())
    ambiguous = added_ids & base_ids
    del raw, source

    tokenizer = Tokenizer.from_file(str(path))
    require(hmac.compare_digest(hashlib.sha256(path.read_bytes()).hexdigest(), digest))
    result = []
    for text in cases:
        encoding = tokenizer.encode(text, add_special_tokens=False)
        ids = encoding.ids
        flags = [
            None if token_id in ambiguous else token_id in added_ids
            for token_id in ids
        ]
        result.append([text, ids, flags])
    return result


def run_node(payload):
    process = subprocess.run(
        ["node", "--input-type=module", "-e", NODE],
        input=json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=300,
        check=False,
    )
    require(process.returncode == 0)
    report = json.loads(process.stdout)
    count = report["count"]
    failures = report["failures"]
    require(type(count) is int and count > 0)
    require(isinstance(failures, list))
    require(all(type(i) is int and 0 <= i < count for i in failures))
    require(len(set(failures)) == len(failures))
    if "cases" in payload:
        require(count == len(payload["cases"]))
        require(type(report["tokens"]) is int and report["tokens"] >= 0)
    return report


def summarize(name, report):
    failures = report["failures"]
    fields = [
        name,
        f"cases={report['count']}",
        f"matched={report['count'] - len(failures)}",
        f"mismatches={len(failures)}",
    ]
    if "tokens" in report:
        fields.append(f"matched_tokens={report['tokens']}")
    if failures:
        fields.append("indices=" + ",".join(map(str, failures[:MAX_INDICES])))
    print(" ".join(fields), flush=True)


def main():
    try:
        sources = verified_sources()
        probes = reference_probes()
    except Exception:
        print("verification errors=1", flush=True)
        return 1

    total = 0
    mismatches = 0
    errors = 0
    for name in ("fixtures", *PROFILES):
        try:
            if name == "fixtures":
                report = run_node({"mode": "fixtures"})
            else:
                path, digest = sources[name]
                cases = oracle_cases(path, digest, probes, name)
                report = run_node({"mode": "compare", "profile": name, "cases": cases})
                del cases
            summarize(name, report)
            total += report["count"]
            mismatches += len(report["failures"])
        except Exception:
            errors += 1
            print(f"{name} errors=1", flush=True)
    print(f"total cases={total} mismatches={mismatches} errors={errors}", flush=True)
    return int(bool(mismatches or errors))


if __name__ == "__main__":
    sys.exit(main())
