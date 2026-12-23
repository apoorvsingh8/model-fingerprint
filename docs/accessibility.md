# Accessibility and page load checks

Run the checks on the full static build. The [playground setup](playground.md) requires the pinned tokenizer assets. Use a trusted checkout, a Python environment with the project dependencies, Node.js, npm and Google Chrome. The audit accepts a local copy of axe-core. It runs that JavaScript in test pages only. The site ships without these test dependencies.

```sh
WITH_PLAYGROUND=1 ./build.sh
python3 -m pip install playwright==1.66.1
tools=$(mktemp -d)
npm install --prefix "$tools" --ignore-scripts --no-audit --no-fund axe-core@4.14.1
axe="$tools/node_modules/axe-core/axe.min.js"
python3 tests/audit_fixtures.py "$axe"
python3 tests/guide_focus.py
python3 build/audit.py "$axe" > "$tools/audit.jsonl"
```

The [guide focus test](../tests/guide_focus.py) delays reference loading until the keyboard reaches the link after the model directory. It checks that the same link stays focused and visible as the directory expands.

[The fixtures](../tests/audit_fixtures.py) include a passing page, an unnamed button, a premature encoder download and pages below, at and one byte above the load budget. Run from the repository root. A baseline test failure can indicate changed browser accounting. Inspect it before interpreting the site results.

[The audit](../build/audit.py) starts a loopback server with a restrictive content policy. It opens the app, guide and playground in separate Chrome contexts at 320 and 1440 pixels in both themes. Expect 12 JSON lines. Each contains a page, viewport width, color scheme, initial network activity, headings, landmarks, live regions, tab count and findings. Serious or critical findings produce a nonzero exit status. Review lower severity findings and outstanding contrast checks separately.

## Interpreting the checks

- **Keyboard.** Tab through controls and compare focus styles with the page before interaction. The script checks the signal disclosure with Enter and Space. Also check reverse tabbing, focus after clearing results, error announcements with a screen reader, zoom and touch input. Automated checks cannot establish how every assistive technology announces the page.
- **Contrast.** The first pass uses the original page. A gradient can make the background ambiguous to axe. A second check temporarily replaces the body background with a solid approximation of the least favorable color in each theme. Update these colors if [the theme](../site/keel-theme.css) changes. Inspect remaining cases against the actual CSS.
- **Page weight.** The development budget is 256 KiB per cold initial page. The script sums Chromium encoded lengths from navigation through network idle plus one second. It rejects incomplete responses and early requests under `encoders/`. The [playground](../site/explore.html) loads encoder data on demand. These local counts include HTTP overhead and do not predict a visitor’s latency.

## December 23, 2026 check

The app exposed 14 tab stops, the guide 29 on narrow screens and 49 on wide screens, and the playground nine. Local initial loads were 190,611, 127,283 and 116,153 bytes respectively. These are snapshots before subsequent documentation changes.

The two playground selectors have gradient arrows. The [control styles](../site/explore.css) reserve two rem at the end so text sits on a solid surface. Using the relative luminance of the theme’s ink and surface colors, text contrast was 17.22 to 1 in dark mode and 17.74 to 1 in light mode. The arrow itself needs separate visual review. The guide’s introductory heading now follows the page title at level two.
