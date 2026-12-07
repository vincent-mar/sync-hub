# Sync Hub user guide

[简体中文](user-guide-zh-CN.md)

## Try M0

1. Open the [offline prototype](../prototype/preview.html) in a modern browser. In **Sync Tasks**, select **Dry run** on a sample task.
2. Review the simulated additions, updates, deletions, conflicts, and transfer size. Select **Run** to simulate a Copy, then open **Logs**. While the task is running, you can select **Stop** in the task list.
3. Use **Details** to inspect the example command, check simulated connectivity, duplicate, or edit a task. To create a task, choose a template or select sample directories.
4. Preview the Grok Bot sample task to explore the proposed two-way confirmation flow. Read the bridge warning, acknowledge the plan, then enter the sample code shown in the dialog.
5. Switch languages in the top bar or choose a language and appearance under **Settings**. The remaining views show the proposed directory mapping, remote, scheduling, and workflow layouts.

Run results, connectivity, and paths are fictional. Do not run prototype commands against real directories. A page reload resets tasks and logs. Language and theme are saved where browser storage permits.

## Proposed MVP steps

Once the execution engine and task UI ship, register local folders, create an add-only Copy task, generate a dry run, and execute or stop the run. View the outcome in Logs. A preview is required before the first write. Existing target files with differences block the write. Review the directory mapping and generate a new plan if you change the task. See the [safety and recovery design](security-and-recovery.md).

## M1 engine walkthrough

In the prototype, use **Directories → Add path** to save a sample address. Reuse it in any task selector. In **Details**, drag the source folder onto the target to open a preview after the animation. Clicking the target or using **Dry run** works with a keyboard. The preview contains the separate Run action.

The CLI requires Python 3.11+ and Rclone 1.76.0. The example uses its own temporary directory. The staging workspace and target must share a volume for atomic publication. Replace `PLAN_ID` with the identifier returned by preview.

```bash
trial=$(mktemp -d)
mkdir "$trial/source" "$trial/target"
printf 'demo\n' > "$trial/source/Research notes.txt"
python3.11 -m synchub --state "$trial/app" preset-set source "$trial/source"
python3.11 -m synchub --state "$trial/app" preset-set target "$trial/target"
python3.11 -m synchub --state "$trial/app" preview source target
python3.11 -m synchub --state "$trial/app" run PLAN_ID
```

With the same `--state`, use `presets`, `check source target`, `runs`, or `logs ID`. Press Ctrl+C to stop a terminal run. The recorded Rclone commands refer to per-run temporary files and support diagnostics. The offline prototype and M1 CLI run independently.

## M2 browser walkthrough

Use Python 3.11+ and Rclone 1.76.0. Install `requirements-web.txt` in a dedicated virtual environment. This example confines the directory picker to a temporary test workspace.

```bash
python3.11 -m pip install -r requirements-web.txt
trial=$(mktemp -d)
mkdir "$trial/source" "$trial/target"
printf 'demo\n' > "$trial/source/Research notes.txt"
python3.11 -m synchub.web --state "$trial/app" --browse-root "$trial"
```

1. Open the link produced by the launcher. In **Directories**, save the two test paths under stable IDs such as `source` and `target`. Browse or enter the absolute paths.
2. In **Sync Tasks**, create a task using the saved paths. Drag the source folder to the target in **Details**, or select **Dry run**. Review the additions and any existing target conflicts.
3. Select **Run Copy** after reviewing the plan. Stop from the execution dialog or inspect the result in **Logs**. A task that is still running can be reopened from the task list.
4. Set language and appearance in **Settings**. Tasks and preferences persist when the service restarts.

In task **Details**, choose **Check** to compare both saved paths without writing to either folder. Findings are accessible from Logs. The CLI equivalent is `compare source target`.

New tasks default to manual, local, add-only Copy. Presets and history remain in the application's private data directory.

## M3 guarded mirror and recovery

1. Use independent test folders. Select **Sync** for the task and set the maximum deletion count and percentage. The default allows at most 10 deletions and at most 5% of destination files in scope.
2. Drag the source to the target, or select **Dry run**. Review the three lists and the deletion limits. An empty source, unsafe paths or exceeded limits block execution.
3. Acknowledge the review and enter the confirmation code within five minutes. Select **Run Mirror** to apply the plan. The code is tied to the session, task revision and plan. A changed plan requires a new preview.
4. In **Logs**, select **Recover backup**. Choose a registered, separate empty directory, review the preview and restore. The original mirror source and destination, their ancestors and nested paths cannot be recovery destinations. Recovery is add-only.
5. In task **Details**, select **Rehearse Bisync** to list files unique to each side and any same-name conflicts. The rehearsal runs on isolated replicas. Two-way writes remain disabled.

The terminal commands are `sync-preview SRC DST`, `sync-run PLAN_ID`, `recovery-preview MIRROR_RUN_ID RECOVERY_PRESET`, and `recover PLAN_ID`. Use `bisync-preview SRC DST` for an initialization rehearsal. Keep the same `--state` across commands.

## Author sync tasks with an agent

Give the agent [AGENTS.md](../profiles/AGENTS.md), the [sample JSON](../profiles/example.json), and the [schema](../profiles/profile.schema.json). Describe the folders and sync direction. Keep existing task and directory IDs when adding tasks. Use an ignored filename such as `profiles/personal.local.json` for a profile with local machine paths.

Open **Profiles** in the app, select JSON or YAML, review additions, updates and retirements, then apply. One profile is active at a time. Definitions omitted from a replacement profile are retired and their run history is retained. Existing manual tasks remain independent. Copy the active JSON when asking an agent to edit the current profile.

For an installed macOS build, use these commands after replacing the file and review digest.

```bash
"/Applications/Sync Hub.app/Contents/MacOS/SyncHub" --profile-preview profile.json
"/Applications/Sync Hub.app/Contents/MacOS/SyncHub" --profile-apply profile.json --confirm REVIEW_DIGEST
```

Use `--profile-export` for the active JSON and `--profile-schema` for the machine-readable schema. Source installations provide the same subcommands without the leading double dash under `python3.11 -m synchub`. Configuration import updates definitions. File transfers still require a separate dry run.

### Share a profile across devices

Ask the agent to use a version 2 profile, fill in each device's paths for logical directories, and assign an `execution_node` to each task. At import, select this device and review the resolved paths and local task changes. On the command line add `--device macbook` to both preview and apply, substituting the local device ID. Export keeps all device definitions, while the device selection is saved locally. [Multi-device JSON example](../profiles/example-multidevice.json)
