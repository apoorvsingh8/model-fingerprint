import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { generateAdaptive } from '../site/adaptive-script.mjs';
import { plan } from '../site/adaptive.mjs';

const slots = Array.from({ length: 12 }, (_, i) => i);
const index = 1;
const base = 101;
const secret = 'offline-secret-DO-NOT-PRINT';
const marker = 'private-response-DO-NOT-PRINT';
const host = 'offline.invalid';
const url = `https://${host}/v1`;
const model = 'offline-model';

function fixture(rows) {
  const selected = [14, 2, 11, 5, 16, 0, 9, 4, 13, 7, 1, 10];
  return {
    version: 'test7',
    prefix: 'frame "\n雪\\',
    suffix: '\nend 🧪',
    probes: Array.from({ length: 18 }, (_, i) =>
      `literal-${i} '${i}' "\\\n${i === 4 ? 'λ😀' : 'é'}`),
    sets: [slots.slice(), selected],
    groups: rows.map((row, g) => {
      const values = Array.from({ length: 18 }, (_, i) => 87650000 + g * 100 + i);
      selected.forEach((p, s) => { values[p] = row[s]; });
      return { name: `synthetic-${g}`, values };
    }),
  };
}

const rows = Array.from({ length: 4 }, (_, g) =>
  slots.map(s => {
    if (s === 7) return g - 2;
    if (s === 3) return g >> 1;
    if (s === 0) return -3;
    return ((g >> (s % 2)) & 1) + s;
  }));

const ref = fixture(rows);

function selectedRows(r) {
  return r.groups.map(g => r.sets[index].map(p => g.values[p]));
}

function oracle(r, observations) {
  const matrix = selectedRows(r);
  const unused = slots.filter(s => !observations.has(s));
  const ranked = matrix.map((row, group) => {
    let exact = 0;
    let error = 0;
    for (const [slot, delta] of observations) {
      exact += Number(row[slot] === delta);
      error += Math.abs(row[slot] - delta);
    }
    return { group, exact, error, upper: exact + unused.length };
  }).sort((a, b) => b.exact - a.exact || a.error - b.error || a.group - b.group);
  const leader = ranked[0];
  if (leader.upper < 9) return { done: true, group: null };
  if (!unused.length || (leader.exact >= 9 &&
      ranked.slice(1).every(other => other.upper < leader.exact))) {
    return { done: true, group: leader.group };
  }
  const viable = ranked.filter(g => g.upper >= Math.max(9, leader.exact));
  let next;
  let minimum;
  for (const slot of unused) {
    const frequencies = new Map();
    for (const { group } of viable) {
      const d = matrix[group][slot];
      frequencies.set(d, (frequencies.get(d) ?? 0) + 1);
    }
    let product = 1n;
    for (const n of frequencies.values()) product *= BigInt(n) ** BigInt(n);
    if (minimum === undefined || product < minimum) {
      minimum = product;
      next = slot;
    }
  }
  return { done: false, next };
}

function trace(r, deltas) {
  const seen = new Map();
  const steps = [];
  for (;;) {
    const decision = oracle(r, seen);
    steps.push({ seen: new Map(seen), decision });
    if (decision.done) return { seen, steps, group: decision.group };
    assert.ok(seen.size < 12);
    assert.ok(!seen.has(decision.next));
    seen.set(decision.next, deltas[decision.next]);
  }
}

const harness = String.raw`
import contextlib
import getpass
import http.client
import io
import json
import os
import socket
import sys
import time
import urllib.request
from email.message import Message
from unittest.mock import patch

cfg = json.loads(sys.stdin.read())
calls = []
events = []
violations = []
passwords = []
responses = iter(cfg["responses"])
pending = None

def forbidden(*args, **kwargs):
    violations.append("network")
    raise AssertionError("network disabled")

def password(*args, **kwargs):
    passwords.append(True)
    return cfg["secret"]

def sleep(seconds):
    events.append(["sleep", seconds])

class Response(io.BytesIO):
    def __init__(self, spec):
        raw = bytes.fromhex(spec["hex"]) if "hex" in spec else spec["raw"].encode("utf-8")
        super().__init__(raw)
        self.status = self.code = spec.get("status", 200)
        self.reason = cfg["marker"]
        self.length = spec.get("length", len(raw))
        self.headers = self.msg = Message()
        self.headers["Content-Type"] = "application/json"
        self.headers["Content-Length"] = str(spec.get("length", len(raw)))
        if 300 <= self.status < 400:
            self.headers["Location"] = "https://redirect.invalid/v1/chat/completions"
        self.url = cfg["url"]
    def getheader(self, name, default=None):
        return self.headers.get(name, default)
    def getheaders(self):
        return list(self.headers.items())
    def getcode(self):
        return self.status
    def info(self):
        return self.headers
    def geturl(self):
        return self.url

def request(self, method, url, body=None, headers=None, **kwargs):
    global pending
    events.append(["request"])
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    if isinstance(body, (bytes, bytearray, memoryview)):
        body = bytes(body).decode("utf-8")
    try:
        payload = json.loads(body)
    except Exception:
        payload = None
    calls.append({
        "method": method, "path": url, "host": self.host,
        "port": self.port, "https": isinstance(self, http.client.HTTPSConnection),
        "auth": headers.get("authorization") == "Bearer " + cfg["secret"],
        "json": headers.get("content-type", "").split(";")[0].strip().lower() == "application/json",
        "timeout": isinstance(self.timeout, (float, int)) and 0 < self.timeout < float("inf"),
        "payload": payload
    })
    pending = next(responses, None)
    if pending is None:
        violations.append("extra request")
        raise AssertionError("unexpected request")
    if pending.get("request_error"):
        raise OSError(cfg["secret"] + cfg["marker"] + cfg["url"])

def getresponse(self, *args, **kwargs):
    global pending
    spec, pending = pending, None
    if spec is None:
        violations.append("missing request")
        raise AssertionError("missing request")
    if spec.get("response_error"):
        raise OSError(cfg["secret"] + cfg["marker"] + cfg["url"])
    return Response(spec)

out, err = io.StringIO(), io.StringIO()
exit_code = 0
uncaught = False
os.environ.clear()
os.environ.update(cfg["env"])
with contextlib.ExitStack() as stack:
    for target, replacement in [
        ("socket.create_connection", forbidden),
        ("socket.getaddrinfo", forbidden),
        ("socket.socket.connect", forbidden),
        ("socket.socket.connect_ex", forbidden),
        ("http.client.HTTPConnection.connect", forbidden),
        ("http.client.HTTPSConnection.connect", forbidden),
        ("http.client.HTTPConnection.request", request),
        ("http.client.HTTPConnection.getresponse", getresponse),
        ("http.client.HTTPSConnection.request", request),
        ("http.client.HTTPSConnection.getresponse", getresponse),
        ("time.sleep", sleep),
        ("getpass.getpass", password),
    ]:
        stack.enter_context(patch(target, replacement))
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            exec(compile(cfg["source"], "<adaptive>", "exec"), {"__name__": "__main__"})
        except SystemExit as exc:
            if isinstance(exc.code, int):
                exit_code = exc.code
            elif exc.code is not None:
                exit_code = 1
                print(exc.code, file=sys.stderr)
        except BaseException:
            uncaught = True
            exit_code = 1

print(json.dumps({
    "stdout": out.getvalue(), "stderr": err.getvalue(), "code": exit_code,
    "uncaught": uncaught, "calls": calls, "events": events,
    "violations": violations, "passwords": len(passwords)
}))
`;

function response(count) {
  return { raw: JSON.stringify({ usage: { prompt_tokens: count } }) };
}

function run(r, responses, overrides = {}) {
  const env = { BASE_URL: url, MODEL: model, API_KEY: secret, ...overrides };
  const source = generateAdaptive(r, index);
  assert.equal(typeof source, 'string');
  const child = spawnSync('python3', ['-I', '-S', '-c', harness], {
    input: JSON.stringify({
      source, responses, env, secret, marker, url: env.BASE_URL ?? url,
    }),
    encoding: 'utf8',
    timeout: 15000,
    maxBuffer: 4 * 1024 * 1024,
    env: { PATH: process.env.PATH },
  });
  assert.ifError(child.error);
  assert.equal(child.status, 0, 'offline Python harness failed');
  assert.equal(child.stderr, '');
  const result = JSON.parse(child.stdout);
  assert.deepEqual(result.violations, []);
  assert.equal(result.uncaught, false, 'generated script raised an uncaught exception');
  for (const sensitive of [secret, marker, host, env.BASE_URL, 'Traceback', 'prompt_tokens']) {
    if (sensitive) {
      assert.ok(!result.stdout.includes(sensitive) && !result.stderr.includes(sensitive),
        'generated script disclosed sensitive data or exception detail');
    }
  }
  const expectedEvents = result.calls.flatMap((_, i) =>
    i ? [['sleep', 3.5], ['request']] : [['request']]);
  assert.deepEqual(result.events, expectedEvents);
  return result;
}

function verifySuccess(r, deltas, options = {}) {
  const expected = trace(r, deltas);
  const baseline = options.base ?? base;
  const counts = [baseline, ...Array.from(expected.seen.values(), d => baseline + d)];
  const responses = counts.map(response);
  if (options.first) responses[0] = options.first;
  const result = run(r, responses, options.env);
  assert.equal(result.code, 0);
  assert.equal(result.calls.length, counts.length);
  assert.ok(result.calls.length <= 13);
  const order = [...expected.seen.keys()];
  const literals = ['', ...order.map(s => r.probes[r.sets[index][s]])];
  result.calls.forEach((call, i) => {
    assert.equal(call.method, 'POST');
    assert.equal(call.path, '/v1/chat/completions');
    assert.equal(call.host, options.host ?? host);
    assert.equal(call.https, options.https ?? true);
    assert.equal(call.port, options.port ?? 443);
    assert.equal(call.auth, true);
    assert.equal(call.json, true);
    assert.equal(call.timeout, true);
    assert.deepEqual(call.payload, {
      model,
      messages: [{ role: 'user', content: r.prefix + literals[i] + r.suffix }],
      max_tokens: 1,
      temperature: 0,
      stream: false,
    });
  });
  const fields = order.map((s, i) => `p${String(s + 1).padStart(2, '0')}=${counts[i + 1]}`);
  assert.equal(result.stdout,
    `IDENTIFY v2 set=${r.version}-${index} base=${baseline} ${fields.join(' ')}\n`);
  return { ...expected, result };
}

function verifyFailure(responses, expectedCalls, env = {}) {
  const result = run(ref, responses, env);
  assert.equal(result.stdout, '');
  assert.notEqual(result.code, 0);
  assert.equal(result.calls.length, expectedCalls);
  return result;
}

test('generation embeds only the selected probe literals and group deltas', () => {
  const source = generateAdaptive(ref, index);
  const changed = structuredClone(ref);
  const selected = new Set(ref.sets[index]);
  for (let p = 0; p < ref.probes.length; p++) {
    if (selected.has(p)) continue;
    changed.probes[p] = `unused-replacement-${p}`;
    for (const group of changed.groups) group.values[p] += 100000;
    assert.ok(!source.includes(`literal-${p} `));
    for (const group of ref.groups) assert.ok(!source.includes(String(group.values[p])));
  }
  assert.equal(generateAdaptive(changed, index), source);
});

test('Python follows the independent entropy and stopping oracle for every group', () => {
  for (const [g, row] of rows.entries()) {
    const outcome = verifySuccess(ref, row);
    assert.equal(outcome.group, g);
    assert.equal([...outcome.seen.keys()][0], 7);
    assert.ok(outcome.seen.size >= 9);
    assert.ok(outcome.seen.size < 12);
    assert.equal(outcome.result.passwords, 0);
  }
});

test('four impossible deltas force abstention and exactly five calls including baseline', () => {
  const outcome = verifySuccess(ref, slots.map(() => 50));
  assert.equal(outcome.group, null);
  assert.equal(outcome.seen.size, 4);
});

test('identical predictions require all twelve slots and preserve original group order', () => {
  const row = slots.map(s => s - 4);
  const r = fixture([row, row.slice(), row.slice()]);
  const outcome = verifySuccess(r, row);
  assert.deepEqual([...outcome.seen.keys()], slots);
  assert.equal(outcome.group, 0);
  assert.equal(outcome.result.calls.length, 13);
});

test('nine exact matches remain viable through the last measurement', () => {
  const row = slots.map(() => 0);
  const observed = row.map((v, s) => s < 3 ? 1 : v);
  const outcome = verifySuccess(fixture([row, row.slice()]), observed);
  assert.equal(outcome.seen.size, 12);
  assert.equal(outcome.group, 0);
});

test('a rival able to tie the leader prevents premature stopping', () => {
  const a = slots.map(() => 0);
  const b = a.slice();
  b[0] = 1;
  const outcome = verifySuccess(fixture([a, b]), a);
  assert.equal(outcome.seen.size, 12);
  assert.equal(outcome.group, 0);
});

test('exhaustive ties use absolute error before group order', () => {
  const a = slots.map(() => 0);
  const b = a.slice();
  a[0] = 8;
  b[0] = 2;
  const outcome = verifySuccess(fixture([a, b]), slots.map(() => 0));
  assert.equal(outcome.seen.size, 12);
  assert.equal(outcome.group, 1);
});

test('large frequency products and equal entropy choose the lowest unused slot', () => {
  const matrix = Array.from({ length: 400 }, (_, g) =>
    slots.map(s => s === 10 ? g % 4 : s === 6 ? 3 - (g % 4) : g % 2));
  const outcome = verifySuccess(fixture(matrix), matrix[0]);
  assert.equal([...outcome.seen.keys()][0], 6);
  assert.equal(outcome.seen.size, 12);
});

test('JavaScript planner agrees with independent decisions and Python measurement order', () => {
  const zero = slots.map(() => 0);
  const near = zero.slice();
  near[0] = 1;
  const cases = [
    ...rows.map(row => [ref, row]),
    [ref, slots.map(() => 50)],
    [fixture([zero, near]), zero],
    [fixture([zero, zero.slice()]), zero],
    [fixture([zero, zero.slice()]), zero.map((x, i) => i < 3 ? 2 : x)],
  ];
  for (const [r, deltas] of cases) {
    const expected = trace(r, deltas);
    for (const { seen, decision } of expected.steps) {
      const observed = Array.from(seen, ([slot,d]) => ({slot, count:base+d}));
      const actual = plan(r, index, base, observed);
      assert.ok(actual && typeof actual === 'object');
      const next = actual.next ?? actual.slot ?? actual.nextSlot;
      if (!decision.done) {
        assert.equal(next, decision.next);
        assert.equal(actual.status, 'next');
      } else {
        assert.ok(next == null || next === -1);
        assert.notEqual(actual.status, 'next');
      }
    }
  }
});

test('hidden getpass supplies an absent API key', () => {
  const { result } = verifySuccess(ref, rows[0], { env: { API_KEY: undefined } });
  assert.equal(result.passwords, 1);
});

test('literal loopback HTTP is accepted without DNS or network access', () => {
  const loopback = [127, 0, 0, 1].join('.');
  const ipv6 = ['', '', '1'].join(':');
  for (const [hostname, authority] of [[loopback, loopback], [ipv6, `[${ipv6}]`]]) {
    verifySuccess(ref, rows[0], {
      env: { BASE_URL: `http://${authority}:8080/v1` },
      host: hostname, port: 8080, https: false,
    });
  }
});

test('unsafe or malformed endpoints fail before any request', () => {
  const remote = [192, 0, 2, 3].join('.');
  const loopback = [127, 0, 0, 1].join('.');
  for (const endpoint of [
    undefined, '', `http://${host}/v1`, 'http://localhost/v1',
    `http://${remote}/v1`, `http://${loopback}.invalid/v1`,
    `https://user:${secret}@${host}/v1`, `https://user@${host}/v1`,
    `https://${host}/v1?key=${secret}`, `https://${host}/v1#${marker}`,
    `https://${host}/v1?`, `https://${host}/v1#`,
    `https://${host}/v2`, `https://${host}/v1/other`,
    `ftp://${host}/v1`, `https://${host}:bad/v1`, 'https:///v1',
  ]) {
    verifyFailure([], 0, { BASE_URL: endpoint });
  }
});

test('missing or empty model fails before any request', () => {
  for (const value of [undefined, '']) verifyFailure([], 0, { MODEL: value });
});

test('both inclusive count endpoints are valid', () => {
  const zero = slots.map(() => 0);
  const r = fixture([zero, zero.slice()]);
  for (const count of [0, 1_000_000_000]) verifySuccess(r, zero, { base: count });
});

test('invalid prompt token values never produce partial output', () => {
  for (const value of [
    'true', 'false', 'null', '"1"', '-1', '1000000001', '1.0', '1e2',
    '[]', '{}', 'NaN', 'Infinity', '-Infinity',
  ]) {
    verifyFailure([response(base), {
      raw: `{"usage":{"prompt_tokens":${value}},"private":"${marker}"}`,
    }], 2);
  }
});

test('malformed JSON, duplicate fields, API errors and invalid UTF-8 are rejected', () => {
  const usage = '"usage":{"prompt_tokens":12}';
  for (const spec of [
    { raw: '' },
    { raw: `{"${marker}":` },
    { raw: 'null' },
    { raw: '[]' },
    { raw: '{}' },
    { raw: '{"usage":null}' },
    { raw: '{"usage":{}}' },
    { raw: `{${usage},${usage}}` },
    { raw: '{"usage":{"prompt_tokens":12,"prompt_tokens":12}}' },
    { raw: '{"usage":{"prompt_tokens":12,"prompt_\\u0074okens":13}}' },
    { raw: `{${usage},"extra":{"x":1,"x":2}}` },
    { raw: `{${usage},"error":{"message":"${marker}"}}` },
    { raw: `{${usage}} trailing` },
    { hex: Buffer.concat([
      Buffer.from(`{${usage},"extra":"`), Buffer.from([0xff]), Buffer.from('"}'),
    ]).toString('hex') },
  ]) verifyFailure([spec], 1);
});

test('response size limit is inclusive and enforced on actual bytes', () => {
  const limit = 1024 * 1024;
  const raw = response(base).raw;
  const exact = raw.padEnd(limit, ' ');
  verifySuccess(ref, rows[0], { first: { raw: exact } });
  verifyFailure([{ raw: exact + ' ' }], 1);
  verifyFailure([{ raw: exact + ' ', length: 10 }], 1);
  const multibyte = JSON.stringify({
    usage: { prompt_tokens: base }, extra: '雪'.repeat(Math.ceil(limit / 3)),
  });
  assert.ok(multibyte.length < limit);
  assert.ok(Buffer.byteLength(multibyte) > limit);
  verifyFailure([{ raw: multibyte }], 1);
});

test('redirects, HTTP failures and transport exceptions never retry or disclose details', () => {
  for (const spec of [
    ...[301, 302, 303, 307, 308, 400, 401, 429, 500, 503].map(status => ({
      status, raw: JSON.stringify({ usage: { prompt_tokens: 1 }, private: marker }),
    })),
    { request_error: true },
    { response_error: true },
  ]) verifyFailure([response(base), response(base - 2), spec], 3);
});

test('failure on the thirteenth call suppresses the entire identification line', () => {
  const row = slots.map(() => 0);
  const r = fixture([row, row.slice()]);
  const result = run(r, [
    ...Array.from({ length: 12 }, () => response(base)),
    { raw: `{"error":{"message":"${marker}"}}` },
  ]);
  assert.equal(result.calls.length, 13);
  assert.equal(result.stdout, '');
  assert.notEqual(result.code, 0);
});
