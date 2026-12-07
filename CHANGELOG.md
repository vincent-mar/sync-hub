# Changelog / 变更记录

## 0.3.2 multi-device profile preview · 2026-12-07

- Added version 2 profiles with per-device directory paths and one execution device per task. Existing version 1 profiles remain readable.
- Added an explicit device selection in the desktop importer and `--device` in the CLI. The review shows resolved paths and changes for the selected device.
- Added a portable JSON example for agents and a packaged test for device selection and an isolated local Copy.

## 0.3.1 configuration preview · 2026-12-07

- Added previewed JSON and YAML profile imports and export of active JSON.
- Added agent instructions, a JSON example, a published schema and profile commands in the desktop launcher.
- Preserved existing manual tasks when activating a profile and invalidated old transfer previews when imported definitions changed.
- Built DMG and ZIP for Apple Silicon and added ZIP extraction checks to the Intel workflow.

## macOS 0.3.0 preview build · 2026-12-07

- Added a native WKWebView launcher and an embedded Python and Rclone runtime.
- Built and verified a local Apple Silicon DMG and ZIP.
- Added GitHub Actions packaging and runtime checks on separate Apple Silicon and Intel runners.

## M3 guarded local Sync · 2026-12-07

- Added local mirror previews, one-time confirmation bound to the task revision and plan, and deletion count and percentage limits.
- Added verified backups and previewed add-only recovery into an independent empty folder.
- Added a read-only Bisync initialization rehearsal using disposable replicas and work history.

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
