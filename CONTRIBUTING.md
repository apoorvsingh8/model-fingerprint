# Contributing to Model Fingerprint

## Before you start

Read the [baseline overview](README.md) and [research index](research/INDEX.md). For a bug report, describe what you did, what you expected, and what happened. Include the script language and relevant runtime versions. Use synthetic counts when possible. Remove credentials, endpoint URLs, and private model identifiers.

Follow [SECURITY.md](SECURITY.md) for suspected vulnerabilities.

## Build and test

Use Node.js 24 and Python 3. From the repository root, run both commands.

```sh
./build.sh
node --test
```

For documentation changes, open `site/docs/index.html` after the build and check the affected instructions and links.

## Check your change

- For script changes, check both Bash and Python. Verify the baseline and 12 probes still total 13 calls and produce one `IDENTIFY v1` line. Use a local test double to avoid paid requests.
- For scoring changes, add a regression test with counts and the expected result. Keep browser scoring independent of credentials and response text.
- For reference changes, follow the [pinned rebuild instructions](research/INDEX.md). Explain the source of any changed totals and include the resulting differences in your review summary.

## Submit a pull request

Explain the change, how to reproduce it, and which checks you ran. Identify any checks you skipped. Keep unrelated changes separate and follow the [code of conduct](CODE_OF_CONDUCT.md).
