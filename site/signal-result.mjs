import {readStrict} from './strict-json.mjs'

const fields = ['schema', 'used', 'probability', 'behavior', 'combined', 'nearest', 'votes']

function isScorePair(value) {
  return Array.isArray(value) &&
    value.length === 2 &&
    value.every(score => Number.isFinite(score) && score >= 0 && score <= 1)
}

function isValid(result) {
  if (result === null || typeof result !== 'object' || Array.isArray(result)) return false
  if (Object.keys(result).length !== fields.length ||
      !fields.every(field => Object.hasOwn(result, field))) return false

  const {schema, used, probability, behavior, combined, nearest, votes} = result
  if (schema !== 'identify.signal-comparison.v1') return false
  if (used === 0) {
    return votes === 0 && probability === null && behavior === null &&
      combined === null && nearest === null
  }

  if (!Number.isInteger(used) || used < 32 || used > 64) return false
  if (!Number.isInteger(votes) || votes < 0 || votes > 8) return false
  if (![probability, behavior, combined].every(isScorePair)) return false

  for (let i = 0; i < 2; i++) {
    if (Math.abs(behavior[i] - Math.round(behavior[i] * 12) / 12) > 1e-12) return false
    if (combined[i] !== (probability[i] + behavior[i]) / 2) return false
  }

  if (combined[0] === combined[1]) return votes === 0 && nearest === null
  if (votes < 6) return nearest === null
  return nearest === (combined[0] < combined[1] ? 'A' : 'B')
}

export function parseSignalResult(text) {
  if (typeof text === 'string') {
    try {
      const result = readStrict(text, 16384)
      if (isValid(result)) return {...result}
    } catch {
      // Keep parser diagnostics out of the public error.
    }
  }
  throw new Error('Invalid signal comparison')
}
