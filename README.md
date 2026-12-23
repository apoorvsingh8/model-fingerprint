# Model Fingerprint

[Live tool](https://ai.apoorvsingh.com/identify/) · [Guide](https://ai.apoorvsingh.com/identify/docs/) · [Documentation](docs/README.md)

Only test endpoints you have permission to use.

Model Fingerprint is a static web app that compares token counts from a model endpoint with a pinned reference collection. It generates a Bash or Python script for you to run locally. The browser scores the counts you paste back into the app.

![The set 4 replay gives Muse Glimmer, Spark and Llama 4 a shared 12 out of 12 match](docs/example.png)

[Try this example offline](docs/getting-started.md#offline-replay). The screenshot uses a synthetic baseline and stored counts. It shows why a perfect score can still leave several models tied.

## Run a comparison

1. Open the app and select **Generate probe set**. Choose Bash or Python for a full comparison, or [Adaptive Python](docs/adaptive.md) to stop early when possible.
2. Review the script before running it. Set `BASE_URL` to your API base URL ending in `/v1` and `MODEL` to the model identifier accepted by your endpoint.
3. Set `API_KEY` or leave it unset to enter your key at the hidden prompt.
4. Run the script locally. The full comparison makes 13 API calls. Adaptive Python makes 5–13 including the baseline and requires HTTPS except for literal loopback addresses. Your provider may charge for these calls.
5. Copy the single output line beginning with `IDENTIFY v1` or `IDENTIFY v2` and paste it into the app without reordering the fields.

The browser uses only the counts for scoring. The script sends requests to the endpoint you configure. Keep your API key out of the browser input, issues, and shared logs.

## Compare local runs

Install the [local CLI](docs/cli.md) with Python 3.11 or later and `pipx install .` in this checkout. Set `OPENAI_BASE_URL`, `OPENAI_MODEL` and, when required, `OPENAI_API_KEY` through your environment. `run`, `drift` and the optional `signals` command send requests.

```sh
identify run > a.json
identify run > b.json
identify compare a.json b.json
```

Use [Custom references](docs/custom-references.md) to import a local tokenizer file, an individual CLI result or a saved profile. Profiles stay in the current tab and score separately from built-in groups.

Open **Compare CLI results** in the browser to inspect the individual files, print a report or export CSV and JSON. Saving a baseline is optional. A change in counts can reflect a different prompt format or a server update.

## Compare models that share a tokenizer

When you control two compatible references, [collect and compare their signal profiles](docs/cli.md#compare-signal-profiles) with a target. Each profile requires 76 chat requests before retries. Treat the files as sensitive. The offline comparison measures relative similarity and can abstain. It cannot tell whether an unlisted model is serving the requests.

## Interpret the results

A close match means the observed counts resemble a reference pattern. Different models can share a tokenizer, and endpoint behavior can affect reported counts. A match does not establish model identity. There is no validated accuracy percentage for an arbitrary remote endpoint.

The reference collection covers 42 sources, 27 groups, and 50 sets. The baseline retains 120 probe strings. See the [research index](research/INDEX.md) for scope and reproduction instructions.

How well can extra signals help? The [first local study](eval/results/2026-12-23-study.md) abstained on all three targets with the combined rule. A [separate replication](eval/results/2026-12-23-replication.md) matched two known checkpoints and rejected one unknown. Probability alone did just as well. The known runs repeated exactly on comparable rows, so small changes in serving conditions may change the outcome.

## Compare chat templates

Open **Compare chat templates** to run a separate [Python check](docs/chat-templates.md) with 8–12 requests. It measures how conversation structure affects the reported token count. The same tokenizer can produce different counts when a server changes its chat template. Conversely, two models can use the same format.

In a [four-checkpoint comparison](eval/results/2026-12-23-templates.md), the public catalog matched one of four known configurations. The other three lacked sufficient evidence.

## Compare tied references locally

For an authorized local server, the [extended comparison](docs/extended.md) tests whether a marker and a spaced control produce different token counts. It requires Node.js 24, Python 3 on macOS or Linux, tokenizers 0.22.2 and the pinned tokenizer cache. From the project root, choose a fresh output path and run the following commands.

```sh
python3 -m build.controlled --output controlled.json
node build/fixture.mjs controlled.json list
```

Check the encoder statuses in the report. Choose a group with markers, then follow the guide to generate and review the scripts. They use local loopback HTTP without credentials. Running both routes takes 24 requests per marker. Compare the two reports separately. A unique result applies only to the tested reference group.

## Build and test

The site build requires Node.js 24 and Python 3. Run from the repository root.

```sh
./build.sh
node --test tests/*.test.mjs
```

To include the [offline tokenizer playground](docs/playground.md) and [model comparison](docs/model-comparison.md), prepare the pinned caches and run `WITH_PLAYGROUND=1 ./build.sh`. Start with an empty output directory when switching back to the default build.

Serve `dist/` over HTTP and open the `docs/` page after building. Use generated scripts or the CLI to collect counts. The local fixture commands are separate from the browser workflow.

## Project information

- [Documentation](docs/README.md)
- [Contributing](CONTRIBUTING.md)
- [Security reporting](SECURITY.md)
- [Code of conduct](CODE_OF_CONDUCT.md)
- [Changelog](CHANGELOG.md)
