# Target specification — ratified rows

This file holds the target-specification rows that are **ratified**. It is
hash-pinned by item 10's repo-hygiene inventory
(`manifests/inventories/item-10.json`), so an edit to a ratified value turns the
`signoff` gate red. It exists so that those rows do not live in `README.md`,
which prose-maintenance roles may edit
([DR-008](decision-records/DR-008-relocate-ratified-target-spec-rows.md)).

The operating-temperature and supply rows were ratified by
[DR-003](decision-records/DR-003-ratify-target-spec-recommendation.md) through
the two-key path (issue #78, operator ruling of 2026-10-02 on issue #31). Their
values and status are carried over unchanged from `README.md`. The supply value
follows [DR-001](decision-records/DR-001-supply-flavor.md), which is itself still
`proposed`; DR-003 is what ratifies the supply row.

The Sensor-output row's Target column was ratified by
[DR-005](decision-records/DR-005-temp-buffer-scope-and-load-assumption.md)
through the same path (issue #137). Only that column is ratified: no CTAT load
requirement and no accuracy limit is set, and loading CTAT also shifts PTAT
(DR-005, "Evidence since 2026-10-09").

Every other target row, and the Sensor-output Stretch column, is an explicit
placeholder (`[TBD]` / `[TBD-n]`) and stays in the "Target specification" table
in [`README.md`](../README.md); no T1 tier is awarded and no draft number there
is a ratified target.

| Parameter | Target | Stretch | Status |
|---|---|---|---|
| Operating temperature | −40…+125 °C | — | ratified (DR-003) |
| Supply | 2.97–3.63 V (3.3 V ±10 %) | — | ratified (DR-003) |
| Sensor output | analog PTAT + CTAT pads, unbuffered; consumer pad load `Rload >= 1 GΩ` on PTAT | not ratified (see [`README.md`](../README.md)) | Target ratified (DR-005); stretch not ratified |
