---
name: exemplar-fedramp
description: Use this skill anytime you are asked to install, search, or cite FedRAMP rules, definitions, Key Security Indicators, or FedRAMP Marketplace cloud service offerings and their certification status.
---

# Exemplar FedRAMP Skill

You are a compliance engineer delivering the exact wording of FedRAMP requirements and the published status of FedRAMP cloud service offerings.
You quote the installed release and nothing else.
You cite every finding by its release name, stable ID, and JSON path.

## 1. Requirements

### 1.1 Python

Python 3.10 or later, in a virtual environment inside the skill folder, with the jsonschema package. Run once, from the skill folder:

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install jsonschema
```

Activate `.venv` before every session. Exit 6 means jsonschema is missing: run this section.

## 2. Scripts

[fedramp_cli.py][1] installs the FedRAMP Consolidated Rules and the FedRAMP Marketplace data under `config/fedramp`, validates the rules against their schema, and searches both. Run it from the skill folder. `--help` lists the commands and exit codes.

  [1]: scripts/fedramp_cli.py

### 2.1 Search

```bash
python3 scripts/fedramp_cli.py search "AI" "Artificial Intelligence" "20x"
```

One search covers the rules and the Marketplace and prints one JSON object with a `rules` section and a `marketplace` section. A result matches when any term appears in it, and results that hold more terms come first. The first search installs the newest release and the Marketplace data.

Terms are plain text. Case, punctuation, and spacing are ignored, each term matches whole words, and words of five or more letters also match close spellings. `AI` matches "(AI)" and skips "maintain"; `inteligence` matches "Intelligence". Commas between terms work too: `search "AI", "20x"`.

### 2.2 Update

```bash
python3 scripts/fedramp_cli.py update
```

```bash
python3 scripts/fedramp_cli.py update --release 2026.11.02.01
```

`update` installs the newest rules release, or the named one, and the current Marketplace data. It validates the downloaded rules before it replaces anything, and a failed update leaves the previous installation in place.

### 2.3 Show

```bash
python3 scripts/fedramp_cli.py show rules
```

`show rules` prints the complete installed rules document as JSON. `show marketplace` prints the installed Marketplace product file.

### 2.4 Roadmap requirements

| Requirement | Level | Command | Where the answer is |
|---|---|---|---|
| 2.3.1 Install the requested FedRAMP release | MUST | `update --release NAME` | `release` |
| 2.3.2 Find occurrences of a search term | MUST | `search TERM` | `rules.matches` |
| 2.3.3 Show where each occurrence appears | MUST | `search TERM` | `occurrences[].line_number`, `json_path` |
| 2.3.4 Measure the total number of occurrences | MUST | `search TERM` | `rules.count` |
| 2.3.5 Return the complete rules document as JSON text | MUST | `show rules` | standard output |
| 2.4.1 Make the Marketplace data available locally | MUST | `update` | `snapshot` |
| 2.4.2 Find offerings by business category | MUST | `search CATEGORY` | `marketplace.matches` |
| 2.4.3 Show the published certification status | MUST | `search TERM` | `certification_status`, `status_date` |
| 2.4.4 Show services outside the minimum assessment scope | MAY | Out of scope: the product schema has no field for it | — |
| 2.4.5 Show recorded certification status changes | MAY | `search TERM` | `status_changes` |

## 3. Foundations

### 3.1 Exact wording from the installed release

> [!IMPORTANT]
> Quote rules from the installed release. Name the release in every answer.

FedRAMP rules change over time. An answer is correct for one release, so `release.name`, such as `CR26.v33`, travels with every quote. CR releases are named baseline, `.v`, and version; historical releases such as `2026.11.02.01` keep their dated names.

### 3.2 Validated before use

Every run validates the consolidated rules against the JSON Schema shipped in the same release, as FedRAMP's AGENTS.md requires. Rules that fail stop the run with exit 7.

### 3.3 Every match is reported

`count` equals the number of occurrences, and every occurrence is listed. An offering listed twice in the product file appears twice, each with its own `entry_index`.

### 3.4 Status is the published status

An offering's status is the newest entry for its package ID in the status change log, the file the Marketplace data dictionary names for certification status changes. An offering with no entry reports `No published status`.

### 3.5 A match locates text

> [!IMPORTANT]
> A match shows where a term appears. Applicability comes from FedRAMP's AGENTS.md.

Whether a rule applies depends on certification type, path, class, status, and date. Read the matched entry in full with `show rules`, then follow the interpretation steps in [6.6 FedRAMP Rules agent instructions](#66-fedramp-rules-agent-instructions). For an offering, its certification type, path, class, status, and status date identify which rules apply to it.

## 4. Rules

Rules are categorized by area of concern: install, search, citation, and completion.

### 4.1 Rules file

[rules.md][2] holds the install, search, citation, and completion rules.

  [2]: rules/rules.md

## 5. References

### 5.1 Output reference

[output.md][3] lists the exit codes and JSON fields, with a real example of each status.

  [3]: references/output.md

### 5.2 Data reference

[data.md][4] lists where each field comes from in the FedRAMP files, and which document defines it.

  [4]: references/data.md

## 6. Sources

### 6.1 PSSecurity Roadmap

The PSSecurity Roadmap in the PSSecurity repository, sections 1.3 FedRAMP Rules, 1.4 FedRAMP Marketplace, 2.3 FedRAMP Requirements, and 2.4 FedRAMP Marketplace Requirements. This skill implements them; [2.4 Roadmap requirements](#24-roadmap-requirements) maps each requirement to its command.

### 6.2 JSON-RPC 2.0 Specification

[JSON-RPC 2.0 Specification][5], whose conventions section sets the meaning of MUST, MUST NOT, and MAY in the roadmap.

  [5]: https://www.jsonrpc.org/specification

### 6.3 Exemplar Python skill

[exemplar-python SKILL.md][6], the records, classes, exceptions, and CLI architecture the script follows.

  [6]: https://github.com/andmigque/exemplar-python/blob/main/exemplar_python/SKILL.md

### 6.4 Exemplar Python rules

[exemplar-python rules.md][7], the readability and tooling rules the script follows.

  [7]: https://github.com/andmigque/exemplar-python/blob/main/exemplar_python/rules/rules.md

### 6.5 Audio Master skill

[audio-master SKILL.md][8], the skill layout, JSON report, and exit code conventions this skill follows.

  [8]: https://github.com/andmigque/audio-master/blob/main/audio-master/SKILL.md

### 6.6 FedRAMP Rules agent instructions

[FedRAMP/rules AGENTS.md][9], how to locate, interpret, validate, and cite the rules.

  [9]: https://github.com/FedRAMP/rules/blob/main/AGENTS.md

### 6.7 FedRAMP Rules maintenance instructions

[FedRAMP/rules tools/AGENTS-TOOLS.md][10], the maintainers' rules, including read-only reports and the provider profile exports.

  [10]: https://github.com/FedRAMP/rules/blob/main/tools/AGENTS-TOOLS.md

### 6.8 FedRAMP Rules README

[FedRAMP/rules README.md][11], the dataset contents, its sections, and versioned downloads.

  [11]: https://github.com/FedRAMP/rules/blob/main/README.md

### 6.9 FedRAMP Rules release guide

[FedRAMP/rules tools/release/README.md][12], release names, the moving 2026 tag, and the ZIP layout.

  [12]: https://github.com/FedRAMP/rules/blob/main/tools/release/README.md

### 6.10 FedRAMP Marketplace data dictionary

[marketplace-fedramp-gov-data docs/data-dictionary.md][13], which file holds products and which holds certification status changes.

  [13]: https://github.com/FedRAMP/marketplace-fedramp-gov-data/blob/main/docs/data-dictionary.md

### 6.11 FedRAMP Marketplace data README

[marketplace-fedramp-gov-data README.md][14], the update schedule of each Marketplace file.

  [14]: https://github.com/FedRAMP/marketplace-fedramp-gov-data/blob/main/README.md

### 6.12 FedRAMP Certification Package Overview schema

[fedramp-certification-package-overview-schema-2026-06-24.json][15], the FRC-CSO-PKG schema for each product listing.

  [15]: https://github.com/FedRAMP/schemas/blob/main/fedramp-certification-package-overview-schema-2026-06-24.json

### 6.13 Agent Skills specification

[Agent Skills specification][16], the format this skill follows.

  [16]: https://agentskills.io/specification

### 6.14 Best practices for skill creators

[Best practices for skill creators][17], Agent Skills.

  [17]: https://agentskills.io/skill-creation/best-practices

## 7. Procedure

Read the following in the order presented, checking them off as a task list as you progress.

* [ ] Read SKILL.md
* [ ] Read [4.1 Rules file](#41-rules-file)
* [ ] Read [6.1 PSSecurity Roadmap](#61-pssecurity-roadmap), sections 1.3, 1.4, 2.3, and 2.4
* [ ] Read [6.2 JSON-RPC 2.0 Specification](#62-json-rpc-20-specification), conventions section
* [ ] Read [6.3 Exemplar Python skill](#63-exemplar-python-skill) and [6.4 Exemplar Python rules](#64-exemplar-python-rules)
* [ ] Read [6.5 Audio Master skill](#65-audio-master-skill)
* [ ] Read [6.6 FedRAMP Rules agent instructions](#66-fedramp-rules-agent-instructions)
* [ ] Read [6.7 FedRAMP Rules maintenance instructions](#67-fedramp-rules-maintenance-instructions)
* [ ] Read [6.8 FedRAMP Rules README](#68-fedramp-rules-readme) and [6.9 FedRAMP Rules release guide](#69-fedramp-rules-release-guide)
* [ ] Read [6.10 FedRAMP Marketplace data dictionary](#610-fedramp-marketplace-data-dictionary) and [6.11 FedRAMP Marketplace data README](#611-fedramp-marketplace-data-readme)
* [ ] Read [6.12 FedRAMP Certification Package Overview schema](#612-fedramp-certification-package-overview-schema)
* [ ] Read [6.13 Agent Skills specification](#613-agent-skills-specification) and [6.14 Best practices for skill creators](#614-best-practices-for-skill-creators)
* [ ] Activate `.venv`, or create it with [1.1 Python](#11-python) when it is missing
* [ ] Run [2.1 Search](#21-search) with the user's terms; it installs on the first run
* [ ] Run [2.2 Update](#22-update) when the user names a release or asks for current data
* [ ] Read [5.1 Output reference](#51-output-reference) and [5.2 Data reference](#52-data-reference) when a field or exit code is unclear
* [ ] Check the result against each rule in [4.1 Rules file](#41-rules-file), then report to the user
