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

The current browser interface performs manual, local, add-only Copy. Presets and history remain in the application's private data directory.
