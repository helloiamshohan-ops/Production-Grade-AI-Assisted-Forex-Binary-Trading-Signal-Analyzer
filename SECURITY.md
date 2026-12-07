# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | Yes (until first stable release) |

## Reporting a vulnerability

Please **do not** open a public issue for security vulnerabilities. Email the
maintainers or use GitHub private vulnerability reporting. Include:

- Affected version and commit.
- A description and reproduction steps.
- Potential impact.

We aim to acknowledge within 5 business days.

## Security design commitments

- **No credentials.** The app never asks for, stores, or logs broker
  passwords. MT5 integration is read-only market data.
- **No network listeners.** The app opens no inbound ports and makes no
  outbound connections except those MT5 itself performs locally.
- **No remote code execution.** No downloads, plugins, or eval of external
  content.
- **No secrets in the repo.** Secret scanning runs in CI; `.gitignore` blocks
  `.env`, keys, and local configs.
- **Dependency hygiene.** Pinned dependencies, `pip-audit` in CI, and SHA-pinned
  GitHub Actions with least-privilege scopes.
- **Local data protection.** User data lives under `%LOCALAPPDATA%\BinaryBot`
  and is never uploaded.

## Known trust boundaries

- MT5 terminal: trusted local process.
- Broker symbol mapping: user-configurable; incorrect mapping is reported, not
  silently guessed.
- External execution platform: untrusted for signal generation; outcomes are
  user-recorded and never mixed into MT5 research statistics.
