# Security policy

## Report vulnerabilities privately

Use GitHub's **Report a vulnerability** form:

[Report a vulnerability](https://github.com/stieglma/club-console/security/advisories/new)

Reports should go through GitHub private vulnerability reporting, not public
issues, pull requests, discussions, or comments. Include the affected revision,
impact, reproduction steps, and a minimal synthetic proof of concept. Never
attach real member/customer data, production dumps, credentials, or private
screenshots. Redact sensitive details without destroying the reproduction.

Repository maintainers must enable **Private vulnerability reporting** in the
repository security settings and verify this route before publication. This
file does not enable that feature, and its enabled status is not yet verified.
If the form is unavailable, do not post vulnerability details publicly. Ask the
maintainer to enable private reporting without disclosing the vulnerability.

## Scope and response

This repository is a development scaffold, not production-ready software. Only
the latest revision is maintained; there are no supported release branches or
guaranteed response times. Maintainers should acknowledge reports privately,
coordinate remediation with the reporter, and agree on disclosure before
publishing vulnerability details.

## Sensitive content accidentally published

Stop further publication and notify the maintainer privately using the route
above. Revoke/rotate exposed credentials immediately; deleting a file or adding
an ignore rule does not remove it from Git history, forks, caches, or artifacts.
Assess data exposure and any notification obligations, then coordinate cleanup
of history and copies as appropriate. Do not reproduce sensitive content in a
public cleanup issue or commit message.

## Repository data policy

Only synthetic data belongs in this repository or its test fixtures. Real data,
even anonymized or pseudonymized production exports, must not be committed.
Ignore rules and secret scanners help prevent accidents; neither is a security
boundary or a substitute for manual publication review.
