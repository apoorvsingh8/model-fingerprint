import test from 'node:test';
import assert from 'node:assert/strict';
import { compile } from '../site/bpe.mjs';

const utf8 = text => Array.from(new TextEncoder().encode(text));
let extra = 256;
const alphabet = Array.from({ length: 256 }, (_, b) =>
  String.fromCodePoint(
    (b >= 33 && b <= 126) || (b >= 161 && b <= 172) || b >= 174
      ? b : extra++
  )
);
const key = text => utf8(text).map(b => alphabet[b]).join('');

function model(profile = 'qwen') {
  return { version: 1, profile, vocab: [...alphabet], merges: [], added: [] };
}

function merge(m, left, right) {
  const value = m.vocab[left] + m.vocab[right];
  let id = m.vocab.indexOf(value);
  if (id < 0) id = m.vocab.push(value) - 1;
  if (!m.merges.some((n, i) => i % 3 === 0 && n === left && m.merges[i + 1] === right)) m.merges.push(left, right, id);
  return id;
}

function word(m, text) {
  return utf8(text).reduce((left, right) => merge(m, left, right));
}

const ids = tokens => tokens.map(t => t.id);
const raw = text => utf8(text).map(id => ({ id, bytes: [id], added: false }));

for (const profile of ['qwen', 'phi', 'glimmer']) {
  test(`${profile} preserves individual UTF-8 bytes and emits no framing tokens`, () => {
    const tokenize = compile(model(profile));
    assert.deepEqual(tokenize(''), []);
    const text = '\0 A\té中🙂\r\n';
    assert.deepEqual(tokenize(text), raw(text));
  });

  test(`${profile} respects digit chunk boundaries`, () => {
    const m = model(profile);
    const three = word(m, '123');
    word(m, '1234');
    const tokenize = compile(m);
    assert.deepEqual(ids(tokenize('1234')),
      profile === 'qwen' ? [49, 50, 51, 52] : [three, 52]);
  });

  test(`${profile} enforces the UTF-16 input limit`, () => {
    const tokenize = compile(model(profile));
    const limit = '🙂'.repeat(2048);
    assert.deepEqual(tokenize(limit), raw(limit));
    assert.throws(() => tokenize(limit + 'a'));
    assert.throws(() => tokenize('a'.repeat(4097)));
    assert.throws(() => tokenize(null));
    assert.throws(() => tokenize(42));
  });
}

test('contractions form separate pretokens, including uppercase suffixes', () => {
  const m = model();
  const we = word(m, 'we');
  const suffix = word(m, "'RE");
  merge(m, we, suffix);
  const short = word(m, "'s");
  merge(m, 97, short);
  const tokenize = compile(m);
  assert.deepEqual(ids(tokenize("we'RE")), [we, suffix]);
  assert.deepEqual(ids(tokenize("a's")), [97, short]);
});

test('higher priority beats an earlier overlapping pair', () => {
  const m = model();
  const bc = merge(m, 98, 99);
  merge(m, 97, 98);
  assert.deepEqual(ids(compile(m)('abc')), [97, bc]);
});

test('equal-ranked overlaps merge from the left and repeat', () => {
  const m = model();
  const aa = merge(m, 97, 97);
  const tokenize = compile(m);
  assert.deepEqual(ids(tokenize('aaa')), [aa, 97]);
  assert.deepEqual(ids(tokenize('aaaaa')), [aa, aa, 97]);
});

test('newly available pairs participate in subsequent merges', () => {
  const m = model();
  const ab = merge(m, 97, 98);
  const abab = merge(m, ab, ab);
  assert.deepEqual(ids(compile(m)('ababab')), [abab, ab]);
});

test('merged tokens can end inside a Unicode scalar', () => {
  const m = model();
  const [a, b, c, d] = utf8('🙂');
  const prefix = merge(m, a, b);
  assert.deepEqual(compile(m)('🙂'), [
    { id: prefix, bytes: [a, b], added: false },
    { id: c, bytes: [c], added: false },
    { id: d, bytes: [d], added: false }
  ]);
});

test('only qwen normalizes ordinary text to NFC', () => {
  const text = 'e\u0301';
  for (const profile of ['qwen', 'phi', 'glimmer']) {
    assert.deepEqual(compile(model(profile))(text),
      raw(profile === 'qwen' ? 'é' : text));
  }
});

test('literal added tokens match leftmost longest before normalization', () => {
  const m = model();
  m.added = [
    ['[', 300, false, false],
    ['.*]x', 301, false, false],
    ['[.*]', 302, false, false],
    ['e\u0301', 303, false, false]
  ];
  const tokenize = compile(m);
  assert.deepEqual(tokenize('[.*]xe\u0301é'), [
    { id: 302, bytes: utf8('[.*]'), added: true },
    ...raw('x'),
    { id: 303, bytes: utf8('e\u0301'), added: true },
    ...raw('é')
  ]);
  assert.deepEqual(tokenize('[abc]'), [
    { id: 300, bytes: [91], added: true },
    ...raw('abc]')
  ]);
});

test('NFC does not create a new added-token match', () => {
  const m = model();
  m.added = [['é', 300, false, false]];
  const tokenize = compile(m);
  assert.deepEqual(tokenize('e\u0301'), raw('é'));
  assert.deepEqual(tokenize('é'), [
    { id: 300, bytes: utf8('é'), added: true }
  ]);
});

test('phi strips Unicode whitespace only on requested sides', () => {
  const m = model('phi');
  m.added = [
    ['<L>', 300, true, false],
    ['<R>', 301, false, true],
    ['<B>', 302, true, true]
  ];
  const tokenize = compile(m);
  assert.deepEqual(ids(tokenize('a\u2003\t<L> b')), [97, 300, 32, 98]);
  assert.deepEqual(ids(tokenize('a <R>\n\u00a0b')), [97, 32, 301, 98]);
  assert.deepEqual(ids(tokenize('\u3000<B>\r\n')), [302]);
  assert.deepEqual(ids(tokenize('<L><R>')), [300, 301]);
});

test('only glimmer bypasses merges for an entire known pretoken', () => {
  for (const profile of ['qwen', 'phi', 'glimmer']) {
    const m = model(profile);
    const ab = merge(m, 97, 98);
    const abc = m.vocab.push(key('abc')) - 1;
    m.vocab.push(key('abc!'));
    const tokenize = compile(m);
    const expected = profile === 'glimmer' ? [abc] : [ab, 99];
    assert.deepEqual(ids(tokenize('abc')), expected);
    assert.deepEqual(ids(tokenize('abc!')), [...expected, 33]);
    assert.deepEqual(ids(tokenize('abcd')), [ab, 99, 100]);
  }
});

test('invalid models are rejected at compilation', () => {
  const invalid = [
    null,
    {},
    { ...model(), version: 2 },
    { ...model(), profile: 'unknown' },
    { ...model(), vocab: alphabet.slice(1) },
    { ...model(), vocab: [...alphabet, null] },
    { ...model(), merges: [97, 98] },
    { ...model(), merges: [-1, 98, 99] },
    { ...model(), merges: [97, 98, 999] },
    { ...model(), merges: [97.5, 98, 99] },
    { ...model(), added: [['', 300, false, false]] },
    { ...model(), added: [['x', -1, false, false]] },
    { ...model(), added: [['x', 300, 'false', false]] }
  ];
  for (const [i, candidate] of invalid.entries()) {
    assert.throws(() => compile(candidate), `invalid model ${i}`);
  }
});
