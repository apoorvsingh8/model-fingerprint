# Developing Model Fingerprint

Model Fingerprint is a static web app. The browser compares token counts against a pinned reference collection. Generated scripts and the optional CLI collect counts separately. Only test endpoints you have permission to use.

See the [project overview](../README.md) for the comparison workflow and the [research index](../research/INDEX.md) for reference data and reproduction instructions.

## Set up your environment

Use Python 3.11 or later and Node.js 24. Run the commands in this guide from the repository root.

Check the versions available in your shell.

```sh
python3 --version
node --version
```

The site build uses Python 3 and Node.js 24. The optional [local CLI](cli.md) requires Python 3.11 or later. To install it from the checkout, run `pipx install .` as described in the [README](../README.md#compare-local-runs).

## Run the tests

Run all three suites when checking a change locally.

```sh
node --test tests/*.test.mjs
python3 -m unittest discover -s tests
python3 -B -m unittest discover -s eval
```

| Suite | When it runs automatically |
| --- | --- |
| Node.js tests in `tests/` | During the build and as a separate CI step |
| Python tests in `tests/` | As a separate CI step |
| Python evaluation tests in `eval/` | During the build |

Running `./build.sh` alone skips the Python suite in `tests/`. See the [build script](../build.sh) and [CI workflow](../.github/workflows/ci.yml) for the exact commands.

## Build the site

### Clean default build

Start with an empty `dist/` directory or let the build create it. If you have an earlier build, move its output aside first. For example, if `dist/` exists and `dist-previous/` is unused, run `mv dist dist-previous`.

```sh
./build.sh
```

The [build script](../build.sh) runs the Node.js and evaluation tests, copies static assets and reference data, and rewrites `.mjs` references to `.js` in the generated pages and modules. It also fills in the initial reference statistics and probe set options.

Serve the generated site locally with `python3 -m http.server 8000 --bind localhost --directory dist`. Open [the app](http://localhost:8000/) and [guide](http://localhost:8000/docs/) in a browser. The server is for local development only. For interface changes, follow the [accessibility guide](accessibility.md).

### Full build with the playground

Prepare the pinned caches using the [offline tokenizer playground guide](playground.md). Then run the full build.

```sh
WITH_PLAYGROUND=1 ./build.sh
```

This build runs the [playground generator](../build/playground.py), includes the offline playground and [model comparison](model-comparison.md), and adds a link from the main page. Check that the link opens `dist/explore.html`.

When switching back to the default build, start with an empty output directory. The [build script](../build.sh) stops if it finds `dist/explore.html` or `dist/encoders`, including symbolic links at either location. It does not clear the output directory for you.

## Generate and inspect a controlled fixture

Use the [extended comparison guide](extended.md) when investigating tied references. This workflow is separate from the browser comparison. It requires macOS or Linux, Node.js 24, Python 3, `tokenizers` 0.22.2, and the pinned tokenizer cache.

Choose a fresh output filename. For example, if `controlled.json` is unused, generate the report and list its groups.

```sh
python3 -m build.controlled --output controlled.json
node build/fixture.mjs controlled.json list
```

1. Check the encoder statuses in the generated report.
2. Choose a group with markers.
3. Follow the [extended comparison guide](extended.md) to generate and review the scripts before running them against an authorized local server.
4. Compare the two route reports separately. Running both routes takes 24 requests per marker.

A unique result applies only to the reference group you tested. See the [fixture generator](../build/controlled.py) and [fixture command](../build/fixture.mjs) for the implementation.

## Continuous integration

The [CI workflow](../.github/workflows/ci.yml) runs on pushes and pull requests with read-only repository contents access. It checks out the full history, runs the [publication history check](../build/check_public.py), and scans Git history with Gitleaks 8.30.1 using the [repository configuration](../build/gitleaks.toml) and redacted output.

CI then runs the Node.js tests, the Python tests in `tests/`, and the default build. The build repeats the Node.js tests and runs the evaluation suite. CI does not select the full playground build.

## Check a release candidate

- [ ] Review the publication history check and Git history scan results. To repeat them locally, use a full checkout and Gitleaks 8.30.1 with the commands below.
- [ ] Confirm that all three test suites pass and the intended build completes from an empty output directory.
- [ ] Open the generated app and guide. Check the reference statistics and the **Restore a set by ID** selector against the [reference data](../data/reference.json).
- [ ] For a default build, confirm that the playground page and encoders are absent. For a full build, follow the playground link and review the [playground guide](playground.md).
- [ ] Review interface changes against the [accessibility guide](accessibility.md). Keep generated fixture reports separate from the site output.

```sh
python3 build/check_public.py
gitleaks git --config build/gitleaks.toml --redact --log-opts="HEAD" .
```

Keep result descriptions within the scope of the evidence. A close token-count match does not establish model identity. The [project overview](../README.md#interpret-the-results) makes no baseline accuracy claim. For chat template results, cite the [December 23, 2026 four-checkpoint report](../eval/results/2026-12-23-templates.md) and retain its distinction between a match and insufficient evidence.

## Reproduce the measured results

Run `python3 eval/replay_reports.py` to check both dated studies in an isolated directory. See [evaluation](evaluation.md) for how to interpret each metric. The [tutorial tests](../tests/test_docs_example.py) start a temporary loopback service to verify the exact result line, command output and request bodies.
