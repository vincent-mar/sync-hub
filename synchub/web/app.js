import { bindFolderDrag } from "./folder-drag.js";

const locales = {};
const langIds = ["en", "zh-CN"];
await Promise.all(langIds.map(async (id) => {
  const [ui, errors] = await Promise.all([
    fetch(`/assets/${id}.json`).then((response) => response.json()),
    fetch(`/assets/errors-${id}.json`).then((response) => response.json()),
  ]);
  locales[id] = { ...ui, ...errors };
}));

const supportedRoutes = ["dashboard", "tasks", "directories", "profiles", "logs", "settings"];
const navIcons = ["▦", "⇄", "◇", "≡", "▤", "⚙"];
const content = document.querySelector("#content");
const nav = document.querySelector("#nav");
const dialog = document.querySelector("#dialog");
const toast = document.querySelector("#toast");
let data = { tasks: [], presets: [], preferences: { language: "system", theme: "system" } };
let historyData = [];
let activeProfile = null;
let profileAssets;
let profileApproval;
let profileUpload;
let activeJob = null;
let page = "tasks";
let toastTimeout;

function language() {
  if (data.preferences.language !== "system") return data.preferences.language;
  for (const value of navigator.languages) {
    if (/^zh-(hans|cn|sg)(-|$)/i.test(value)) return "zh-CN";
    if (/^en(-|$)/i.test(value)) return "en";
  }
  return "en";
}

function t(key, parameters = {}) {
  return (locales[language()][key] ?? locales[language()].engineBlocked)
    .replace(/\{(\w+)\}/g, (_, name) => parameters[name]);
}

function html(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}

function notify(key) {
  clearTimeout(toastTimeout);
  toast.textContent = t(key);
  toastTimeout = setTimeout(() => { toast.textContent = ""; }, 3600);
}

async function api(path, method = "GET", body) {
  const options = { method, cache: "no-store" };
  if (body !== undefined) {
    options.body = JSON.stringify(body);
    options.headers = { "Content-Type": "application/json", "X-Sync-Hub-CSRF": data.csrf ?? "" };
  }
  const response = await fetch(`/api/v1/${path}`, options);
  const json = await response.json();
  if (!response.ok) throw new Error(json.code ?? "engineBlocked");
  return json;
}

function button(action, label, id = "", classes = "") {
  return `<button type="button" class="button ${classes}" data-action="${action}" data-id="${html(id)}">${t(label)}</button>`;
}

function pathOf(id) {
  return data.presets.find((preset) => preset.id === id)?.path ?? id;
}

function field(label, input) {
  return `<label class="field">${t(label)}${input}</label>`;
}

function head(pageId, action = "") {
  return `<div class="page-head"><div><h1>${t(pageId)}</h1><p>${t(`${pageId}Desc`)}</p></div>${action}</div>`;
}

function panel(title, body) {
  return `<section class="panel"><div class="panel-head"><h2>${t(title)}</h2></div><div class="detail">${body}</div></section>`;
}

function formatDate(value) {
  return new Intl.DateTimeFormat(language(), {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  }).format(value * 1000);
}

function badge(state) {
  return `<span class="status ${html(state)}"><i aria-hidden="true"></i>${t(state)}</span>`;
}

function show(title, body, subtitle = "") {
  delete dialog.dataset.job;
  dialog.innerHTML = `<header class="dialog-head"><div><h2 id="dialog-title">${t(title)}</h2>
    ${subtitle ? `<p>${html(subtitle)}</p>` : ""}</div>
    <button class="icon-button" type="button" data-action="close" aria-label="${t("close")}">×</button></header>${body}`;
  dialog.setAttribute("aria-labelledby", "dialog-title");
  if (!dialog.open) dialog.showModal();
}

function formOptions(options, selection) {
  return options.map(([value, label]) =>
    `<option value="${html(value)}" ${selection === value ? "selected" : ""}>${html(label)}</option>`).join("");
}

function tasksPage() {
  const manualCount = data.presets.filter((preset) => !preset.profile_key).length;
  let body = `<p class="section-desc">${t(manualCount < 2 ? "noPresets" : "noTasks")}</p>
    <p><a href="#profiles">${t("importProfile")}</a></p>`;
  if (data.tasks.length) {
    body = data.tasks.map((task) => {
      const last = historyData.find((run) => run.task_id === task.id);
      const active = data.active?.task === task.id;
      const status = active ? "running" : last?.state ?? "draft";
      const actions = active ? button("resume", "liveExecution", task.id, "primary")
        : button("detail", "details", task.id) + button("preview", "preview", task.id, "text");
      return `<article class="simple-row"><div>
        <h3>${html(task.name)}</h3><p>${html(pathOf(task.source))} → ${html(pathOf(task.target))}</p>
        <p>${t(task.mode)} · ${t(task.profile_key ? "profileOwned" : "manual")} · ${badge(status)} ${last ? formatDate(last.started) : ""}</p>
        ${task.description ? `<p>${html(task.description)}</p>` : ""}</div>
        <div class="task-buttons">${actions}</div></article>`;
    }).join("");
  }
  return `${head("tasks", manualCount > 1 ? button("task-new", "newTask", "", "primary") : "")}
    ${panel("allTasks", body)}`;
}

function directoryPage() {
  const body = data.presets.map((preset) => `<article class="simple-row"><div><h3>${html(preset.profile_key ?? preset.id)}</h3>
    <p>${html(preset.path)}</p></div>${preset.profile_key
      ? `<a href="#profiles">${t("profileOwned")}</a>` : button("preset-edit", "edit", preset.id)}</article>`).join("");
  return `${head("directories", button("preset-new", "newPreset", "", "primary"))}
    ${panel("pathPresets", body || `<p class="section-desc">${t("noPresets")}</p>`)}`;
}

function profilesPage() {
  const profile = activeProfile?.profile;
  const device = activeProfile?.device;
  return `${head("profiles")}
    ${panel("importProfile", `<form id="profile-file-form">
      ${field("profileFile", '<input type="file" name="profile_file" accept=".json,.yaml,.yml" required>')}
      <p class="section-desc">${t("profileNoSync")}</p>
      <div class="dialog-actions"><button class="button primary">${t("profileReview")}</button></div>
    </form>`)}
    <div class="notice"><div><strong>${t("agentSupport")}</strong>
      <p>${t("agentSupportDesc")}</p><div class="dialog-actions">
        ${button("profile-template", "profileTemplate")}${button("profile-device-template", "profileDeviceTemplate")}${button("profile-agent", "profileAgent")}
      </div></div></div>
    ${profile ? `<br>${panel("profileActive", `<article><h3>${html(profile.name)}</h3>
      <p>${t("profileCounts", { paths: Object.keys(profile.directories).length, tasks: Object.keys(profile.tasks).length })}</p>
      ${device ? `<p>${t("device")} · <code>${html(device)}</code></p>
        <p>${t("profileLocalTasks", { tasks: Object.values(profile.tasks).filter((task) => task.execution_node === device).length })}</p>` : ""}
      ${button("profile-copy", "profileCopyJson")}</article>`)}` : ""}`;
}

function profileReview(upload, report) {
  profileApproval = { ...upload, approval: report.approval };
  const rows = ["directories", "tasks"].map((section) => `<div><h3>${t(section)}</h3>
    ${[["add", "profileAdd"], ["update", "profileUpdate"], ["remove", "profileRetire"]].map(([key, label]) =>
      `<p>${t(label)} · ${report[section][key].length}${report[section][key].length
        ? `<br><code>${html(report[section][key].join(", "))}</code>` : ""}</p>`).join("")}</div>`);
  const local = report.device ? `<p>${t("device")} · <code>${html(report.device)}</code></p>
    <details open><summary>${t("profileLocalPaths")}</summary><dl>${Object.entries(report.local_paths).map(([key, path]) =>
      `<dt><code>${html(key)}</code></dt><dd><code>${html(path)}</code></dd>`).join("")}</dl></details>` : "";
  const others = report.other_tasks?.length ? `<p>${t("profileOtherTasks")} · <code>${html(report.other_tasks.join(", "))}</code></p>` : "";
  show("profileReview", `${local}<div class="form-grid">${rows.join("")}</div>${others}<p>${t("profileNoSync")}</p>
    <details><summary>${t("profileJson")}</summary><pre><code>${html(JSON.stringify(report.configuration, null, 2))}</code></pre></details>
    <div class="dialog-actions">${button("close", "cancel")}${button("profile-apply", "profileApply", "", "primary")}</div>`, report.name);
}

function chooseProfileDevice(report) {
  const options = [["", t("profileChooseDevice")], ...report.devices.map((id) => [id, id])];
  show("profileChooseDevice", `<form id="profile-device-form">
    <p>${t("profileDeviceScope")}</p>
    ${field("device", `<select name="device" required>${formOptions(options, report.suggested_device ?? "")}</select>`)}
    <div class="dialog-actions">${button("close", "cancel")}<button class="button primary">${t("profileReview")}</button></div>
  </form>`, report.name);
}

async function reviewProfileFile(file) {
  if (!file || file.size === 0) return notify("profile_invalid");
  if (file.size > 65536) return notify("profile_too_large");
  const format = /\.json$/i.test(file.name) ? "json" : /\.ya?ml$/i.test(file.name) ? "yaml" : null;
  if (!format) return notify("profile_format");
  const upload = { text: await file.text(), format };
  const report = await api("profile/preview", "POST", upload);
  if (report.requires_device) {
    profileUpload = upload;
    chooseProfileDevice(report);
  } else {
    profileReview(upload, report);
  }
}

function logsPage(title) {
  const rows = historyData.map((run) => `<article class="simple-row"><div>
    <h3>${html(run.task_name ?? run.id)}</h3><p>${formatDate(run.started)} · ${badge(run.state)}</p></div>
    <div class="task-buttons">
    ${run.backup ? button("recovery", "restoreBackup", run.id) : ""}
    ${run.comparison ? button("comparison-result", "check", run.id) : button("logs", "viewLogs", run.id)}</div></article>`).join("");
  return `${head(title)}${panel("recentRuns", rows || `<p class="section-desc">${t("emptyLogs")}</p>`)}`;
}

function settingsPage() {
  const languageOptions = [["system", t("systemLanguage")], ["en", t("english")], ["zh-CN", t("simplifiedChinese")]];
  const themeOptions = [["system", t("systemTheme")], ["light", t("lightTheme")], ["dark", t("darkTheme")]];
  return `${head("settings")}${panel("settings", `<form id="preferences">
    ${field("language", `<select name="language">${formOptions(languageOptions, data.preferences.language)}</select>`)}
    ${field("theme", `<select name="theme">${formOptions(themeOptions, data.preferences.theme)}</select>`)}
    </form>`)}`;
}

function render() {
  document.documentElement.lang = language();
  const chosen = data.preferences.theme;
  document.documentElement.dataset.theme = chosen === "system"
    ? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light") : chosen;
  document.querySelectorAll("[data-text]").forEach((node) => { node.textContent = t(node.dataset.text); });
  document.querySelector("#crumb").textContent = t(page);
  document.querySelector("#language").textContent = t("languageButton");
  document.querySelector("#language").setAttribute("aria-label", t("switchLanguage"));
  document.title = `${t(page)} · Sync Hub`;
  nav.setAttribute("aria-label", t("navigation"));
  nav.innerHTML = supportedRoutes.map((route, index) =>
    `<a href="#${route}" ${page === route ? 'aria-current="page"' : ""}>
    <span class="nav-icon" aria-hidden="true">${navIcons[index]}</span>${t(route)}</a>`).join("");
  const views = { tasks: tasksPage, directories: directoryPage, profiles: profilesPage, settings: settingsPage };
  content.innerHTML = views[page] ? views[page]() : logsPage(page);
  content.setAttribute("aria-busy", "false");
}

async function reload() {
  data = await api("bootstrap");
  if (["tasks", "logs", "dashboard"].includes(page)) historyData = await api("runs");
  if (page === "profiles") {
    activeProfile = await api("profile");
    profileAssets ??= await Promise.all(["profile.example.json", "profile-agent.md", "profile.multidevice.json"].map(async (name) => {
      const response = await fetch(`/assets/${name}`);
      if (!response.ok) throw new Error("workspaceUnavailable");
      return response.text();
    }));
  }
  render();
}

function taskForm(task, duplication = false) {
  const options = data.presets.filter((preset) => !preset.profile_key).map(({ id, path }) => [id, `${id} · ${path}`]);
  const name = duplication ? t("taskDuplicate", { name: task.name }) : task?.name;
  const templates = ["templates", "backup", "research", "archive"];
  show(task && !duplication ? "edit" : "newTask", `<form id="task-form">
    <input type="hidden" name="taskId" value="${duplication ? "" : task?.id ?? ""}">
    <input type="hidden" name="revision" value="${task?.revision ?? ""}">
    ${task ? "" : field("template", `<select data-template>${formOptions([["", t("blankTemplate")], ...templates.map((key) => [key, t(key)])], "")}</select>`)}
    ${field("name", `<input name="name" required maxlength="90" value="${html(name)}">`)}
    ${field("description", `<input name="description" maxlength="1000" value="${html(task?.description)}">`)}
    ${field("group", `<input name="group" maxlength="90" value="${html(task?.group)}">`)}
    <div class="form-grid">
    ${field("source", `<select name="source">${formOptions(options, task?.source ?? options[0]?.[0])}</select>`)}
    ${field("destination", `<select name="target">${formOptions(options, task?.target ?? options[1]?.[0])}</select>`)}
    </div>
    ${field("mode", `<select name="mode">${formOptions([["copy", t("copy")], ["sync", t("sync")]], task?.mode ?? "copy")}</select>`)}
    <div id="mirror-policy" ${task?.mode !== "sync" ? "hidden" : ""}>
      <div class="form-grid">
        ${field("maxDeleteCount", `<input name="max_delete_count" type="number" min="0" step="1" value="${task?.max_delete_count ?? 10}" required>`)}
        ${field("maxDeletePercent", `<input name="max_delete_percent" type="number" min="0" max="100" step="1" value="${task?.max_delete_percent ?? 5}" required>`)}
      </div>
      <p class="section-desc">${t("mirrorSafety")}</p>
    </div>
    <div class="dialog-actions">${button("close", "cancel")}<button class="button primary">${t("save")}</button></div>
    </form>`);
}

function presetForm(preset) {
  show(preset ? "editPreset" : "newPreset", `<form id="preset-form">
    ${field("presetId", `<input name="id" pattern="[a-z][a-z0-9_\\-]{0,63}" value="${html(preset?.id)}" ${preset ? "readonly" : ""} required>`)}
    ${field("localPath", `<input name="path" value="${html(preset?.path)}" required>`)}
    ${button("browse", "chooseFolder")}<div id="folder-browser"></div>
    <div class="dialog-actions">${button("close", "cancel")}<button class="button primary">${t("savePreset")}</button></div>
    </form>`);
}

function details(task) {
  show("details", `<div class="transfer-guide">
    <div class="transfer-route" data-transfer-route="${task.id}">
      <div class="route-end source-end" data-draggable="true"><span class="folder" aria-hidden="true"></span>
        <strong>${t("source")}</strong><span>${html(pathOf(task.source))}</span></div>
      <div class="route-arrow" aria-hidden="true">→</div>
      <button type="button" class="route-end destination-end" data-action="drag-preview" data-id="${task.id}">
        <span class="folder" aria-hidden="true"></span><strong>${t("destination")}</strong>
        <span>${html(pathOf(task.target))}</span><small>${t("dropTarget")}</small></button>
    </div><p class="section-desc">${t("dragHint")}</p>
    </div><div class="dialog-actions">
      ${button("check", "checkConnection", task.id)}${button("compare", "check", task.id)}
      ${button("bisync-preview", "bisyncPreview", task.id)}
      ${button("drag-preview", "preview", task.id, "primary")}
      ${task.profile_key ? `<a class="button" href="#profiles" data-action="close">${t("profileOwned")}</a>` :
        button("edit", "edit", task.id) + button("duplicate", "duplicate", task.id)
        + button("delete-review", "remove", task.id, "danger")}</div>`, task.name);
}

async function browse(path = "") {
  const result = await api(`folders?path=${encodeURIComponent(path)}`);
  const browser = document.querySelector("#folder-browser");
  if (!browser) return;
  browser.innerHTML = `<div class="detail">
    <p>${html(result.current)}</p>
    <div class="task-buttons">${result.parent ? button("browse", "parentFolder", result.parent) : ""}
    ${button("use-path", "useFolder", result.current, "primary")}</div>
    <select data-folder aria-label="${t("chooseFolder")}">${formOptions(
      [["", t("chooseFolder")], ...result.items.map((item) => [item.path, item.label])], "",
    )}</select></div>`;
}

function fileList(label, items) {
  return items.length ? `<h3>${t(label)} · ${items.length}</h3>
    <ul>${items.map((item) => `<li>${html(item.path ?? item)}</li>`).join("")}</ul>` : "";
}

function resultPlan(task, plan) {
  const mirror = plan.mode === "sync";
  const policy = mirror ? `<p class="section-desc">${t("mirrorSafety")}</p><p>${t("mirrorLimit", {
    count: plan.limits.count, percent: plan.limits.percent, total: plan.target_files,
  })}</p>${plan.blocker ? `<p role="alert">${t(plan.blocker)}</p>` : ""}` : "";
  const statistics = mirror ? `<div>${t("updated")}<strong>${plan.overwrites.length}</strong></div>
    <div>${t("removed")}<strong>${plan.deletions.length}</strong></div>`
    : `<div>${t("conflicts")}<strong>${plan.conflicts.length}</strong></div>`;
  const action = mirror ? "review-mirror" : "run";
  const label = mirror ? "approve" : "confirmWrite";
  show("preview", `<div class="preview-grid">
    <div>${t("added")}<strong>${plan.additions.length}</strong></div>
    ${statistics}
    <div>${t("bytes")}<strong>${t("bytesValue", { count: plan.estimated_bytes.toLocaleString(language()) })}</strong></div>
    </div>
    ${policy}
    ${fileList("additionsList", plan.additions)}
    ${fileList("updated", plan.overwrites ?? [])}
    ${fileList("removed", plan.deletions ?? [])}
    ${fileList("planConflicts", plan.conflicts ?? [])}
    ${plan.command ? `<pre><code>${html(plan.command)}</code></pre>${button("copy-command", "copyCommand", plan.command)}` : ""}
    <div class="dialog-actions">${button("close", "close")}${plan.can_run
      ? `<button type="button" class="button primary" data-action="${action}" data-id="${task.id}" data-plan="${plan.id}">${t(label)}</button>`
      : ""}</div>`, task.name);
}

function mirrorReview(task, planId) {
  show("confirmTitle", `<form id="mirror-review">
    <input name="taskId" type="hidden" value="${task.id}">
    <input name="planId" type="hidden" value="${planId}">
    <p class="section-desc">${t("mirrorSafety")}</p>
    <p>${t("safetyDesc")}</p>
    <label class="check-line"><input name="reviewed" type="checkbox" required>${t("acknowledge")}</label>
    <div class="dialog-actions">${button("close", "cancel")}<button class="button primary">${t("approve")}</button></div>
    </form>`, task.name);
}

async function requestChallenge(task, planId, reviewed) {
  const challenge = await api(`tasks/${task.id}/confirm`, "POST", {
    revision: task.revision, plan_id: planId, reviewed,
  });
  show("confirmTitle", `<form id="mirror-code">
    <input name="taskId" type="hidden" value="${task.id}">
    <input name="planId" type="hidden" value="${planId}">
    <input name="challengeId" type="hidden" value="${challenge.id}">
    <p class="section-desc">${t("confirmDesc")} <code class="confirm-code">${html(challenge.code)}</code></p>
    ${field("enterCode", '<input name="code" inputmode="numeric" pattern="[0-9]{6}" required maxlength="6" autocomplete="off">')}
    <div class="dialog-actions">${button("close", "cancel")}<button class="button primary">${t("confirmMirror")}</button></div>
    </form>`, task.name);
}

function recoveryForm(runId) {
  const options = data.presets.map(({ id, path }) => [id, `${id} · ${path}`]);
  show("restoreBackup", `<form id="recovery-form">
    <input name="runId" type="hidden" value="${html(runId)}">
    <p>${t("recoveryNote")}</p>
    ${field("recoveryTarget", `<select name="target" required>${formOptions([["", t("chooseFolder")], ...options], "")}</select>`)}
    <div class="dialog-actions">${button("close", "cancel")}<button class="button primary">${t("preview")}</button></div>
  </form>`);
}

async function previewRecovery(runId, target) {
  const plan = await api(`runs/${runId}/recovery`, "POST", { target });
  show("preview", `<p>${html(pathOf(target))}</p>${fileList("additionsList", plan.additions)}
    <div class="dialog-actions">${button("close", "cancel")} ${button("restore", "restoreFiles", plan.id, "primary")}</div>`);
}

async function restoreBackup(planId) {
  if (activeJob) return notify("busy");
  const { id } = await api(`recovery/${planId}/run`, "POST", { request_id: crypto.randomUUID() });
  show("restoreBackup", `<div id="job-progress"><p>${t("working")}</p></div>`);
  dialog.dataset.job = id;
  await watch(id, { name: t("restoreBackup") }, "restore");
}

function bisyncPlan(task, plan) {
  show("bisyncPreview", `<p>${t("bisyncPreviewNote")}</p>
    ${plan.blocker ? `<p role="alert">${t(plan.blocker)}</p>` : ""}
    ${fileList("onlySource", plan.left_only)}${fileList("onlyTarget", plan.right_only)}
    ${fileList("planConflicts", plan.conflicts)}
    <div class="dialog-actions">${plan.command ? button("logs", "viewLogs", plan.id) : ""}${button("close", "close")}</div>`,
    task.name);
}

function comparisonDetails(run, taskName) {
  const summary = run.comparison;
  const groups = [
    ["onlySource", summary.only_source],
    ["onlyTarget", summary.only_target],
    ["differentFiles", summary.different],
  ];
  const list = groups.map(([label, files]) => `<h3>${t(label)} · ${files.length}</h3>${files.length
    ? `<ul>${files.map((file) => `<li>${html(file)}</li>`).join("")}</ul>` : ""}`).join("");
  show("check", `<p>${t("equalFiles")} · ${summary.same}</p>${list}
    <div class="dialog-actions">${button("logs", "viewLogs", run.id)}${button("close", "close")}</div>`, taskName);
}

function eventText(event) {
  if (["rclone", "command"].includes(event.type)) return event.text;
  if (event.type === "published") return `${t("published")} ${event.count} · ${event.path}`;
  if (event.type === "mirror_change") {
    const labels = { add: "mirrorAdd", remove: "mirrorRemove", replace: "mirrorReplace" };
    return `${t(labels[event.kind])} · ${event.path}`;
  }
  if (event.path) return `${t(event.type)} · ${event.path}`;
  return t(event.code);
}

function operationText(job) {
  const last = job.events.findLast((event) => event.progress?.bytes !== null && event.progress?.bytes !== undefined);
  const progress = last?.progress;
  const statistics = progress?.totalTransfers != null && progress?.transfers != null
    ? t("fileProgress", { done: progress.transfers, total: progress.totalTransfers }) : t("unknown");
  const metric = (key, number, unit) => `<strong>${t(key)}</strong><p>${number == null ? t("unknown")
    : `${number.toLocaleString(language(), { maximumFractionDigits: 1 })}${unit ? " " + t(unit) : ""}`}</p>`;
  const publish = job.events.findLast((event) => event.type === "published");
  return `<p>${t("unknownBytes")} · ${progress?.bytes == null ? t("unknown") :
    t("bytesValue", { count: progress.bytes.toLocaleString(language()) })} · ${statistics}</p>
    ${progress?.totalBytes > 0 ? `<progress max="${progress.totalBytes}" value="${progress.bytes ?? 0}"
      aria-label="${t("unknownBytes")}"></progress>` : ""}
    <div class="preview-grid"><div>${metric("speed", progress?.speed, "bytesPerSecond")}</div>
      <div>${metric("remainingTime", progress?.eta, "seconds")}</div>
      <div>${metric("errorCount", progress?.errors)}</div></div>
    ${publish ? `<p>${t("published")} · ${publish.count}</p>` : ""}
    <pre><code>${html(job.events.slice(-80).map(eventText).join("\n"))}</code></pre>
    <div class="dialog-actions">${button("stop", "stop", job.id, "danger")}</div>`;
}

async function watch(id, task, action) {
  const isRun = !["preview", "bisync-preview"].includes(action);
  activeJob = id;
  let after = 0;
  const events = [];
  try {
    for (;;) {
      const job = await api(`jobs/${id}?after=${after}`);
      after = job.sequence;
      events.push(...job.events);
      if (events.length > 100) events.splice(0, events.length - 100);
      if (job.state !== "running") {
        await reload();
        if (job.code && job.state !== "cancelled") notify(job.code);
        if (dialog.open && dialog.dataset.job === id) {
          if (action === "compare" && job.data?.comparison) {
            comparisonDetails(job.data, task.name);
          } else if (isRun) {
            const run = job.data;
            show("liveExecution", `<p>${badge(job.state)} ${job.code ? t(job.code) : ""}</p>
              ${run?.published == null ? "" : `<p>${t(run.mode === "sync" ? "mirrorWritten" : "published")} · ${run.published}</p>`}
              ${run?.backup ? `<p>${t("backupLocation")} · <code>${html(run.backup)}</code></p>` : ""}
              <div class="dialog-actions">${run?.backup ? button("recovery", "restoreBackup", run.id) : ""}
              ${run ? button("logs", "viewLogs", run.id) : ""}${button("close", "close")}</div>`, task.name);
          } else if (job.state === "succeeded") {
            const current = data.tasks.find((item) => item.id === task.id) ?? task;
            if (action === "bisync-preview") bisyncPlan(current, job.data);
            else resultPlan(current, job.data);
          } else {
            dialog.close();
          }
        }
        return;
      }
      const progress = dialog.querySelector("#job-progress");
      if (isRun && progress && dialog.dataset.job === id) progress.innerHTML = operationText({ id, events });
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
  } finally {
    activeJob = null;
  }
}

async function startJob(action, task, planId, confirmation) {
  if (activeJob) return notify("busy");
  const body = { revision: task.revision };
  if (action === "run") {
    body.plan_id = planId;
    body.request_id = crypto.randomUUID();
    if (confirmation) Object.assign(body, confirmation);
  }
  const { id } = await api(`tasks/${task.id}/${action}`, "POST", body);
  data.active = { id, action, task: task.id };
  render();
  show(["preview", "bisync-preview"].includes(action) ? "preview" : "liveExecution", `<div id="job-progress"><p>${t("working")}</p></div>`, task.name);
  dialog.dataset.job = id;
  await watch(id, task, action);
}

function dragPreview(id) {
  const route = dialog.querySelector("[data-transfer-route]");
  const task = data.tasks.find((item) => item.id === id);
  if (!task || !route || route.classList.contains("dropping")) return;
  route.classList.add("dropping");
  route.parentElement.querySelector(".section-desc").textContent = t("dropSent");
  const delay = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 260;
  setTimeout(() => {
    if (route.isConnected && dialog.open) startJob("preview", task).catch((error) => {
      route.classList.remove("dropping");
      route.parentElement.querySelector(".section-desc").textContent = t("dragHint");
      notify(error.message);
    });
  }, delay);
}

bindFolderDrag(dialog, dragPreview);

document.addEventListener("click", async (event) => {
  const control = event.target.closest("[data-action], #language");
  if (!control) return;
  const id = control.dataset.id;
  const task = data.tasks.find((record) => record.id === id);
  try {
    switch (control.dataset.action ?? "language") {
      case "language":
        data.preferences = await api("preferences", "PUT", {
          ...data.preferences, language: language() === "en" ? "zh-CN" : "en",
        });
        render();
        break;
      case "close": dialog.close(); profileApproval = profileUpload = null; break;
      case "profile-template":
      case "profile-agent":
      case "profile-device-template": {
        const index = ["profile-template", "profile-agent", "profile-device-template"].indexOf(control.dataset.action);
        await navigator.clipboard.writeText(profileAssets[index]);
        notify("profileCopied");
        break;
      }
      case "profile-copy":
        await navigator.clipboard.writeText(JSON.stringify(activeProfile.profile, null, 2));
        notify("profileCopied");
        break;
      case "profile-apply": {
        if (!profileApproval) return notify("profile_changed");
        control.disabled = true;
        try {
          await api("profile/apply", "POST", profileApproval);
        } finally {
          control.disabled = false;
        }
        profileApproval = null;
        dialog.close();
        await reload();
        notify("profileApplied");
        break;
      }
      case "preset-new": presetForm(); break;
      case "preset-edit": presetForm(data.presets.find((item) => item.id === id)); break;
      case "browse": await browse(id); break;
      case "use-path": dialog.querySelector('[name="path"]').value = id; break;
      case "task-new": taskForm(); break;
      case "detail": details(task); break;
      case "edit": taskForm(task); break;
      case "duplicate": taskForm(task, true); break;
      case "drag-preview": dragPreview(id); break;
      case "preview": await startJob("preview", task); break;
      case "compare": await startJob("compare", task); break;
      case "bisync-preview": await startJob("bisync-preview", task); break;
      case "run": await startJob("run", task, control.dataset.plan); break;
      case "review-mirror": mirrorReview(task, control.dataset.plan); break;
      case "recovery": recoveryForm(id); break;
      case "restore": await restoreBackup(id); break;
      case "resume": {
        const job = data.active;
        if (!job || activeJob) break;
        show(["preview", "bisync-preview"].includes(job.action) ? "preview" : "liveExecution",
          `<div id="job-progress"><p>${t("working")}</p></div>`, task.name);
        dialog.dataset.job = job.id;
        await watch(job.id, task, job.action);
        break;
      }
      case "stop": await api(`jobs/${id}/stop`, "POST", {}); break;
      case "check":
        await api(`tasks/${id}/check`, "POST", { revision: task.revision });
        show("checkConnection", `<p>${html(pathOf(task.source))} → ${html(pathOf(task.target))}</p>`, task.name);
        break;
      case "copy-command":
        await navigator.clipboard.writeText(id);
        notify("commandCopied");
        break;
      case "comparison-result": {
        const result = historyData.find((item) => item.id === id);
        if (result?.comparison) comparisonDetails(result, result.task_name ?? "");
        break;
      }
      case "logs": {
        const { events } = await api(`logs/${id}`);
        show("logs", `<pre><code>${html(events.map(eventText).join("\n") || t("emptyLogs"))}</code></pre>`);
        break;
      }
      case "delete-review":
        show("removeTitle", `<p>${t("removeDesc")}</p><div class="dialog-actions">
          ${button("close", "cancel")}${button("archive", "remove", id, "danger")}</div>`, task.name);
        break;
      case "archive":
        await api(`tasks/${id}/archive`, "POST", { revision: task.revision });
        dialog.close();
        await reload();
        notify("removeSuccess");
        break;
    }
  } catch (error) {
    notify(error.message);
  }
});

document.addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(event.target));
  const form = event.target.getAttribute("id");
  try {
    if (form === "profile-file-form") {
      await reviewProfileFile(values.profile_file);
      return;
    }
    if (form === "profile-device-form") {
      if (!profileUpload) return notify("profile_changed");
      const upload = { ...profileUpload, device: values.device };
      const report = await api("profile/preview", "POST", upload);
      if (event.target.isConnected && dialog.open) {
        profileUpload = null;
        profileReview(upload, report);
      }
      return;
    }
    if (form === "recovery-form") {
      await previewRecovery(values.runId, values.target);
      return;
    }
    if (form === "mirror-review" || form === "mirror-code") {
      const task = data.tasks.find((item) => item.id === values.taskId);
      if (!task) return notify("changed_task");
      if (form === "mirror-review") await requestChallenge(task, values.planId, values.reviewed === "on");
      else await startJob("run", task, values.planId, { challenge_id: values.challengeId, code: values.code });
      return;
    }
    if (form === "preset-form") {
      await api("presets", "POST", values);
      notify("presetSaved");
    } else if (form === "task-form") {
      const { taskId, revision, ...task } = values;
      task.max_delete_count = Number(task.max_delete_count);
      task.max_delete_percent = Number(task.max_delete_percent);
      if (taskId) await api(`tasks/${taskId}`, "PUT", { ...task, revision: Number(revision) });
      else await api("tasks", "POST", task);
      notify("saveSuccess");
    }
    dialog.close();
    await reload();
  } catch (error) {
    notify(error.message);
  }
});

document.addEventListener("change", async (event) => {
  const control = event.target;
  try {
    if (control.form?.id === "preferences") {
      data.preferences = await api("preferences", "PUT", Object.fromEntries(new FormData(control.form)));
      render();
      document.querySelector(`[name="${control.name}"]`)?.focus();
    } else if (control.name === "mode" && control.form?.id === "task-form") {
      document.querySelector("#mirror-policy").hidden = control.value !== "sync";
    } else if (control.hasAttribute("data-template") && control.value) {
      control.form.elements.namedItem("name").value = t(control.value);
    } else if (control.hasAttribute("data-folder") && control.value) {
      await browse(control.value);
    }
  } catch (error) {
    notify(error.message);
  }
});

async function navigate() {
  const requested = location.hash.slice(1);
  page = supportedRoutes.includes(requested) ? requested : "tasks";
  await reload();
}

try {
  const ticket = new URLSearchParams(location.hash.slice(1)).get("ticket");
  if (ticket) {
    history.replaceState(null, "", location.pathname);
    await api("session", "POST", { ticket });
  }
  await navigate();
  window.addEventListener("hashchange", () => navigate().catch((error) => notify(error.message)));
} catch (error) {
  content.innerHTML = `<p>${t(error.message === "session_required" ? "sessionExpired" : "workspaceUnavailable")}</p>`;
  content.setAttribute("aria-busy", "false");
}
