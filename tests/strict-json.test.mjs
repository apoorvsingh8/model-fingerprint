import test from 'node:test';
import assert from 'node:assert/strict';
import { readStrict } from '../site/strict-json.mjs';

test('accepts JSON values and surrounding JSON whitespace', () => {
  assert.deepEqual(readStrict(' \t\r\n[null,true,false,0,-1.25,2e3] \n'),
    [null, true, false, 0, -1.25, 2000]);
  assert.equal(readStrict('null'), null);
  assert.equal(readStrict(String.raw`"\"\\\/\b\f\n\r\t\u0041"`), '"\\/\b\f\n\r\tA');
  assert.equal(readStrict('{"a":1,"b":{"a":2}}').b.a, 2);
});

test('counts UTF-8 bytes including quotes and whitespace', () => {
  const text = ' "é😀" ';
  assert.equal(readStrict(text, 10), 'é😀');
  assert.throws(() => readStrict(text, 9));
  assert.equal(readStrict('0', 1), 0);
  assert.throws(() => readStrict('0', 0));
});

test('enforces the inclusive default and maximum byte limits', () => {
  const text = '0'.padEnd(65536);
  assert.equal(readStrict(text), 0);
  assert.throws(() => readStrict(text + ' '));
  assert.equal(readStrict(text + ' ', 65537), 0);
  const limit = 32 * 1024 * 1024;
  assert.equal(readStrict('0'.padEnd(limit), limit), 0);
  assert.throws(() => readStrict('0'.padEnd(limit + 1), limit));
  assert.throws(() => readStrict('0', limit + 1));
});

test('rejects duplicate decoded keys within each object', () => {
  for (const text of [
    '{"a":1,"a":2}', '{"":0,"":1}', '{"x":{"a":1,"\\u0061":2}}',
    '{"😀":1,"\\ud83d\\ude00":2}', '{"__proto__":1,"__proto__":2}',
  ]) assert.throws(() => readStrict(text), text);
  assert.equal(readStrict('[{"a":1},{"a":2}]')[1].a, 2);
});

test('rejects incomplete JSON, trailing content and invalid syntax', () => {
  for (const text of [
    '', ' \n', 'true false', '{}[]', '0x1', 'null!', '[]/*comment*/',
    '[1,]', '{"a":1,}', '{a:1}', '[1 2]', '{"a":', '01', '+1', '.5', '1.', '1e',
  ]) assert.throws(() => readStrict(text), text);
});

test('rejects malformed strings and unpaired surrogates in keys and values', () => {
  for (const text of [
    '"open', '"end\\', '"\\x41"', '"\\u123"', '"\\uZZZZ"', '"a\nb"', '"\0"',
    '"\\ud800"', '"\\udfff"', '"\\ud800A"', '"\\udc00\\ud800"',
    '"\ud800"', '"\udfff"', '{"\\ud800":1}', '{"\udc00":1}',
  ]) assert.throws(() => readStrict(text), JSON.stringify(text));
  assert.equal(readStrict('"\\ud83d\\ude00"'), '😀');
  assert.equal(readStrict('{"😀":1}')['😀'], 1);
});

test('accepts safe integer endpoints and rejects unsafe or nonfinite values', () => {
  for (const n of [Number.MIN_SAFE_INTEGER, Number.MAX_SAFE_INTEGER])
    assert.equal(readStrict(String(n)), n);
  for (const text of ['9007199254740992', '-9007199254740992', '9007199254740993',
    '1e20', '1e309', '-1e309', 'NaN', 'Infinity', '-Infinity'])
    assert.throws(() => readStrict(text), text);
});

test('counts nested arrays and objects together up to depth 32', () => {
  const nested = n => '{"a":['.repeat(n) + '0' + ']}'.repeat(n);
  assert.doesNotThrow(() => readStrict(nested(16)));
  assert.throws(() => readStrict('[' + nested(16) + ']'));
});

test('keeps __proto__ as own data without prototype pollution', () => {
  const obj = readStrict('{"__proto__":{"strictJsonProbe":42},"constructor":1}');
  assert.ok([null, Object.prototype].includes(Object.getPrototypeOf(obj)));
  const desc = Object.getOwnPropertyDescriptor(obj, '__proto__');
  assert.equal(desc?.value?.strictJsonProbe, 42);
  assert.equal(desc.enumerable, true);
  assert.equal(obj.constructor, 1);
  assert.equal(obj.strictJsonProbe, undefined);
  assert.equal(Object.hasOwn(Object.prototype, 'strictJsonProbe'), false);
});
