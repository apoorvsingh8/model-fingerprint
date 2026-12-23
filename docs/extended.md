## Extended tokenizer references

From the repository root, after downloading the pinned files into the build cache, run this command with tokenizers 0.22.2 installed.

```bash
python3 build/extended.py --output extended.json
```

The builder reads trusted local manifests and tokenizer JSON files. It checks each asset against its SHA-256 pin before decoding. A changed file stops the build. A missing file, unavailable runtime or failed measurement leaves the affected pair unresolved. Check every encoder status before using the output. Use a new output path because the command replaces its destination.

For each reference group containing multiple repositories, the builder compares added-token definitions by literal and properties, ignoring token IDs. The special-token and postprocessor hashes describe artifacts. They do not establish that input counts differ.

Each test inserts a marker into two carriers, a quoted phrase and a pair of newlines. For each carrier, subtract the count without the marker. Automatic special-token insertion, padding and truncation are disabled. A marker witnesses a pair only when its definition differs and both carrier deltas differ between the two references.

The builder chooses the smallest set covering all witnessed pairs within each group. It uses exact dynamic programming over pair masks with sorted hash order to settle ties. Cost can grow exponentially with the number of pairs. Use this for small groups only.

Member indices are zero-based in sorted repository order. Repository hashes use the SHA-256 of the ASCII JSON string, including quotation marks. Marker hashes use raw UTF-8. To resolve a marker locally, hash the content of each added-token entry from the pinned group. The report omits the literals. Each member's selected_deltas follows selected_marker_hashes order, with two signed integers per marker. Null means unavailable. An empty list means no marker was selected for that available member.

Equal counts on this panel leave candidates tied. A missing panel gives no evidence. Different local counts do not establish the deployed tokenizer, wrapper settings or model weights. These are offline measurements with no accuracy estimate.

### Matched controls

To select markers that also distinguish a literal from a spaced control, run the following from the repository root.

```bash
python3 -m build.controlled --output controlled.json
```

The control inserts one ASCII space after the first Unicode code point. Each pair retains its original separation requirement. For each member, the builder adds a directional requirement whenever a separating marker also differs from its spaced control on both carriers for that member. The minimum set covers all attainable requirements. This can take more markers than the original panel. The two lists in `directional_witness_hashes` follow the pair's member order. An empty list means that direction lacks a witness. The member's `selected_control_deltas` follows the same ordering as its marker deltas.

The offline `classify(group, observations)` function in `site/extended.mjs` expects observations in selected hash order. Each entry contains `hash` and `carriers`. Each of the two carriers has two repeated samples containing `base`, `control` and `probe` prompt counts. Use null for missing counts and the string `rejected` only for explicit content rejection of the probe.

- **Rejected** requires repeated rejection with valid stable controls on both carriers.
- **Neutralized** means the probe and control counts agree on both carriers. Counts alone cannot establish whether text was escaped.
- **Observable** requires stable counts, a difference from the control on both carriers, and an exact match to an available reference's two deltas.
- **Inconclusive** covers missing, unstable, mixed and unrecognized observations.

Only observable rows narrow candidates. Conflicting rows can yield no match. An unavailable encoder prevents a unique decision. A unique result requires a witness against each alternative on both carriers. It identifies a compatible reference within this group only. These controls do not establish which model weights a service uses.
