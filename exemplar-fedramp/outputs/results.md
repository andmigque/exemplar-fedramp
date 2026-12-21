# Output

## 1. Exit codes

| Exit | `status` | Meaning |
|------|----------|---------|
| 0 | `ok` | Searched, updated, or shown |
| 2 | — | Invalid arguments or no term containing a letter or number. Usage goes to standard error with no JSON |
| 4 | `rejected` | FedRAMP published no rules release with that name; nothing changed |
| 5 | `failed` | Download, archive or data error, including a broken schema or a changed installation during a read |
| 6 | `failed` | Missing `jsonschema` or `referencing`. Follow SKILL.md section 1.1 |
| 7 | `invalid` | The rules fail their schema; nothing quoted |

For exits 4 through 7, the CLI returns JSON with an `error` field and writes the message to standard error. On exit 0, `show` prints the requested document. On an empty installation, `show` exits with status 5 and leaves the directory unchanged.

## 2. Fields

### 2.1 Installation

`release` is the installed rules release: `name` (such as `CR26.v33`), `baseline` (empty for historical releases), `version`, `last_updated`, `source_url`, and `files`, the formatted JSON files installed under `data/fedramp/rules`.

`snapshot` is the installed Marketplace data: `source_url`, `commit` (the GitHub commit the ZIP was built from), `products_exported`, `changelog_exported`, and `files`.

### 2.2 Rules

`rules.count` is the total number of matching lines. `rules.matches` groups them by the ID that contains them:

- `stable_id`: the definition, rule, indicator, or control ID; empty outside any ID.
- `json_path`: the path of that ID, or of the section when `stable_id` is empty.
- `terms`: the terms found anywhere in the group.
- `occurrences`: each matching line, with `line_number` in the installed rules file, `json_path` of the line, `line` (trimmed), and `terms`.

Groups that hold more terms come first.

### 2.3 Marketplace

`marketplace.count` is the number of matching offerings. Each match holds `entry_index` (position in the product file), `package_id`, `provider_name`, `service_name`, `certification_type`, `business_categories`, `certification_status`, `status_date`, `certification_path`, `certification_class`, `certified_services`, `status_changes` (oldest first), `terms`, and `fields`, the searched fields the terms hit. [fields.md](../data/fields.md) gives the source of each field.

Offerings that hold more terms come first.

### 2.4 Order

Fields appear as the run reaches them. If the installation changes during a read, the CLI discards the mixed metadata and asks you to retry.

## 3. Examples

Lists are cut to one entry and repeated blocks to a few fields; every value is from a real run.

### 3.1 ok (search)

`search "AI" "Artificial Intelligence" "20x"` on CR26.v33:

```json
{
  "status": "ok",
  "command": "search",
  "release": {
    "name": "CR26.v33",
    "baseline": "CR26",
    "version": "33",
    "last_updated": "2026-12-03",
    "source_url": "https://github.com/FedRAMP/rules/releases/download/CR26.v33/fedramp-consolidated-rules-CR26.v33.zip",
    "files": ["fedramp-consolidated-rules.json", "fedramp-consolidated-rules.schema.json", "fedramp-definitions.json", "20x/fedramp-providers-20x-class-a-rules.json"]
  },
  "snapshot": {
    "source_url": "https://codeload.github.com/FedRAMP/marketplace-fedramp-gov-data/zip/refs/heads/main",
    "commit": "17d050f7fe7c2f7105c87e3362e0eb9bb65fc78c",
    "products_exported": "2026-12-13T05:01:57.873Z",
    "changelog_exported": "2026-12-13T20:59:31.791Z",
    "files": ["fedramp-frc-cso-pkg.json", "fedramp-status-changelog.json"]
  },
  "terms": ["AI", "Artificial Intelligence", "20x"],
  "rules": {
    "count": 86,
    "matches": [
      {
        "stable_id": "FRD-CPF",
        "json_path": "FRD.data.all.FRD-CPF",
        "terms": ["20x"],
        "occurrences": [
          {
            "line_number": 224,
            "json_path": "FRD.data.all.FRD-CPF.definition",
            "line": "\"definition\": \"The combination of a FedRAMP Certification Type (Rev5 or 20x), FedRAMP Certification Path (Program or Agency), and FedRAMP Certification Class (A, B, C, or D) for a cloud service offering.\",",
            "terms": ["20x"]
          }
        ]
      }
    ]
  },
  "marketplace": {
    "count": 228,
    "matches": [
      {
        "entry_index": 2,
        "package_id": "FR2628647238",
        "provider_name": "Eleven Labs Inc.",
        "service_name": "ElevenLabs Platform",
        "certification_type": "20x",
        "business_categories": ["Artificial Intelligence (AI)"],
        "certification_status": "FedRAMP Certified",
        "status_date": "2026-09-23T04:00:00.000Z",
        "certification_path": "Program",
        "certification_class": "Class A",
        "certified_services": ["Text to Speech", "Speech to Text", "Agents"],
        "status_changes": [
          {"from_status": "", "to_status": "FedRAMP In Process", "transition_date": "2026-08-31T04:00:00.000Z", "recorded_date": "2026-08-31T04:00:00.000Z", "cert_type": "20x", "cert_path": "Program", "cert_class": "Unknown"},
          {"from_status": "FedRAMP In Process", "to_status": "FedRAMP Certified", "transition_date": "2026-09-23T04:00:00.000Z", "recorded_date": "2026-09-23T04:00:00.000Z", "cert_type": "20x", "cert_path": "Program", "cert_class": "Class A"}
        ],
        "terms": ["AI", "Artificial Intelligence", "20x"],
        "fields": ["business_category", "certification_type"]
      }
    ]
  }
}
```

### 3.2 ok (search for an ID)

`search "KSI-CED-RAT"` on 2026.11.02.01 finds the indicator and the rule that references it. `rules` section:

```json
{
  "count": 3,
  "matches": [
    {
      "stable_id": "FRC-CLA-MFR",
      "json_path": "FRR.FRC.data.all.CLA.FRC-CLA-MFR",
      "terms": ["KSI-CED-RAT"],
      "occurrences": [
        {"line_number": 3848, "json_path": "FRR.FRC.data.all.CLA.FRC-CLA-MFR.following_information[19]", "line": "\"Key Security Indicators: KSI-CED-RAT (Reviewing All Training)\",", "terms": ["KSI-CED-RAT"]},
        {"line_number": 3879, "json_path": "FRR.FRC.data.all.CLA.FRC-CLA-MFR.related[19]", "line": "\"KSI-CED-RAT\",", "terms": ["KSI-CED-RAT"]}
      ]
    },
    {
      "stable_id": "KSI-CED-RAT",
      "json_path": "KSI.CED.indicators.KSI-CED-RAT",
      "terms": ["KSI-CED-RAT"],
      "occurrences": [
        {"line_number": 10812, "json_path": "KSI.CED.indicators.KSI-CED-RAT", "line": "\"KSI-CED-RAT\": {", "terms": ["KSI-CED-RAT"]}
      ]
    }
  ]
}
```

### 3.3 ok (update a historical release)

`update --release 2026.11.02.01`. Historical releases have no baseline and ship only the consolidated rules and schema:

```json
{
  "status": "ok",
  "command": "update",
  "release": {
    "name": "2026.11.02.01",
    "baseline": "",
    "version": "2026.11.02.01",
    "last_updated": "2026-11-02",
    "source_url": "https://github.com/FedRAMP/rules/releases/download/2026.11.02.01/fedramp-consolidated-rules-2026.11.02.01.zip",
    "files": ["fedramp-consolidated-rules.json", "fedramp-consolidated-rules.schema.json"]
  },
  "snapshot": {"commit": "17d050f7fe7c2f7105c87e3362e0eb9bb65fc78c", "products_exported": "2026-12-13T05:01:57.873Z", "changelog_exported": "2026-12-13T20:59:31.791Z"}
}
```

### 3.4 rejected

```json
{
  "status": "rejected",
  "command": "update",
  "error": "FedRAMP has published no rules release named NOPE; see https://github.com/FedRAMP/rules/releases"
}
```

### 3.5 failed

A failed download names the URL and the reason, such as `"error": "Cannot download URL: <urlopen error [Errno 111] Connection refused>"`. The previous installation stays in place.

### 3.6 invalid

```json
{
  "status": "invalid",
  "command": "search",
  "release": {"name": "CR26.v33"},
  "error": "fedramp-consolidated-rules.json has 1 schema violation: (root): 'KSI' is a required property"
}
```

### 3.7 missing dependency

```json
{
  "status": "failed",
  "error": "Cannot load jsonschema (No module named 'jsonschema'). Run python -m pip install 'jsonschema>=4.18' in the skill's virtual environment."
}
```
