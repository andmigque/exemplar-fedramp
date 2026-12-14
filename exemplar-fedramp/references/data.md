# Data

## 1. Rules

### 1.1 Files

| Installed file | From | Defined by |
|---|---|---|
| `config/fedramp/rules/fedramp-consolidated-rules.json` | Release ZIP | FedRAMP/rules README |
| `config/fedramp/rules/fedramp-consolidated-rules.schema.json` | Release ZIP | FedRAMP/rules README |
| `config/fedramp/rules/fedramp-definitions.json` | Release ZIP, CR releases | FedRAMP/rules tools/AGENTS-TOOLS.md |
| `config/fedramp/rules/20x/`, `rev5/` | Release ZIP, CR releases: one provider profile per certification type and class | FedRAMP/rules tools/AGENTS-TOOLS.md |
| `config/fedramp/rules/release.json` | Written by update | This skill |

Release ZIP: `https://github.com/FedRAMP/rules/releases/download/NAME/fedramp-consolidated-rules-NAME.zip`. The newest release name comes from `info.meta.baseline`, `.v`, and `info.version` in the rules file at the moving `2026` tag.

### 1.2 Sections

From FedRAMP/rules AGENTS.md. IDs are object keys.

| Section | Lookup path | Example |
|---|---|---|
| Dataset | `info` | `info.version` |
| Definitions | `FRD.data.<bucket>.<id>` | `FRD.data.all.FRD-ACV` |
| Process rules | `FRR.<process>.data.<bucket>.<subset>.<id>` | `FRR.AFC.data.all.FRP.AFC-FRP-VRE` |
| Key Security Indicators | `KSI.<theme>.indicators.<id>` | `KSI.CED.indicators.KSI-CED-RAT` |
| Rev5 controls | `CTL.<family>.<id>` | `CTL.AC.AC-06-01` |

A match's `stable_id` is the deepest key in its path shaped like these IDs. Matches outside an ID, such as `info.meta`, carry an empty `stable_id` and the first two parts of their path.

## 2. Marketplace

### 2.1 Files

| Installed file | Data dictionary entity | Schema |
|---|---|---|
| `config/fedramp/marketplace/fedramp-frc-cso-pkg.json` | Product (Cloud Service Offering) | FRC-CSO-PKG, `fedramp-certification-package-overview-schema-2026-06-24.json` |
| `config/fedramp/marketplace/fedramp-status-changelog.json` | CertProcessChangeLog | — |
| `config/fedramp/marketplace/snapshot.json` | Written by update | This skill |

Snapshot ZIP: `https://codeload.github.com/FedRAMP/marketplace-fedramp-gov-data/zip/refs/heads/main`. The README of that repository gives the update schedule: the status change log daily, the product file as needed.

### 2.2 Offering fields

| Output field | Source |
|---|---|
| `package_id` | `serviceIdentification.fedRampPackageId` |
| `provider_name` | `serviceIdentification.providerName` |
| `service_name` | `serviceIdentification.serviceName` |
| `certification_type` | `serviceIdentification.certificationType` |
| `business_categories` | `serviceProperties.businessCategory[]` |
| `certified_services` | `certifiedServices[].serviceName` |
| `certification_status` | Newest `to_status` in the change log for `product_id == package_id` |
| `status_date` | That entry's `transition_date` |
| `certification_path`, `certification_class` | That entry's `cert_path`, `cert_class` |
| `status_changes` | Every change log entry for the offering, sorted by `transition_date`, then `recorded_date` |

### 2.3 Searched fields

Business categories, service name, provider name, service acronym, service type, and certification type. `fields` in each match names the ones a term hit.

### 2.4 Out of scope

Roadmap 2.4.4 (MAY) asks for services outside the minimum assessment scope. The FRC-CSO-PKG schema defines `certifiedServices` and `thirdPartyInformationResources` and no field for excluded services, so this skill leaves 2.4.4 out.
