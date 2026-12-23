import { readStrict } from './strict-json.mjs';
import { compile } from './bpe.mjs';

const MAX_BYTES = 32 * 1024 * 1024;
const MAX_VOCAB = 260_000;
const MAX_MERGES = 500_000;
const MAX_ADDED = 8192;
const MAX_TOKEN_LENGTH = 8192;
const MAX_TEXT_LENGTH = 4096;

const contraction = "(?i:'s|'t|'re|'ve|'m|'ll|'d)";
const word = String.raw`[^\r\n\p{L}\p{N}]?\p{L}+`;
const tail = String.raw`|\s*[\r\n]+|\s+(?!\S)|\s+`;
const punctuation = String.raw` ?[^\s\p{L}\p{N}]+[\r\n]*`;
const initial = String.raw`[^\r\n\p{L}\p{N}]?`;
const upper = String.raw`[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]`;
const lower = String.raw`[\p{Ll}\p{Lm}\p{Lo}\p{M}]`;

function configuration(normalizer, regex, behavior, invert, trimOffsets) {
  return {
    normalizer,
    pre_tokenizer: {
      type: 'Sequence',
      pretokenizers: [
        { type: 'Split', pattern: { Regex: regex }, behavior, invert },
        { type: 'ByteLevel', add_prefix_space: false, trim_offsets: trimOffsets, use_regex: false },
      ],
    },
  };
}

const profiles = {
  qwen: configuration(
    { type: 'NFC' },
    `${contraction}|${word}|\\p{N}|${punctuation}${tail}`,
    'Isolated', false, false,
  ),
  phi: configuration(
    null, `${contraction}|${word}|\\p{N}{1,3}|${punctuation}${tail}`,
    'Removed', true, true,
  ),
  glimmer: configuration(
    null,
    `${initial}${upper}*${lower}+${contraction}?|${initial}${upper}+${lower}*${contraction}?` +
      String.raw`|\p{N}{1,3}| ?[^\s\p{L}\p{N}]+[\r\n/]*` + tail,
    'Isolated', false, true,
  ),
};

function requireValid(condition) {
  if (!condition) throw new Error('Unsupported tokenizer');
}

function record(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function matches(actual, expected) {
  if (actual === expected) return true;
  if (Array.isArray(expected)) {
    return Array.isArray(actual) && actual.length === expected.length &&
      expected.every((item, index) => matches(actual[index], item));
  }
  if (!record(expected) || !record(actual)) return false;
  const keys = Object.keys(expected);
  return Object.keys(actual).length === keys.length &&
    keys.every(key => Object.hasOwn(actual, key) && matches(actual[key], expected[key]));
}

function allowedKeys(value, names) {
  requireValid(record(value) && Object.keys(value).every(key => names.includes(key)));
}

function tokenString(value) {
  return typeof value === 'string' && value.length > 0 && value.length <= MAX_TOKEN_LENGTH;
}

function build(data) {
  allowedKeys(data, [
    'version', 'normalizer', 'pre_tokenizer', 'model', 'added_tokens',
    'truncation', 'padding', 'post_processor', 'decoder',
  ]);
  requireValid((data.version === undefined || data.version === '1.0') &&
    data.padding == null && data.truncation == null);

  const profile = Object.keys(profiles).find(name =>
    matches(data.normalizer, profiles[name].normalizer) &&
    matches(data.pre_tokenizer, profiles[name].pre_tokenizer));
  requireValid(profile !== undefined);

  // Encoding raw text skips the post-processor and never invokes the decoder.
  const model = data.model;
  allowedKeys(model, [
    'type', 'vocab', 'merges', 'dropout', 'unk_token', 'fuse_unk', 'byte_fallback',
    'continuing_subword_prefix', 'end_of_word_suffix', 'ignore_merges',
  ]);
  requireValid(model.type === 'BPE' && (model.dropout == null || model.dropout === 0) &&
    model.unk_token == null && (model.fuse_unk === undefined || model.fuse_unk === false) &&
    (model.byte_fallback === undefined || model.byte_fallback === false) &&
    (model.continuing_subword_prefix == null || model.continuing_subword_prefix === '') &&
    (model.end_of_word_suffix == null || model.end_of_word_suffix === '') &&
    (model.ignore_merges === undefined ? false : model.ignore_merges) === (profile === 'glimmer'));

  const dictionary = model.vocab;
  requireValid(record(dictionary));
  const keys = Object.keys(dictionary);
  requireValid(keys.length > 0 && keys.length <= MAX_VOCAB);
  const vocab = new Array(keys.length);
  for (const token of keys) {
    const id = dictionary[token];
    requireValid(tokenString(token) && Number.isInteger(id) && id >= 0 &&
      id < vocab.length && !Object.hasOwn(vocab, id));
    vocab[id] = token;
  }

  requireValid(Array.isArray(model.merges) && model.merges.length <= MAX_MERGES);
  const merges = new Array(model.merges.length * 3);
  const seenPairs = new Set();
  let offset = 0;
  for (const pair of model.merges) {
    let left;
    let right;
    if (typeof pair === 'string') {
      requireValid(pair.length <= MAX_TOKEN_LENGTH + 1);
      const space = pair.indexOf(' ');
      requireValid(space > 0 && space === pair.lastIndexOf(' '));
      left = pair.slice(0, space);
      right = pair.slice(space + 1);
    } else {
      requireValid(Array.isArray(pair) && pair.length === 2);
      [left, right] = pair;
    }
    requireValid(tokenString(left) && tokenString(right) &&
      left.length + right.length <= MAX_TOKEN_LENGTH &&
      Object.hasOwn(dictionary, left) && Object.hasOwn(dictionary, right));
    const target = left + right;
    requireValid(Object.hasOwn(dictionary, target));
    const leftID = dictionary[left];
    const rightID = dictionary[right];
    const pairKey = leftID * vocab.length + rightID;
    requireValid(!seenPairs.has(pairKey));
    seenPairs.add(pairKey);
    merges[offset++] = leftID;
    merges[offset++] = rightID;
    merges[offset++] = dictionary[target];
  }

  const rows = data.added_tokens === undefined ? [] : data.added_tokens;
  requireValid(Array.isArray(rows) && rows.length <= MAX_ADDED);
  const contents = new Set();
  const ids = new Set();
  const added = [];
  for (const row of rows) {
    allowedKeys(row, ['id', 'content', 'single_word', 'lstrip', 'rstrip', 'normalized', 'special']);
    const { id, content, single_word, lstrip, rstrip, normalized, special } = row;
    requireValid(tokenString(content) && Number.isSafeInteger(id) && id >= 0 &&
      id <= 0x7fffffff && single_word === false && normalized === false &&
      typeof lstrip === 'boolean' && typeof rstrip === 'boolean' &&
      typeof special === 'boolean' && !contents.has(content) && !ids.has(id));
    if (Object.hasOwn(dictionary, content)) {
      requireValid(dictionary[content] === id);
    } else {
      requireValid(id >= vocab.length);
    }
    contents.add(content);
    ids.add(id);
    added.push([content, id, lstrip, rstrip]);
  }

  const encode = compile({ version: 1, profile, vocab, merges, added });
  requireValid(typeof encode === 'function');
  return function tokenize(text) {
    if (typeof text !== 'string' || text.length > MAX_TEXT_LENGTH) {
      throw new Error('Invalid tokenizer input');
    }
    try {
      return encode(text);
    } catch {
      throw new Error('Tokenization failed');
    }
  };
}

export function compileLocal(bytes) {
  try {
    requireValid(bytes instanceof Uint8Array && bytes.byteLength <= MAX_BYTES);
    const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    return build(readStrict(text, MAX_BYTES));
  } catch {
    throw new Error('Unsupported tokenizer');
  }
}
