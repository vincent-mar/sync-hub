# Changelog / 变更记录

## M3 read-only Check · 2026-12-07

- Added read-only local comparison for saved paths, backed by Rclone checks and verified snapshots.
- Exposed source-only, destination-only, different and identical files in the browser and CLI.

## M2 · 2026-12-07

- Connected the bilingual loopback UI to the local Copy engine.
- Added SQLite task definitions and preferences, a constrained directory picker, and authenticated previews, execution, stop, and logs.
- Reused the drag-to-preview interaction and added tests for session isolation, persistence, stale plans, and idempotent runs.

## M1 · 2026-12-07

- Added reusable path presets and drag-to-preview with a keyboard alternative in the offline GUI.
- Added the local Rclone engine, SQLite registry, guarded dry run, atomic add-only publication, cancellation, and redacted logs.
- Verified Unicode and special names, stale plans, external collisions, credential filters, and configuration isolation with temporary fixtures.

## M0 · 2026-12-07

- Added the product, architecture, data model, safety, localization, and release proposals.
- Added an offline bilingual GUI prototype with simulated task, approval and run flows.
- Defined the M1–M2 MVP and measurable acceptance gates for M0–M7.
- Added bilingual documentation for evaluating the prototype and the proposed installation experience.
