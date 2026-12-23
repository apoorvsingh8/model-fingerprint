import { compareTemplates } from './templates.mjs';

const prefix = 'TEMPLATE v1 ';
const keys = ['user', 'system', 'multi', 'prefill', 'tools', 'repeat'];
const optional = ['prefill', 'tools'];

function invalidInput() {
  throw new TypeError('Paste the complete TEMPLATE v1 line exactly as printed.');
}

export function parseTemplateLine(text) {
  if (typeof text !== 'string') invalidInput();
  const line = text.trim();
  if (!line.startsWith(prefix) || /[\r\n\u2028\u2029]/u.test(line)) invalidInput();

  if (line.length > 512) invalidInput();
  const json = line.slice(prefix.length);
  let variants;
  try {
    variants = JSON.parse(json);
  } catch {
    invalidInput();
  }

  if (!Array.isArray(variants) || variants.length !== 2) invalidInput();
  for (const variant of variants) {
    if (!variant || typeof variant !== 'object' || Array.isArray(variant)) invalidInput();
    const names = Object.keys(variant);
    if (names.length !== keys.length) invalidInput();
    for (const [index, key] of keys.entries()) {
      if (names[index] !== key) invalidInput();
      const value = variant[key];
      if (value === null && optional.includes(key)) continue;
      if (!Number.isInteger(value) || value < 0 || value > 1e9) invalidInput();
    }
  }
  for (const key of optional) {
    if ((variants[0][key] === null) !== (variants[1][key] === null)) invalidInput();
  }
  if (JSON.stringify(variants) !== json) invalidInput();
  return variants;
}

function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function table(caption, headings, records) {
  const wrapper = element('div');
  wrapper.className = 'comparison';
  wrapper.tabIndex = 0;
  wrapper.setAttribute('role', 'region');
  wrapper.setAttribute('aria-label', caption);
  const grid = element('table');
  grid.append(element('caption', caption));
  const heading = grid.createTHead().insertRow();
  for (const label of headings) {
    const cell = element('th', label);
    cell.scope = 'col';
    heading.append(cell);
  }
  const body = grid.createTBody();
  for (const [label, ...values] of records) {
    const row = body.insertRow();
    const cell = element('th', label);
    cell.scope = 'row';
    row.append(cell);
    for (const value of values) row.insertCell().textContent = value;
  }
  wrapper.append(grid);
  return wrapper;
}

const summaries = {
  unique: ['good', 'One compatible reference', 'The match is unique among comparable references in this catalog.'],
  tie: ['warn', 'Multiple compatible references', 'The observed signals fit each matching reference with a fixed offset.'],
  none: ['bad', 'No compatible reference', 'The comparable references have conflicting evidence.'],
  insufficient: ['warn', 'Insufficient evidence', 'Too few comparable signals are available to identify a match.'],
  unstable: ['warn', 'Unstable controls', 'The repeated user controls differ from their baselines. Run the test again before interpreting the counts.'],
};

function render(result, observed) {
  const { status, rows, matches } = result;
  const [tone, title, explanation] = summaries[status];
  const content = document.createDocumentFragment();
  const heading = element('h2', title);
  heading.className = tone;
  content.append(heading, element('p', explanation));
  if (matches.length) content.append(element('p', matches.join(' · ')));
  if (rows.length) {
    const conflicts = rows.filter(row => row.state === 'conflict').length;
    const missing = rows.length - matches.length - conflicts;
    content.append(element('p', `${matches.length} compatible · ${conflicts} conflicting · ${missing} with insufficient evidence`));
    if (conflicts) content.append(element('p', 'For conflicting references, a constant offset cannot explain the differences. Counts alone cannot tell whether a server changed the prompt, used another template or counted tokens differently.'));
  }
  content.append(element('p', 'Compatibility means the compared counts fit a reference with one fixed offset. A server can swap templates. A match cannot establish which model weights it uses.'));

  const deltas = keys.slice(1).map(key => [
    key === 'repeat' ? 'repeat (control)' : key,
    ...observed.map(variant => {
      if (variant[key] === null) return 'Unavailable';
      const delta = variant[key] - variant.user;
      return delta > 0 ? `+${delta}` : String(delta);
    }),
  ]);
  content.append(table('Observed token counts minus the user baseline', ['Signal', 'Variant 1', 'Variant 2'], deltas));

  if (!rows.length) return content;
  const details = element('details');
  details.append(element('summary', `Candidate details (${rows.length})`));
  const ordered = [...rows].sort((a, b) => Number(b.state === 'compatible') - Number(a.state === 'compatible'));
  const labels = { compatible: 'Compatible', conflict: 'Conflicting evidence', insufficient: 'Insufficient signals' };
  details.append(table('Reference evidence', ['Reference', 'Result', 'Offset', 'Signals compared', 'Conflicts'], ordered.map(row => [
    row.repo,
    labels[row.state],
    row.offset === null ? 'Unavailable' : String(row.offset),
    String(row.compared),
    row.conflicts.map(value => value.replace(/^([01]):/, (_, n) => 'V' + (Number(n) + 1) + ' ')).join(', ') || 'None reported',
  ])));
  content.append(details);
  return content;
}

export function mountTemplates() {
  const panel = document.querySelector('#template-panel');
  const input = panel.querySelector('#template-input');
  const button = panel.querySelector('#template-compare');
  const error = panel.querySelector('#template-error');
  const results = panel.querySelector('#template-results');
  let generation = 0;
  let catalogPromise;

  function loadCatalog() {
    if (!catalogPromise) {
      catalogPromise = fetch('./template-reference.json', {
        credentials: 'omit',
        referrerPolicy: 'no-referrer',
        redirect: 'error',
      }).then(response => {
        if (!response.ok) throw new Error('Reference load failed.');
        return response.json();
      }).catch(cause => {
        catalogPromise = undefined;
        throw cause;
      });
    }
    return catalogPromise;
  }

  function reset() {
    generation += 1;
    results.hidden = true;
    results.replaceChildren();
    error.textContent = '';
    return generation;
  }

  input.addEventListener('input', reset);
  button.addEventListener('click', async event => {
    event.preventDefault();
    const request = reset();
    const text = input.value;
    const current = () => generation === request && input.value === text;
    let observed;
    try {
      observed = parseTemplateLine(text);
    } catch {
      error.textContent = 'Paste the complete TEMPLATE v1 line exactly as printed.';
      input.focus();
      return;
    }

    let catalog;
    try {
      catalog = await loadCatalog();
    } catch {
      if (current()) error.textContent = 'Could not load the template references. Try comparing again.';
      return;
    }
    if (!current()) return;
    try {
      results.replaceChildren(render(compareTemplates(catalog, observed), observed));
      results.hidden = false;
      results.focus();
    } catch {
      catalogPromise = undefined;
      error.textContent = 'Could not compare the template references. Try comparing again.';
    }
  });
}
