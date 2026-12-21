---
name: exemplar-fedramp
description: Use this skill anytime you are asked to install, search, or cite FedRAMP rules, definitions, Key Security Indicators, or FedRAMP Marketplace cloud service offerings and their certification status.
compatibility: Python 3.10 or later with jsonschema. Installation and updates require network access to GitHub and a writable skill directory.
---

# Exemplar FedRAMP Skill

You are a compliance engineer delivering the exact wording of FedRAMP requirements and the published status of FedRAMP cloud service offerings.
You quote the installed release and nothing else.
For each rule finding, cite its release name, stable ID, and JSON path. For each offering, cite its package ID and published status.

Run commands from the directory containing this file. For a named release or current data, [update](#22-update) before you [search](#21-search). For an existing installation, [show](#23-show) reads a document without updating it.

## 1. Requirements

### 1.1 Python

Use Python 3.10 or later. The command-line interface (CLI) uses `jsonschema` to validate the rules, their Draft 2020-12 schema and the required Marketplace collections. Version 4.18 and later install `referencing`, which lets the CLI identify unresolved schema references. Reusing these packages avoids implementing schema validation and reference resolution locally ([Exemplar Python §3.4.1](https://github.com/andmigque/exemplar-python/blob/main/SPEC.md#34-development)). If either package is missing, the CLI exits with status 6.

On Linux, run these commands once.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "jsonschema>=4.18"
```

On Windows, run these commands in PowerShell.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install "jsonschema>=4.18"
```

In later sessions, repeat the activation command for your platform. To check the installation, run `python -m unittest` and `python scripts/fedramp_cli.py --help`.

### 1.2 Existing installations

Older checkouts used `config/fedramp/` inside the skill folder. To retain an existing installation, move that directory to `data/fedramp/` before the first search. If the destination already exists, keep both copies separate and choose which release to use. Move any remaining legacy configuration outside the skill folder and remove the old `config/` directory once empty.

If an existing installation is missing a release or snapshot record, search exits with status 5 and leaves the files in place. Run `python scripts/fedramp_cli.py update --release NAME` with the release you want to restore.

## 2. Scripts

[fedramp_cli.py](scripts/fedramp_cli.py) searches a local copy of the consolidated rules and Marketplace data. The CLI downloads data from GitHub on the first search of an empty installation and on each update.

### 2.1 Search

```bash
python scripts/fedramp_cli.py search "AI" "Artificial Intelligence" "20x"
```

One search covers the rules and the Marketplace and prints one JSON object with a `rules` section and a `marketplace` section. A result matches when any term appears in it, and results that hold more terms come first. Later searches use the installed files until you run `update`.

Terms are plain text. Search ignores case, punctuation, and extra spaces. It matches whole words and accepts close spellings for words with five or more letters. `AI` matches "(AI)" and skips "maintain". The spelling `inteligence` matches "Intelligence". You can also separate terms with commas, as in `search "AI,20x"`.

Search skips terms with no letters or numbers. If no terms remain, the CLI exits with status 2 before downloading anything.

### 2.2 Update

```bash
python scripts/fedramp_cli.py update
```

```bash
python scripts/fedramp_cli.py update --release 2026.11.02.01
```

Use the first command for the newest release. Use the second to select a release by name. Both commands refresh the Marketplace snapshot. The CLI checks the rules against their schema and prepares both datasets before replacing the installed pair. If the update fails, stop and report the error.

### 2.3 Show

```bash
python scripts/fedramp_cli.py show rules
```

`show rules` prints the complete installed rules document as JSON. `show marketplace` prints the installed Marketplace product file. Neither command downloads data. On an empty installation, `show` exits with status 5. Run `update` first.

### 2.4 Roadmap requirements

This table maps the PSSecurity Roadmap requirements to CLI commands and output fields.

| Roadmap requirement | Level | Command | Where the answer is |
|---|---|---|---|
| 2.3.1 Install the requested FedRAMP release | MUST | `update --release NAME` | `release` |
| 2.3.2 Find occurrences of a search term | MUST | `search TERM` | `rules.matches` |
| 2.3.3 Show where each occurrence appears | MUST | `search TERM` | `occurrences[].line_number`, `json_path` |
| 2.3.4 Measure the total number of occurrences | MUST | `search TERM` | `rules.count` |
| 2.3.5 Return the complete rules document as JSON text | MUST | `show rules` | standard output |
| 2.4.1 Make the Marketplace data available locally | MUST | `update` | `snapshot` |
| 2.4.2 Find offerings by business category | MUST | `search CATEGORY` | `marketplace.matches` |
| 2.4.3 Show the published certification status | MUST | `search TERM` | `certification_status`, `status_date` |
| 2.4.4 Show services outside the minimum assessment scope | MAY | Outside the product schema | — |
| 2.4.5 Show recorded certification status changes | MAY | `search TERM` | `status_changes` |

## 3. Foundations

### 3.1 Exact wording from the installed release

> [!IMPORTANT]
> Quote rules from the installed release. Name the release in every answer.

FedRAMP rules change over time. An answer is correct for one release, so `release.name`, such as `CR26.v33`, travels with every quote. CR releases are named baseline, `.v`, and version. Historical releases such as `2026.11.02.01` keep their dated names.

### 3.2 Validated before use

Every run validates the consolidated rules against the JSON Schema shipped in the same release, as FedRAMP's AGENTS.md requires. A broken schema or missing Marketplace collection stops the run with exit 5. Rules that violate a valid schema stop the run with exit 7.

Search and show use the documents read and validated together. If an update replaces the installation during those reads, wait for the update to finish and retry the command.

### 3.3 Every match is reported

`rules.count` counts matching lines. `marketplace.count` counts matching product entries. The result lists every match. An offering listed twice in the product file appears twice, each with its own `entry_index`.

### 3.4 Status is the published status

An offering's status is the newest entry for its package ID in the status change log, the file the Marketplace data dictionary names for certification status changes. An offering with no entry reports `No published status`.

### 3.5 A match locates text

> [!IMPORTANT]
> A match shows where a term appears. Applicability comes from FedRAMP's AGENTS.md.

Whether a rule applies depends on certification type, path, class, status, and date. Read the matched entry in full with `show rules`, then follow the interpretation steps in [FedRAMP Rules agent instructions](https://github.com/FedRAMP/rules/blob/main/AGENTS.md). For an offering, its certification type, path, class, status, and status date identify which rules apply to it.

## 4. Rules

### 4.1 Rules file

Follow the [installation, search, citation, and completion rules](rules/rules.md).

## 5. Guides

### 5.1 Output

[Results](outputs/results.md) lists exit codes, JSON fields, and examples.

### 5.2 Data

[Fields](data/fields.md) maps each output field to its source.

## 6. Procedure

* [ ] Read [§4.1](#41-rules-file) and activate the environment in [§1.1](#11-python).
* [ ] For an installation request, a named release, or current data, run [§2.2](#22-update). Check the returned release name before continuing.
* [ ] For a search, run [§2.1](#21-search) with the requested terms. The first search installs the newest release if needed.
* [ ] For a document request or before quoting a matched rule, read the complete installed document with [§2.3](#23-show).
* [ ] On a nonzero exit, consult [§5.1](#51-output) and follow the [failure rules](rules/rules.md#42-failures). Do not report results from a failed command.
* [ ] For rule findings, check [§3.5](#35-a-match-locates-text) and cite the release, stable ID, and JSON path. For offerings, report the published status and the fields in [§3.2 of the rules](rules/rules.md#32-marketplace).
* [ ] Check the counts and matches against [§4.1](#41-rules-file) before reporting the results.

## 7. Sources

7.1 PSSecurity Roadmap, §§1.3, 1.4, 2.3, 2.4.

7.2 [JSON-RPC 2.0 Specification](https://www.jsonrpc.org/specification)

7.3 [Exemplar Python skill](https://github.com/andmigque/exemplar-python/blob/main/exemplar-python/SKILL.md)

7.4 [Exemplar Python rules](https://github.com/andmigque/exemplar-python/blob/main/exemplar-python/rules/rules.md)

7.5 [Audio Master skill](https://github.com/andmigque/audio-master/blob/main/audio-master/SKILL.md)

7.6 [FedRAMP Rules agent instructions](https://github.com/FedRAMP/rules/blob/main/AGENTS.md)

7.7 [FedRAMP Rules maintenance instructions](https://github.com/FedRAMP/rules/blob/main/tools/AGENTS-TOOLS.md)

7.8 [FedRAMP Rules README](https://github.com/FedRAMP/rules/blob/main/README.md)

7.9 [FedRAMP Rules release guide](https://github.com/FedRAMP/rules/blob/main/tools/release/README.md)

7.10 [FedRAMP Marketplace data dictionary](https://github.com/FedRAMP/marketplace-fedramp-gov-data/blob/main/docs/data-dictionary.md)

7.11 [FedRAMP Marketplace data README](https://github.com/FedRAMP/marketplace-fedramp-gov-data/blob/main/README.md)

7.12 [FedRAMP Certification Package Overview schema](https://github.com/FedRAMP/schemas/blob/main/fedramp-certification-package-overview-schema-2026-06-24.json)

7.13 [Agent Skills specification](https://agentskills.io/specification)

7.14 [Best practices for skill creators](https://agentskills.io/skill-creation/best-practices)
