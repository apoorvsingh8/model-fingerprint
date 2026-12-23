# Security policy

## Report a vulnerability

If GitHub private vulnerability reporting is enabled for this repository, use **Security → Report a vulnerability**.

If that option is unavailable, open a public issue asking a maintainer for a private contact method. Include no vulnerability details, reproduction steps, credentials, endpoint information, or logs in the issue. Wait for a private channel before sharing the report.

In private, describe the affected revision, impact, and minimal steps to reproduce the problem. Use synthetic data and remove secrets. If a key has been exposed, revoke or rotate it with the provider.

## Use generated scripts safely

- Review the generated script and verify `BASE_URL` before running it. The fixed script sends 13 requests. Adaptive collection uses 5–13.
- Use the hidden prompt if you prefer to leave `API_KEY` unset. Avoid putting a key in shell history or saving it in a script.
- Use counts-only result lines or individual CLI result files. Keep keys and raw logs out of browser inputs.
- Review terminal output and screenshots before sharing them.

## Local CLI and saved baselines

Review the configured endpoint and the baseline’s collection options before running `identify drift`. It sends new measurements, including any optional probes enabled in the baseline. Use `identify compare` for offline comparisons. Set credentials through a protected environment. Avoid sharing shell history or environment dumps.

The browser saves one baseline only when you choose **Save A**. Other pages on the same origin can read it. Use **Delete saved A** when finished on a shared device. Downloaded reports and local files remain on disk until you remove them.
