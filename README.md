<p align="center">
  <img src="exemplar-fedramp.svg" alt="Exemplar FedRAMP — Consolidated Rules and Marketplace search" width="720">
</p>

# Exemplar FedRAMP

Search the FedRAMP Consolidated Rules and the FedRAMP Marketplace in one command. Use the results to locate rule text, find cloud offerings by business category, and check their published certification status.

## 1. Quick start

Use Python 3.10 or later and `jsonschema`. Installation and updates need network access to GitHub and a writable skill folder. If you have an older installation, [check the upgrade instructions](#2-upgrading) first.

From the repository root, enter the skill folder.

```bash
cd exemplar-fedramp
```

Follow the [Linux or Windows setup instructions](exemplar-fedramp/SKILL.md#11-python) to create and activate the virtual environment and install `jsonschema`. Run the tests, then try a search.

```bash
python -m unittest
python scripts/fedramp_cli.py search "AI" "Artificial Intelligence" "20x"
```

The first search downloads the latest rules and a Marketplace snapshot. Later searches reuse the installed files. Any term can match. Results with more matching terms appear first.

## 2. Upgrading

To retain a release stored in `config/fedramp/`, follow the [migration instructions](exemplar-fedramp/SKILL.md#12-existing-installations) before running the CLI.

## 3. Refresh or select a release

Run `python scripts/fedramp_cli.py update` before answering a question about current data. To select a specific rules release, use `python scripts/fedramp_cli.py update --release NAME` with a [published release name](https://github.com/FedRAMP/rules/releases).

Both commands refresh the Marketplace snapshot. Selecting a historical rules release does **not** select historical Marketplace data. Record `release.name` and `snapshot.commit` together. Let the update finish before starting a search.

## 4. Verify a result

| Result | What to check |
| --- | --- |
| Rules | `rules.count` counts matching lines. Use the stable ID and JSON path to read the full entry and [check applicability](exemplar-fedramp/SKILL.md#35-a-match-locates-text) before quoting it. |
| Marketplace | `marketplace.count` counts matching product entries. Check the package ID, certification status and status date. `No published status` means the change log has no entry for that ID. |

These commands print the installed rules and product documents without downloading data. On an empty installation they exit with code 5.

```bash
python scripts/fedramp_cli.py show rules
python scripts/fedramp_cli.py show marketplace
```

See the [citation requirements](exemplar-fedramp/rules/rules.md#3-citation), [field sources](exemplar-fedramp/data/fields.md), and [JSON examples and exit codes](exemplar-fedramp/outputs/results.md).

## 5. Project standard

[Exemplar Python specification](https://github.com/andmigque/exemplar-python/blob/main/SPEC.md)

## 6. License

[GPL-3.0](LICENSE)
