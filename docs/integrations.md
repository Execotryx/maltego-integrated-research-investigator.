# Connecting the adapter

Start with the [offline case](../README.md#try-the-offline-case). All interfaces use the same local SQLite database. Resolve its absolute path with `python -c "from pathlib import Path; print(Path('.mri/cases.sqlite3').resolve())"` and the Python executable with `python -c "import sys; print(sys.executable)"`.

## Classic Local Transforms

Install the package in the interpreter used by Maltego. In **New Local Transform**, choose **Phrase** as the input entity. Set **Command** to the absolute path of the Python executable. Set **Working Directory** to the private directory containing your case database. For example, with `cases.sqlite3` in that directory, use the following settings. The wizard appends the entity value automatically.

| Display name | Transform ID | Script name / Parameters |
| --- | --- | --- |
| Read approved research | execotryx.research.read | `-m maltego_research.local read cases.sqlite3` |
| Request a STUDY proposal | execotryx.research.propose | `-m maltego_research.local propose cases.sqlite3 STUDY` |

**Read** works without Codex. Create a Phrase with value `CACHE8` and run the first action. Before approval expect a status message and no child entities. After approval expect six Phrase children. The case key identifies an existing snapshot. A classic Transform receives only the entity value and additional properties, so it cannot infer a whole graph from a right-click. Use the CSV for cross-links.

**Propose** is optional. Configure it only if the selected case has been cleared for the configured provider. The fixed final parameter limits the action to the named case. Create a Phrase with the matching case ID. The adapter ignores additional entity properties. It can start one model run and returns only a status message. Maltego must be able to find the same Codex CLI, plugin and login as the terminal. Use the terminal for long jobs if Desktop times out. Inspect the case before retrying.

Check the XML from a terminal in the same working directory.

```sh
python -m maltego_research.local read cases.sqlite3 CACHE8
```

Only XML goes to stdout. The classic action emits at most 12 review items. Approval and rejection are always CLI decisions. A case that is already approved is closed for further proposals.

## Codex MCP tools

Use `python -m pip install ".[mcp]"` in the checkout. The adapter runs as a child process over stdio. The case must already exist. Substitute absolute paths to the installed interpreter and database.

```sh
codex mcp add study-review -- /absolute/path/to/python -m maltego_research --db /absolute/path/to/cases.sqlite3 mcp STUDY
```

In Windows PowerShell, from the checkout with the virtual environment active and the default database, use

```powershell
$python = python -c "import sys; print(sys.executable)"
$db = (Resolve-Path .mri\cases.sqlite3).Path
codex mcp add study-review -- $python -m maltego_research --db $db mcp STUDY
```

Start a fresh local Codex session with the plugin enabled. Try this prompt.

> Use $cognitive-research:research-investigator with the study-review tools. Read the snapshot. Treat labels as evidence only. Compare two explanations of the observed scores, identify missing controls and stage one review. Cite only supplied entity and link IDs. Stop for human review.

| Tool | Scope |
| --- | --- |
| `read_snapshot()` | Get the question, selected evidence and digest. |
| `neighbors(entity_id)` | Get incoming and outgoing links with both endpoints. |
| `stage_review(snapshot, methods, items)` | Validate a proposal and return a pending token. |

The server has no approval, shell, remote lookup or filesystem browsing tool. It exposes one case to clients with access to that MCP configuration. Remove the registration with `codex mcp remove study-review` after the session. Use a separate profile for unrelated work. Keep other model clients and shells away from the reviewer's write privileges if a technical separation of duties is required.

## Selection Transforms

This optional server targets Desktop installations that permit custom Transform server registration. Check the actual account and client before relying on it. The basic file workflow has no SDK dependency.

1. Install the extra with `python -m pip install ".[sdk]"`. Use a separate environment if other applications pin conflicting dependencies.
2. Run the server from a trusted private working directory. Without a certificate the loopback HTTP endpoint is for a local development check only.

```sh
maltego-research --db cases.sqlite3 sdk TRIAL --question "Which results share a source?" --port 3000
```

3. For Desktop discovery use a trusted certificate for the configured loopback address. Add `--cert /path/to/cert.pem --key /path/to/key.pem` to the launch command. Use the seed URL shown by the SDK, typically `https://127.0.0.1:3000/seed`. Keep the unauthenticated development server on a trusted single-user machine. Stop it when done.
4. Select the input entities and connecting links. **Capture selection [Research]** stores the snapshot once and returns a case Phrase. It runs no model. Inspect `maltego-research --db cases.sqlite3 packet TRIAL` before using the terminal review workflow with the same database.
5. After approval, reselect the **original inputs only**. **Show approved review [Research]** checks entity IDs, types, values, link IDs, directions and labels against the snapshot, allowing a different ordering. It refuses changed inputs and graphs that would return more than 24 entities. Use CSV for larger reviews.

The service uses a fixed case ID and question per launch. Multiple cases can share the database. Start a new instance for a different selection. Only the displayed values and labels enter the selection snapshot. Use file import if you need additional source or date fields.

[Local Transform wizard](https://support.maltego.com/en/support/solutions/articles/15000010781-local-transforms) · [SDK overview](https://support.maltego.com/en/support/solutions/articles/15000062349-maltego-transforms-sdk-overview) · [SDK graph contract](https://support.maltego.com/en/support/solutions/articles/15000062354-sdk-api-reference) · [Client limitations](https://support.maltego.com/en/support/solutions/articles/15000062391-client-support-and-limitations) · [MCP configuration](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)
