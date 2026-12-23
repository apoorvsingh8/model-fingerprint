# Model Fingerprint architecture

Model Fingerprint is a static web application that compares observed prompt token counts with a pinned [reference collection](../data/reference.json). The browser prepares probes and scores results. A script running on the user's machine sends requests to an authorized model endpoint.

A close match indicates a similar token count pattern. Multiple models can share a tokenizer, and changes in prompt formatting can affect reported counts. A match alone cannot establish model identity.

## Module map

```mermaid
flowchart TD
    Index[index.html] --> App[app.mjs]
    Reference[reference.json] --> App
    App --> Scripts[Script generators]
    Scripts --> Local[Local Bash or Python script]
    Local --> Endpoint[Authorized model endpoint]
    Local -->|User pastes counts| App
    App --> Matcher[Matcher and report modules]
    App --> Panels[Comparison and reference panels]
    Panels --> Workers[Local browser workers]
    CLI[Python CLI] --> Endpoint
    CLI -->|Saved results| Panels
    Explore[explore.html] --> Explorer[explore.mjs]
    Explorer --> Models[Model and encoder panels]
```

## Browser entry points

The [main page](../site/index.html) loads [app.mjs](../site/app.mjs), which coordinates probe selection, script generation, input parsing and result rendering. The [guide](../site/docs/index.html) has its own [JavaScript entry point](../site/docs/guide.js) and receives source metadata from [sources.json](../data/sources.json).

The optional [explorer](../site/explore.html) loads [explore.mjs](../site/explore.mjs). It initializes the [model browser](../site/model-panel.mjs) and [tokenizer playground](../site/encoder-panel.mjs). Both application entry points follow the system light/dark preference and respond to changes. [keel-theme.css](../site/keel-theme.css) supplies shared design tokens.

## Comparison methods

| Method | Responsibilities |
| --- | --- |
| [Full comparison](../README.md#run-a-comparison) | [scripts.mjs](../site/scripts.mjs) generates Bash and Python probes. [matcher.mjs](../site/matcher.mjs) parses counts and ranks references. |
| [Adaptive Python](adaptive.md) | [adaptive-script.mjs](../site/adaptive-script.mjs) generates a script that chooses probes from observed counts. [report.mjs](../site/report.mjs) parses results and prepares evidence. |
| [Custom references](custom-references.md) | [custom.mjs](../site/custom.mjs) manages tab-local profiles. [local-report.mjs](../site/local-report.mjs) scores them separately from built-in groups. |
| [Chat templates](chat-templates.md) | [template-panel.mjs](../site/template-panel.mjs) presents a separate [Python probe](../site/template_probe.py) and [template reference](../site/template-reference.json). |
| [Signal profiles](cli.md#compare-signal-profiles) | The CLI collects profiles for offline comparison. [signal-view.mjs](../site/signal-view.mjs) handles browser presentation. |

Local browser workers handle tokenizer processing off the main UI thread. The [custom reference panel](../site/custom-panel.mjs) provides the import controls. For example, import a tokenizer file, then paste a full probe result to compare its profile alongside the built-in rankings. Closing the tab discards the custom profile.

## Python CLI and research lab

The [Python CLI](cli.md) supports repeatable comparisons. For example, capture two runs around a configuration change and compare the saved files.

```sh
identify run > before.json
identify run > after.json
identify compare before.json after.json
```

The [comparison panel](../site/compare-panel.mjs) also accepts individual result files for inspection and export. The [research index](../research/INDEX.md) documents lab scope and reproduction procedures. The [evaluation suite](evaluation.md) is separate from browser scoring.

## Build and static hosting

[build.sh](../build.sh) runs JavaScript and Python tests before assembling `dist/`. It converts top-level `site/*.mjs` source modules to `.js` files and rewrites module references. The guide's existing `.js` file is copied unchanged. The build embeds reference statistics and set options in HTML so the selector is available before the reference request completes.

Set `WITH_PLAYGROUND=1` to include the [playground build](../build/playground.py), explorer and encoder assets. The default build rejects stale explorer or encoder output.

Serve `dist/` as static files. Configure Content Security Policy (CSP) to allow the application’s scripts, styles, fonts, data requests and local workers. Model requests originate from the local probe script, so a `connect-src` policy restricted to the same origin is sufficient.
