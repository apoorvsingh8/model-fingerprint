import test from 'node:test';
import assert from 'node:assert/strict';
import { expandProfile } from '../site/expand.mjs';

function byteAlphabet() {
  const bytes = [];
  for (const [start, end] of [[33, 126], [161, 172], [174, 255]]) {
    for (let byte = start; byte <= end; byte++) bytes.push(byte);
  }
  const visible = new Set(bytes);
  const codes = [...bytes];
  for (let byte = 0; byte < 256; byte++) {
    if (!visible.has(byte)) {
      bytes.push(byte);
      codes.push(256 + codes.length - visible.size);
    }
  }
  return codes.map(code => String.fromCharCode(code));
}

const alphabet = byteAlphabet();
const baseSeeds = alphabet.map((key, id) => [id, key]);

function profile(overrides = {}) {
  return {
    version: 2,
    profile: 'glimmer',
    size: 256,
    seeds: baseSeeds.map(pair => [...pair]),
    merges: [],
    added: [],
    ...overrides,
  };
}

function dependency(overrides = {}) {
  return profile({ order: 'dependency', ...overrides });
}

function expected(input, vocab) {
  return {
    version: 1,
    profile: input.profile,
    vocab,
    merges: [...input.merges],
    added: input.added.map(entry => [...entry]),
  };
}

function check(input, vocab) {
  const before = structuredClone(input);
  const result = expandProfile(input);
  assert.deepStrictEqual(result, expected(before, vocab));
  assert.deepStrictEqual(input, before);
  return result;
}

function reject(input) {
  assert.throws(() => expandProfile(input));
}

for (const name of ['glimmer', 'phi', 'qwen']) {
  test(`expands the minimum ${name} profile with shuffled seeds`, () => {
    const input = profile({ profile: name });
    input.seeds.reverse();
    check(input, alphabet);
  });
}

test('preserves added literals, IDs, whitespace flags and rank order', () => {
  const input = profile({
    size: 260,
    merges: [
      2, 3, 258,
      0, 1, 256,
      256, 258, 259,
      1, 258, 257,
      0, 257, 259,
    ],
    added: [
      ['<|end|>', 260, false, false],
      ['<左>', 261, true, false],
      ['<right>', 262, false, true],
      ['<both>', 263, true, true],
    ],
  });
  check(input, [...alphabet, '!"', '"#$', '#$', '!"#$']);
});

test('original mode allows a seed needed before its own producing merge', () => {
  const input = profile({
    size: 258,
    merges: [256, 2, 257, 0, 1, 256],
  });
  input.seeds.unshift([256, '!"']);
  check(input, [...alphabet, '!"', '!"#']);
});

test('original mode checks a known seeded target against its producer', () => {
  const input = profile({
    size: 258,
    merges: [256, 2, 257, 0, 1, 256],
  });
  input.seeds.push([256, '!!']);
  reject(input);
});

test('original mode rejects conflicting producers after a valid merge', () => {
  reject(profile({
    size: 257,
    merges: [0, 1, 256, 1, 0, 256],
  }));
});

test('dependency mode resolves both operands and retains original ranks', () => {
  const input = dependency({
    profile: 'qwen',
    size: 262,
    merges: [
      259, 260, 261,
      256, 257, 259,
      258, 3, 260,
      0, 1, 256,
      1, 2, 257,
      2, 2, 258,
    ],
    added: [['<|special|>', 262, true, false]],
  });
  input.seeds.reverse();
  check(input, [...alphabet, '!"', '"#', '##', '!""#', '##$', '!""###$']);
});

test('dependency mode accepts equivalent alternative decompositions', () => {
  const input = dependency({
    size: 260,
    merges: [
      258, 3, 259,
      0, 257, 258,
      256, 2, 258,
      1, 2, 257,
      0, 1, 256,
    ],
  });
  check(input, [...alphabet, '!"', '"#', '!"#', '!"#$']);
});

test('dependency mode validates alternatives even when no later merge uses them', () => {
  reject(dependency({
    size: 259,
    merges: [
      0, 257, 258,
      256, 3, 258,
      0, 1, 256,
      1, 2, 257,
    ],
  }));
});

test('dependency mode validates a later alternative with an unresolved input', () => {
  reject(dependency({
    size: 259,
    merges: [0, 1, 256, 256, 2, 257, 0, 258, 257],
  }));
});

test('omitting order keeps forward references invalid', () => {
  const input = dependency({
    size: 258,
    merges: [256, 2, 257, 0, 1, 256],
  });
  check(input, [...alphabet, '!"', '!"#']);
  delete input.order;
  reject(input);
});

test('dependency mode also accepts an already ordered graph', () => {
  check(dependency({
    size: 258,
    merges: [0, 1, 256, 256, 256, 257],
  }), [...alphabet, '!"', '!"!"']);
});

for (const order of ['forward', 'rank', 'Dependency', '', null, false, 0, {}, []]) {
  test(`rejects unknown order ${JSON.stringify(order)}`, () => {
    reject(profile({ order }));
  });
}

for (const [name, size, merges] of [
  ['left self-reference', 257, [256, 0, 256]],
  ['right self-reference', 257, [0, 256, 256]],
  ['two-node cycle', 258, [257, 0, 256, 1, 256, 257]],
  ['cycle behind an acyclic prefix', 260, [
    0, 1, 256, 256, 258, 257, 259, 2, 258, 3, 257, 259,
  ]],
  ['disconnected cycle', 259, [0, 1, 256, 258, 0, 257, 257, 1, 258]],
  ['cyclic first producer with a later acyclic alternative', 258, [
    257, 2, 256, 256, 3, 257, 0, 1, 256,
  ]],
  ['self-reference in a later alternative', 257, [0, 1, 256, 256, 0, 256]],
  ['missing left producer', 258, [257, 0, 256]],
  ['missing right producer', 258, [0, 257, 256]],
  ['unreferenced unresolved entry', 258, [0, 1, 256]],
]) {
  test(`dependency mode rejects ${name}`, () => {
    reject(dependency({ size, merges }));
  });
}

test('dependency mode rejects a deep cycle without overflowing the call stack', () => {
  const size = 30256;
  const merges = [];
  for (let id = 256; id < size; id++) {
    merges.push(id + 1 === size ? 256 : id + 1, 0, id);
  }
  assert.throws(
    () => expandProfile(dependency({ size, merges })),
    error => error instanceof Error && !/call stack|recursion/i.test(error.message),
  );
});

for (const make of [profile, dependency]) {
  const mode = make === profile ? 'original' : 'dependency';

  test(`${mode} mode rejects missing byte inputs`, () => {
    for (const id of [0, 1]) {
      const input = make({ size: 257, merges: [0, 1, 256] });
      input.seeds.splice(id, 1);
      reject(input);
    }
  });

  test(`${mode} mode rejects unresolved slots without any merges`, () => {
    reject(make({ size: 257 }));
    const input = make();
    input.seeds.pop();
    reject(input);
  });

  test(`${mode} mode rejects duplicate seed IDs even with identical keys`, () => {
    for (const key of [alphabet[0], alphabet[1]]) {
      const input = make();
      input.seeds.push([0, key]);
      reject(input);
    }
  });

  test(`${mode} mode rejects invalid seed indices`, () => {
    for (const id of [-1, 256, 1.5, '0', null, NaN, Infinity, 2 ** 32]) {
      const input = make();
      input.seeds.push([id, '!']);
      reject(input);
    }
  });

  for (const [position, label] of ['left', 'right', 'target'].entries()) {
    test(`${mode} mode rejects invalid ${label} indices`, () => {
      for (const id of [-1, 257, 1.5, '0', null, NaN, Infinity, 2 ** 32]) {
        const merges = [0, 1, 256];
        merges[position] = id;
        reject(make({ size: 257, merges }));
      }
    });
  }

  test(`${mode} mode rejects incomplete merge triples`, () => {
    for (const merges of [[0], [0, 1], [0, 1, 256, 0], [0, 1, 256, 0, 1]]) {
      reject(make({ size: 257, merges }));
    }
  });

  test(`${mode} mode rejects malformed seed keys`, () => {
    for (const key of [null, 123, [], {}, '', ' ', '\n', '🙂', '\u0144']) {
      const input = make();
      input.seeds[0][1] = key;
      reject(input);
    }
  });

  test(`${mode} mode accepts a seed of exactly 4096 code units`, () => {
    const key = '!'.repeat(4096);
    const input = make({ size: 257 });
    input.seeds.push([256, key]);
    check(input, [...alphabet, key]);
  });

  test(`${mode} mode rejects a seed of 4097 code units`, () => {
    const input = make({ size: 257 });
    input.seeds.push([256, '!'.repeat(4097)]);
    reject(input);
  });

  test(`${mode} mode bounds concatenated keys at 4096 code units`, () => {
    const merges = [];
    const vocab = [...alphabet];
    let previous = 0;
    for (let length = 2; length <= 4096; length *= 2) {
      const id = vocab.length;
      merges.push(previous, previous, id);
      vocab.push('!'.repeat(length));
      previous = id;
    }
    check(make({ size: vocab.length, merges }), vocab);
    reject(make({
      size: vocab.length + 1,
      merges: [...merges, previous, 0, vocab.length],
    }));
  });
}

test('rejects unsupported versions and profile names', () => {
  for (const version of [1, 3, '2', null, undefined]) {
    reject(profile({ version }));
  }
  for (const name of ['llama', 'Glimmer', '', null, undefined, 1, '__proto__']) {
    reject(profile({ profile: name }));
  }
});

test('rejects sizes outside the inclusive integer range', () => {
  for (const size of [255, 260001, -1, 256.5, '256', null, NaN, Infinity]) {
    reject(profile({ size }));
  }
});

test('rejects malformed top-level input and missing required arrays', () => {
  for (const input of [null, undefined, false, 'glimmer', [], {}]) {
    reject(input);
  }
  for (const field of ['seeds', 'merges', 'added']) {
    const input = profile();
    delete input[field];
    reject(input);
    for (const value of [null, {}, '']) {
      reject(profile({ [field]: value }));
    }
  }
});

test('accepts exactly 260000 entries and reconstructs the final ID', () => {
  const size = 260000;
  const input = dependency({ size });
  const vocab = [...alphabet];
  for (let id = 256; id < size; id++) {
    const offset = id - 256;
    const left = Math.floor(offset / 256);
    const right = offset % 256;
    vocab.push(vocab[left] + alphabet[right]);
  }
  for (let id = size - 1; id >= 256; id--) {
    const offset = id - 256;
    input.merges.push(Math.floor(offset / 256), offset % 256, id);
  }
  const result = expandProfile(input);
  assert.equal(result.version, 1);
  assert.equal(result.vocab.length, size);
  assert.equal(result.vocab[size - 1], vocab[size - 1]);
  assert.deepStrictEqual(result.vocab, vocab);
  assert.deepStrictEqual(result.merges, input.merges);
});

const totalLimit = 16 * 1024 * 1024;

function totalLengthFixture(extra, order) {
  const input = profile();
  if (order) input.order = order;
  const vocab = [...alphabet];
  let total = alphabet.length;

  function seed(key) {
    const id = vocab.length;
    input.seeds.push([id, key]);
    vocab.push(key);
    total += key.length;
    return id;
  }

  function merge(left, right) {
    const id = vocab.length;
    const key = vocab[left] + vocab[right];
    input.merges.push(left, right, id);
    vocab.push(key);
    total += key.length;
    return id;
  }

  const suffix = seed('~'.repeat(4094));
  for (let i = 0; i < 4092; i++) {
    const prefix = merge(Math.floor(i / 256), i % 256);
    merge(prefix, suffix);
  }
  const remaining = totalLimit + extra - total;
  assert.ok(remaining > 0);
  let padding = remaining;
  while (padding > 4096) {
    seed('a'.repeat(4095) + alphabet[padding % 256]);
    padding -= 4096;
  }
  seed('b'.repeat(padding));
  input.size = vocab.length;
  assert.equal(total, totalLimit + extra);
  return { input, vocab };
}

for (const order of [undefined, 'dependency']) {
  const mode = order ?? 'original';

  test(`${mode} mode accepts exactly 16 Mi code units across seeds and targets`, () => {
    const { input, vocab } = totalLengthFixture(0, order);
    const result = expandProfile(input);
    assert.deepStrictEqual(result.vocab, vocab);
    assert.equal(result.vocab.reduce((sum, key) => sum + key.length, 0), totalLimit);
  });

  test(`${mode} mode rejects one code unit over the aggregate limit`, () => {
    const { input } = totalLengthFixture(1, order);
    reject(input);
  });
}
