import { plan } from './adaptive.mjs';

const SLOTS = 12;
const LIMIT = 1_000_000_000;

function decimal(token, message) {
  if (!/^(?:0|[1-9][0-9]{0,9})$/.test(token)) throw new Error(message);
  const value = Number(token);
  if (value > LIMIT) throw new Error(message);
  return value;
}

export function parseAdaptive(text, ref) {
  if (typeof text !== 'string') throw new TypeError('Expected a report string');
  const line = text.trim();
  if (/[\r\n\u0085\u2028\u2029]/u.test(line)) throw new Error('Expected a single report line');

  const [command, version, setField, baseField, ...fields] = line.split(/[ \t]+/);
  if (command !== 'IDENTIFY' || version !== 'v2') throw new Error('Expected IDENTIFY v2');

  const prefix = `set=${ref.version}-`;
  if (!setField?.startsWith(prefix)) throw new Error('Expected the reference set version');
  const index = decimal(setField.slice(prefix.length), 'Invalid set index');
  if (index >= ref.sets.length) throw new Error('Unknown set index');
  if (!baseField?.startsWith('base=')) throw new Error('Expected base count');
  const base = decimal(baseField.slice(5), 'Invalid base count');

  const observations = [];
  const seen = new Set();
  let decision = plan(ref, index, base, observations);
  for (const field of fields) {
    if (decision.status !== 'next') throw new Error('Extra observation after terminal decision');
    const match = /^p(0[1-9]|1[0-2])=(.*)$/u.exec(field);
    if (!match) throw new Error('Expected a probe count for p01 through p12');
    const slot = Number(match[1]) - 1;
    const count = decimal(match[2], 'Invalid probe count');
    if (seen.has(slot)) throw new Error('Duplicate probe observation');
    if (slot !== decision.slot) throw new Error('Probe observations are out of order');
    seen.add(slot);
    observations.push({ slot, count });
    decision = plan(ref, index, base, observations);
  }
  if (decision.status === 'next') throw new Error('Missing requested probe observation');
  return { index, base, observations, decision };
}

export function evidence(ref, parsed) {
  const { index, base, observations, decision } = parsed;
  const { status, requests, group: leader } = decision;
  const observed = observations.length;
  const partial = observed < SLOTS;
  const groups = new Map(ref.groups.map(group => [group.name, group]));
  const rows = decision.rows.map(row => ({
    ...row,
    models: groups.get(row.name).models.map(model =>
      typeof model === 'string' ? model : model.repo
    )
  }));

  const ties = [];
  if (status === 'matched' && !partial) {
    const first = rows[0];
    const equal = rows.filter(row => row.exact === first.exact && row.error === first.error);
    if (equal.length > 1) ties.push(...equal.map(row => row.name));
  }

  const signals = [];
  const unknowns = [];
  if (status === 'matched') {
    const values = groups.get(leader).values;
    for (const { slot, count } of observations) {
      const delta = count - base;
      const expected = values[ref.sets[index][slot]];
      signals.push({
        name: `p${String(slot + 1).padStart(2, '0')}`,
        state: delta === expected ? 'match' : 'conflict',
        detail: `Observed delta ${delta}. Expected delta for ${leader} is ${expected}.`
      });
    }
  } else {
    signals.push({
      name: 'Group match threshold',
      state: 'conflict',
      detail: `The highest possible exact count is ${rows[0].upper}. A match requires 9 of 12.`
    });
    unknowns.push('The observations do not identify a reference group.');
  }

  if (partial) unknowns.push(`${SLOTS - observed} probe deltas remain unobserved.`);
  if (ties.length) unknowns.push('The scoring rules leave these groups tied. Probe details use the first tied group for comparison.');
  unknowns.push('The individual model repository is undetermined.');

  for (const [name, detail] of [
    ['Added tokens', 'Added-token configuration was not measured.'],
    ['Template', 'The chat template was not measured.'],
    ['Behavior', 'Model behavior was not measured.']
  ]) {
    signals.push({ name, state: 'unavailable', detail });

  }

  return { status, leader, ties, observed, requests, partial, rows, signals, unknowns };
}
