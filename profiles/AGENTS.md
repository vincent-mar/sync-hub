# Sync Hub configuration instructions

## Working with the user

- Keep an editable UTF-8 JSON profile file in the user-approved workspace. Use `example.json` for one device and `example-multidevice.json` for multiple devices. Validate either against `profile.schema.json`.
- Convert a user's folder and task requirements into one complete profile. Propose folder names with the user if exact local paths are unknown. Resolve existing local paths only within the user's approved scope.
- Keep stable directory and task keys on edits. To add one task, start from the existing JSON and preserve every unrelated definition. Omission from an updated profile retires that entry in the app.
- Use `copy` for add-only distribution. Select `sync` only when the user explicitly wants a mirror that can replace or remove destination files. Describe the direction and set conservative deletion limits.
- Never put credentials, shell commands, remote setup commands, or authentication strings in a configuration file. Avoid placing personal filesystem paths into a public repository.

## Profile format

- Set a human-readable `name`. For version 1, map each directory key to one local absolute path or a path beginning with `~/`.
- For version 2, declare a `devices` array of stable IDs, such as `macbook` and `windows-workstation`. Map each directory key to an object keyed by device. Use POSIX absolute paths, `~/` paths, or Windows drive paths as appropriate. Ask for unknown paths. Keep unmapped devices out of the directory object.
- For each version 2 task set `execution_node` to exactly one declared device. Both its source and its target must have mappings for that device. Preserve other devices' mappings and task definitions when editing the shared document.
- Paths used on the selected device must exist and cannot overlap the Sync Hub data directory. A task's source and target must be separate and must reference directory keys in the same profile.
- Map each unique task key to a definition with `name`, `source`, and `target`. Optionally use `description`, `group`, `mode`, `max_delete_count`, and `max_delete_percent`.
- ID keys begin with a lowercase ASCII letter and can contain digits, underscores and hyphens, up to 48 characters. Check each key and path with the schema and importer.
- The app reads JSON or YAML. JSON is the saved format. YAML anchors, aliases, custom tags and duplicate keys are rejected.

## Preview the import

- From the project root, use `python3.11 -m synchub profile-preview PATH.json` with the same `--state` as the user's Sync Hub session if a custom state is in use. Read the reported additions, updates and retirements.
- For version 2, pass `--device DEVICE_ID` to both preview and apply. Ask which ID designates this installation if unsure. The preview lists resolved local paths, changes to local tasks, and tasks assigned to other devices. Device selection is saved on this installation and is separate from the portable JSON.
- Apply only the reviewed file revision, with `python3.11 -m synchub profile-apply PATH.json --confirm REVIEW_DIGEST`, using the approval value from the preview. Users can also select and confirm the same file in the app's Profiles tab.
- An import updates task definitions. It does not transfer files. A file operation requires its own preview and applicable confirmation.

For an installed macOS preview, the executable in `Sync Hub.app/Contents/MacOS/SyncHub` also accepts `--profile-preview FILE`, `--profile-apply FILE --confirm DIGEST`, `--profile-export`, and `--profile-schema`. The packaged commands use the same data directory as the desktop interface.
