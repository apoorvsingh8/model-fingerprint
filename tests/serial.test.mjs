import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { generateExtended } from '../site/extended-scripts.mjs';

const digest = value => createHash('sha256').update(value, 'utf8').digest('hex');
const markers = ['🧪alpha', 'β"\\\n終'];
const groupFor = values => ({ selected_count: values.length, selected_marker_hashes: values.map(digest) });
const model = 'synthetic-model';
const loopback = [127, 0, 0, 1].join('.');
const ipv6Any = ':'.repeat(2);
const ipv6Local = ipv6Any + '1';
const maxResponse = 1 << 20;

const harness = String.raw`
import contextlib
import http.client
import io
import ipaddress
import json
import os
import sys

def deny_network(event, args):
    if event.startswith("socket."):
        raise AssertionError("network access attempted")

sys.addaudithook(deny_network)
spec = json.load(sys.stdin)
program = compile(spec["source"], "<generated>", "exec")
loopback = str(ipaddress.ip_address(2130706433))

class Response:
    def __init__(self, index, fixture):
        self.index = index
        self.fixture = fixture
        self.status = fixture.get("status", 200)
        self.length = None

    def getheader(self, name, default=None):
        if name.lower() == "location":
            return "http://" + loopback + ":9090/redirected"
        return default

    def read(self, amount=None):
        events.append(["read", self.index, amount])
        fixture = self.fixture
        if fixture.get("fail") == "read":
            raise http.client.IncompleteRead(b"partial")
        if "bytes" in fixture:
            body = bytes(fixture["bytes"])
        elif "raw" in fixture:
            body = fixture["raw"].encode("utf-8")
        else:
            data = fixture.get("data", {"usage": {"prompt_tokens": self.index + 1}})
            if isinstance(data, dict) and "usage" in data and "choices" not in data and "error" not in data:
                output = ({"message": {"role": "assistant", "content": "x"}}
                          if "messages" in events[-3][4] else {"text": "x"})
                data = {**data, "choices": [{"finish_reason": "length", **output}]}
            body = json.dumps(data).encode("utf-8")
        if "size" in fixture:
            body = body.ljust(fixture["size"], b" ")
        chunk = body if amount is None else body[:amount]
        self.length = fixture.get("remaining", len(body) - len(chunk))
        return chunk

class Connection:
    def __init__(self, host, port=None, timeout=None, **kwargs):
        self.index = len(connections)
        connections.append(self)
        self.fixture = scenario.get("responses", {}).get(str(self.index), {})
        events.append(["open", self.index, host, port, timeout, kwargs])
        if self.fixture.get("fail") == "open":
            raise OSError("synthetic connection failure")

    def request(self, method, url, body=None, headers=None, **kwargs):
        events.append(["request", self.index, method, url,
                       json.loads(body.decode("ascii")), headers, kwargs])
        if self.fixture.get("fail") == "request":
            raise BrokenPipeError("synthetic write failure")

    def getresponse(self):
        events.append(["response", self.index])
        if self.fixture.get("fail") == "response":
            raise http.client.BadStatusLine("synthetic invalid status")
        return Response(self.index, self.fixture)

    def close(self):
        events.append(["close", self.index])

http.client.HTTPConnection = Connection
http.client.HTTPSConnection = Connection
results = []
for scenario in spec["scenarios"]:
    events = []
    connections = []
    os.environ.clear()
    os.environ.update(LOCAL_HOST=loopback, LOCAL_PORT="8080", LOCAL_MODEL=spec["model"])
    for key, value in scenario.get("env", {}).items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    if "stdinBytes" in scenario:
        raw = bytes(scenario["stdinBytes"])
    else:
        raw = scenario.get("stdin", spec["stdin"]).encode("utf-8")
    sys.stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")
    out = io.StringIO()
    err = io.StringIO()
    status = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            exec(program, {"__name__": "__main__"})
        except SystemExit as exc:
            status = 0 if exc.code is None else exc.code
    results.append({"status": status, "stdout": out.getvalue(),
                    "stderr": err.getvalue(), "events": events})
print(json.dumps(results))
`;

function run(route, values, scenarios = [{}]) {
  const source = generateExtended(groupFor(values), route);
  const child = spawnSync('python3', ['-I', '-B', '-S', '-c', harness], {
    input: JSON.stringify({ source, model, stdin: JSON.stringify(values), scenarios }),
    encoding: 'utf8',
    env: { PATH: process.env.PATH },
    timeout: 30_000,
    maxBuffer: 16 << 20,
  });
  assert.ifError(child.error);
  assert.equal(child.signal, null);
  assert.equal(child.status, 0, child.stderr);
  assert.equal(child.stderr, '');
  const results = JSON.parse(child.stdout);
  assert.equal(results.length, scenarios.length);
  return results;
}

function expectedRows(values, counts = []) {
  let index = 0;
  function next() {
    const i = index++;
    return Object.hasOwn(counts, i) ? counts[i] : i + 1;
  }
  return values.map(marker => ({
    hash: digest(marker),
    carriers: Array.from({ length: 2 }, () =>
      Array.from({ length: 2 }, () => ({
        base: next(),
        control: next(),
        probe: next(),
      }))),
  }));
}

function expectedEvents(route, values, host = loopback, port = 8080) {
  const events = [];
  let index = 0;
  for (const marker of values) {
    const [first, ...rest] = Array.from(marker);
    const control = `${first} ${rest.join('')}`;
    for (const wrap of [s => `Repeat after me: «${s}»`, s => `\n${s}\n`]) {
      for (let repeat = 0; repeat < 2; repeat++) {
        for (const content of ['', control, marker].map(wrap)) {
          const payload = { model, max_tokens: 1, stream: false };
          if (route === 'chat') payload.messages = [{ role: 'user', content }];
          else payload.prompt = content;
          events.push(
            ['open', index, host, port, 10, {}],
            ['request', index, 'POST',
              route === 'chat' ? '/v1/chat/completions' : '/v1/completions',
              payload, { 'Content-Type': 'application/json' }, {}],
            ['response', index],
            ['read', index, maxResponse + 1],
            ['close', index],
          );
          index++;
        }
      }
    }
  }
  return events;
}

function success(result, rows) {
  assert.equal(result.status, 0);
  assert.equal(result.stderr, '');
  assert.deepEqual(JSON.parse(result.stdout), rows);
}

function failure(result, events = [], label = '') {
  assert.equal(result.status, 1, label);
  assert.equal(result.stdout, '', label);
  assert.equal(result.stderr, '', label);
  assert.deepEqual(result.events, events, label);
}

test('generator rejects unknown routes and invalid hash collections', () => {
  const valid = groupFor(markers);
  for (const route of [undefined, null, '', 'CHAT', 'completion', {}, 1]) {
    assert.throws(() => generateExtended(valid, route), TypeError);
  }
  for (const group of [undefined, null, {}, { selected_marker_hashes: null },
    { selected_marker_hashes: 'a'.repeat(64) }, { selected_marker_hashes: [] },
    groupFor(Array.from({ length: 9 }, (_, i) => `synthetic-${i}`))]) {
    assert.throws(() => generateExtended(group, 'chat'), TypeError);
  }
});

test('generator rejects malformed, duplicate, sparse and inherited hashes', () => {
  const hash = 'a'.repeat(64);
  const inherited = new Array(1);
  Object.setPrototypeOf(inherited, Object.assign(Object.create(Array.prototype), { 0: hash }));
  for (const selected of [
    [null], [undefined], [42], [new String(hash)], [''], [hash.slice(1)],
    [hash + 'a'], [hash.toUpperCase()], ['g' + hash.slice(1)],
    [hash.slice(1) + '\n'], [' ' + hash.slice(1)], [hash, hash],
    [hash, digest('other'), hash], new Array(1), [hash, , digest('other')], inherited,
  ]) {
    assert.throws(() => generateExtended({ selected_count: selected.length, selected_marker_hashes: selected }, 'raw'),
      TypeError);
  }
});

for (const route of ['chat', 'raw']) {
  test(`${route} sends exactly 12 sequential requests per marker with matching samples`, () => {
    const [result] = run(route, markers);
    success(result, expectedRows(markers));
    assert.equal(result.events.filter(([event]) => event === 'request').length, 24);
    assert.deepEqual(result.events, expectedEvents(route, markers));
  });

  test(`${route} accepts eight markers including a single Unicode code point`, () => {
    const values = ['🌱', ...Array.from({ length: 7 }, (_, i) => `fixture-${i}`)];
    const [result] = run(route, values);
    success(result, expectedRows(values));
    assert.deepEqual(result.events, expectedEvents(route, values));
  });

  test(`${route} aborts redirects and nonaccepted statuses without retries`, () => {
    const values = ['synthetic'];
    const statuses = [100, 199, 300, 301, 302, 303, 307, 308, 399, 401, 404, 408,
      409, 429, 500, 502, 503, 504];
    const results = run(route, values, statuses.map(status => ({
      responses: { 2: { status, data: { error: { code: 'content_filter' } } } },
    })));
    const events = expectedEvents(route, values);
    const expected = [...events.slice(0, 13), ['close', 2]];
    results.forEach((result, i) => failure(result, expected, `status ${statuses[i]}`));
  });

  test(`${route} distinguishes output filtering from explicit input rejection`, () => {
    const values = ['synthetic'];
    const filtered = {
      data: { choices: [{ finish_reason: 'content_filter' }], usage: { prompt_tokens: 99 } },
    };
    const rejected = (status, code) => ({ status, data: { error: { code } } });
    const responses = {
      0: rejected(400, 'content_filter'),
      1: rejected(403, 'content_policy_violation'),
      2: filtered,
      3: filtered,
      4: filtered,
      5: rejected(422, 'content_filter'),
      6: rejected(200, 'content_policy_violation'),
      7: rejected(422, 'content_filter'),
      8: rejected(403, 'content_policy_violation'),
      9: { status: 201, data: { usage: { prompt_tokens: 0 } } },
      10: { status: 299, data: { usage: { prompt_tokens: 17 } } },
      11: rejected(200, 'content_filter'),
    };
    const [result] = run(route, values, [{ responses }]);
    success(result, expectedRows(values, [
      null, null, null, null, null, 'rejected',
      null, null, 'rejected', 0, 17, 'rejected',
    ]));
    assert.deepEqual(result.events, expectedEvents(route, values));
  });
}

test('missing or invalid usage yields null and safe integer boundaries are preserved', () => {
  const values = ['synthetic'];
  const usage = prompt_tokens => ({ data: { usage: { prompt_tokens } } });
  const responses = {
    0: { data: {} },
    1: { data: { usage: null } },
    2: { data: { usage: {} } },
    3: { data: { usage: [] } },
    4: usage(true),
    5: usage(false),
    6: usage('12'),
    7: usage(-1),
    8: { raw: '{"usage":{"prompt_tokens":1.0}}' },
    9: usage(Number.MAX_SAFE_INTEGER + 1),
    10: usage(0),
    11: usage(Number.MAX_SAFE_INTEGER),
  };
  const [result] = run('raw', values, [{ responses }]);
  success(result, expectedRows(values, [...Array(10).fill(null), 0, Number.MAX_SAFE_INTEGER]));
  assert.deepEqual(result.events, expectedEvents('raw', values));
});

test('invalid hosts, ports and models fail before opening a connection', () => {
  const hosts = [null, '', 'localhost', 'example.invalid', [192, 0, 2, 1].join('.'),
    [0, 0, 0, 0].join('.'), ipv6Any, ipv6Local + "%zone", `${loopback}%zone`,
    `${loopback}:8080`, ` ${loopback}`, '2130706433'];
  const ports = [null, '', '0', '00000', '-1', '+1', ' 1', '1 ', '1\n', '1.0',
    '1e3', '１２', '65536', '99999', '000001'];
  const scenarios = [
    ...hosts.map(LOCAL_HOST => ({ env: { LOCAL_HOST } })),
    ...ports.map(LOCAL_PORT => ({ env: { LOCAL_PORT } })),
    ...[null, '', ' \t\n'].map(LOCAL_MODEL => ({ env: { LOCAL_MODEL } })),
  ];
  run('chat', ['synthetic'], scenarios).forEach((result, i) =>
    failure(result, [], JSON.stringify(scenarios[i])));
});

test('loopback endpoints accept inclusive port boundaries and decimal leading zeros', () => {
  const values = ['synthetic'];
  const endpoints = [[loopback, '1'], [ipv6Local, '65535'], [loopback, '00001']];
  const results = run('raw', values, endpoints.map(([LOCAL_HOST, LOCAL_PORT]) => ({
    env: { LOCAL_HOST, LOCAL_PORT },
  })));
  results.forEach((result, i) => {
    const [host, port] = endpoints[i];
    success(result, expectedRows(values));
    assert.deepEqual(result.events, expectedEvents('raw', values, host, Number(port)));
  });
});

test('malformed, reordered and mismatched marker input fails before any requests', () => {
  const scenarios = [
    { stdin: '' }, { stdin: '[' }, { stdin: '{}' }, { stdin: 'null' },
    { stdinBytes: [0xff] }, { stdin: '["\\ud800","x"]' },
    ...[[], [markers[0]], [...markers, 'extra'], [...markers].reverse(),
      [markers[0], 'wrong'], [markers[0], ''], [markers[0], null],
      [markers[0], 123], [markers[0], {}]].map(input => ({ stdin: JSON.stringify(input) })),
  ];
  run('chat', markers, scenarios).forEach((result, i) => failure(result, [], `input ${i}`));
  const [emptyMarker] = run('raw', ['']);
  failure(emptyMarker);
});

test('marker input limit counts UTF-8 bytes and includes exactly 65536 bytes', () => {
  const values = ['🧪'];
  const input = JSON.stringify(values);
  const padded = input + ' '.repeat(65536 - Buffer.byteLength(input));
  const [atLimit, overLimit] = run('raw', values, [{ stdin: padded }, { stdin: padded + ' ' }]);
  success(atLimit, expectedRows(values));
  assert.deepEqual(atLimit.events, expectedEvents('raw', values));
  failure(overLimit);
});

test('response limit accepts exactly one MiB and rejects excess bytes or unread data', () => {
  const values = ['synthetic'];
  const fixtures = [
    { size: maxResponse, remaining: 0 },
    { size: maxResponse, remaining: null },
    { size: maxResponse + 1, remaining: null },
    { size: maxResponse + 2 },
    { remaining: 1 },
  ];
  const results = run('chat', values, fixtures.map(fixture => ({ responses: { 1: fixture } })));
  const events = expectedEvents('chat', values);
  for (const result of results.slice(0, 2)) {
    success(result, expectedRows(values));
    assert.deepEqual(result.events, events);
  }
  for (const result of results.slice(2)) failure(result, events.slice(0, 10));
});

test('invalid response bodies and unrecognized errors abort without partial output', () => {
  const fixtures = [
    { raw: '' }, { raw: '{' }, { bytes: [0xff] }, { data: null }, { data: [] },
    { data: 'invalid' }, { raw: '['.repeat(2000) + ']'.repeat(2000) },
    { status: 400, data: {} }, { status: 403, data: { error: 'content_filter' } },
    { status: 422, data: { error: { code: 'invalid_request' } } },
    { data: { error: null, usage: { prompt_tokens: 1 } } },
    { data: { error: { code: 'unknown' } } },
  ];
  const results = run('raw', markers, fixtures.map(fixture => ({ responses: { 14: fixture } })));
  const expected = expectedEvents('raw', markers).slice(0, 75);
  results.forEach((result, i) => failure(result, expected, `response ${i}`));
});

test('transport failures stop immediately and close every constructed connection', () => {
  const values = ['synthetic'];
  const stages = ['open', 'request', 'response', 'read'];
  const results = run('chat', values, stages.map(fail => ({ responses: { 4: { fail } } })));
  const events = expectedEvents('chat', values);
  results.forEach((result, i) => {
    const expected = events.slice(0, 21 + i);
    if (i > 0) expected.push(['close', 4]);
    failure(result, expected, stages[i]);
  });
});

for (const route of ['chat', 'raw']) {
  const values = ['🧪alpha', 'β"\\\n終'];
  const choice = route === 'chat'
    ? { message: { role: 'assistant', content: 'ok' }, finish_reason: 'stop' }
    : { text: 'ok', finish_reason: 'stop' };
  const encodedChoice = JSON.stringify(choice);

  for (const [name, raw] of [
    ['duplicate top-level keys', `{"choices":[],"choices":[${encodedChoice}]}`],
    ['duplicate nested keys', `{"choices":[{"finish_reason":"length",${encodedChoice.slice(1)}]}`],
    ['duplicate count', `{"choices":[${encodedChoice}],"usage":{"prompt_tokens":999,"prompt_tokens":12}}`],
    ['NaN', `{"choices":[${encodedChoice}],"extra":NaN}`],
    ['error alongside a valid choice', JSON.stringify({
      error: { message: 'failed' },
      choices: [choice],
    })],
  ]) {
    test(`${route} rejects ${name} without partial stdout`, () => {
      const [result] = run(route, values, [{ responses: { 2: { raw } } }]);
      failure(result, expectedEvents(route, values).slice(0, 15));
    });
  }

  const { finish_reason, ...unfinished } = choice;
  const invalidShapes = route === 'chat'
    ? [
        ['raw text instead of a message', { text: 'ok' }],
        ['missing assistant role', { message: { content: 'ok' } }],
        ['non-assistant role', { message: { role: 'user', content: 'ok' } }],
        ['missing message content', { message: { role: 'assistant' } }],
        ['null message content', { message: { role: 'assistant', content: null } }],
        ['array message content', { message: { role: 'assistant', content: [] } }],
      ]
    : [
        ['chat message instead of text', { message: { role: 'assistant', content: 'ok' } }],
        ['missing text', {}],
        ['null text', { text: null }],
        ['numeric text', { text: 0 }],
      ];

  for (const [name, body] of [
    ['absent choices', {}],
    ['zero choices', { choices: [] }],
    ['multiple choices', { choices: [choice, choice] }],
    ['missing finish_reason', { choices: [unfinished] }],
    ['unsupported finish reason', { choices: [{ ...choice, finish_reason: 'unknown' }] }],
    ['filtered output', { choices: [{ ...choice, finish_reason: 'content_filter' }] }],
    ...invalidShapes.map(([name, shape]) => [name, { choices: [{ ...shape, finish_reason }] }]),
  ]) {
    test(`${route} records a null probe count for ${name}`, () => {
      const [result] = run(route, values, [
        { responses: { 2: { raw: JSON.stringify({...body, usage: {prompt_tokens: 12}}) } } },
      ]);
      const rows = expectedRows(values);
      rows[0].carriers[0][0].probe = null;
      success(result, rows);
    });
  }
}

test('generateExtended rejects missing selected_count', () => {
  const values = ['alpha', 'beta'];
  const group = groupFor(values);
  delete group.selected_count;
  assert.throws(() => generateExtended(group, 'chat'), TypeError);
});

test('generateExtended rejects selected_count inconsistent with marker hashes', () => {
  const values = ['alpha', 'beta'];
  for (const selected_count of [values.length - 1, values.length + 1]) {
    const group = { ...groupFor(values), selected_count };
    assert.throws(() => generateExtended(group, 'chat'), TypeError);
  }
});
