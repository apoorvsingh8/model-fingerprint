import test from 'node:test';
import assert from 'node:assert/strict';
import { parseTemplateLine } from '../site/template-panel.mjs';

const prefix = 'TEMPLATE v1 ';
const example = 'TEMPLATE v1 [{"user":9,"system":12,"multi":24,"prefill":null,"tools":null,"repeat":9},{"user":9,"system":13,"multi":25,"prefill":null,"tools":null,"repeat":9}]';
const keys = ['user', 'system', 'multi', 'prefill', 'tools', 'repeat'];

function variants() {
  return [
    { user: 9, system: 12, multi: 24, prefill: null, tools: null, repeat: 9 },
    { user: 9, system: 13, multi: 25, prefill: null, tools: null, repeat: 9 },
  ];
}

function line(value) {
  return prefix + JSON.stringify(value);
}

function rejects(input) {
  assert.throws(() => parseTemplateLine(input), TypeError);
}

test('parses the canonical script output and trims surrounding whitespace', () => {
  assert.deepEqual(parseTemplateLine(example), variants());
  for (const whitespace of [' ', '\t', '\n', '\r\n', '\u00a0', ' \t\r\n ']) {
    assert.deepEqual(parseTemplateLine(whitespace + example + whitespace), variants());
  }
});

test('returns independent observations on successive calls', () => {
  const first = parseTemplateLine(example);
  const second = parseTemplateLine(example);
  assert.deepEqual(first, second);
  assert.notStrictEqual(first, second);
  for (let i = 0; i < 2; i++) {
    assert.notStrictEqual(first[i], second[i]);
  }
});

test('accepts both inclusive integer boundaries in every field', () => {
  for (const value of [0, 1_000_000_000]) {
    const observed = variants();
    for (const variant of observed) {
      for (const key of keys) variant[key] = value;
    }
    assert.deepEqual(parseTemplateLine(line(observed)), observed);
  }
});

test('accepts unstable controls and differing counts across variants', () => {
  const observed = variants();
  observed[0].repeat = 0;
  observed[1].user = 1_000_000_000;
  observed[1].repeat = 17;
  assert.deepEqual(parseTemplateLine(line(observed)), observed);
});

test('prefill and tools can each be independently skipped in both variants', () => {
  for (const prefill of [false, true]) {
    for (const tools of [false, true]) {
      const observed = variants();
      if (prefill) {
        observed[0].prefill = 0;
        observed[1].prefill = 31;
      }
      if (tools) {
        observed[0].tools = 42;
        observed[1].tools = 0;
      }
      assert.deepEqual(parseTemplateLine(line(observed)), observed);
    }
  }
});

test('rejects optional signals skipped in only one variant', () => {
  for (const key of ['prefill', 'tools']) {
    for (const index of [0, 1]) {
      const observed = variants();
      observed[index][key] = 0;
      rejects(line(observed));
    }
  }
  const observed = variants();
  observed[0].prefill = 4;
  observed[1].tools = 4;
  rejects(line(observed));
});

test('rejects null in every required field of either variant', () => {
  for (const key of ['user', 'system', 'multi', 'repeat']) {
    for (const index of [0, 1]) {
      const observed = variants();
      observed[index][key] = null;
      rejects(line(observed));
    }
  }
});

test('rejects non-string inputs without coercion', () => {
  for (const input of [
    undefined, null, false, true, 0, 1n, Symbol('input'), {}, [],
    variants(), [example], new String(example),
    { toString: () => example },
    { [Symbol.toPrimitive]: () => example },
    Object.create(null),
  ]) {
    rejects(input);
  }
});

test('requires the exact prefix and a single complete payload', () => {
  const payload = example.slice(prefix.length);
  for (const input of [
    '', ' \t\r\n', prefix, payload,
    'template v1 ' + payload,
    'TEMPLATE V1 ' + payload,
    'TEMPLATE v0 ' + payload,
    'TEMPLATE v2 ' + payload,
    'TEMPLATE v01 ' + payload,
    'TEMPLATE  v1 ' + payload,
    'TEMPLATE\tv1 ' + payload,
    'TEMPLATE v1' + payload,
    'TEMPLATE v1  ' + payload,
    'TEMPLATE v1\t' + payload,
    'before ' + example,
    example + ' after',
    example + payload,
    example + '\n' + example,
    example.slice(0, -1),
    example + ']',
    prefix + 'undefined',
    prefix + '[,]',
    prefix + payload.slice(0, -1) + ',]',
  ]) {
    rejects(input);
  }
});

test('rejects embedded line breaks and noncompact JSON whitespace', () => {
  for (const separator of ['\n', '\r', '\r\n', '\u2028', '\u2029']) {
    rejects(example.replace(' v1', separator + 'v1'));
    rejects(example.replace('v1 ', 'v1 ' + separator));
    rejects(example.replace('},{', '},' + separator + '{'));
  }
  for (const input of [
    example.replace('[{', '[ {'),
    example.replace('}]', '} ]'),
    example.replace('":9', '": 9'),
    example.replace('":9', '" :9'),
    example.replace(',"system"', ',\t"system"'),
    example.replace('},{', '}, {'),
    prefix + JSON.stringify(variants(), null, 2),
  ]) {
    rejects(input);
  }
});

test('requires an array of exactly two object variants', () => {
  const [a, b] = variants();
  for (const value of [
    null, false, true, 0, 'text', {}, a,
    { 0: a, 1: b, length: 2 },
    [], [a], [a, b, a], [[a, b]],
  ]) {
    rejects(line(value));
  }
  for (const invalid of [null, false, true, 0, 'text', [], [a], Object.values(a), {}]) {
    rejects(line([invalid, b]));
    rejects(line([a, invalid]));
  }
});

test('requires all six keys including skipped optional keys', () => {
  for (const key of keys) {
    for (const index of [0, 1]) {
      const observed = variants();
      delete observed[index][key];
      rejects(line(observed));
    }
  }
});

test('rejects extra, renamed, and reordered keys in either variant', () => {
  for (const index of [0, 1]) {
    for (const extra of ['extra', '__proto__', 'constructor', 'toString']) {
      const observed = variants();
      observed[index] = { ...observed[index], [extra]: 0 };
      rejects(line(observed));
    }
    for (let i = 0; i < keys.length; i++) {
      const observed = variants();
      const entries = Object.entries(observed[index]);
      entries[i][0] = keys[i].toUpperCase();
      observed[index] = Object.fromEntries(entries);
      rejects(line(observed));
    }
    for (let i = 1; i < keys.length; i++) {
      const observed = variants();
      const entries = Object.entries(observed[index]);
      [entries[i - 1], entries[i]] = [entries[i], entries[i - 1]];
      observed[index] = Object.fromEntries(entries);
      rejects(line(observed));
    }
  }
});

test('rejects duplicate keys even when JSON parsing would preserve the expected value', () => {
  for (const index of [0, 1]) {
    for (const key of keys) {
      const observed = variants();
      const objects = observed.map(value => JSON.stringify(value));
      const field = JSON.stringify(key) + ':' + JSON.stringify(observed[index][key]);
      for (const duplicate of [field, JSON.stringify(key) + ':999']) {
        const parts = [...objects];
        parts[index] = parts[index].replace(field, duplicate + ',' + field);
        rejects(prefix + '[' + parts.join(',') + ']');
      }
    }
  }
});

test('rejects escaped spellings of canonical keys', () => {
  rejects(example.replace('"user"', '"\\u0075ser"'));
  rejects(example.replace('"tools"', '"tool\\u0073"'));
  rejects(example.replace('"repeat":9}]', '"\\u0072epeat":9}]'));
});

test('rejects out-of-range, fractional, and nonnumeric values in every field', () => {
  for (const key of keys) {
    for (const index of [0, 1]) {
      for (const value of [
        -1, 1_000_000_001, Number.MAX_SAFE_INTEGER, 0.5, 9.25,
        '9', '0', '', true, false, [], [9], {}, { value: 9 },
      ]) {
        const observed = variants();
        observed[0].prefill = observed[1].prefill = 1;
        observed[0].tools = observed[1].tools = 1;
        observed[index][key] = value;
        rejects(line(observed));
      }
    }
  }
});

test('rejects noncanonical numeric tokens even when they decode to valid integers', () => {
  for (const token of [
    '-0', '-0.0', '00', '09', '+9', '9.', '.9', '9.0', '9.00',
    '9e0', '9E+0', '90e-1', '1e9', '1e-999', '1e999',
    '9.0000000000000001', '0x09', 'NaN', 'Infinity', '-Infinity',
  ]) {
    rejects(example.replace('"user":9', '"user":' + token));
    rejects(example.replace('"repeat":9}]', '"repeat":' + token + '}]'));
  }
});

test('all failures use a static TypeError without echoing input or parser diagnostics', () => {
  const secret = 'synthetic input that must never appear in an error';
  const observed = variants();
  observed[1].system = secret;
  const invalid = [
    '', undefined, null, 123, secret,
    prefix + secret,
    prefix + '["' + secret + '",',
    prefix + JSON.stringify(secret),
    line(observed),
    example + secret,
    example.replace('"user"', JSON.stringify(secret)),
    example.replace('"user":9', '"user":-0'),
    line([]),
    line([null, null]),
    { toString() { throw new Error(secret); } },
  ];
  let message;
  for (const input of invalid) {
    assert.throws(() => parseTemplateLine(input), error => {
      assert.equal(error.constructor, TypeError);
      assert.equal(typeof error.message, 'string');
      assert.equal(error.message.includes(secret), false);
      if (message === undefined) message = error.message;
      assert.equal(error.message, message);
      assert.equal(String(error).includes(secret), false);
      assert.equal(Object.hasOwn(error, 'cause'), false);
      return true;
    });
  }
});

test('fresh import and parsing do not access DOM, network, or storage', async () => {
  const accesses = [];
  const originals = new Map();
  const names = [
    'document', 'window', 'fetch', 'localStorage', 'sessionStorage',
    'indexedDB', 'XMLHttpRequest', 'addEventListener',
  ];
  try {
    for (const name of names) {
      const descriptor = Object.getOwnPropertyDescriptor(globalThis, name);
      if (descriptor && !descriptor.configurable) continue;
      originals.set(name, descriptor);
      Object.defineProperty(globalThis, name, {
        configurable: true,
        get() {
          accesses.push(name);
          throw new Error(`Unexpected global access to ${name}`);
        },
        set() {
          accesses.push(name);
          throw new Error(`Unexpected global assignment to ${name}`);
        },
      });
    }
    const panel = await import('../site/template-panel.mjs?test=import-purity');
    assert.equal(typeof panel.mountTemplates, 'function');
    assert.equal(typeof panel.parseTemplateLine, 'function');
    assert.deepEqual(accesses, []);
    assert.deepEqual(panel.parseTemplateLine(example), variants());
    assert.throws(() => panel.parseTemplateLine('invalid'), TypeError);
    await Promise.resolve();
    assert.deepEqual(accesses, []);
  } finally {
    for (const [name, descriptor] of originals) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else Reflect.deleteProperty(globalThis, name);
    }
  }
});
