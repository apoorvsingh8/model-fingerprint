import {plan} from './adaptive.mjs';

const required = ['version', 'reference', 'set', 'counts'];
const allowed = new Set([...required, 'adaptive', 'templates']);
const fields = ['multi', 'prefill', 'repeat', 'system', 'tools', 'user'];

function invalid() {
  throw new TypeError('Invalid evidence');
}

function readJSON(text) {
  if (typeof text !== 'string' || text.length > 65536 ||
      new TextEncoder().encode(text).length > 65536) invalid();

  let pos = 0;
  const whitespace = /[ \t\r\n]*/y;
  const quoted = /"(?:[^"\\\u0000-\u001f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/y;
  const integer = /-?(?:0|[1-9][0-9]*)/y;

  function scan(pattern) {
    pattern.lastIndex = pos;
    const match = pattern.exec(text);
    if (!match) invalid();
    pos = pattern.lastIndex;
    return match[0];
  }

  function take(token) {
    scan(whitespace);
    if (!text.startsWith(token, pos)) return false;
    pos += token.length;
    return true;
  }

  function value(depth) {
    if (depth > 3) invalid();
    if (take('{')) {
      const object = {};
      if (take('}')) return object;
      do {
        scan(whitespace);
        const key = JSON.parse(scan(quoted));
        if (Object.hasOwn(object, key) || !take(':')) invalid();
        Object.defineProperty(object, key, {
          value: value(depth + 1), enumerable: true, writable: true, configurable: true
        });
      } while (take(','));
      if (!take('}')) invalid();
      return object;
    }
    if (take('[')) {
      const array = [];
      if (take(']')) return array;
      do {
        array.push(value(depth + 1));
      } while (take(','));
      if (!take(']')) invalid();
      return array;
    }
    if (text[pos] === '"') return JSON.parse(scan(quoted));
    if (take('true')) return true;
    if (take('null')) return null;
    const number = Number(scan(integer));
    if (!Number.isSafeInteger(number)) invalid();
    return number;
  }

  const result = value(0);
  scan(whitespace);
  if (pos !== text.length) invalid();
  return result;
}

function record(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function count(value) {
  return Number.isSafeInteger(value) && value >= 0 && value <= 1e9;
}

function verifyTrace(row, ref) {
  const observations = [];
  const seen = new Set();
  for (;;) {
    const {status, slot} = plan(ref, row.set, row.counts[0], observations);
    if (status === 'matched' || status === 'unknown') break;
    if (status !== 'next' || !Number.isInteger(slot) || slot < 0 || slot >= 12 ||
        seen.has(slot) || row.counts[slot + 1] === null) invalid();
    seen.add(slot);
    observations.push({slot, count: row.counts[slot + 1]});
  }
  if (row.counts.slice(1).some((n, slot) => (n !== null) !== seen.has(slot))) invalid();
}

export function parseEvidence(text, ref) {
  const row = readJSON(text);
  if (!record(row) || !required.every(key => Object.hasOwn(row, key)) ||
      Object.keys(row).some(key => !allowed.has(key))) invalid();
  if (row.version !== 1 || typeof row.reference !== 'string' || row.reference !== ref.version ||
      !Number.isInteger(row.set) || row.set < 0 || row.set >= 50) invalid();

  const adaptive = Object.hasOwn(row, 'adaptive');
  if (adaptive && row.adaptive !== true) invalid();
  if (!Array.isArray(row.counts) || row.counts.length !== 13 || !count(row.counts[0]) ||
      row.counts.slice(1).some(n => !count(n) && !(adaptive && n === null))) invalid();

  if (Object.hasOwn(row, 'templates')) {
    if (!Array.isArray(row.templates) || row.templates.length !== 2) invalid();
    for (const variant of row.templates) {
      if (!record(variant) || Object.keys(variant).length !== fields.length) invalid();
      for (const field of fields) {
        if (!Object.hasOwn(variant, field)) invalid();
        const optional = field === 'prefill' || field === 'tools';
        if (!count(variant[field]) && !(optional && variant[field] === null)) invalid();
      }
    }
    for (const field of ['prefill', 'tools']) {
      if ((row.templates[0][field] === null) !== (row.templates[1][field] === null)) invalid();
    }
  }
  if (adaptive) verifyTrace(row, ref);
  return row;
}

export function summarize(row, ref) {
  const slots = ref.sets[row.set];
  const measured = row.counts.slice(1);
  const observed = measured.filter(n => n !== null).length;
  const stable = !row.templates || row.templates.every(v => v.user === v.repeat);
  let best = null;
  for (const group of ref.groups) {
    let exact = 0;
    let error = 0;
    for (let slot = 0; slot < measured.length; slot++) {
      if (measured[slot] === null) continue;
      const difference = measured[slot] - row.counts[0] - group.values[slots[slot]];
      if (difference === 0) exact++;
      error += Math.abs(difference);
    }
    if (!best || exact > best.exact || (exact === best.exact && error < best.error)) {
      best = {name: group.name, exact, error};
    }
  }
  return {
    group: best && best.exact >= 9 ? best.name : null,
    exact: best?.exact ?? 0,
    error: best?.error ?? 0,
    observed,
    stable
  };
}

export function compareEvidence(a, b, ref) {
  const changed_slots = [];
  const changed_templates = [];
  const result = status => ({status, changed_slots, changed_templates});
  if (a.set !== b.set || a.adaptive !== b.adaptive || Boolean(a.templates) !== Boolean(b.templates)) {
    return result('insufficient evidence');
  }
  if (a.templates) {
    for (const field of ['prefill', 'tools']) {
      if ((a.templates[0][field] === null) !== (b.templates[0][field] === null)) {
        return result('insufficient evidence');
      }
    }
    for (let i = 0; i < a.templates.length; i++) {
      for (const field of fields) {
        if (a.templates[i][field] !== b.templates[i][field]) changed_templates.push([i, field]);
      }
    }
  }
  for (let i = 0; i < a.counts.length; i++) {
    if (a.counts[i] !== b.counts[i]) changed_slots.push(i);
  }
  if (changed_slots.length || changed_templates.length) return result('review recommended');
  const summary = summarize(a, ref);
  return result(summary.stable && summary.group !== null ? 'no change' : 'insufficient evidence');
}
