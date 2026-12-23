import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { generateExtended } from '../site/extended-scripts.mjs'
import { classify } from '../site/extended.mjs'

function main([path, action, index, route, ...extra]) {
  const { groups } = JSON.parse(readFileSync(path, 'utf8'))
  const sources = JSON.parse(readFileSync('data/sources.json', 'utf8'))
  const names = new Map(sources.map(({ repo }) =>
    [createHash('sha256').update(JSON.stringify(repo)).digest('hex'), repo]))
  const repos = group => group.members.map(member => {
    if (!names.has(member.repo_hash)) throw new Error('Unknown source')
    return names.get(member.repo_hash)
  })
  if (action === 'list' && index === undefined) {
    return groups.map((group, id) => ({ id, repos: repos(group), markers: group.selected_count }))
  }
  if (!/^(0|[1-9][0-9]*)$/.test(index) || !groups[index] || extra.length) throw new Error()
  const group = groups[index]
  if (action === 'generate') return generateExtended(group, route)
  if (action !== 'score' || route !== undefined) throw new Error()
  const { decision, candidates, rows } = classify(group, JSON.parse(readFileSync(0, 'utf8')))
  const members = repos(group)
  return { decision, candidates: candidates.map(i => members[i]), rows }
}

try {
  const result = main(process.argv.slice(2))
  console.log(typeof result === 'string' ? result : JSON.stringify(result, null, 2))
} catch {
  console.error('Usage: node build/fixture.mjs REPORT list | generate INDEX chat|raw | score INDEX')
  process.exitCode = 1
}
