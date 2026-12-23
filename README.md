<p align="center">
  <img src="exemplar-logo.svg" alt="Exemplar Python" height=“150” width="150">
</p>

# Exemplar FedRAMP

Search the FedRAMP Consolidated Rules and the FedRAMP Marketplace in one command. Each result identifies the installed rules release and the Marketplace snapshot. Use the [skill instructions](exemplar-fedramp/SKILL.md) to check applicability and cite findings.

## 1. Quick start

From the repository root, enter the skill folder.

```bash
cd exemplar-fedramp
```

Follow [§1.1 of the skill](exemplar-fedramp/SKILL.md#11-python) to create and activate the virtual environment and install `jsonschema`. If you have an older installation, read [§2](#2-upgrading) first.

```bash
python -m unittest
python scripts/fedramp_cli.py search "AI" "Artificial Intelligence" "20x"
```

The first search downloads and validates the latest release. Later searches use local data. For a specific release, run `python scripts/fedramp_cli.py update --release NAME` before searching. See the [output guide](exemplar-fedramp/outputs/results.md) for exit codes and sample results.

## 2. Upgrading

To keep a previously downloaded release, follow [§1.2 of the skill](exemplar-fedramp/SKILL.md#12-existing-installations) before running the CLI.

## 3. Project standard

[Exemplar Python specification](https://github.com/andmigque/exemplar-python/blob/main/SPEC.md)

## 4. License

[GPL-3.0](LICENSE)
