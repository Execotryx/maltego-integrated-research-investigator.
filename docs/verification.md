# Verification

## Local checks

```sh
python -m unittest discover -v
```

Core tests use Python's standard library. Install `.[mcp]` for the stdio client/server test or `.[sdk]` for the SDK object, registration and loopback discovery tests. Missing optional packages cause explicit skips. The SDK contract test with stand-in objects always runs. No unit test sends a real model request.

For an additional protocol check, supply the root of a trusted Cognitive Research checkout including its local marketplace and plugin manifests. The probe creates a temporary Codex profile, installs that plugin from disk and uses a scripted HTTP endpoint bound to loopback. The temporary profile has no provider credentials. It disables project instruction discovery for the empty temporary working directory. The regular adapter uses your configured profile.

```sh
python -m tests.probe_cli /path/to/cognitive-research-skills
```

A successful probe observes the full investigator and explicitly requested strong-inference instructions, case data and schema in the request from the real CLI. It then verifies the synthetic reply, pending state, scripted test decision and CSV. This tests the interface. It does not evaluate model reasoning or establish Maltego plan entitlements.

## Development checks on 26 December 2026

- Python 3.12 and 3.13 on Linux. Core workflow exercised with synthetic evidence.
- Codex CLI 0.172.0-alpha.2 and Cognitive Research 1.0.1. The two Codex manifests and 30 skill files matched [d487bf6](https://github.com/Execotryx/cognitive-research-skills/tree/d487bf6f8ea735922a97eaa7ad0f17c208f97cdf). The loopback probe passed.
- A separate MCP client using Python MCP 1.29.0 listed the three tools, inspected a snapshot, followed a link, rejected a stale digest and staged a pending review.
- The [Maltego SDK v3 fixture](https://github.com/MaltegoTech/maltego-transforms/blob/aa3fb0fc25f17e125a121647beed2de97f5d19c2/src/tests/resources/graph_request.json) supplied 22 entities and 92 directed links. The graph object imported successfully.
- GitHub Actions tested the core on Linux, Windows and macOS. A separate Linux job installed maltego-transforms 1.4.2 and exercised both registered functions with real SDK types, returning ten entities and 22 links. The Desktop UI still needs the checks below.

## Desktop acceptance checklist

1. Import [the example CSV](../examples/review.csv) into a blank graph. Check 10 distinct nodes, 22 directed links and six separate review items.
2. Stage the offline demo in a fresh database. Use the classic read action on a Phrase named `CACHE8`. Confirm that no proposals appear before approval.
3. Review the evidence and approve the demo token. Run the action again. Check six children and their evidence references. Try an unknown case. It should produce a status message only.
4. Export a small original selection as entities and links. Import it under a new ID and compare the normalized packet with the source, including repeated values, edge direction and labels.
5. Where custom SDK servers are available, capture a selection. Confirm the approved action rejects a changed label or a different selection.
6. Only with approved data and provider settings, try a model-backed run. Inspect all references and decisions. Record the client version, plan, plugin version and any discrepancies.

Keep the test graphs separate from the source evidence.
