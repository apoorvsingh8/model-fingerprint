import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { rank } from '../site/matcher.mjs'

const ref = JSON.parse(readFileSync(new URL('../data/reference.json', import.meta.url), 'utf8'))
const { rows, summary } = JSON.parse(readFileSync(new URL('../eval/results/2026-12-23-robustness.json', import.meta.url), 'utf8'))

const expected = new Map()
for (const [family, truth] of [['pythia', 'Pythia'], ['salamandra', null], ['qwen', 'Qwen 2.5 / 3']]) {
  for (let i = 0; i < 3; i++) {
    const conditions = ['baseline', 'hidden', 'sampling', 'bracket']
    if (family === 'qwen') conditions.push('adapter', 'quantized')
    expected.set(`${family}-${i}`, { truth, conditions })
  }
}

function compare(a, b) {
  return a < b ? -1 : a > b ? 1 : 0
}

function choose(ranked) {
  const first = ranked.rows[0]
  return first.score >= 9 ? first.name : null
}

test('rows cover each required case and condition exactly once', () => {
  assert.ok(Array.isArray(rows))
  assert.equal(rows.length, 42)
  const seen = new Map()
  for (const row of rows) {
    assert.ok(expected.has(row.case), `Unexpected case ${row.case}`)
    const { conditions } = expected.get(row.case)
    assert.ok(conditions.includes(row.condition), `Unexpected condition ${row.case} ${row.condition}`)
    if (!seen.has(row.case)) seen.set(row.case, new Set())
    const conditionsSeen = seen.get(row.case)
    assert.ok(!conditionsSeen.has(row.condition), `Duplicate ${row.case} ${row.condition}`)
    conditionsSeen.add(row.condition)
  }
  for (const [name, { conditions }] of expected) {
    assert.ok(seen.get(name)?.has('baseline'), `Missing baseline for ${name}`)
    assert.deepEqual(seen.get(name), new Set(conditions), name)
  }
})

test('every row has the required truth, set and 13 nonnegative safe integer counts', () => {
  for (const row of rows) {
    const label = `${row.case} ${row.condition}`
    assert.deepEqual(Object.keys(row).sort(), ['case', 'condition', 'counts', 'set', 'truth'], label)
    assert.ok(expected.has(row.case), label)
    assert.equal(row.truth, expected.get(row.case).truth, label)
    assert.equal(row.set, 0, label)
    assert.ok(Array.isArray(row.counts), label)
    assert.equal(row.counts.length, 13, label)
    for (const [i, count] of row.counts.entries()) {
      assert.ok(Number.isSafeInteger(count) && count >= 0, `${label} counts[${i}]`)
    }
  }
})

test('selection rejects scores below nine and accepts the first group at nine', () => {
  const group = Symbol('first')
  assert.equal(choose({ rows: [{ score: 8, name: group }] }), null)
  assert.equal(choose({ rows: [{ score: 9, name: group }, { score: 9, name: Symbol('second') }] }), group)
})

test('summary exactly matches ranked rows and same-case baseline comparisons in codepoint order', () => {
  const evaluated = rows.map(row => {
    const ranked = rank(ref, row.set, row.counts)
    const deltas = row.counts.slice(1).map(count => count - row.counts[0])
    assert.deepEqual(ranked.measured, deltas, `${row.case} ${row.condition}`)
    const group = choose(ranked)
    if (ranked.rows[0].score >= 9) assert.equal(typeof group, 'string')
    return { row, group, deltas }
  })

  const baselines = new Map()
  for (const entry of evaluated) {
    if (entry.row.condition !== 'baseline') continue
    assert.ok(!baselines.has(entry.row.case), `Duplicate baseline for ${entry.row.case}`)
    baselines.set(entry.row.case, entry)
  }
  for (const name of expected.keys()) {
    assert.ok(baselines.has(name), `Missing baseline for ${name}`)
  }

  const computed = evaluated.map(({ row, group, deltas }) => {
    const baseline = baselines.get(row.case)
    return {
      case: row.case,
      condition: row.condition,
      group,
      correct: group === row.truth,
      changed: deltas.filter((delta, i) => delta !== baseline.deltas[i]).length,
      offset: row.counts[0] - baseline.row.counts[0],
      same_group: group === baseline.group,
    }
  })
  computed.sort((a, b) => compare(a.case, b.case) || compare(a.condition, b.condition))
  assert.deepEqual(summary, computed)
})
