import test from 'node:test';
import assert from 'node:assert/strict';
import { compareTemplates } from '../site/templates.mjs';

const probes = ['user', 'system', 'multi', 'prefill', 'tools'];

function observed() {
  return [
    { user: 10, repeat: 10, system: 14, multi: 23, prefill: 12, tools: 35 },
    { user: 17, repeat: 17, system: 24, multi: 39, prefill: 20, tools: 51 },
  ];
}

function candidate(repo = 'org/model', offset = 0) {
  return {
    repo,
    revision: 'a'.repeat(40),
    status: 'ready',
    variants: observed().map(variant =>
      Object.fromEntries(probes.map(key => [
        key,
        {
          status: 'ok',
          count: variant[key] - offset,
          delta: key === 'user' ? 0 : variant[key] - variant.user,
        },
      ])),
    ),
  };
}

function row(repo, state, offset, compared, conflicts = []) {
  return { repo, state, offset, compared, conflicts };
}

function emptyResult(status) {
  return { status, matches: [], rows: [] };
}

function deepFreeze(value) {
  if (value !== null && typeof value === 'object') {
    for (const child of Object.values(value)) deepFreeze(child);
    Object.freeze(value);
  }
  return value;
}

test('exact match reports only the contracted fields and counts each user once', () => {
  assert.deepEqual(compareTemplates([candidate()], observed()), {
    status: 'unique',
    matches: ['org/model'],
    rows: [row('org/model', 'compatible', 0, 10)],
  });
});

test('positive and negative constant residuals tie in catalog order regardless of delta', () => {
  const first = candidate('org/z', -11);
  const second = candidate('org/a', 10);
  for (const variant of first.variants) {
    for (const key of probes) variant[key].delta = null;
  }
  second.variants[1].tools.delta = -999;
  assert.deepEqual(compareTemplates([first, second], observed()), {
    status: 'tie',
    matches: ['org/z', 'org/a'],
    rows: [
      row('org/z', 'compatible', -11, 10),
      row('org/a', 'compatible', 10, 10),
    ],
  });
});

test('each residual is checked against the first user, including the second user', () => {
  const ref = candidate('org/shift', 3);
  for (const key of probes) ref.variants[1][key].count += 1;
  assert.deepEqual(compareTemplates([ref], observed()), {
    status: 'none',
    matches: [],
    rows: [
      row('org/shift', 'conflict', null, 10, [
        '1:user', '1:system', '1:multi', '1:prefill', '1:tools',
      ]),
    ],
  });
});

test('all conflicting probes are reported even when stored deltas still agree', () => {
  const first = candidate('org/first');
  const second = candidate('org/second', -2);
  first.variants[0].system.count += 1;
  first.variants[0].tools.count -= 2;
  first.variants[1].prefill.count += 3;
  second.variants[1].multi.count -= 1;
  assert.deepEqual(compareTemplates([first, second], observed()), {
    status: 'none',
    matches: [],
    rows: [
      row('org/first', 'conflict', null, 10, ['0:system', '0:tools', '1:prefill']),
      row('org/second', 'conflict', null, 10, ['1:multi']),
    ],
  });
});

test('two shared nonuser kinds suffice and one-sided observations still count', () => {
  const input = observed();
  input[0].system = null;
  input[1].multi = null;
  const ref = candidate('org/sparse', 4);
  ref.variants[0].system = { status: 'unavailable', count: null, delta: null };
  ref.variants[1].multi.count = 999;
  assert.deepEqual(compareTemplates([ref], input), {
    status: 'unique',
    matches: ['org/sparse'],
    rows: [row('org/sparse', 'compatible', 4, 8)],
  });

  ref.variants[0].multi.count += 1;
  assert.deepEqual(compareTemplates([ref], input), {
    status: 'none',
    matches: [],
    rows: [row('org/sparse', 'conflict', null, 8, ['0:multi'])],
  });
});

test('exactly two shared kinds and no other nonuser observations are sufficient', () => {
  const input = observed();
  for (const variant of input) {
    variant.prefill = null;
    variant.tools = null;
  }
  assert.deepEqual(compareTemplates([candidate()], input), {
    status: 'unique',
    matches: ['org/model'],
    rows: [row('org/model', 'compatible', 0, 6)],
  });
});

test('coverage requires two distinct nonuser kinds in the intersection', () => {
  for (const [left, right] of [
    [[], []],
    [['system'], ['system']],
    [['system', 'multi'], ['prefill', 'tools']],
    [['system', 'multi', 'tools'], ['multi', 'prefill']],
    [['system', 'multi', 'prefill', 'tools'], ['tools']],
  ]) {
    const input = observed();
    for (const [index, present] of [left, right].entries()) {
      for (const key of probes.slice(1)) {
        if (!present.includes(key)) input[index][key] = null;
      }
    }
    assert.deepEqual(compareTemplates([candidate()], input), emptyResult('insufficient'));
  }
});

test('null user or repeat in either variant prevents comparison', () => {
  for (const index of [0, 1]) {
    for (const key of ['user', 'repeat']) {
      const input = observed();
      input[index][key] = null;
      assert.deepEqual(compareTemplates([candidate()], input), emptyResult('insufficient'));
    }
  }
});

test('unequal controls in either variant yield unstable with no rows', () => {
  for (const index of [0, 1]) {
    const input = observed();
    input[index].repeat += 1;
    assert.deepEqual(compareTemplates([candidate()], input), emptyResult('unstable'));
  }
});

test('non-ready references never contribute evidence or matches', () => {
  const catalog = ['unsupported', 'unavailable', 'incomplete'].map(status => ({
    ...candidate(`org/${status}`),
    status,
    variants: status === 'incomplete' ? candidate().variants : [],
  }));
  assert.deepEqual(compareTemplates(catalog, observed()), {
    status: 'insufficient',
    matches: [],
    rows: [
      row('org/unsupported', 'insufficient', null, 0),
      row('org/unavailable', 'insufficient', null, 0),
      row('org/incomplete', 'insufficient', null, 0),
    ],
  });
});

test('non-ok evidence is missing even when a numeric count is present', () => {
  for (const status of ['unavailable', 'ignored', 'unstable']) {
    const ref = candidate();
    ref.variants[1].tools = { status, count: 999, delta: null };
    assert.deepEqual(compareTemplates([ref], observed()), {
      status: 'insufficient',
      matches: [],
      rows: [row('org/model', 'insufficient', null, 9)],
    });
  }
});

test('null reference counts cannot be used as zero or inferred from deltas', () => {
  const ref = candidate();
  ref.variants[0].system.count = null;
  ref.variants[1].user.count = null;
  assert.deepEqual(compareTemplates([ref], observed()), {
    status: 'insufficient',
    matches: [],
    rows: [row('org/model', 'insufficient', null, 8)],
  });
});

test('missing first user evidence prevents a compatible result', () => {
  const ref = candidate('org/missing', -5);
  ref.variants[0].user = { status: 'unavailable', count: null, delta: null };
  assert.deepEqual(compareTemplates([ref], observed()), {
    status: 'insufficient',
    matches: [],
    rows: [row('org/missing', 'insufficient', null, 9)],
  });
});

test('missing evidence for a one-sided observation prevents full eligibility', () => {
  const input = observed();
  input[1].tools = null;
  const ref = candidate();
  ref.variants[0].tools = { status: 'ignored', count: null, delta: null };
  assert.deepEqual(compareTemplates([ref], input), {
    status: 'insufficient',
    matches: [],
    rows: [row('org/model', 'insufficient', null, 8)],
  });
});

test('a comparable conflict takes precedence over missing evidence in the same row', () => {
  const ref = candidate();
  ref.variants[0].multi = { status: 'ignored', count: null, delta: null };
  ref.variants[1].system.count += 2;
  ref.variants[1].tools = { status: 'unstable', count: null, delta: null };
  assert.deepEqual(compareTemplates([ref], observed()), {
    status: 'none',
    matches: [],
    rows: [row('org/model', 'conflict', null, 8, ['1:system'])],
  });
});

test('mixed conflict and insufficient rows give insufficient until a compatible row exists', () => {
  const bad = candidate('org/bad');
  bad.variants[0].prefill.count += 1;
  const missing = candidate('org/missing');
  missing.variants[1].multi = { status: 'unavailable', count: null, delta: null };
  const rows = [
    row('org/bad', 'conflict', null, 10, ['0:prefill']),
    row('org/missing', 'insufficient', null, 9),
  ];
  assert.deepEqual(compareTemplates([bad, missing], observed()), {
    status: 'insufficient',
    matches: [],
    rows,
  });
  assert.deepEqual(compareTemplates([bad, missing, candidate('org/good', 2)], observed()), {
    status: 'unique',
    matches: ['org/good'],
    rows: [...rows, row('org/good', 'compatible', 2, 10)],
  });
});

test('zero and one billion are valid observed counts, including controls', () => {
  const input = observed();
  const ref = candidate();
  for (const [index, value] of [0, 1_000_000_000].entries()) {
    input[index].repeat = value;
    for (const key of probes) {
      input[index][key] = value;
      ref.variants[index][key] = { status: 'ok', count: value, delta: 0 };
    }
  }
  assert.deepEqual(compareTemplates([ref], input), {
    status: 'unique',
    matches: ['org/model'],
    rows: [row('org/model', 'compatible', 0, 10)],
  });
  ref.variants[0].tools.count = 1;
  assert.deepEqual(compareTemplates([ref], input), {
    status: 'none',
    matches: [],
    rows: [row('org/model', 'conflict', null, 10, ['0:tools'])],
  });
});

test('malformed observed containers and missing fields throw TypeError', () => {
  const [first, second] = observed();
  const malformed = [
    undefined, null, false, 'invalid', {}, [], [first], [first, second, first],
    [null, second], [first, null], [[], second], [first, 17], [first, {}],
    { 0: first, 1: second, length: 2 }, new Array(2),
  ];
  for (const input of malformed) {
    assert.throws(() => compareTemplates([candidate()], input), TypeError);
  }
  for (const index of [0, 1]) {
    for (const key of [...probes, 'repeat']) {
      const input = observed();
      delete input[index][key];
      assert.throws(() => compareTemplates([candidate()], input), TypeError);
    }
  }
});

test('every observed field rejects invalid numbers and nonnumeric values with a static TypeError', () => {
  const invalid = [
    -1, 0.5, 1_000_000_001, Number.MAX_SAFE_INTEGER + 1,
    NaN, Infinity, -Infinity, undefined, true, false, '123', 'private-input-7382',
    10n, [], {}, Symbol('private-input-7382'),
  ];
  let message;
  for (const index of [0, 1]) {
    for (const key of [...probes, 'repeat']) {
      for (const value of invalid) {
        const input = observed();
        input[index][key] = value;
        assert.throws(() => compareTemplates([candidate()], input), error => {
          assert.ok(error instanceof TypeError);
          message ??= error.message;
          assert.equal(error.message, message);
          assert.doesNotMatch(error.message, /private-input-7382/);
          return true;
        });
      }
    }
  }
});

test('malformed observations are rejected even when controls would prevent comparison', () => {
  for (const control of [null, 11]) {
    const input = observed();
    input[0].repeat = control;
    input[1].tools = -1;
    assert.throws(() => compareTemplates([candidate()], input), TypeError);
  }
});

test('empty catalog, empty repo and duplicate repo across revisions are rejected', () => {
  const duplicate = {
    ...candidate('org/model'),
    revision: 'b'.repeat(40),
    status: 'unsupported',
    variants: [],
  };
  for (const catalog of [[], [candidate('')], [candidate(), duplicate]]) {
    assert.throws(() => compareTemplates(catalog, observed()));
  }
});

test('comparison preserves deeply frozen inputs and produces repeatable results', () => {
  const input = observed();
  input[0].tools = null;
  const ref = candidate('org/other');
  ref.variants[1].system.count += 1;
  const catalog = [candidate('org/z', -4), ref, candidate('org/a', 2)];
  const originalCatalog = structuredClone(catalog);
  const originalInput = structuredClone(input);
  deepFreeze(catalog);
  deepFreeze(input);
  const expected = {
    status: 'tie',
    matches: ['org/z', 'org/a'],
    rows: [
      row('org/z', 'compatible', -4, 9),
      row('org/other', 'conflict', null, 9, ['1:system']),
      row('org/a', 'compatible', 2, 9),
    ],
  };
  assert.deepEqual(compareTemplates(catalog, input), expected);
  assert.deepEqual(compareTemplates(catalog, input), expected);
  assert.deepEqual(catalog, originalCatalog);
  assert.deepEqual(input, originalInput);
});
