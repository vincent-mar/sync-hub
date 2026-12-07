# Sync Hub

A local-first desktop manager for Rclone file transfer tasks. Sync Hub is designed to coordinate selected OneDrive and Syncthing folders and approved SFTP workspaces from a single device at a time.

[简体中文](README.zh-CN.md)

## macOS desktop preview

The DMG and ZIP bundle Python, Rclone, and a native macOS window. See the [installation and GitHub download guide](docs/install-macos.md).

## Configuration as JSON

Import a JSON or YAML profile, review the definition changes, and apply it. Sync Hub stores the active configuration as JSON. File transfers still require their own preview. Use the [agent instructions](profiles/AGENTS.md), [sample JSON](profiles/example.json), and [JSON Schema](profiles/profile.schema.json) to author profiles.

A shared profile can map directories by device and assign each task to one `execution_node`. Select this device at import to review its resolved local paths and the tasks assigned elsewhere. [Multi-device example](profiles/example-multidevice.json)

## M3 guarded local mirror

A local Sync task can preview additions, overwrites, and removals. Apply it with a one-time, five-minute confirmation after reviewing both deletion limits. Sync Hub retains verified versions and can restore them to a separate empty preset. Use the [M3 test walkthrough](docs/user-guide-en.md#m3-guarded-mirror-and-recovery). Bisync currently provides an initialization rehearsal on disposable replicas.

## M2 local interface

Install the web dependencies with `python3.11 -m pip install -r requirements-web.txt`, then run `python3.11 -m synchub.web` from the project root. See the [browser walkthrough](docs/user-guide-en.md#m2-browser-walkthrough) for an isolated setup. The interface authenticates a loopback session and saves tasks, path presets, language, and appearance to local SQLite.

## M1 local engine

The Python 3.11+ engine can save and reuse local path presets, verify endpoints, preview and run add-only Copy, and show execution logs. Testing used Rclone 1.76.0 on macOS ARM64. See the [M1 isolated walkthrough](docs/user-guide-en.md#m1-engine-walkthrough).

## M0 prototype

Open [prototype/preview.html](prototype/preview.html) in a modern browser. It includes fictional sample data for all eight views and supports task editing, the dry-run and confirmation flow, simulated execution and logs, language switching, and light/dark themes. Task changes and simulated runs last for the current page session. Language and theme are saved where browser storage is available.

The prototype contains no Rclone integration. File paths and engine output are examples. Do not run the sample commands against real directories. Regenerate the offline preview with `python3 prototype/build-preview.py` after editing the prototype source.

## M0 proposal

| Deliverable | Location |
| --- | --- |
| Product requirements and MVP | [PRD](docs/PRD.md) |
| Technology, architecture, and localization | [Architecture](docs/architecture.md) |
| Data model and task format | [Database design](docs/database.md) |
| Execution safety and recovery | [Safety design](docs/security-and-recovery.md) |
| macOS and Windows installation and release | [Packaging design](docs/packaging.md) · [macOS guide](docs/install-macos.md) · [Windows guide](docs/install-windows.md) |
| Milestone acceptance criteria and verification | [Implementation plan](docs/implementation-plan.md) · [Progress report](docs/progress-report.md) |
| Walkthrough | [English user guide](docs/user-guide-en.md) · [中文操作手册](docs/user-guide-zh-CN.md) |
| Changes | [Changelog](CHANGELOG.md) |

M0 proposes a Python/FastAPI service on loopback, a plain JavaScript UI, SQLite, and Rclone CLI. The proposed MVP covers manual, add-only local Copy. The M2 implementation follows the M0 architecture proposal. Native platform support will be reported after installation testing.
