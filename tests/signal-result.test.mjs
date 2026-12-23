import test from 'node:test';
import assert from 'node:assert/strict';
import {parseSignalResult} from '../site/signal-result.mjs';

const schema = 'identify.signal-comparison.v1';
const errorMessage = 'Invalid signal comparison';
const secret = 'hidden-text';

function full(overrides = {}) {
  return {
    schema,
    used: 48,
    probability: [0.25, 0.75],
    behavior: [0, 1],
    combined: [0.125, 0.875],
    nearest: 'A',
    votes: 6,
    ...overrides,
  };
}

function empty(overrides = {}) {
  return {
    schema,
    used: 0,
    probability: null,
    behavior: null,
    combined: null,
    nearest: null,
    votes: 0,
    ...overrides,
  };
}

function accept(value) {
  assert.deepStrictEqual(parseSignalResult(JSON.stringify(value)), value);
}

function rejectText(text) {
  assert.throws(
    () => parseSignalResult(text),
    (error) => {
      assert.ok(error instanceof Error);
      assert.equal(error.constructor, Error);
      assert.equal(error.message, errorMessage);
      assert.equal(String(error), `Error: ${errorMessage}`);
      assert.equal(error.cause, undefined);
      assert.ok(!String(error.stack).includes(secret));
      assert.ok(!JSON.stringify(error).includes(secret));
      return true;
    },
  );
}

function reject(value) {
  rejectText(JSON.stringify(value));
}

test('returns the complete validated full and empty objects', () => {
  accept(full());
  accept(empty());
  accept(full({
    probability: [1, 0],
    behavior: [1, 0],
    combined: [1, 0],
    nearest: 'B',
    votes: 8,
  }));
});

test('accepts surrounding JSON whitespace', () => {
  const value = full();
  assert.deepStrictEqual(
    parseSignalResult(` \t\r\n${JSON.stringify(value)}\n `),
    value,
  );
});

test('rejects malformed JSON without exposing parser input', () => {
  for (const text of [
    '',
    ' \t\r\n',
    '{',
    '{"schema":',
    `${JSON.stringify(full())} trailing`,
    `${JSON.stringify(empty())}${JSON.stringify(full())}`,
    JSON.stringify(full()).replace(/}$/, ',}'),
    `{"${secret}":}`,
    `{"schema":"${secret}`,
    `{"schema":"\\x41${secret}"}`,
    `/*${secret}*/${JSON.stringify(full())}`,
  ]) {
    rejectText(text);
  }
});

test('rejects duplicate keys even when values agree or names use escapes', () => {
  const text = JSON.stringify(full());
  for (const prefix of [
    '"used":48',
    '"used":0',
    '"\\u0075sed":48',
    '"nearest":"A"',
    `"schema":"${secret}"`,
    '"probability":[0.25,0.75]',
  ]) {
    rejectText(`{${prefix},${text.slice(1)}`);
  }
  rejectText(JSON.stringify(empty()).replace(/}$/, ',"votes":0}'));
});

test('rejects non-string input without coercion', () => {
  for (const input of [
    undefined,
    null,
    true,
    42,
    1n,
    Symbol(secret),
    full(),
    [JSON.stringify(full())],
    new String(JSON.stringify(full())),
    Buffer.from(JSON.stringify(full())),
    {toString: () => JSON.stringify(full())},
  ]) {
    rejectText(input);
  }
});

test('rejects JSON roots other than objects', () => {
  for (const value of [null, false, 0, secret, [], [full()]]) {
    reject(value);
  }
});

test('requires every field and rejects all extra fields in both forms', () => {
  for (const value of [full(), empty()]) {
    for (const key of Object.keys(value)) {
      const incomplete = {...value};
      delete incomplete[key];
      reject(incomplete);
    }
    for (const key of ['extra', 'constructor', '__proto__', secret]) {
      reject({...value, [key]: secret});
    }
  }
});

test('requires the exact schema string and never echoes invalid values', () => {
  for (const value of [null, 1, [schema], `${schema} `, schema.toUpperCase(), secret]) {
    reject(full({schema: value}));
    reject(empty({schema: value}));
  }
  reject(full({nearest: secret}));
  reject(full({behavior: [secret, 1]}));
});

test('enforces the inclusive 16384-byte limit', () => {
  for (const value of [full(), empty()]) {
    const json = JSON.stringify(value);
    const exact = json.padEnd(16384, ' ');
    assert.equal(Buffer.byteLength(exact, 'utf8'), 16384);
    assert.deepStrictEqual(parseSignalResult(exact), value);
    rejectText(`${exact} `);
  }
});

test('rejects oversized UTF-8 input even when its UTF-16 length is below the limit', () => {
  for (const character of ['é', '界', '😀']) {
    const json = JSON.stringify(full({schema: character.repeat(6000)}));
    const text = json.padEnd(Math.max(json.length, 16385 - (Buffer.byteLength(json) - json.length)), ' ');
    assert.ok(text.length < 16384);
    assert.ok(Buffer.byteLength(text, 'utf8') > 16384);
    rejectText(text);
  }
});

test('empty results require null scores, null nearest and zero votes', () => {
  for (const key of ['probability', 'behavior', 'combined']) {
    for (const value of [[], [0, 0], 0, false, 'null']) {
      reject(empty({[key]: value}));
    }
  }
  for (const nearest of ['A', 'B', '', false, 0]) {
    reject(empty({nearest}));
  }
  for (const votes of [1, -1, 0.5, '0', false, null]) {
    reject(empty({votes}));
  }
  reject(empty({used: 32}));
  reject(full({used: 0}));
});

test('used is an integer from 32 through 64 for full results', () => {
  for (const used of [32, 33, 63, 64]) {
    accept(full({used}));
  }
  for (const used of [-1, 1, 31, 31.999, 32.5, 64.01, 65, '32', null, true, [48]]) {
    reject(full({used}));
  }
  for (const used of ['0', null, false, -1, 1]) {
    reject(empty({used}));
  }
});

test('each score field must be an array of exactly two numbers', () => {
  for (const key of ['probability', 'behavior', 'combined']) {
    const pair = full()[key];
    for (const value of [
      null,
      false,
      0,
      '0,1',
      {},
      {0: pair[0], 1: pair[1], length: 2},
      [],
      [pair[0]],
      [...pair, 0],
    ]) {
      reject(full({[key]: value}));
    }
    for (const index of [0, 1]) {
      for (const value of [null, false, true, String(pair[index]), [pair[index]], {}]) {
        const invalid = [...pair];
        invalid[index] = value;
        reject(full({[key]: invalid}));
      }
    }
  }
});

test('rejects non-finite numeric literals and overflow in every numeric field', () => {
  for (const key of ['used', 'votes', 'probability', 'behavior', 'combined']) {
    const positions = ['used', 'votes'].includes(key) ? [null] : [0, 1];
    for (const index of positions) {
      const value = full();
      if (index === null) {
        value[key] = secret;
      } else {
        value[key][index] = secret;
      }
      for (const literal of ['1e999', '-1e999', 'NaN', 'Infinity', '-Infinity']) {
        rejectText(JSON.stringify(value).replace(`"${secret}"`, literal));
      }
    }
  }
});

test('score bounds are inclusive and reject out-of-range inputs even with matching means', () => {
  accept(full({
    probability: [0, 1],
    behavior: [0, 1],
    combined: [0, 1],
  }));
  for (const key of ['probability', 'behavior']) {
    for (const index of [0, 1]) {
      for (const score of [-Number.EPSILON, 1 + Number.EPSILON]) {
        const value = full({
          probability: [0.5, 0.5],
          behavior: [0.5, 0.5],
          nearest: null,
          votes: 0,
        });
        value[key][index] = score;
        value.combined = value.probability.map((p, i) => (p + value.behavior[i]) / 2);
        reject(value);
      }
    }
  }
  for (const combined of [[-Number.EPSILON, 0.875], [0.125, 1 + Number.EPSILON]]) {
    reject(full({combined}));
  }
});

test('accepts every behavior multiple of one twelfth in either position', () => {
  for (let n = 0; n <= 12; n++) {
    const behavior = [n / 12, (12 - n) / 12];
    const probability = [0.137, 0.823];
    const combined = probability.map((p, i) => (p + behavior[i]) / 2);
    accept(full({probability, behavior, combined, nearest: null, votes: 0}));
  }
});

test('behavior tolerance is measured against the nearest multiple of one twelfth', () => {
  for (const index of [0, 1]) {
    for (const delta of [-2e-12, -5e-13, 5e-13, 2e-12, 0.01]) {
      const value = full({behavior: [0.5, 0.5], nearest: null, votes: 0});
      value.behavior[index] += delta;
      value.combined = value.probability.map((p, i) => (p + value.behavior[i]) / 2);
      if (Math.abs(delta) <= 1e-12) {
        accept(value);
      } else {
        reject(value);
      }
    }
  }
  accept(full({behavior: [1e-12, 1], combined: [(0.25 + 1e-12) / 2, 0.875]}));
  reject(full({behavior: [1.001e-12, 1], combined: [(0.25 + 1.001e-12) / 2, 0.875]}));
});

test('combined must equal the exact arithmetic mean at each index', () => {
  for (const index of [0, 1]) {
    for (const delta of [-Number.EPSILON, Number.EPSILON, 0.01]) {
      const value = full();
      value.combined[index] += delta;
      reject(value);
    }
  }
  reject(full({combined: [0.875, 0.125], nearest: 'B'}));
  reject(full({combined: [0.25, 0.75]}));
  reject(full({combined: [0, 1]}));
  const probability = [0.1, 0.7];
  const behavior = [1 / 12, 11 / 12];
  const combined = probability.map((p, i) => (p + behavior[i]) / 2);
  accept(full({probability, behavior, combined}));
  reject(full({probability, behavior, combined: combined.map(n => Number(n.toFixed(12)))}));
});

test('votes must be an integer from zero through eight without coercion', () => {
  for (const votes of [-1, 0.5, 5.5, 6.5, 9, '6', true, false, null, [6]]) {
    reject(full({votes, nearest: null}));
    reject(full({votes, nearest: 'A'}));
  }
});

test('nearest follows the lower combined score and the six-vote threshold', () => {
  for (const winner of ['A', 'B']) {
    const scores = winner === 'A'
      ? {probability: [0.75, 0.25], behavior: [0, 1], combined: [0.375, 0.625]}
      : {probability: [0.25, 0.75], behavior: [1, 0], combined: [0.625, 0.375]};
    for (let votes = 0; votes <= 8; votes++) {
      const expected = votes >= 6 ? winner : null;
      for (const nearest of [null, 'A', 'B']) {
        const value = full({...scores, votes, nearest});
        if (nearest === expected) {
          accept(value);
        } else {
          reject(value);
        }
      }
    }
  }
});

test('rejects alternative nearest labels and coerced values', () => {
  for (const nearest of ['a', 'b', ' A', 'A ', 'C', '', 0, 1, false, ['A'], {}]) {
    reject(full({nearest}));
    reject(full({nearest, votes: 5}));
  }
});

test('a combined tie requires zero votes and null nearest even when component scores differ', () => {
  for (const scores of [
    {probability: [0.5, 0.5], behavior: [0.5, 0.5], combined: [0.5, 0.5]},
    {probability: [0, 1], behavior: [1, 0], combined: [0.5, 0.5]},
    {probability: [0, 0], behavior: [0, 0], combined: [0, 0]},
    {probability: [1, 1], behavior: [1, 1], combined: [1, 1]},
  ]) {
    accept(full({...scores, votes: 0, nearest: null}));
    for (const votes of [0, 1, 5, 6, 8]) {
      for (const nearest of [null, 'A', 'B']) {
        if (votes !== 0 || nearest !== null) {
          reject(full({...scores, votes, nearest}));
        }
      }
    }
  }
});

test('a tiny strict difference in combined scores still determines the winner', () => {
  const higher = 0.5 + Number.EPSILON;
  for (const winner of ['A', 'B']) {
    const probability = winner === 'A' ? [0.5, higher] : [higher, 0.5];
    const behavior = [0.5, 0.5];
    const combined = probability.map((p, i) => (p + behavior[i]) / 2);
    assert.notEqual(combined[0], combined[1]);
    const scores = {probability, behavior, combined};
    accept(full({...scores, nearest: winner, votes: 6}));
    accept(full({...scores, nearest: null, votes: 5}));
    reject(full({...scores, nearest: null, votes: 6}));
    reject(full({...scores, nearest: winner === 'A' ? 'B' : 'A', votes: 6}));
  }
});
