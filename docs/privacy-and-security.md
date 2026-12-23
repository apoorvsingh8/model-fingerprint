# Privacy and security

Model Fingerprint compares observations from an endpoint with reference patterns. Only query endpoints you have permission to use. Review what leaves your device, what you retain and who can access the results.

A close match does not establish model identity. Different models can share a tokenizer, and changes in prompt formatting or routing can affect observations.

## Browser comparisons

The [browser workflow](../README.md#run-a-comparison) generates a script for local execution. The script sends probe messages to the endpoint you configure. The browser scores the counts you paste back.

Review the generated script and verify `BASE_URL` before running it. A misconfigured destination could receive your credential and probe messages. Leave `API_KEY` unset to use the hidden prompt. Paste only the output line beginning with `IDENTIFY v1` or `IDENTIFY v2`.

The **Save A** button in [Compare CLI results](cli.md#compare-cli-results-in-the-browser) writes one baseline to local storage. Other pages on the same origin can read it. Clearing an input leaves this copy in place. Use **Delete saved A** to remove it. On a shared device, leave saving disabled unless you intend to retain the result. Check for previously saved baselines before handing the device to someone else.

## Local files and exports

[Custom references](custom-references.md) accept tokenizer files, individual CLI results and saved profiles. Imported profiles stay in the current tab and score separately from built-in groups.

For example, open two individual result files in **Compare CLI results** to inspect changes. Review any CSV, JSON or printed report before distributing it. Closing the tab leaves downloaded files and printed copies under your control.

## CLI collection and comparison

The [CLI guide](cli.md) describes endpoint configuration and request protections. Supply credentials through the environment using a secret manager or hidden prompt. The CLI requires HTTPS except for loopback addresses and refuses redirects.

To compare existing files offline, run

```sh
identify compare a.json b.json
```

Running `identify drift a.json` sends fresh requests using the baseline’s collection options. Verify those options and the configured destination first. The resulting wrapper includes the fresh result under `current`.

## Active probes

Review request costs and rate limits before collection. A full count comparison makes 13 logical requests before retries. [Adaptive collection](adaptive.md) uses 5–13. The separate [chat-template check](chat-templates.md) makes 8–12 requests to measure how conversation structure affects counts.

The CLI spaces count requests at least 3.5 seconds apart and limits retries to HTTP `429` and `503`, with three attempts maximum per request. Retries can increase charges.

## Signal profiles

[Signal collection](cli.md#compare-signal-profiles) sends 64 [prefixes](../eval/replication_prefixes.json) and 12 [questions](../eval/replication_questions.json) per endpoint before retries. Comparing a target with two references requires 228 logical requests.

Restrict access to new profile files on POSIX systems with

```sh
umask 077
identify signals > target.json
```

Profiles omit credentials, endpoint URLs, model identifiers and full messages. They retain token bytes encoded as hexadecimal, log probabilities and behavioral checks. Hexadecimal encoding is reversible. Treat profiles as sensitive even when comparing them offline.

## Before sharing

- Inspect files, screenshots and terminal output for credentials, endpoint details, model identifiers and private labels.
- Share only the observations needed to explain the comparison.
- Check whether recipients are authorized to receive signal profiles or custom references.
- Revoke or rotate exposed credentials. Follow the [security policy](../SECURITY.md) to report vulnerabilities privately.
