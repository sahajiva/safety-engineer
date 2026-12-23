# Security Policy

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Report it through GitHub private vulnerability reporting:
[open a private report](https://github.com/sahajiva/safety-engineer/security/advisories/new)
(the **Security** tab, then **Report a vulnerability**), or by email to
[security@sahajiva.org](mailto:security@sahajiva.org) if you cannot use GitHub.

Include the affected package and version or commit, the steps to reproduce, and
the impact you expect. Remove any real credentials or personal data first.

## Supported versions

The project is in alpha. Fixes are made on `main`; older pre-releases are not
maintained.

## Scope

In scope: the code in this repository, for example an adapter executing real
tools without the documented opt-in, secrets leaking into traces or reports, or
unsafe handling of untrusted scenario or taxonomy-pack input.

Not a vulnerability here: the scenarios intentionally contain attack and
manipulation text, and the seed corpus uses fake secrets. A weakness found in
someone else's agent or model while using this framework should be reported to
its owner.
