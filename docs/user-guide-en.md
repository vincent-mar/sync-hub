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
