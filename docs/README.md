# Club Console

Club Console is a club and association management system (*Vereinsverwaltung*)
for German clubs and non-profit organizations.

**Status:** early development, not ready for production or real member data.
The capabilities below are planned, not implemented.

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

The roadmap is not a guarantee of regulatory compliance; soft deletion alone
does not fulfill GDPR erasure requirements.

## Quick start

Follow the [development guide](development.md#getting-started) for local setup
or the [assembled preview](development.md#assembled-application-one-process).
There is no supported deployment package yet.

## Contributing and documentation

- [Contributing](CONTRIBUTING.md): proposing changes and preparing a pull request
- [Development](development.md): setup, commands, environment, and checks
- [Code conventions](code-conventions.md): coding and documentation guidance
- [E2E testing](testing.md): coverage policy and execution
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
