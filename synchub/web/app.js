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

const supportedRoutes = ["dashboard", "tasks", "directories", "logs", "settings"];
const navIcons = ["▦", "⇄", "◇", "▤", "⚙"];
const content = document.querySelector("#content");
const nav = document.querySelector("#nav");
const dialog = document.querySelector("#dialog");
const toast = document.querySelector("#toast");
let data = { tasks: [], presets: [], preferences: { language: "system", theme: "system" } };
let historyData = [];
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
  let body = `<p class="section-desc">${t(data.presets.length < 2 ? "noPresets" : "noTasks")}</p>`;
  if (data.tasks.length) {
    body = data.tasks.map((task) => {
      const last = historyData.find((run) => run.task_id === task.id);
      const active = data.active?.task === task.id;
      const status = active ? "running" : last?.state ?? "draft";
      const actions = active ? button("resume", "liveExecution", task.id, "primary")
        : button("detail", "details", task.id) + button("preview", "preview", task.id, "text");
      return `<article class="simple-row"><div>
        <h3>${html(task.name)}</h3><p>${html(pathOf(task.source))} → ${html(pathOf(task.target))}</p>
        <p>${t("copy")} · ${t("manual")} · ${badge(status)} ${last ? formatDate(last.started) : ""}</p>
        ${task.description ? `<p>${html(task.description)}</p>` : ""}</div>
        <div class="task-buttons">${actions}</div></article>`;
    }).join("");
  }
  return `${head("tasks", data.presets.length > 1 ? button("task-new", "newTask", "", "primary") : "")}
    ${panel("allTasks", body)}`;
}

function directoryPage() {
  const body = data.presets.map((preset) => `<article class="simple-row"><div><h3>${html(preset.id)}</h3>
    <p>${html(preset.path)}</p></div>${button("preset-edit", "edit", preset.id)}</article>`).join("");
  return `${head("directories", button("preset-new", "newPreset", "", "primary"))}
    ${panel("pathPresets", body || `<p class="section-desc">${t("noPresets")}</p>`)}`;
}

function logsPage(title) {
  const rows = historyData.map((run) => `<article class="simple-row"><div>
    <h3>${html(run.task_name ?? run.id)}</h3><p>${formatDate(run.started)} · ${badge(run.state)}</p></div>
    ${run.comparison ? button("comparison-result", "check", run.id) : button("logs", "viewLogs", run.id)}</article>`).join("");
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
  const views = { tasks: tasksPage, directories: directoryPage, settings: settingsPage };
  content.innerHTML = views[page] ? views[page]() : logsPage(page);
  content.setAttribute("aria-busy", "false");
}

async function reload() {
  data = await api("bootstrap");
  if (["tasks", "logs", "dashboard"].includes(page)) historyData = await api("runs");
  render();
}

function taskForm(task, duplication = false) {
  const options = data.presets.map(({ id, path }) => [id, `${id} · ${path}`]);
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
      ${button("drag-preview", "preview", task.id, "primary")}
      ${button("edit", "edit", task.id)}${button("duplicate", "duplicate", task.id)}
      ${button("delete-review", "remove", task.id, "danger")}</div>`, task.name);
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

function resultPlan(task, plan) {
  const added = plan.additions.map((entry) => `<li>${html(entry.path)}</li>`).join("");
  const conflicts = plan.conflicts.map((entry) => `<li>${html(entry)}</li>`).join("");
  show("preview", `<div class="preview-grid">
    <div>${t("added")}<strong>${plan.additions.length}</strong></div>
    <div>${t("conflicts")}<strong>${plan.conflicts.length}</strong></div>
    <div>${t("bytes")}<strong>${t("bytesValue", { count: plan.estimated_bytes.toLocaleString(language()) })}</strong></div>
    </div>
    ${added ? `<h3>${t("additionsList")}</h3><ul>${added}</ul>` : ""}
    ${conflicts ? `<h3>${t("planConflicts")}</h3><ul>${conflicts}</ul>` : ""}
    ${plan.command ? `<pre><code>${html(plan.command)}</code></pre>${button("copy-command", "copyCommand", plan.command)}` : ""}
    <div class="dialog-actions">${button("close", "close")}${plan.can_run
      ? `<button type="button" class="button primary" data-action="run" data-id="${task.id}" data-plan="${plan.id}">${t("confirmWrite")}</button>`
      : ""}</div>`, task.name);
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
  if (event.type === "rclone") return event.text;
  if (event.type === "published") return `${t("published")} ${event.count} · ${event.path}`;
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
  const isRun = action !== "preview";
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
              ${run?.published == null ? "" : `<p>${t("published")} · ${run.published}</p>`}
              <div class="dialog-actions">${run ? button("logs", "viewLogs", run.id) : ""}${button("close", "close")}</div>`, task.name);
          } else if (job.state === "succeeded") {
            resultPlan(data.tasks.find((item) => item.id === task.id) ?? task, job.data);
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

async function startJob(action, task, planId) {
  if (activeJob) return notify("busy");
  const body = { revision: task.revision };
  if (action === "run") {
    body.plan_id = planId;
    body.request_id = crypto.randomUUID();
  }
  const { id } = await api(`tasks/${task.id}/${action}`, "POST", body);
  data.active = { id, action, task: task.id };
  render();
  show(action === "preview" ? "preview" : "liveExecution", `<div id="job-progress"><p>${t("working")}</p></div>`, task.name);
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
      case "close": dialog.close(); break;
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
      case "run": await startJob("run", task, control.dataset.plan); break;
      case "resume": {
        const job = data.active;
        if (!job || activeJob) break;
        show(job.action === "preview" ? "preview" : "liveExecution",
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
  try {
    if (event.target.getAttribute("id") === "preset-form") {
      await api("presets", "POST", values);
      notify("presetSaved");
    } else {
      const { taskId, revision, ...task } = values;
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
