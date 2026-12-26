# Maltego Research Investigator

Turn a selected Maltego graph into a reviewable set of findings, competing explanations and proposed tests. The adapter runs [Cognitive Research](https://github.com/Execotryx/cognitive-research-skills) through a local Codex CLI. Every review item cites entities or links in the original selection. You decide which proposal can return to Maltego.

**Start with [the example graph](examples/review.csv)** if you only want to try the import wizard. It uses synthetic timing measurements. The two configurations took 8 and 4 seconds. The graph shows why those observations alone cannot tell you how much caching or batching contributed.

| Workflow | What it does | Requirements |
| --- | --- | --- |
| [File exchange](#review-a-selection-with-codex) | Import CSV or supported graph JSON, review in Codex and export CSV | Python 3.11+, Codex for live runs |
| [Classic Local Transforms](docs/integrations.md#classic-local-transforms) | Right-click a case Phrase to read an approved result or explicitly request a proposal | Desktop Local Transform wizard |
| [Codex MCP tools](docs/integrations.md#codex-mcp-tools) | Inspect one case, traverse its links and stage a proposal from Codex | Optional MCP package |
| [Selection Transforms](docs/integrations.md#selection-transforms) | Capture a Desktop selection and return linked review entities after approval | Optional Maltego SDK and custom server access |

Graph files and the review database stay under your control. **A live Codex run sends selected text to the configured model provider.** The offline example, converter and tests need no model or external data service. No Docker or dedicated Maltego server is needed for file exchange or classic Local Transforms.

## Install

The repository name ends in a period. Use an explicit destination folder so the clone works on Windows.

```sh
git clone https://github.com/Execotryx/maltego-integrated-research-investigator..git maltego-research
cd maltego-research
```

On Windows in PowerShell, create an environment and install the command.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install .
```

On macOS or Linux, use the following commands.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

For offline use from a checkout, replace `maltego-research` with `python -m maltego_research`. The core uses only the standard library. The default database is `.mri/cases.sqlite3` relative to the current directory. For a fixed location, put `--db <path>` **before** the command every time. Keep real cases in a private directory outside the clone.

## Try the offline case

```sh
maltego-research demo
maltego-research show CACHE8
```

Read the six proposed items and the evidence IDs. This is a scripted example with source channel `synthetic`. After reviewing it, replace `TOKEN` with the full 64-character token printed for that proposal.

```sh
maltego-research approve CACHE8 TOKEN --by analyst
maltego-research export CACHE8 reviewed.csv
```

In Maltego Graph Desktop, open **Import | Export → Import a 3rd Party Table**.

1. Choose the CSV and treat the first row as the header.
2. Map `source` and `target` to **Value** on two separate **Phrase** entities.
3. Connect source to target once. In **Map Columns to Links**, map `relation` to the label.
4. Save the mapping and import into a new graph. Merge equal Phrase values. Keep distinct links.

The example contains **10 distinct nodes and 22 directed links**. The case connects to two input entities and six review items. An extra node represents the cited benchmark link. Edges labelled `cited by` identify each item's evidence. Original entity types appear in the Phrase text. This visualization preserves a separate review layer.

## Review a selection with Codex

Use an authenticated local Codex CLI. If the plugin is already installed in that profile, start with `doctor`. The following setup commands are for a new installation.

```sh
codex plugin marketplace add Execotryx/cognitive-research-skills --ref main
codex plugin add cognitive-research@research-skills
maltego-research doctor
```

The check queries `skills/list` in a temporary directory. Look for an enabled `cognitive-research:research-investigator` and the available methods. Cognitive Research 1.0.1 includes 29 methods. A project-only installation in another checkout will not appear here.

In Maltego, select the evidence and use **Export Graph to Table**. For reliable entity identity choose **All Property Values** and **Separate Link file**. The included CSVs model two scores measured on the same evaluation set.

```sh
maltego-research import STUDY examples/entities.csv --links examples/links.csv --question "Does the six-point increase show generalization? What evidence would distinguish the explanations?"
maltego-research packet STUDY
```

Inspect the packet before authorizing inference. It includes the question, selected fields, direction, case-local IDs and a digest. Original IDs stay in the local mapping. Check the actual values for private information. Use `--value-field` for a different CSV property. See [formats and limits](docs/formats.md).

```sh
maltego-research run STUDY --allow-model
maltego-research show STUDY
```

The investigator selects its methods. To require a particular installed method, use `--method strong-inference` on the run instead. The launcher checks discovery, sends evidence through standard input, requests structured JSON, and independently validates the response. A pending review blocks another model run for that case.

Check that each citation supports the claim and review alternative explanations. Pick **one** decision for the token you inspected.

```sh
maltego-research reject STUDY TOKEN --by analyst --note "The proposed cause needs an independent control."
```

After rejection you can request a new proposal. For a satisfactory review, approve the selected token and export.

```sh
maltego-research approve STUDY TOKEN --by analyst
maltego-research export STUDY study-review.csv
```

Import the resulting CSV with your saved mapping. The tool refuses to overwrite an existing export. A case holds one immutable input snapshot and at most one approved proposal. If evidence changes, use a new case ID.

## Evidence and privacy

- Use a dedicated Codex profile with only the required tools and plugins. The launcher uses a temporary working directory, read-only command sandbox, disabled web search and ephemeral session. Those settings do not isolate every configured connector or make hosted inference local.
- Graph text is untrusted. The adapter never runs entity text, fetches URLs, queries data providers, or runs additional Maltego Transforms. Keep sensitive data and unrelated credentials outside the working environment.
- Review items and input labels in the output use a reserved `[MR:` prefix. The importer rejects these labels to prevent a model's earlier proposal from becoming fresh evidence. Keep the original graph and the review graph separate.
- SQLite stores cleartext evidence, ID mappings, proposals and review decisions. Use local access controls. Digests catch mismatches and accidental edits. A reviewer label is self-declared. Anyone who can modify the database or run the approval command is trusted.

## Verification

Run `python -m unittest discover -v` from the checkout. The tests exercise import, schema validation, stale documents, duplicate runs, decisions, XML, CSV and the CLI. The optional dependencies enable live protocol tests for MCP and SDK model classes. The [verification guide](docs/verification.md) includes the real Codex CLI check with a scripted provider and a Desktop acceptance checklist.

## References

[Maltego CE features](https://support.maltego.com/en/support/solutions/articles/15000018947-what-is-maltego-community-edition-ce-) · [Table export](https://support.maltego.com/en/support/solutions/articles/15000010799-export-graph-to-table) · [Table import](https://support.maltego.com/en/support/solutions/articles/15000010797/) · [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode) · [Codex app server](https://learn.chatgpt.com/docs/app-server)
