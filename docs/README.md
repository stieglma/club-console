# Club Console

Club Console is a modern online club and association management system
(*Vereinsverwaltung*) designed for German clubs and non-profit organizations.

**Status:** early development. The repository currently contains a Django API
scaffold and a React echo form integrated through the generated SDK, with
backend-owned static delivery, not a usable club management system.
The features below are planned, not implemented. It is not ready for production
or real member data.

## Roadmap / planned features

### Member management (Mitgliederverwaltung)

- Personal data management: name, address, birth date, and entry/exit dates
- Department/division assignments (Spartenzugehörigkeit)
- IBAN/SEPA payment information with bank validation
- Customizable member lists with advanced filters
- Soft deletion with GDPR-compliant retention and erasure workflows
- Export and reporting capabilities

### Accounting system (Kassenbuch)

- Multiple accounts: cash, bank accounts, savings, and credit
- Transaction management with flexible categories
- Bank statement import (CSV/MT940)
- Receipt management via paperless-ngx integration
- Non-profit sphere classification (Gemeinnützigkeit)
- Financial reporting and analysis

### Member fees (Mitgliedsbeiträge)

- Age-based fee tiers
- Family discounts
- SEPA direct debit file generation (`sepa.xml`)
- Fee collection tracking

### Document management (Protokolle)

- Protocol storage as PDFs via paperless-ngx
- Document categorization and search
- Version control and approval workflows

### Access control

- Role-based permissions: read/write per module
- User management and authentication
- Audit logging

The roadmap describes intended capabilities, not delivery dates or a guarantee
of regulatory compliance. Soft deletion alone does not fulfill GDPR erasure
requirements.

## Quick start

There is no packaged release or Docker-only application deployment yet. To try
the scaffold locally, you need Git, Node.js/pnpm, Python/uv, Varlock, and Docker
with Compose v2 for PostgreSQL.

Follow the [development getting-started guide](development.md#getting-started)
for pinned tool versions, installation commands, and separate backend/frontend
terminals, or the [one-process assembled preview](development.md#assembled-application-one-process).
It includes an explicitly disposable test profile for a local preview; never use
that profile with real data.

## Contributing and documentation

- [Contributing](CONTRIBUTING.md): proposing changes and preparing a pull request
- [Development](development.md): setup, commands, environment, and checks
- [Code conventions](code-conventions.md): coding and documentation guidance
- [Agent guidance](../AGENTS.md): repository context for coding assistants
- [Security policy](SECURITY.md): private vulnerability reporting and data policy

## License

Club Console is **source-available, not open source**, under the
[PolyForm Noncommercial License 1.0.0](../LICENSE)
(`PolyForm-Noncommercial-1.0.0`). Non-commercial use, modification, and
redistribution are permitted subject to its terms; the license also expressly
permits use by certain organizations, including charitable organizations.
The license text controls these permissions.

For a separate commercial license, contact
[@stieglma](https://github.com/stieglma). Dependencies retain their own licenses.
See [contribution terms](CONTRIBUTING.md#contribution-terms) before submitting code.
Dependency changes must satisfy the [license-policy gate](license-checking.md);
passing its metadata check is not a certification of release compliance.
