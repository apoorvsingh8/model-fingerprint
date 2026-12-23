import {parseSignalResult} from './signal-result.mjs';

export function setupSignalView(root) {
  const input = root.querySelector('#signal-file');
  const clear = root.querySelector('#signal-clear');
  const status = root.querySelector('#signal-status');
  const output = root.querySelector('#signal-output');
  let revision = 0;

  function reset() {
    revision++;
    output.hidden = true;
    output.textContent = '';
    status.textContent = '';
  }

  function append(parent, tag, text) {
    const element = root.ownerDocument.createElement(tag);
    if (text !== undefined) element.textContent = text;
    parent.appendChild(element);
    return element;
  }

  function formatDistance(value) {
    const fixed = value.toFixed(5);
    return value !== 0 && fixed === '0.00000' ? value.toExponential(5) : fixed;
  }

  function render(result) {
    const {used, votes, nearest} = result;
    const heading = used === 0 ? 'Insufficient shared evidence' :
      nearest === null ? 'No stable preference' : `Nearer reference ${nearest}`;
    append(output, 'h3', heading);
    if (used) append(output, 'p', `${used} of 64 prefixes had shared evidence. ${votes} of 8 blocks supported the overall leader.`);
    if (used > 0) {
      const table = append(output, 'table');
      append(table, 'caption', 'Distances to each reference. A lower distance is closer.');
      const header = append(append(table, 'thead'), 'tr');
      for (const label of ['Measure', 'A', 'B']) {
        append(header, 'th', label).scope = 'col';
      }
      const body = append(table, 'tbody');
      for (const [label, pair] of [
        ['JS bits', result.probability],
        ['Behavior mismatch', result.behavior],
        ['Equal-weight mean', result.combined]
      ]) {
        const row = append(body, 'tr');
        append(row, 'th', label).scope = 'row';
        for (const value of pair) append(row, 'td', formatDistance(value));
      }
    }
    append(output, 'p', 'This compares two references. A different model could be closer than either one.');
    output.hidden = false;
  }

  clear.addEventListener('click', event => {
    event.preventDefault();
    reset();
    input.value = '';
    status.textContent = 'Comparison cleared.';
  });

  input.addEventListener('change', async () => {
    reset();
    const current = revision;
    const file = input.files?.[0];
    if (!file) return;
    input.value = '';
    try {
      if (file.size > 16384) throw new Error();
      status.textContent = 'Reading comparison…';
      const bytes = await file.arrayBuffer();
      if (current !== revision) return;
      const text = new TextDecoder('utf-8', {fatal: true}).decode(bytes);
      render(parseSignalResult(text));
      status.textContent = 'Comparison loaded.';
    } catch {
      if (current !== revision) return;
      reset();
      status.textContent = 'Could not load this comparison. Please choose a valid comparison file.';
    }
  });
}
