# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for a security problem. Use GitHub's private vulnerability reporting for this repository (Security tab > *Report a vulnerability*) and include what you found, how to reproduce it, and the version (`ark --version`). You will get an answer as soon as the maintainer can; a fix is released and credited once it is available.

## Supported versions

Only the latest release receives fixes.

## Scope

In scope: authentication bypass, CSRF, reading the server's secrets (`state/`, `providers.json`, provider keys, the password) from the web API or from inside the VM, escaping the VM's path confinement through the file tools or symlinks, exposing the server's `/proc`, command injection through the API or CLI, the preview proxy leaking the session cookie.

Out of scope, by design (see [docs/security.md](docs/security.md)): the agent running commands you approved or ran in `auto` mode; proot not being a hardware-level boundary; prompt injection that needs you to approve the resulting command; anything that requires a leaked password or provider key.

## Handling secrets

If you pasted a token into a chat, a log, an issue or a screenshot, revoke it.
