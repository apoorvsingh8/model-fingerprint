import {setupSignalView} from './signal-view.mjs'
import {setupComparison} from './compare-panel.mjs'
import {mountTemplates} from './template-panel.mjs'
import {parse, rank} from './matcher.mjs'
import {generate} from './scripts.mjs'
import {generateAdaptive} from './adaptive-script.mjs'
import {parseAdaptive, evidence} from './report.mjs'

import {createRegistry} from './custom.mjs'
import {setupCustom} from './custom-panel.mjs'
import {renderLocal} from './local-report.mjs'

mountTemplates()

const $ = id => document.getElementById(id)
const element = (tag, text = '') => Object.assign(document.createElement(tag), {textContent: text})
const options = $('sets')
const languages = ['bash', 'python', 'adaptive']
const classicNote = $('modeNote').textContent.trim() ||
  'Set BASE_URL (ending in /v1), MODEL and API_KEY, or enter the key when prompted. Save the script and run it with bash or python3. Allow at least 45 seconds.'
const adaptiveNote = 'Save the script and run it locally with python3. It uses only prompt token counts to choose probes and can stop early after 5–13 requests, including the baseline. Set BASE_URL to an HTTPS endpoint ending in /v1. HTTP is allowed only for a literal loopback IP address. Set MODEL and supply API_KEY or enter the key at the hidden prompt.'

let ref
let scripts
let currentIndex = -1
let lang = 'bash'
let line = ''

const media = matchMedia('(prefers-color-scheme: light)')
function theme() {
  document.documentElement.dataset.theme = media.matches ? 'light' : 'dark'
}
theme()
media.addEventListener('change', theme)

let refreshLocal
function attachLocal(panel, index, counts) {
  const container = element('div')
  container.className = 'local-results'
  panel.append(container)
  refreshLocal = () => renderLocal(container, ref, index, counts, registry.list())
  refreshLocal()
}

function clear() {
  refreshLocal = undefined
  $('results').replaceChildren()
  $('error').textContent = ''
  $('results').hidden = $('line').hidden = true
  line = ''
}

function renderMode() {
  const adaptive = lang === 'adaptive'
  for (const name of languages) {
    $(name).setAttribute('aria-pressed', String(name === lang))
  }
  $('modeNote').textContent = adaptive ? adaptiveNote : classicNote
  $('manualDetails').hidden = adaptive
  if (currentIndex < 0) {
    $('script').textContent = ''
    return
  }
  $('script').textContent = adaptive ? generateAdaptive(ref, currentIndex) : scripts[lang]
}

function show(index) {
  currentIndex = index
  $('pending').hidden = index >= 0
  options.selectedIndex = index + 1
  $('run').hidden = index < 0
  scripts = index >= 0 ? generate(ref, index) : null
  $('manual').textContent = scripts ? scripts.prompts.map(s => JSON.stringify(s)).join('\n') : ''
  renderMode()
}

function choose(index) {
  clear()
  show(index)
  if (index >= 0) $('run').scrollIntoView({block: 'nearest'})
}

function copy(id, get) {
  const button = $(id)
  const label = button.textContent
  let timer
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(get())
      clearTimeout(timer)
      button.textContent = 'Copied'
      timer = setTimeout(() => { button.textContent = label }, 1400)
    } catch {
      $('error').textContent = 'Clipboard unavailable. Select the text and copy manually.'
    }
  }
}

copy('copy', () => $('script').textContent)
copy('line', () => line)
for (const name of languages) {
  $(name).onclick = () => {
    lang = name
    renderMode()
  }
}
renderMode()

function renderClassic(input, panel) {
  const {index, counts} = parse(input, ref, options.value)
  if (lang === 'adaptive') lang = 'python'
  show(index)
  const {verdict, rows, measured} = rank(ref, index, counts)
  line = 'IDENTIFY v1 set=' + options.value + ' ' + counts.map((n, i) =>
    (i ? 'p' + String(i).padStart(2, '0') : 'base') + '=' + n
  ).join(' ')
  const best = rows[0]
  const leaders = rows.filter(g => g.score === best.score && g.error === best.error)
  const title = element('h2', verdict + (best.score >= 9 ? ' · ' + leaders.map(g => g.name).join(' or ') : ''))
  title.className = verdict === 'Strong match' ? 'good' : verdict === 'Likely' ? 'warn' : 'bad'
  panel.replaceChildren(title, element('p', best.score < 9
    ? 'The tokenizer may be missing or the endpoint may change its prompts.'
    : 'Models in one group share these counts. Compare context limits, knowledge cutoff, speed and style for more clues.'))
  for (const [i, g] of rows.slice(0, 5).entries()) {
    const d = element('details')
    const summary = element('summary', (i + 1) + '. ' + g.name + ' ')
    summary.append(element('span', g.score + '/12 exact · error ' + g.error))
    const table = element('table')
    const header = table.insertRow()
    for (const label of ['Probe', 'Expected Δ', 'Measured Δ']) header.append(element('th', label))
    measured.forEach((n, j) => {
      const tr = table.insertRow()
      for (const v of [j + 1, g.expected[j], n]) tr.insertCell().textContent = v
      tr.lastChild.className = n === g.expected[j] ? 'good' : 'warn'
    })
    d.append(summary, element('p', g.models.map(m => m.repo).join(' · ')), table)
    panel.append(d)
  }
  attachLocal(panel, index, counts)
}

function candidateTable(rows, observed) {
  const table = element('table')
  table.append(element('caption', 'Candidate comparison'))
  const header = table.createTHead().insertRow()
  for (const label of ['Group', 'Exact / observed', 'Total absolute error', 'Upper bound (exact out of 12)']) {
    const cell = element('th', label)
    cell.scope = 'col'
    header.append(cell)
  }
  const body = table.createTBody()
  for (const row of rows) {
    const tr = body.insertRow()
    const name = element('th', row.name)
    name.scope = 'row'
    tr.append(name)
    for (const value of [row.exact + '/' + observed, row.error, row.upper]) {
      tr.insertCell().textContent = value
    }
  }
  return table
}

function renderAdaptive(input, panel) {
  const parsed = parseAdaptive(input, ref)
  const report = evidence(ref, parsed)
  lang = 'adaptive'
  show(parsed.index)
  line = input.trim()

  const tied = report.ties.length > 1
  let heading = 'No good match'
  if (report.status === 'matched') {
    heading = tied ? 'Tied tokenizer groups · ' + report.ties.join(' or ') : 'Matched tokenizer group · ' + report.leader
  }
  const title = element('h2', heading)
  title.className = report.status === 'unknown' ? 'bad' : tied ? 'warn' : 'good'
  const coverage = report.partial ? 'Partial probe evidence' : 'Complete probe evidence'
  const rows = report.rows.filter((row, index) => index < 5 || report.ties.includes(row.name))
  const comparison = element('div')
  comparison.className = 'comparison'
  comparison.tabIndex = 0
  comparison.setAttribute('role', 'region')
  comparison.setAttribute('aria-label', 'Candidate comparison')
  comparison.append(candidateTable(rows, report.observed))
  panel.replaceChildren(title,
    element('p', `${coverage} · ${report.observed}/12 probes observed · ${report.requests} requests including the baseline`),
    comparison)

  if (report.partial) panel.append(element('p', 'Only observed probes contribute to the ranking. The upper bound assumes every remaining probe matches.'))
  const signals = element('dl')
  for (const signal of report.signals) {
    signals.append(element('dt', signal.name + ' · ' + signal.state), element('dd', signal.detail))
  }
  panel.append(element('h3', 'Evidence by signal'), signals)

  const unknowns = element('ul')
  for (const item of report.unknowns) unknowns.append(element('li', item))
  panel.append(element('h3', 'Outstanding unknowns'), unknowns)

  const models = element('dl')
  for (const row of rows) {
    models.append(element('dt', row.name), element('dd', row.models.join(' · ')))
  }
  panel.append(element('h3', 'Reference models by candidate group'), models)
  const counts = [parsed.base, ...Array(12).fill(null)]
  for (const {slot, count} of parsed.observations) counts[slot + 1] = count
  attachLocal(panel, parsed.index, counts)
}

const status = $('referenceStatus')
const stats = $('stats')
const families = $('families')
let loading
let revision = 0

function announce(message) {
  status.textContent = message
}

async function initializeReference() {
  const response = await fetch('./reference.json', {mode: 'same-origin', credentials: 'omit', redirect: 'error'})
  if (!response.ok) throw Error('Reference request failed')
  const data = await response.json()
  const directory = document.createDocumentFragment()
  let modelCount = 0
  for (const group of data.groups) {
    modelCount += group.models.length
    directory.append(element('strong', group.name),
      element('p', group.models.map(m => m.repo + ' (' + m.vocab.toLocaleString() + ')').join(' · ')))
  }
  if (data.sets.length + 1 !== options.length ||
      data.sets.some((_, i) => options[i + 1].value !== data.version + '-' + i)) {
    throw Error('Reference version mismatch')
  }
  families.append(directory)
  stats.textContent = data.groups.length + ' groups · ' + modelCount + ' models'
  ref = data
  $('generate').disabled = options.disabled = data.sets.length === 0
  announce(data.sets.length ? 'Reference data ready.' : 'Reference data ready. No probe sets available.')
}

function ensureReference() {
  if (!loading) {
    announce('Loading reference data…')
    loading = initializeReference().then(() => true, () => {
      loading = undefined
      announce('Reference data unavailable. Use a reference control again to retry.')
      return false
    })
  }
  return loading
}

async function getRef() {
  if (!await ensureReference()) throw Error('Reference unavailable')
  return ref
}

const registry = createRegistry(getRef)
setupCustom($('custom-panel'), registry)
registry.subscribe(() => refreshLocal?.())
setupComparison(getRef, registry)
setupSignalView($('signal-panel'))

for (const panel of [$('custom-card').querySelector('details'), $('cli-panel').querySelector('details'), families.closest('details')]) {
  panel.addEventListener('toggle', () => {
    if (panel.open) {
      void ensureReference()
      if (panel.closest('#custom-card')) registry.prepareWorker()
    }
  })
}

$('generate').disabled = options.disabled = $('match').disabled = false
options.onchange = async () => {
  const action = ++revision
  const index = options.selectedIndex - 1
  if (!await ensureReference()) {
    if (action === revision) options.selectedIndex = currentIndex + 1
    return
  }
  if (action === revision) choose(index)
}
$('generate').onclick = async () => {
  const action = ++revision
  if (!await ensureReference() || action !== revision) return
  const count = ref.sets.length
  if (!count) return
  let index = Math.floor(Math.random() * count)
  if (count > 1 && currentIndex >= 0) {
    index = (currentIndex + 1 + Math.floor(Math.random() * (count - 1))) % count
  }
  choose(index)
}

$('input').oninput = () => {
  ++revision
  clear()
  void ensureReference()
}
$('match').onclick = async () => {
  clear()
  const action = ++revision
  if (!await ensureReference() || action !== revision) return
  try {
    const input = $('input').value
    const panel = $('results')
    if (/^IDENTIFY\s+v2\b/.test(input.trimStart())) renderAdaptive(input, panel)
    else renderClassic(input, panel)
    panel.hidden = $('line').hidden = false
    panel.focus()
    panel.scrollIntoView({block: 'nearest'})
  } catch (e) {
    $('error').textContent = e.message
  }
}
