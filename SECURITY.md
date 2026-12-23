# Security policy

## Report a vulnerability

If GitHub private vulnerability reporting is enabled for this repository, use **Security → Report a vulnerability**.

If that option is unavailable, open a public issue asking a maintainer for a private contact method. Include no vulnerability details, reproduction steps, credentials, endpoint information, or logs in the issue. Wait for a private channel before sharing the report.

In private, describe the affected revision, impact, and minimal steps to reproduce the problem. Use synthetic data and remove secrets. If a key has been exposed, revoke or rotate it with the provider.

## Use generated scripts safely

- Review the generated script and verify `BASE_URL` before running it. The script sends 13 requests to that endpoint using your credentials.
- Use the hidden prompt if you prefer to leave `API_KEY` unset. Avoid putting a key in shell history or saving it in a script.
- Paste only the `IDENTIFY v1` line into the app. Browser scoring requires counts only.
- Review terminal output and screenshots before sharing them.
