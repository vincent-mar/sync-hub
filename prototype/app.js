const localeIds = ["en", "zh-CN"];
const embeddedLocales = document.querySelector("[data-locales]");
const resources = embeddedLocales ? JSON.parse(embeddedLocales.textContent) : Object.fromEntries(await Promise.all(localeIds.map(async (id) => {
  const response = await fetch(`locales/${id}.json`);
  return [id, await response.json()];
})));

const pages = [
  ["dashboard", "▦"], ["tasks", "⇄"], ["directories", "◇"], ["workflows", "⑂"],
  ["scheduler", "◷"], ["remotes", "◎"], ["logs", "▤"], ["settings", "⚙"],
];
const directories = [
  ["templatesDir", "/demo/OneDrive/Templates"],
  ["templatesDir", "/demo/Syncthing/Templates"],
  ["pptDir", "/demo/Syncthing/PPT"],
  ["backupDir", "/demo/OneDrive/Active-Backup/PPT"],
  ["researchDir", "/demo/OneDrive/Research/Project"],
  ["referenceDir", "/demo/Syncthing/Reference/Project"],
  ["outputDir", "/demo/Syncthing/PPT/Project/output"],
  ["deliverablesDir", "/demo/OneDrive/Deliverables/Project"],
  ["workspaceDir", "/demo/Syncthing/Project/Agent"],
  ["remoteDir", "demo-grok:workspace/Project"],
];
const builtInDirectoryCount = directories.length;
const savedPaths = loadPresets();
directories.push(...savedPaths);

const templates = [
  ["templates", 0, 1, "copy"], ["backup", 2, 3, "copy"], ["research", 4, 5, "copy"],
  ["archive", 6, 7, "copy"], ["bridge", 8, 9, "bisync"],
];

const tasks = templates.map(([title, source, target, mode], index) => ({
  id: String(index + 1), title, source, target, mode, rev: 1,
  status: index === 1 ? "succeeded" : "draft",
}));
const runs = [{
  taskId: "2", title: "backup", state: "succeeded", started: Date.now() - 3_600_000,
  finished: Date.now() - 3_597_000, progress: 3, total: 3, lines: ["INFO  : Project notes.md: Copied (new)", "INFO  : Transferred: 3 / 3, 100%"],
}];
const modes = ["copy", "sync", "bisync", "check"];
const dialog = document.querySelector("#dialog");
const content = document.querySelector("#content");
const nav = document.querySelector("#nav");
const toast = document.querySelector("#toast");
let languageChoice = stored("language", "system");
let theme = stored("theme", matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
let page = "tasks";
let search = "";
let toastTimer;
let scheduleNext = null;

function stored(key, fallback) {
  try {
    return localStorage.getItem(`sync-hub-m0.${key}`) ?? fallback;
  } catch {
    return fallback;
  }
}

function remember(key, value) {
  try {
    localStorage.setItem(`sync-hub-m0.${key}`, value);
  } catch {
    // Preview remains usable when storage is disabled.
  }
}

function loadPresets() {
  try {
    return JSON.parse(stored("path-presets", "[]")).filter((preset) =>
      Array.isArray(preset) && preset.length === 2 && preset.every((part) => typeof part === "string"));
  } catch {
    return [];
  }
}

function directoryName(index) {
  const [label] = directories[index];
  return index < builtInDirectoryCount ? t(label) : label;
}

function currentLocale() {
  if (localeIds.includes(languageChoice)) return languageChoice;
  for (const rawLanguage of navigator.languages) {
    const language = rawLanguage.toLowerCase();
    if (/^zh-(hans|cn|sg)(-|$)/.test(language)) return "zh-CN";
    if (/^en(-|$)/.test(language)) return "en";
  }
  return "en";
}

function t(key, values = {}) {
  return resources[currentLocale()][key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

function html(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}

function button(action, key, style = "", id = "") {
  return `<button type="button" class="button ${style}" data-action="${action}" data-id="${id}">${t(key)}</button>`;
}

function heading(key, action = "") {
  return `<div class="page-head"><div><h1>${t(key)}</h1><p>${t(key + "Desc")}</p></div>${action}</div>`;
}

function notice(title, description) {
  return `<div class="notice"><i aria-hidden="true">i</i><div><strong>${t(title)}</strong><p>${t(description)}</p></div></div>`;
}

function badge(status) {
  return `<span class="status ${status}"><i aria-hidden="true"></i>${t(status)}</span>`;
}

function displayName(item) {
  return item.name ?? t(item.title);
}

function formatDate(timestamp) {
  if (!timestamp) return "—";
  return new Intl.DateTimeFormat(currentLocale(), {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  }).format(timestamp);
}

function summary() {
  const metrics = [
    ["taskCount", tasks.length, "⇄"], ["needsPreview", tasks.filter((task) => task.status === "draft").length, "◷"],
    ["successfulRuns", runs.filter((run) => run.state === "succeeded").length, "✓"],
  ];
  return `<section class="metrics">
    ${metrics.map(([label, value, icon]) => `<div class="metric"><div><span>${t(label)}</span>
      <strong>${value.toLocaleString(currentLocale())}</strong></div><b aria-hidden="true">${icon}</b></div>`).join("")}
  </section>`;
}

function taskRows() {
  const filtered = tasks.filter((task) => [displayName(task), directories[task.source][1], directories[task.target][1]]
    .some((value) => value.toLocaleLowerCase(currentLocale()).includes(search.toLocaleLowerCase(currentLocale()))));
  if (!filtered.length) return `<tr><td colspan="7">${t("emptyTasks")}</td></tr>`;
  return filtered.map((task) => {
    const run = runs.find((record) => record.taskId === task.id);
    const direction = { bisync: "twoWay", check: "compare" }[task.mode] ?? "oneWay";
    const next = task.title === "templates" && scheduleNext ? formatDate(scheduleNext) : t("manual");
    return `<tr>
      <td class="name">${html(displayName(task))}</td>
      <td class="path">
        <div><span class="path-symbol" aria-label="${t("source")}">↗</span>${html(directories[task.source][1])}</div>
        <div><span class="path-symbol" aria-label="${t("destination")}">↳</span>${html(directories[task.target][1])}</div>
      </td>
      <td><span class="mode">${t(task.mode)}</span><span class="direction">${t(direction)}</span></td>
      <td>${badge(task.status)}</td>
      <td class="time optional-column">${formatDate(run?.started)}</td>
      <td class="time optional-column">${next}</td>
      <td class="actions"><div class="task-buttons">${task.status === "running"
        ? button("stop", "stop", "danger", task.id)
        : button("preview", "preview", "text", task.id)}${button("detail", "details", "", task.id)}</div></td>
    </tr>`;
  }).join("");
}

function taskList() {
  return `${heading("tasks", button("new", "newTask", "primary"))}${summary()}
    <section class="panel">
      <div class="panel-head"><h2>${t("allTasks")}</h2>
        <input class="search" type="search" aria-label="${t("search")}" placeholder="${t("search")}" value="${html(search)}">
      </div>
      <div class="table-wrap"><table><thead><tr>
      ${["name", "route", "mode", "status", "lastRun", "nextRun", "actions"].map((key) => {
        const classes = ["lastRun", "nextRun"].includes(key) ? ' class="optional-column"' : "";
        return `<th scope="col"${classes}>${t(key)}</th>`;
      }).join("")}</tr></thead><tbody id="task-rows">${taskRows()}</tbody></table></div>
    </section>${notice("safetyTitle", "safetyDesc")}`;
}

function panel(title, body) {
  return `<section class="panel"><div class="panel-head"><h2>${t(title)}</h2></div><div class="detail">${body}</div></section>`;
}

function article(title, description, extra = "") {
  return `<article><div class="simple-row"><div><h3>${title}</h3><p>${description}</p></div>${extra}</div></article>`;
}

function runHistory(taskId) {
  const visible = taskId ? runs.filter((run) => run.taskId === taskId) : runs;
  if (!visible.length) return `<p class="section-desc">${t("emptyLogs")}</p>`;
  return visible.map((run) => `<article>
    <div class="simple-row"><div><h3>${html(displayName(run))}</h3><p>${formatDate(run.started)}</p></div>${badge(run.state)}</div>
    <p>${t("fileProgress", { done: run.progress, total: run.total })} · ${t("logTime", {
      value: Intl.NumberFormat(currentLocale(), { style: "unit", unit: "second" }).format(Math.round(((run.finished ?? Date.now()) - run.started) / 1000)),
    })}</p>
    <progress value="${run.progress}" max="${run.total}" aria-label="${t("fileProgress", { done: run.progress, total: run.total })}"></progress>
    <pre aria-label="${t("logOutput")}"><code>${html(run.lines.join("\n"))}</code></pre>
  </article>`).join("");
}

function setting(key, values, value) {
  return `<label class="field">${t(key)}<select data-setting="${key}">${values.map(([id, label]) =>
    `<option value="${id}" ${id === value ? "selected" : ""}>${t(label)}</option>`).join("")}</select></label>`;
}

const pageViews = {
  tasks: taskList,
  dashboard: () => `${heading("dashboard")}${summary()}${panel("logs", runHistory())}`,
  directories: () => `${heading("directories", button("preset-new", "newPreset", "primary"))}
    ${panel("pathPresets", `<p class="section-desc">${t("presetDesc")}</p>`
      + directories.map(([, path], index) => article(html(directoryName(index)), html(path),
        index < builtInDirectoryCount ? `<span class="status ready">${t("readyPath")}</span>`
          : button("preset-edit", "edit", "", index))).join(""))}`,
  workflows: () => `${heading("workflows")}${panel("workflows",
    article(t("workflowA"), t("workflowStart"), badge("planned"))
    + article(t("workflowB"), t("workflowFinish"), badge("planned")))}`,
  scheduler: () => `${heading("scheduler")}${panel("scheduler", article(t("appSchedule"), t("appScheduleDesc"))
    + article(t("osSchedule"), t("osScheduleDesc"), badge("planned"))
    + article(t("templates"), t("sampleSchedule"), `<label class="check-line"><input type="checkbox" data-setting="schedule" ${scheduleNext ? "checked" : ""}>${t("scheduleEnabled")}</label>`))}`,
  remotes: () => `${heading("remotes")}${panel("remotes", article(t("remoteGateway"), t("remoteGatewayDesc"))
    + article(t("remoteGrok"), t("remoteGrokDesc")))}${notice("remotePolicy", "remotePolicyDesc")}`,
  logs: () => `${heading("logs")}${panel("logs", runHistory())}`,
  settings: () => `${heading("settings")}${panel("settings",
    setting("language", [["system", "systemLanguage"], ["en", "english"], ["zh-CN", "simplifiedChinese"]], languageChoice)
    + setting("theme", [["light", "light"], ["dark", "dark"]], theme))}${notice("prototype", "simulationNote")}`,
};

function render() {
  document.documentElement.lang = currentLocale();
  document.documentElement.dataset.theme = theme;
  document.title = `${t(page)} · Sync Hub`;
  document.querySelectorAll("[data-key]").forEach((node) => { node.textContent = t(node.dataset.key); });
  document.querySelector("#crumb").textContent = t(page);
  const languageButton = document.querySelector("[data-action=language]");
  languageButton.textContent = t("languageButton");
  languageButton.setAttribute("aria-label", t("switchLanguage"));
  nav.setAttribute("aria-label", t("navigation"));
  nav.innerHTML = pages.map(([key, icon]) => `<a href="#${key}" ${page === key ? 'aria-current="page"' : ""}>
    <span class="nav-icon" aria-hidden="true">${icon}</span>${t(key)}</a>`).join("");
  content.innerHTML = pageViews[page]();
}

function navigate() {
  const route = location.hash.slice(1);
  page = Object.hasOwn(pageViews, route) ? route : "tasks";
  render();
}

function showDialog(title, body, subtitle = "", kind = "") {
  dialog.dataset.kind = kind;
  dialog.innerHTML = `<header class="dialog-head"><div><h2 id="dialog-title">${t(title)}</h2>
    ${subtitle ? `<p>${html(subtitle)}</p>` : ""}</div>
    <button class="icon-button" type="button" data-action="close" aria-label="${t("close")}">×</button></header>${body}`;
  dialog.setAttribute("aria-labelledby", "dialog-title");
  if (!dialog.open) dialog.showModal();
  dialog.querySelector("input:not([type=hidden]), select, [data-action=close]")?.focus();
}

function tell(key) {
  clearTimeout(toastTimer);
  toast.textContent = t(key);
  toastTimer = setTimeout(() => { toast.textContent = ""; }, 3600);
}

function formField(key, input) {
  return `<label class="field">${t(key)}${input}</label>`;
}

function fieldOptions(options, active) {
  return options.map(([id, label]) => `<option value="${id}" ${String(active) === String(id) ? "selected" : ""}>${html(label)}</option>`).join("");
}

function editTask(task) {
  const directoryOptions = directories.map(([, path], index) => [index, `${directoryName(index)} · ${path}`]);
  const routeField = (key, id, index) => formField(key,
    `<select name="${id}">${fieldOptions(directoryOptions, index)}</select>`);
  showDialog(task ? "edit" : "newTask", `<form id="task-form">
    <input type="hidden" name="id" value="${task?.id ?? ""}">
    ${task ? "" : formField("template", `<select name="template">${fieldOptions(
      [["", t("blankTemplate")], ...templates.map(([label], index) => [index, t(label)])], "",
    )}</select>`)}
    ${formField("name", `<input name="name" value="${html(task ? displayName(task) : "")}" required maxlength="90">`)}
    <div class="form-grid">
    ${formField("description", `<input name="description" value="${html(task?.description)}" maxlength="240">`)}
    ${formField("group", `<input name="group" value="${html(task?.group)}" maxlength="60">`)}
    ${routeField("source", "source", task?.source ?? 0)}
    ${routeField("destination", "target", task?.target ?? 1)}
    ${formField("mode", `<select name="mode">${fieldOptions(modes.map((mode) => [mode, t(mode)]), task?.mode ?? "copy")}</select>`)}
    ${formField("executionDevice", `<input value="${t("device")}" readonly>`)}
    </div><p class="section-desc">${t("advancedDesc")}</p>
    <div class="dialog-actions">${button("close", "cancel")}<button class="button primary">${t("save")}</button></div>
  </form>`, "", "form");
}

function taskCommand(task, preview = false) {
  const literal = (value) => "'" + value.replaceAll("'", "'\\''") + "'";
  const args = [task.mode, literal(directories[task.source][1]), literal(directories[task.target][1])];
  if (task.mode === "copy") args.push("--ignore-existing");
  if (preview && task.mode !== "check") args.push("--dry-run");
  return ["rclone", ...args].join(" ");
}

function showCommand(task) {
  showDialog("command", `<pre><code>${html(taskCommand(task))}</code></pre>
    <p class="section-desc">${t("commandNote")}</p>
    <div class="dialog-actions">${button("command-copy", "copyCommand", "primary", task.id)}</div>`, displayName(task));
}

function presetForm(index) {
  const existing = directories[index];
  showDialog(existing ? "editPreset" : "newPreset", `<form id="preset-form">
    <input type="hidden" name="slot" value="${existing ? index : ""}">
    ${formField("presetName", `<input name="label" maxlength="90" required value="${html(existing?.[0])}">`)}
    ${formField("presetPath", `<input name="path" maxlength="480" required value="${html(existing?.[1])}">`)}
    <div class="dialog-actions">${button("close", "cancel")}<button class="button primary">${t("savePreset")}</button></div>
  </form>`);
}

function savePreset(form, values) {
  const index = values.slot === "" ? directories.length : Number(values.slot);
  const path = values.path.trim();
  const label = values.label.trim();
  if (!path || !label) {
    tell("presetInvalid");
    return;
  }
  if (directories.some(([, value], slot) => value === path && slot !== index)) {
    tell("presetDuplicate");
    return;
  }
  directories[index] = [label, path];
  remember("path-presets", JSON.stringify(directories.slice(builtInDirectoryCount)));
  for (const task of tasks) {
    if (task.status !== "running" && [task.source, task.target].includes(index)) {
      task.rev++;
      task.plan = null;
      task.approval = null;
      task.status = "draft";
    }
  }
  form.closest("dialog").close();
  render();
  tell("presetSaved");
}

function transferRoute(task) {
  const active = task.status !== "running";
  return `<div class="transfer-guide">
    <div class="transfer-route" data-transfer-route="${task.id}">
      <div class="route-end source-end" data-draggable="${active}">
        <span class="folder" aria-hidden="true"></span>
        <strong>${t("source")}</strong>
        <span>${html(directories[task.source][1])}</span>
      </div>
      <div class="route-arrow" aria-hidden="true">${task.mode === "bisync" ? "⇄" : "→"}</div>
      <button type="button" class="route-end destination-end" data-action="route-preview" data-id="${task.id}" ${active ? "" : "disabled"}>
        <span class="folder" aria-hidden="true"></span>
        <strong>${t("destination")}</strong>
        <span>${html(directories[task.target][1])}</span>
        ${active ? `<small>${t("dropTarget")}</small>` : ""}
      </button>
    </div>
    <p class="section-desc">${active ? t("dragHint") : t("running")}</p>
  </div>`;
}

function animatePreview(task) {
  const route = dialog.querySelector("[data-transfer-route]");
  if (!route || route.classList.contains("dropping") || task.status === "running") return;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
    showPreview(task);
    return;
  }
  route.classList.remove("dragging", "drag-over");
  route.classList.add("dropping");
  route.parentElement.querySelector(".section-desc").textContent = t("dropSent");
  setTimeout(() => {
    if (dialog.open && route.isConnected) showPreview(task);
  }, 260);
}

function showDetails(task) {
  showDialog("details", `${transferRoute(task)}
    <p class="route-status">${t("executionDevice")} · ${t("device")} ${badge(task.status)}</p>
    ${task.mode === "bisync" ? notice("safetyTitle", "bridgeWarning") : ""}
    <div class="dialog-actions">
      ${button("connect", "checkConnection", "", task.id)}${button("command", "command", "", task.id)}
      ${button("task-logs", "viewLogs", "", task.id)}
      ${task.status === "running" ? button("stop", "stop", "danger", task.id) :
        button("route-preview", "preview", "primary", task.id) + button("edit", "edit", "", task.id)
        + button("duplicate", "duplicate", "", task.id) + button("delete-review", "remove", "danger", task.id)}
    </div>`, displayName(task));
}

function showPreview(task) {
  const highRisk = ["sync", "bisync"].includes(task.mode);
  const plan = { id: crypto.randomUUID(), rev: task.rev, highRisk };
  task.plan = plan;
  task.status = highRisk ? "review" : "ready";
  const stats = [
    ["added", task.mode === "check" ? "—" : "3"], ["updated", task.mode === "copy" ? "0" : "—"],
    ["removed", task.mode === "sync" ? "1" : task.mode === "bisync" ? t("unknown") : "0"],
    ["conflicts", task.mode === "bisync" ? t("unknown") : t("none")],
    ["bytes", task.mode === "copy" ? "12.4 MiB" : t("unknown")], ["status", t("estimate")],
  ];
  render();
  showDialog("preview", `<div class="preview-grid">${stats.map(([key, value]) =>
    `<div>${t(key)}<strong>${value}</strong></div>`).join("")}</div>
    <pre><code>${html(taskCommand(task, true))}</code></pre>
    <p class="section-desc">${t(highRisk ? "previewRisk" : "previewReady")}</p>
    ${task.mode === "bisync" ? notice("safetyTitle", "bridgeWarning") : ""}
    <div class="dialog-actions">${button("close", "cancel")}${highRisk
      ? button("confirm", "approve", "primary", task.id) : button("run", "run", "primary", task.id)}</div>`, displayName(task));
}

function confirmRisk(task) {
  const code = String(crypto.getRandomValues(new Uint32Array(1))[0] % 900000 + 100000);
  task.approval = { code, plan: task.plan.id, expires: performance.now() + 300_000 };
  showDialog("confirmTitle", `<form id="confirm-form">
    <input type="hidden" name="id" value="${task.id}">
    <p class="section-desc">${t("confirmDesc")} <code class="confirm-code">${code}</code></p>
    <p><label class="check-line"><input type="checkbox" name="acknowledge" required>${t("acknowledge")}</label></p>
    ${formField("enterCode", '<input name="code" inputmode="numeric" pattern="[0-9]{6}" required maxlength="6">')}
    <div class="dialog-actions">${button("close", "cancel")}<button class="button primary">${t("run")}</button></div>
  </form>`, displayName(task));
}

function finishRun(task, run, state) {
  clearInterval(run.timer);
  run.state = state;
  run.finished = Date.now();
  task.status = state;
  run.lines.push(state === "succeeded" ? "INFO  : Transfer completed" : "NOTICE: Run cancelled");
  refreshRun();
  tell(state === "succeeded" ? "runCompleted" : "runStopped");
}

function refreshRun() {
  if (page === "logs" || page === "dashboard") {
    const logPanel = content.querySelector(".detail");
    if (logPanel) logPanel.innerHTML = runHistory();
  } else if (page === "tasks") {
    content.querySelector("#task-rows").innerHTML = taskRows();
    const metrics = content.querySelector(".metrics");
    metrics.outerHTML = summary();
  }
  if (dialog.open && dialog.dataset.kind === "logs") {
    dialog.querySelector(".detail").innerHTML = runHistory(dialog.dataset.taskId);
  }
}

function startRun(task) {
  if (!task.plan || task.plan.rev !== task.rev || task.status === "running") return;
  task.plan = null;
  task.approval = null;
  task.status = "running";
  const run = {
    taskId: task.id, title: task.title, name: task.name, state: "running", started: Date.now(),
    progress: 0, total: 3, lines: ["INFO  : Starting sample run"],
  };
  runs.unshift(run);
  dialog.close();
  refreshRun();
  tell("runStarted");
  run.timer = setInterval(() => {
    run.progress++;
    run.lines.push(`INFO  : Checks: ${run.progress} / ${run.total}`);
    if (run.progress === run.total) {
      finishRun(task, run, "succeeded");
    } else {
      refreshRun();
    }
  }, 950);
}

function stopRun(task) {
  const run = runs.find((record) => record.taskId === task.id && record.state === "running");
  if (!run) return;
  if (dialog.open) dialog.close();
  finishRun(task, run, "cancelled");
}

const actions = {
  language: () => {
    languageChoice = currentLocale() === "en" ? "zh-CN" : "en";
    remember("language", languageChoice);
    render();
  },
  new: () => editTask(),
  edit: (task) => editTask(task),
  detail: (task) => showDetails(task),
  close: () => dialog.close(),
  preview: (task) => showPreview(task),
  "route-preview": (task) => animatePreview(task),
  "preset-new": () => presetForm(),
  "preset-edit": (_, control) => presetForm(Number(control.dataset.id)),
  run: (task) => { if (!task.plan?.highRisk) startRun(task); },
  stop: (task) => stopRun(task),
  connect: (task) => showDialog("checkConnection", notice("status", "connectionResult"), displayName(task)),
  command: (task) => showCommand(task),
  "command-copy": async (task) => {
    try {
      await navigator.clipboard.writeText(taskCommand(task));
      tell("commandCopied");
    } catch {
      tell("clipboardDenied");
    }
  },
  "task-logs": (task) => {
    dialog.dataset.taskId = task.id;
    showDialog("logs", `<section class="detail">${runHistory(task.id)}</section>`, displayName(task), "logs");
  },
  confirm: (task) => confirmRisk(task),
  duplicate: (task) => {
    tasks.push({ ...task, id: crypto.randomUUID(), name: t("taskDuplicate", { name: displayName(task) }),
      rev: 1, plan: null, approval: null, status: "draft" });
    dialog.close();
    search = "";
    render();
    tell("saveSuccess");
  },
  "delete-review": (task) => showDialog("removeTitle", `<p>${t("removeDesc")}</p>
    <div class="dialog-actions">${button("close", "cancel")}${button("delete", "remove", "danger", task.id)}</div>`, displayName(task)),
  delete: (task) => {
    tasks.splice(tasks.indexOf(task), 1);
    dialog.close();
    render();
    tell("removeSuccess");
  },
};

document.addEventListener("click", (event) => {
  const control = event.target.closest("[data-action]");
  if (!control) return;
  actions[control.dataset.action]?.(tasks.find((task) => task.id === control.dataset.id), control);
});

let folderDrag;

dialog.addEventListener("pointerdown", (event) => {
  const source = event.target.closest('.source-end[data-draggable="true"]');
  if (!source || event.button !== 0 || !event.isPrimary) return;
  const route = source.closest("[data-transfer-route]");
  source.setPointerCapture(event.pointerId);
  folderDrag = { source, route, pointerId: event.pointerId, x: event.clientX, y: event.clientY };
});

dialog.addEventListener("pointermove", (event) => {
  const drag = folderDrag;
  if (!drag || event.pointerId !== drag.pointerId) return;
  if (!drag.ghost && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 10) {
    drag.ghost = drag.source.querySelector(".folder").cloneNode();
    drag.ghost.classList.add("folder-ghost");
    drag.route.append(drag.ghost);
    drag.route.classList.add("dragging");
  }
  if (!drag.ghost) return;
  drag.ghost.style.left = `${event.clientX}px`;
  drag.ghost.style.top = `${event.clientY}px`;
  drag.route.classList.toggle("drag-over", overDestination(event, drag.route));
});

function overDestination(event, route) {
  const box = route.querySelector(".destination-end").getBoundingClientRect();
  return event.clientX >= box.left && event.clientX <= box.right
    && event.clientY >= box.top && event.clientY <= box.bottom;
}

function finishDrag(event) {
  const drag = folderDrag;
  if (!drag || event.pointerId !== drag.pointerId) return;
  folderDrag = null;
  drag.ghost?.remove();
  drag.route.classList.remove("dragging", "drag-over");
  if (event.type === "pointerup" && drag.ghost && overDestination(event, drag.route)) {
    animatePreview(tasks.find((task) => task.id === drag.route.dataset.transferRoute));
  }
}

dialog.addEventListener("pointerup", finishDrag);
dialog.addEventListener("pointercancel", finishDrag);
dialog.addEventListener("lostpointercapture", finishDrag);

document.addEventListener("input", (event) => {
  if (!event.target.matches(".search")) return;
  search = event.target.value;
  document.querySelector("#task-rows").innerHTML = taskRows();
});

document.addEventListener("change", (event) => {
  const field = event.target;
  if (field.dataset.setting === "language") {
    languageChoice = field.value;
    remember("language", languageChoice);
    render();
    content.querySelector('[data-setting="language"]').focus();
  } else if (field.dataset.setting === "theme") {
    theme = field.value;
    remember("theme", theme);
    render();
    content.querySelector('[data-setting="theme"]').focus();
  } else if (field.dataset.setting === "schedule") {
    scheduleNext = field.checked ? Date.now() + 7_200_000 : null;
  } else if (field.name === "template" && field.value !== "") {
    const [label, source, target, mode] = templates[Number(field.value)];
    field.form.elements.namedItem("name").value = t(label);
    field.form.elements.source.value = source;
    field.form.elements.target.value = target;
    field.form.elements.mode.value = mode;
  }
});

document.addEventListener("submit", (event) => {
  const formId = event.target.getAttribute("id");
  if (!["task-form", "confirm-form", "preset-form"].includes(formId)) return;
  event.preventDefault();
  const values = Object.fromEntries(new FormData(event.target));
  if (formId === "preset-form") {
    savePreset(event.target, values);
    return;
  }
  const task = tasks.find((item) => item.id === values.id);
  if (formId === "confirm-form") {
    const approval = task?.approval;
    if (!approval || approval.code !== values.code || approval.plan !== task.plan?.id
      || approval.expires < performance.now() || !values.acknowledge) {
      tell("invalidCode");
      return;
    }
    startRun(task);
    return;
  }
  if (!values.name.trim()) {
    event.target.elements.namedItem("name").focus();
    return;
  }
  if (values.source === values.target) {
    tell("samePath");
    return;
  }
  const data = {
    name: values.name.trim(), description: values.description, group: values.group,
    source: Number(values.source), target: Number(values.target), mode: values.mode,
    rev: (task?.rev ?? 0) + 1, status: "draft", plan: null, approval: null,
  };
  if (task) Object.assign(task, data);
  else tasks.push({ id: crypto.randomUUID(), ...data });
  search = "";
  dialog.close();
  render();
  tell("saveSuccess");
});

window.addEventListener("hashchange", navigate);
window.addEventListener("languagechange", render);
navigate();
