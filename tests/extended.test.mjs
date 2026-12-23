import test from 'node:test';
import assert from 'node:assert/strict';
import { classify } from '../site/extended.mjs';

const hash = index => index.toString(16).padStart(64, '0');

function available(...pairs) {
  return { encoder_status: 'available', selected_deltas: pairs };
}

function missing(count) {
  return {
    encoder_status: 'asset_missing',
    selected_deltas: Array(count).fill(null),
  };
}

function sample(probe, base = 10, control = 10) {
  return { base, control, probe };
}

function repeat(value) {
  return [{ ...value }, { ...value }];
}

function observation(index, left, right) {
  return {
    hash: hash(index),
    carriers: [repeat(left), repeat(right)],
  };
}

function measured(index, left, right) {
  return observation(index, sample(10 + left), sample(10 + right));
}

function fixture() {
  return {
    group: {
      selected_count: 2,
      selected_marker_hashes: [hash(0), hash(1)],
      members: [
        available([1, 2], [3, 4]),
        available([5, 6], [3, 4]),
        available([1, 2], [7, 8]),
      ],
    },
    observations: [measured(0, 1, 2), measured(1, 3, 4)],
  };
}

function row(index, status, deltas = null) {
  return { hash: hash(index), status, deltas };
}

function check(group, observations, rows, candidates, decision) {
  assert.deepStrictEqual(classify(group, observations), {
    rows,
    candidates,
    decision,
  });
}

function invalid(group, observations) {
  check(group, observations, [], [], 'inconclusive');
}

const malformed = [
  ['null group', f => { f.group = null; }],
  ['array group', f => { f.group = []; }],
  ['missing count', f => { delete f.group.selected_count; }],
  ['negative count', f => { f.group.selected_count = -1; }],
  ['fractional count', f => { f.group.selected_count = 1.5; }],
  ['string count', f => { f.group.selected_count = '2'; }],
  ['unsafe count', f => { f.group.selected_count = Number.MAX_SAFE_INTEGER + 1; }],
  ['wrong marker count', f => { f.group.selected_count = 1; }],
  ['missing hashes', f => { delete f.group.selected_marker_hashes; }],
  ['duplicate hashes', f => {
    f.group.selected_marker_hashes[1] = hash(0);
    f.observations[1].hash = hash(0);
  }],
  ...['a'.repeat(63), 'a'.repeat(65), 'A'.repeat(64), 'g'.repeat(64),
    'a'.repeat(63) + '\n', null, 42].map(value => [
    `invalid marker hash ${JSON.stringify(value)}`,
    f => {
      f.group.selected_marker_hashes[0] = value;
      f.observations[0].hash = value;
    },
  ]),
  ['missing members', f => { delete f.group.members; }],
  ['empty members', f => { f.group.members = []; }],
  ['single member', f => { f.group.members.length = 1; }],
  ['null member', f => { f.group.members[1] = null; }],
  ['array member', f => { f.group.members[1] = []; }],
  ['missing encoder status', f => { delete f.group.members[0].encoder_status; }],
  ['unknown encoder status', f => { f.group.members[0] = {encoder_status: 'availble', selected_deltas: null}; }],
  ['blank encoder status', f => { f.group.members[0] = { encoder_status: ' \t' }; }],
  ['non-string encoder status', f => { f.group.members[0] = { encoder_status: 1 }; }],
  ['missing available deltas', f => { delete f.group.members[0].selected_deltas; }],
  ['short delta list', f => { f.group.members[0].selected_deltas.pop(); }],
  ['long delta list', f => { f.group.members[0].selected_deltas.push([1, 2]); }],
  ['null available pair', f => { f.group.members[0].selected_deltas[0] = null; }],
  ['short pair', f => { f.group.members[0].selected_deltas[0] = [1]; }],
  ['long pair', f => { f.group.members[0].selected_deltas[0] = [1, 2, 3]; }],
  ['unavailable member with measured deltas', f => {
    f.group.members[1].encoder_status = 'asset_missing';
  }],
  ['unavailable member with short null list', f => { f.group.members[1] = missing(1); }],
  ['unavailable member with mixed deltas', f => {
    f.group.members[1] = missing(2);
    f.group.members[1].selected_deltas[1] = [3, 4];
  }],
  ['null observations', f => { f.observations = null; }],
  ['short observations', f => { f.observations.pop(); }],
  ['long observations', f => { f.observations.push(measured(2, 1, 2)); }],
  ['reordered observations', f => { f.observations.reverse(); }],
  ['wrong observation hash', f => { f.observations[1].hash = hash(2); }],
  ['null observation', f => { f.observations[0] = null; }],
  ['missing carriers', f => { delete f.observations[0].carriers; }],
  ['one carrier', f => { f.observations[0].carriers.pop(); }],
  ['three carriers', f => { f.observations[0].carriers.push(repeat(sample(11))); }],
  ['one repeat', f => { f.observations[0].carriers[0].pop(); }],
  ['three repeats', f => { f.observations[0].carriers[0].push(sample(11)); }],
  ['null sample', f => { f.observations[1].carriers[1][1] = null; }],
  ['array sample', f => { f.observations[1].carriers[1][1] = []; }],
  ['sparse hashes', f => { delete f.group.selected_marker_hashes[0]; }],
  ['sparse members', f => { delete f.group.members[1]; }],
  ['sparse delta list', f => { delete f.group.members[1].selected_deltas[0]; }],
  ['sparse delta pair', f => { delete f.group.members[1].selected_deltas[0][1]; }],
  ['sparse unavailable deltas', f => {
    f.group.members[1] = missing(2);
    delete f.group.members[1].selected_deltas[0];
  }],
  ['sparse observations', f => { delete f.observations[1]; }],
  ['sparse carriers', f => { delete f.observations[1].carriers[0]; }],
  ['sparse repeats', f => { delete f.observations[1].carriers[0][1]; }],
  ['inherited repeat in a sparse array', f => {
    const repeats = f.observations[0].carriers[0];
    const prototype = Object.create(Array.prototype);
    prototype[1] = repeats[1];
    delete repeats[1];
    Object.setPrototypeOf(repeats, prototype);
  }],
];

for (const [name, mutate] of malformed) {
  test(`malformed input returns an empty result for ${name}`, () => {
    const f = fixture();
    mutate(f);
    invalid(f.group, f.observations);
  });
}

for (const value of [null, undefined, '1', true, 1.5, NaN, Infinity,
  Number.MAX_SAFE_INTEGER + 1, Number.MIN_SAFE_INTEGER - 1]) {
  test(`invalid expected delta ${String(value)} invalidates the group`, () => {
    const { group, observations } = fixture();
    group.members[2].selected_deltas[1][0] = value;
    invalid(group, observations);
  });
}

for (const field of ['base', 'control', 'probe']) {
  for (const value of [undefined, -1, 0.5, '1', false, NaN, Infinity,
    Number.MAX_SAFE_INTEGER + 1, 'REJECTED', ...(field === 'probe' ? [] : ['rejected'])]) {
    test(`invalid ${field} value ${String(value)} invalidates all observations`, () => {
      const { group, observations } = fixture();
      observations[1].carriers[1][1][field] = value;
      invalid(group, observations);
    });
  }

  test(`omitted ${field} invalidates the sample`, () => {
    const { group, observations } = fixture();
    delete observations[0].carriers[0][0][field];
    invalid(group, observations);
  });

  test(`stable null ${field} leaves the row inconclusive`, () => {
    const { group, observations } = fixture();
    for (const value of observations[0].carriers[0]) value[field] = null;
    check(group, observations, [
      row(0, 'inconclusive'),
      row(1, 'observable', [3, 4]),
    ], [0, 1], 'ambiguous');
  });

  for (const carrier of [0, 1]) {
    test(`unstable ${field} on carrier ${carrier} discards the entire row`, () => {
      const { group, observations } = fixture();
      observations[1].carriers[carrier][1][field] += 1;
      check(group, observations, [
        row(0, 'observable', [1, 2]),
        row(1, 'inconclusive'),
      ], [0, 2], 'ambiguous');
    });
  }
}

test('zero selected markers preserve all candidates without evidence', () => {
  const group = {
    selected_count: 0,
    selected_marker_hashes: [],
    members: [available(), available(), missing(0)],
  };
  check(group, [], [], [0, 1, 2], 'inconclusive');
});

test('zero counts and signed safe-integer delta boundaries are valid', () => {
  const max = Number.MAX_SAFE_INTEGER;
  const group = {
    selected_count: 1,
    selected_marker_hashes: [hash(0)],
    members: [available([0, 0]), available([-max, max])],
  };
  const observations = [observation(0, sample(0, max, max), sample(max, 0, 0))];
  check(group, observations, [row(0, 'observable', [-max, max])], [1], 'unique');
});

test('zero deltas are observable when both probes differ from control', () => {
  const { group, observations } = fixture();
  group.members[0].selected_deltas[0] = [0, 0];
  observations[0] = observation(0, sample(0, 0, 1), sample(10, 10, 9));
  check(group, observations, [
    row(0, 'observable', [0, 0]),
    row(1, 'observable', [3, 4]),
  ], [0], 'unique');
});

test('agreement with control on either carrier prevents scoring even for known deltas', () => {
  const { group } = fixture();
  const observations = [
    observation(0, sample(11, 10, 11), sample(12)),
    observation(1, sample(13), sample(14, 10, 14)),
  ];
  check(group, observations, [
    row(0, 'inconclusive', [1, 2]),
    row(1, 'inconclusive', [3, 4]),
  ], [0, 1, 2], 'inconclusive');
});

test('mixed rejection across carriers is inconclusive in either order', () => {
  const { group } = fixture();
  const observations = [
    observation(0, sample('rejected'), sample(12)),
    observation(1, sample(13), sample('rejected')),
  ];
  check(group, observations, [
    row(0, 'inconclusive'),
    row(1, 'inconclusive'),
  ], [0, 1, 2], 'inconclusive');
});

test('rejection must repeat consistently and have stable base and control counts', () => {
  const { group } = fixture();
  const observations = [0, 1].map(i =>
    observation(i, sample('rejected'), sample('rejected')));
  observations[0].carriers[0][1].probe = 11;
  observations[1].carriers[1][1].control = 9;
  check(group, observations, [
    row(0, 'inconclusive'),
    row(1, 'inconclusive'),
  ], [0, 1, 2], 'inconclusive');
});

test('explicit rejection and neutralization produce distinct non-scoring rows', () => {
  const { group } = fixture();
  const observations = [
    observation(0, sample('rejected', 0, 1), sample('rejected', 20, 25)),
    observation(1, sample(13, 10, 13), sample(14, 10, 14)),
  ];
  check(group, observations, [
    row(0, 'rejected'),
    row(1, 'neutralized', [3, 4]),
  ], [0, 1, 2], 'inconclusive');
});

test('neutralization does not require a known delta pair', () => {
  const { group, observations } = fixture();
  observations[0] = observation(0, sample(0, 10, 0), sample(42, 10, 42));
  check(group, observations, [
    row(0, 'neutralized', [-10, 32]),
    row(1, 'observable', [3, 4]),
  ], [0, 1], 'ambiguous');
});

test('unknown pairs cannot combine separate members or borrow another marker', () => {
  const { group } = fixture();
  check(group, [measured(0, 1, 6), measured(1, 1, 2)], [
    row(0, 'inconclusive', [1, 6]),
    row(1, 'inconclusive', [1, 2]),
  ], [0, 1, 2], 'inconclusive');
});

test('only observable rows score when a neutralized pair would contradict evidence', () => {
  const { group, observations } = fixture();
  observations[0] = measured(0, 5, 6);
  observations[1] = observation(1, sample(17, 10, 17), sample(18, 10, 18));
  check(group, observations, [
    row(0, 'observable', [5, 6]),
    row(1, 'neutralized', [7, 8]),
  ], [1], 'unique');
});

test('partial evidence can uniquely cover every alternative despite an unknown row', () => {
  const { group, observations } = fixture();
  observations[0] = measured(0, 90, 91);
  observations[1] = measured(1, 7, 8);
  check(group, observations, [
    row(0, 'inconclusive', [90, 91]),
    row(1, 'observable', [7, 8]),
  ], [2], 'unique');
});

test('partial evidence retains every matching candidate despite explicit rejection', () => {
  const { group, observations } = fixture();
  observations[1] = observation(1, sample('rejected'), sample('rejected'));
  check(group, observations, [
    row(0, 'observable', [1, 2]),
    row(1, 'rejected'),
  ], [0, 2], 'ambiguous');
});

test('exact ties remain ambiguous when all measured members match', () => {
  const { group, observations } = fixture();
  group.members = [available([1, 2], [3, 4]), available([1, 2], [3, 4])];
  check(group, observations, [
    row(0, 'observable', [1, 2]),
    row(1, 'observable', [3, 4]),
  ], [0, 1], 'ambiguous');
});

test('a tied pair remains inconclusive when an excluded member lacks coverage', () => {
  const { group, observations } = fixture();
  group.members = [
    available([1, 2], [3, 4]),
    available([1, 9], [3, 4]),
    available([1, 2], [3, 4]),
  ];
  check(group, observations, [
    row(0, 'observable', [1, 2]),
    row(1, 'observable', [3, 4]),
  ], [0, 2], 'inconclusive');
});

test('conflicting observable rows leave no matching measured member', () => {
  const { group } = fixture();
  check(group, [measured(0, 5, 6), measured(1, 7, 8)], [
    row(0, 'observable', [5, 6]),
    row(1, 'observable', [7, 8]),
  ], [], 'conflict');
});

test('unmeasured candidates survive a conflict among measured members', () => {
  const { group } = fixture();
  group.members.splice(1, 0, missing(2));
  check(group, [measured(0, 5, 6), measured(1, 7, 8)], [
    row(0, 'observable', [5, 6]),
    row(1, 'observable', [7, 8]),
  ], [1], 'conflict');
});

test('missing encoders preclude unique even with complete measured coverage', () => {
  const { group, observations } = fixture();
  group.members.unshift({ encoder_status: 'asset_unlisted' });
  group.members.push(missing(2), { encoder_status: 'measurement_failed', selected_deltas: null });
  check(group, observations, [
    row(0, 'observable', [1, 2]),
    row(1, 'observable', [3, 4]),
  ], [0, 1, 4, 5], 'inconclusive');
});

test('a sole available member cannot establish unique against an unmeasured member', () => {
  const { group, observations } = fixture();
  group.members = [missing(2), group.members[0]];
  check(group, observations, [
    row(0, 'observable', [1, 2]),
    row(1, 'observable', [3, 4]),
  ], [0, 1], 'inconclusive');
});

test('without available encoders numeric observations cannot become evidence', () => {
  const { group, observations } = fixture();
  group.members = [missing(2), { encoder_status: 'asset_unlisted' }];
  check(group, observations, [
    row(0, 'inconclusive', [1, 2]),
    row(1, 'inconclusive', [3, 4]),
  ], [0, 1], 'inconclusive');
});

test('a unique candidate can cover different rivals on different markers', () => {
  const { group, observations } = fixture();
  check(group, observations, [
    row(0, 'observable', [1, 2]),
    row(1, 'observable', [3, 4]),
  ], [0], 'unique');
});

test('one uncovered rival prevents unique even when every other rival is covered', () => {
  const { group, observations } = fixture();
  group.members.push(available([1, 9], [3, 4]));
  check(group, observations, [
    row(0, 'observable', [1, 2]),
    row(1, 'observable', [3, 4]),
  ], [0], 'inconclusive');
});

test('disagreement on opposite carriers across markers cannot form a two-carrier witness', () => {
  const { group, observations } = fixture();
  group.members = [available([9, 2], [3, 8]), available([1, 2], [3, 4])];
  check(group, observations, [
    row(0, 'observable', [1, 2]),
    row(1, 'observable', [3, 4]),
  ], [1], 'inconclusive');
});

test('a non-observable marker cannot supply missing two-carrier coverage', () => {
  const { group, observations } = fixture();
  group.members = [available([1, 2], [3, 4]), available([1, 6], [7, 8])];
  observations[1] = observation(1, sample(13, 10, 13), sample(14));
  check(group, observations, [
    row(0, 'observable', [1, 2]),
    row(1, 'inconclusive', [3, 4]),
  ], [0], 'inconclusive');
});
