# Input and review formats

## CSV

Use UTF-8 with an optional BOM and a comma or semicolon delimiter. The importer accepts these layouts.

| Export | Required columns | Behavior |
| --- | --- | --- |
| Value pairs | `Source Entity,Target Entity` or `source,target` | Exact equal values merge. Optional `relation` or `label` names the directed edge. Distinct entities with identical text cannot be recovered. |
| Flat entities | `EntityID,EntityType` plus a value column | Keeps equal display values with different IDs separate. Pass `--value-field` to choose another value column. |
| Grouped entities | Type and display header, then header starting with `EntityID` | Accepts repeated groups and an optional link block at the end. |
| Links | `LinkID,SourceEntityID,TargetEntityID,maltego.link.label` | Accepts the optional display header. Use `--links` for a separate file. |

Value resolution checks `value`, `entityvalue`, `text`, `phrase`, `name`, `title`, and `fqdn` in that order. A grouped export can also use its first property. Inspect the preview. Unrecognized or unusually complex types should be reduced to the desired display value before import. A missing link label falls back to the Transform display name or a generic link. Explicit `origin` and `observed_at` are carried forward when supplied. Extra property columns are discarded.

## JSON

Use an object with `entities` and `links` arrays. See [the benchmark](../examples/benchmark.json). The same object may be wrapped in `graph` or `input.graph`. A link supports `source` and `target` or `sourceId` and `targetId`. An entity can have a direct scalar `value` or name a property with `valueRef`. The loader accepts the corresponding SDK v3 property list. Entities must have distinct IDs. Link IDs are optional and must be unique when supplied.

```sh
maltego-research import PERF examples/benchmark.json --question "What caused the speedup?"
maltego-research packet PERF
maltego-research run PERF --allow-model --method strong-inference
```

Desktop Graph JSON and MTGJ are usable only when the JSON layout matches the fields above. The loader does not parse compressed MTGX, XLSX, arbitrary GraphML, nested entities or every Desktop serialization. For unsupported layouts export a CSV using the wizard.

## Proposal contract

The local mapping in `show` connects `E1`, `L1` and similar identifiers to the original graph. The packet sent to Codex contains the case ID, question, selected values, directed links, optional provenance and a digest over that normalized evidence. The source mapping is stored separately. A proposal must reproduce the case ID and digest. Use `schema CASE` for the machine-readable output schema. Runtime checks enforce additional limits.

Example shape for the benchmark above, with the placeholder replaced by the digest from `packet PERF`.

```json
{
  "case_id": "PERF",
  "snapshot": "REPLACE_WITH_PACKET_DIGEST",
  "methods": ["strong-inference"],
  "items": [
    {
      "kind": "hypothesis",
      "text": "Caching alone could explain the improvement.",
      "evidence_ids": ["E1", "E2"]
    },
    {
      "kind": "test",
      "text": "Measure the two missing combinations under the same workload.",
      "evidence_ids": ["L1"]
    }
  ]
}
```

For file-based handoff, run `maltego-research stage PERF proposal.json`. This passes through the same structural checks as Codex output and is marked as a file submission. The adapter records the channel and the reported methods. Direct Codex runs additionally check method availability in the discovered profile. These checks cannot prove the methods were followed or that a citation supports a conclusion.

| Limit | Value |
| --- | --- |
| Raw input | 8 MiB per file, UTF-8 |
| Normalized evidence | 1–400 entities, up to 800 links, up to 96 KiB |
| Entity values and link labels | 320 and 160 printable characters respectively, single line |
| Methods | 1–10 distinct lowercase names with optional digits or hyphens |
| Review | 1–12 distinct items, up to 240 characters each and 32 KiB total |
| References | 1–16 distinct entity or link IDs per item |
| Item kinds | `finding`, `hypothesis`, `contradiction`, `test`, `conclusion`, `uncertainty` |

A review token binds the normalized evidence, local ID map, proposal and source metadata. A decision requires the entire token. Only one proposal can be approved per case. Alternative pending proposals remain visible in history and can be rejected. A rejected proposal cannot be approved. A second identical submission from the same source is rejected. If an interrupted run leaves a reservation, it expires after the requested timeout plus 60 seconds. A timeout does not guarantee that the provider stopped processing the request.

The adapter checks recorded snapshots. It cannot observe changes in an open Desktop graph during file exchange. Export current data to a new case whenever the evidence changes.
