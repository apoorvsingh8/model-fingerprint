import { getCatalog, loadEncoder } from './encoder-loader.mjs';

const profiles = ['glimmer', 'qwen', 'phi'];
const names = { glimmer: 'Muse Glimmer 1.5 30B', qwen: 'Qwen2.5 7B Instruct', phi: 'Phi-4' };
const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
const escapes = new Map([
  [' ', '\\u0020'], ['\t', '\\t'], ['\n', '\\n'], ['\r', '\\r'], ['\\', '\\\\'],
]);

function visibleBytes(bytes) {
  let text;
  try {
    text = decoder.decode(Uint8Array.from(bytes));
  } catch {
    return Array.from(bytes, byte => `\\x${byte.toString(16).padStart(2, '0')}`).join('');
  }
  return text.replace(/[\\\p{White_Space}\p{Cc}\p{Cf}]/gu, char =>
    escapes.get(char) ?? `\\u{${char.codePointAt(0).toString(16)}}`);
}

export function setupPlayground(root) {
  const doc = root.ownerDocument;
  function element(tag, text) {
    const node = doc.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function button(text) {
    const node = element('button', text);
    node.type = 'button';
    return node;
  }

  const catalogButton = button('Show tokenizer details');
  const loadButton = button('Load tokenizers');
  const compareButton = button('Compare text');
  catalogButton.className = 'details';
  loadButton.className = 'load primary';
  compareButton.className = 'compare primary';
  const status = element('p', 'Show tokenizer details to view download sizes and links.');
  status.setAttribute('role', 'status');
  const results = element('div');
  results.className = 'token-columns';

  const choices = ['Left tokenizer', 'Right tokenizer'].map((name, index) => {
    const select = element('select');
    for (const profile of profiles) {
      const option = element('option', names[profile]);
      option.value = profile;
      select.append(option);
    }
    select.value = profiles[index];
    const label = element('label', name + ' ');
    label.append(select);
    const details = element('p');
    const group = element('div');
    group.className = 'choice';
    group.append(label, details);
    return { select, details, group, name };
  });

  const input = element('textarea');
  input.maxLength = 4096;
  input.spellcheck = false;
  input.autocomplete = 'off';
  input.setAttribute('autocorrect', 'off');
  input.setAttribute('autocapitalize', 'off');
  const inputLabel = element('label', 'Text to compare ');
  inputLabel.append(input);
  input.disabled = loadButton.disabled = compareButton.disabled = true;
  root.replaceChildren(...choices.map(choice => choice.group), catalogButton,
    loadButton, inputLabel, compareButton, status, results);

  let catalog;
  let generation = 0;
  let active;

  function selectionChanged() {
    generation++;
    active = undefined;
    input.disabled = compareButton.disabled = true;
    loadButton.disabled = !catalog;
    results.replaceChildren();
    if (!catalog) return;
    for (const { select, details } of choices) {
      const profile = select.value;
      const link = element('a', `License (${catalog.get(profile).license})`);
      link.href = new URL(`./encoders/${profile}.txt`, import.meta.url).href;
      details.replaceChildren(`${catalog.get(profile).size.toLocaleString('en-US')} bytes compressed · `, link);
    }
    status.textContent = 'Ready to load the selected tokenizers.';
  }
  for (const { select } of choices) select.addEventListener('change', selectionChanged);

  catalogButton.addEventListener('click', async () => {
    if (catalogButton.disabled) return;
    catalogButton.disabled = true;
    status.textContent = 'Loading tokenizer details…';
    try {
      const entries = new Map((await getCatalog()).map(entry => [entry.profile, entry]));
      if (!profiles.every(profile => Number.isSafeInteger(entries.get(profile)?.size)
          && entries.get(profile).size >= 0)) throw new Error();
      catalog = entries;
      selectionChanged();
    } catch {
      catalogButton.disabled = false;
      status.textContent = 'Could not load tokenizer details. Try again.';
    }
  });

  loadButton.addEventListener('click', async () => {
    if (loadButton.disabled) return;
    const version = ++generation;
    loadButton.disabled = true;
    status.textContent = 'Loading selected tokenizers…';
    try {
      const functions = await Promise.all(choices.map(({ select }) => loadEncoder(select.value)));
      if (version !== generation) return;
      active = functions;
      input.disabled = compareButton.disabled = false;
      status.textContent = 'Selected tokenizers loaded. Ready to compare text.';
    } catch {
      if (version !== generation) return;
      loadButton.disabled = false;
      status.textContent = 'Could not load the selected tokenizers. Try again.';
    }
  });

  input.addEventListener('input', () => {
    if (!results.hasChildNodes()) return;
    results.replaceChildren();
    status.textContent = 'Text changed. Compare again to update the results.';
  });

  compareButton.addEventListener('click', () => {
    if (!active) return;
    results.replaceChildren();
    const text = input.value;
    if (text.length > input.maxLength) {
      status.textContent = 'Enter at most 4096 UTF-16 code units.';
      return;
    }
    try {
      const counts = [];
      const columns = active.map((tokenize, index) => {
        const tokens = tokenize(text);
        const { select, name } = choices[index];
        const column = element('section');
        const heading = `${name} (${names[select.value]})`;
        const count = `${tokens.length} token${tokens.length === 1 ? '' : 's'}`;
        counts.push(`${heading}: ${count}`);
        column.append(element('h3', `${heading} · ${count}`));
        for (const { id, bytes } of tokens) {
          const chip = element('span', `#${id} ${visibleBytes(bytes)}`);
          chip.className = 'token-chip';
          column.append(chip, ' ');
        }
        return column;
      });
      results.replaceChildren(...columns);
      status.textContent = counts.join('. ') + '.';
    } catch {
      status.textContent = 'Could not tokenize this text.';
    }
  });
}
