# Security Policy

## Supported Versions

Only the latest release line receives active fixes and updates.

| Version | Supported          |
| ------- | ------------------ |
| x0.3.3  | :white_check_mark: |
| < x0.3.3 | :x:                |

## Reporting a Vulnerability

Please do **not** report security vulnerabilities through public GitHub issues before they have been reviewed.

* **Where to report:** Open a private security advisory on GitHub under **Security → Advisories → Report a vulnerability** in the `Arthur756123/StreamBox` repository (or contact the maintainer directly via GitHub if advisories are not enabled).
* **Response & updates:** Because StreamBox is a hobby/AI-assisted project maintained in spare time, there is no strict SLA, but reports are reviewed as soon as reasonably possible, with status updates when investigation starts or a fix is prepared.
* **Accepted reports:** Confirmed issues that affect StreamBox (such as path traversal, unsafe file access, or unintended network exposure in the local browser portal) will be investigated, and a fix or mitigation will be published in a new release when possible.
* **Declined or out-of-scope reports:** Reports involving issues outside StreamBox itself—such as intentionally enabling the local browser portal on untrusted or public networks, port forwarding, OS-level firewall rules, or media codec/browser bugs—may be closed with guidance rather than a code change.

## Security Notes for StreamBox

* **Local browser portal:** Browser sharing is disabled by default and is designed strictly for trusted local home networks without user authentication or TLS encryption. Do not expose it over the public internet or configure port forwarding.
* **Unsigned binaries:** Prebuilt ZIP releases may be unsigned unless signed with a code-signing certificate; always verify that you download releases from the official `Arthur756123/StreamBox` repository.
