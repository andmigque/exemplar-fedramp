# Rules

## 1. Install

### 1.1 Release

#### 1.1.1 On update, install the requested release or the newest release if the user gives no name.

#### 1.1.2 Keep every formatted JSON file of the release and discard every minified copy.

#### 1.1.3 Validate the downloaded rules against their schema before they replace the installed release.

### 1.2 Marketplace

#### 1.2.1 Install the product file and the status change log, the two files the Marketplace data dictionary names for products and status changes.

#### 1.2.2 Record the snapshot's commit and the export time of each file.

## 2. Search

### 2.1 Read-only

#### 2.1.1 Show and searches of installed data are read-only.

#### 2.1.2 Only update and the first search on an empty installation may write data. Store downloads in `generated/fedramp/`. Prepare the replacement beside `data/fedramp/` and publish both datasets together.

### 2.2 Validation

#### 2.2.1 Validate the installed rules against their schema before every search and show.

#### 2.2.2 On exit 7, report the violations to the user and quote nothing from that release.

### 2.3 Every match

#### 2.3.1 `count` equals the number of occurrences, and every occurrence is listed.

#### 2.3.2 An offering listed twice is reported twice.

## 3. Citation

### 3.1 Rules

#### 3.1.1 Cite the release name, the stable ID, and the JSON path of every rule finding.

#### 3.1.2 Quote the statement from the installed release, read in full with `show rules`.

#### 3.1.3 Determine applicability with the steps in FedRAMP's AGENTS.md; a match alone locates text.

### 3.2 Marketplace

#### 3.2.1 Cite the package ID, certification status, status date, certification type, path, and class of every offering.

#### 3.2.2 When the change log contains no entry, report `No published status`. Do not infer a status.

## 4. Completion

### 4.1 Done

#### 4.1.1 The task is complete when the script exits 0 and the user has the release name, the counts, and every match that answers the question.

### 4.2 Failures

#### 4.2.1 On exit 4, give the user the release name FedRAMP has not published and the releases page.

#### 4.2.2 On exit 5, report the error. Preserve the previous installation if an update fails.

#### 4.2.3 On exit 6, run SKILL.md section 1.1 and run the command again.
