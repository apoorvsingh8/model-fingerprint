import test from 'node:test';
import assert from 'node:assert/strict';
import { expandProfile } from '../site/expand.mjs';

function byteAlphabet() {
  let next = 256;
  return Array.from({ length: 256 }, (_, byte) => {
    const printable =
      (byte >= 33 && byte <= 126) ||
      (byte >= 161 && byte <= 172) ||
      (byte >= 174 && byte <= 255);
    return String.fromCharCode(printable ? byte : next++);
  });
}

const alphabet = byteAlphabet();

function fixture(overrides = {}) {
  return {
    version: 2,
    profile: 'glimmer',
    size: 256,
    seeds: alphabet.map((key, id) => [id, key]),
    merges: [],
    added: [],
    ...overrides,
  };
}

function reject(input) {
  assert.throws(() => expandProfile(input));
}

function expected(input, vocab) {
  return {
    version: 1,
    profile: input.profile,
    vocab,
    merges: input.merges,
    added: input.added,
  };
}

test('the independent GPT-2 byte alphabet covers all 256 bytes', () => {
  assert.equal(new Set(alphabet).size, 256);
  assert.equal(alphabet[0], 'Ā');
  assert.equal(alphabet[10], 'Ċ');
  assert.equal(alphabet[32], 'Ġ');
  assert.equal(alphabet[33], '!');
  assert.equal(alphabet[126], '~');
  assert.equal(alphabet[127], 'ġ');
  assert.equal(alphabet[160], 'ł');
  assert.equal(alphabet[173], 'Ń');
  assert.equal(alphabet[255], 'ÿ');
});

for (const profile of ['glimmer', 'phi', 'qwen']) {
  test(`${profile} expands the minimum size with unordered seeds`, () => {
    const input = fixture({ profile });
    input.seeds.reverse();
    assert.deepStrictEqual(expandProfile(input), expected(input, alphabet));
  });
}

test('forward reconstruction supports alternate splits, repeated targets and nonmonotonic IDs', () => {
  const input = fixture({
    size: 263,
    merges: [
      97, 98, 259,
      98, 99, 256,
      259, 99, 258,
      97, 256, 258,
      97, 98, 259,
      32, 258, 257,
      257, 257, 260,
      10, 0, 261,
      260, 261, 262,
    ],
    added: [
      ['<|endoftext|>', 263, false, false],
      [' special ', 264, true, false],
      ['世界', 265, false, true],
      ['a', 97, true, true],
    ],
  });
  const vocab = [
    ...alphabet,
    'bc',
    'Ġabc',
    'abc',
    'ab',
    'ĠabcĠabc',
    'ĊĀ',
    'ĠabcĠabcĊĀ',
  ];
  const snapshot = structuredClone(input);
  assert.deepStrictEqual(expandProfile(input), expected(snapshot, vocab));
  assert.deepStrictEqual(input, snapshot);
});

test('seed IDs need not follow byte order or occupy the first 256 slots', () => {
  const input = fixture({ size: 257, merges: [256, 98, 97] });
  input.seeds[97] = [256, 'a'];
  const vocab = [...alphabet, 'a'];
  vocab[97] = 'ab';
  assert.deepStrictEqual(expandProfile(input), expected(input, vocab));
});

test('a seeded key needed before its matching merge remains valid', () => {
  const input = fixture({
    size: 258,
    merges: [256, 99, 257, 97, 98, 256],
  });
  input.seeds.push([256, 'ab']);
  assert.deepStrictEqual(
    expandProfile(input),
    expected(input, [...alphabet, 'ab', 'abc']),
  );
});

test('a conflicting repeated target is rejected even when every ID is resolved', () => {
  reject(fixture({
    size: 257,
    merges: [97, 98, 256, 98, 97, 256],
  }));
});

test('a merge cannot overwrite a conflicting seed', () => {
  reject(fixture({ merges: [97, 98, 99] }));
});

test('missing left and right inputs cannot be repaired by later merges', () => {
  for (const pair of [[256, 99], [99, 256], [256, 256]]) {
    reject(fixture({
      size: 258,
      merges: [...pair, 257, 97, 98, 256],
    }));
  }
});

test('self-references and cycles cannot supply missing inputs', () => {
  reject(fixture({ size: 257, merges: [256, 97, 256] }));
  reject(fixture({
    size: 258,
    merges: [257, 97, 256, 256, 98, 257],
  }));
});

test('unresolved entries are rejected at the beginning, middle and end', () => {
  for (const id of [0, 127, 255]) {
    const input = fixture();
    input.seeds.splice(id, 1);
    reject(input);
  }
  reject(fixture({ size: 257 }));
  reject(fixture({ size: 258, merges: [97, 98, 257] }));
});

test('duplicate seed IDs are rejected even with identical values', () => {
  for (const key of ['a', 'ab']) {
    const input = fixture();
    input.seeds.push([97, key]);
    reject(input);
  }
});

test('only numeric version 2 is accepted', () => {
  for (const version of [undefined, null, false, 0, 1, 3, 2.5, '2', [2], {}]) {
    reject(fixture({ version }));
  }
  reject(expected(fixture(), alphabet));
});

test('unknown and coercible profile names are rejected', () => {
  for (const profile of [
    undefined, null, '', 'Glimmer', 'phi ', 'other', '__proto__',
    'constructor', 'toString', ['qwen'], {},
  ]) {
    reject(fixture({ profile }));
  }
});

test('invalid top-level values and missing fields are rejected', () => {
  for (const value of [undefined, null, false, 2, 'glimmer', [], {}]) {
    reject(value);
  }
  for (const field of ['version', 'profile', 'size', 'seeds', 'merges', 'added']) {
    const input = fixture();
    delete input[field];
    reject(input);
  }
});

test('size must be an integer in the inclusive range 256 through 260000', () => {
  for (const size of [
    undefined, null, false, -1, 0, 255, 256.5, 260001,
    Number.MAX_SAFE_INTEGER, NaN, Infinity, -Infinity, '256', [256], {},
  ]) {
    reject(fixture({ size }));
  }
});

test('the maximum vocabulary size and final legal target ID are accepted', () => {
  const size = 260000;
  const input = fixture({ size });
  const digits = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
  const vocab = [...alphabet];
  for (let id = 256; id < size - 1; id++) {
    const n = id - 256;
    const key = digits[n >> 12] + digits[(n >> 6) & 63] + digits[n & 63];
    input.seeds.push([id, key]);
    vocab.push(key);
  }
  input.merges.push(97, 98, size - 1);
  vocab.push('ab');
  assert.deepStrictEqual(expandProfile(input), expected(input, vocab));
});

test('collection fields must be arrays', () => {
  for (const field of ['seeds', 'merges', 'added']) {
    for (const value of [null, false, 0, '', {}, { length: 0 }]) {
      reject(fixture({ [field]: value }));
    }
  }
});

test('malformed seed tuples and sparse seed arrays are rejected', () => {
  for (const row of [
    null, false, 97, 'ab', {}, [], [97], [97, 'a', 0],
    { 0: 97, 1: 'a', length: 2 },
  ]) {
    const input = fixture();
    input.seeds[97] = row;
    reject(input);
  }
  const input = fixture();
  delete input.seeds[97];
  reject(input);
});

const invalidIndices = [
  -1, 257, 258, 1.5, NaN, Infinity, -Infinity, 2 ** 32,
  Number.MAX_SAFE_INTEGER, '97', '0', null, undefined, true, false,
  [97], {}, '__proto__', 'constructor', 'length',
];

test('seed IDs reject invalid indices and implicit coercion', () => {
  for (const id of invalidIndices) {
    const input = fixture({ size: 257, merges: [97, 98, 256] });
    input.seeds.push([id, 'extra']);
    reject(input);
  }
});

test('each merge position rejects invalid indices and implicit coercion', () => {
  for (const position of [0, 1, 2]) {
    for (const id of invalidIndices) {
      const merges = [97, 98, 256];
      merges[position] = id;
      reject(fixture({ size: 257, merges }));
    }
  }
});

test('merge streams must contain complete flat triples without holes', () => {
  for (const merges of [
    [97], [97, 98], [97, 98, 256, 97], [97, 98, 256, 97, 98],
    [[97, 98, 256]], [[97], [98], [256]], new Array(3),
  ]) {
    reject(fixture({ size: 257, merges }));
  }
  for (const position of [0, 1, 2]) {
    const merges = [97, 98, 256];
    delete merges[position];
    reject(fixture({ size: 257, merges }));
  }
});

test('seed keys must be nonempty strings from the GPT-2 byte alphabet', () => {
  for (const key of [
    undefined, null, 97, false, {}, ['a'], '', ' ', '\n', '\0',
    '\u007f', '\u00a0', '\u00ad', '\u0144', 'a b', 'a\nb',
    '世界', '😀', '\ud800', '\udfff',
  ]) {
    const input = fixture({ size: 257 });
    input.seeds.push([256, key]);
    reject(input);
  }
});

test('added entries reject malformed tuples, invalid IDs and nonboolean flags', () => {
  for (const row of [
    null, false, 'token', {}, [], ['token'], ['token', 256],
    ['token', 256, false], ['token', 256, false, false, false],
    [null, 256, false, false], [123, 256, false, false],
    ['token', -1, false, false], ['token', 1.5, false, false],
    ['token', '256', false, false], ['token', NaN, false, false],
    ['token', Infinity, false, false], ['token', null, false, false],
    ['token', 256, 0, false], ['token', 256, false, 1],
    ['token', 256, 'false', true], ['token', 256, true, null],
  ]) {
    reject(fixture({ added: [row] }));
  }
});

test('a seed may contain exactly 4096 code units but no more', () => {
  const key = 'Ġ'.repeat(4096);
  const input = fixture({ size: 257 });
  input.seeds.push([256, key]);
  assert.deepStrictEqual(
    expandProfile(input),
    expected(input, [...alphabet, key]),
  );
  input.seeds[256][1] += 'a';
  reject(input);
});

test('doubling merges reach exactly 4096 code units and reject further growth', () => {
  const input = fixture();
  const vocab = [...alphabet];
  let previous = 97;
  for (let power = 1; power <= 12; power++) {
    const target = input.size++;
    input.merges.push(previous, previous, target);
    vocab.push('a'.repeat(2 ** power));
    previous = target;
  }
  assert.deepStrictEqual(expandProfile(input), expected(input, vocab));
  for (const right of [98, previous]) {
    reject({
      ...input,
      size: input.size + 1,
      merges: [...input.merges, previous, right, input.size],
    });
  }
});

function totalLengthFixture(extra, deriveLast) {
  const input = fixture();
  const filler = 'x'.repeat(4092);
  for (let i = 0; i < 4094; i++) {
    input.seeds.push([input.size++, i.toString(16).padStart(4, '0') + filler]);
  }
  input.seeds.push([input.size++, 'z'.repeat(3840 + extra)]);
  const target = input.size++;
  if (deriveLast) {
    const left = 256;
    input.seeds[left][1] = 'L'.repeat(2048);
    input.seeds[left + 1][1] = 'R'.repeat(2048);
    input.seeds.push([input.size++, 'y'.repeat(4096)]);
    input.merges.push(left, left + 1, target, left, left + 1, target);
  } else {
    input.seeds.push([target, 'w'.repeat(4096)]);
  }
  return input;
}

for (const deriveLast of [false, true]) {
  const mode = deriveLast ? 'including a repeated merge target' : 'from seeds alone';

  test(`exactly 16 Mi code units are accepted ${mode}`, () => {
    const input = totalLengthFixture(0, deriveLast);
    const result = expandProfile(input);
    assert.equal(result.vocab.length, input.size);
    assert.equal(
      result.vocab.reduce((total, key) => total + key.length, 0),
      16 * 1024 * 1024,
    );
    if (deriveLast) {
      assert.equal(
        result.vocab[input.merges[2]],
        'L'.repeat(2048) + 'R'.repeat(2048),
      );
    }
  });

  test(`16 Mi code units plus one are rejected ${mode}`, () => {
    reject(totalLengthFixture(1, deriveLast));
  });
}
