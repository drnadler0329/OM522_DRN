"use strict";

const runForm = document.querySelector("#run");
const checkForm = document.querySelector("#check");
const saved = document.querySelector("#saved");
const methods = ["baseline", "annealing"];
const names = {baseline: "CPM fixed", annealing: "Annealing fixed",
  baseline_replanning: "CPM replanned", replanning: "Annealing replanned"};

function node(tag, content) {
  const element = document.createElement(tag);
  if (content !== undefined) element.textContent = content;
  return element;
}

function showTool() {
  const active = location.hash === "#checker" ? "checker" : "scheduler";
  for (const tool of ["scheduler", "checker"]) {
    document.getElementById(tool).hidden = tool !== active;
    const link = document.getElementById(tool + "-link");
    if (tool === active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}
window.addEventListener("hashchange", showTool);
showTool();

const CUSTOM = "custom";

function syncInstance(form) {
  const input = form.elements.custom_instance;
  const useCustom = form.elements.case_choice.value === CUSTOM;
  input.closest("label").hidden = !useCustom;
  input.required = useCustom;
}

for (const form of [runForm, checkForm]) {
  form.elements.case_choice.addEventListener("change", () => syncInstance(form));
}

async function loadCatalog() {
  const response = await fetch("/api/catalog");
  if (!response.ok) throw new Error("Could not load the local instance list.");
  const catalog = await response.json();
  for (const form of [runForm, checkForm]) {
    const select = form.elements.case_choice;
    const previous = select.value;
    select.replaceChildren(new Option("Choose an instance", ""));
    for (const path of catalog.cases) {
      select.add(new Option(path.split(/[\\/]/).at(-1), path));
    }
    select.add(new Option("Custom folder…", CUSTOM));
    const defaultCase = form === runForm ?
      catalog.cases.find(path => path.split(/[\\/]/).at(-1) === "development_small") : "";
    select.value = [...select.options].some(option => option.value === previous) && previous ?
      previous : defaultCase || "";
    syncInstance(form);
  }
  const selection = saved.value;
  saved.options.length = 1;
  for (const decision of catalog.decisions) {
    const option = new Option(decision.label, decision.path);
    option.dataset.instance = decision.instance;
    saved.add(option);
  }
  if ([...saved.options].some(option => option.value === selection)) saved.value = selection;
}

saved.addEventListener("change", () => {
  if (saved.value) {
    checkForm.elements.decision.value = saved.value;
    const path = saved.selectedOptions[0].dataset.instance;
    const select = checkForm.elements.case_choice;
    const listed = [...select.options].some(option => option.value === path);
    select.value = listed ? path : CUSTOM;
    if (!listed) checkForm.elements.custom_instance.value = path;
    syncInstance(checkForm);
  }
});
loadCatalog().catch(error => {
  document.querySelector("#run-status").textContent = error.message;
});

const number = new Intl.NumberFormat(undefined, {maximumFractionDigits: 3});
const percent = new Intl.NumberFormat(undefined, {style: "percent", maximumFractionDigits: 1});
const format = (value, formatter = number) => value == null ? "—" : formatter.format(value);

function table(headers, rows) {
  const result = node("table");
  const heading = result.createTHead().insertRow();
  for (const label of headers) {
    const cell = node("th", label);
    cell.scope = "col";
    heading.append(cell);
  }
  const body = result.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) row.append(node("td", value));
  }
  const scroll = node("div");
  scroll.className = "table-scroll";
  scroll.append(result);
  return scroll;
}

function downloads(result, report) {
  if (!report.output_dir) return;
  result.append(node("h3", "Saved files"));
  const path = node("p", report.output_dir);
  path.className = "path";
  result.append(path);
  const links = node("div");
  links.className = "downloads";
  for (const [label, url] of Object.entries(report.downloads || {})) {
    const link = node("a", label);
    link.href = url;
    links.append(link);
  }
  result.append(links);
}

function renderResourceUsage(section, plan) {
  const resources = Object.entries(plan?.resource_usage || {});
  if (!resources.length) return;
  section.append(node("h3", "Resource use over time"));
  section.append(node("p", "The filled area shows planned usage. The dashed line marks capacity."));
  for (const [resource, {capacity, points}] of resources) {
    const peak = Math.max(...points.map(([, units]) => units));
    section.append(node("h4", `${resource} · Peak ${format(peak)} of ${format(capacity)} units`));
    const canvas = node("canvas");
    canvas.width = 620;
    canvas.height = 170;
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", `${resource} use by project day. Peak ${peak} of ${capacity} units.`);
    const frame = node("div");
    frame.className = "resource-chart";
    frame.append(canvas);
    section.append(frame);
    const ctx = canvas.getContext("2d");
    if (!ctx) continue;

    const left = 50, right = 598, top = 22, bottom = 124;
    const lastDay = plan.makespan || 1;
    const x = day => left + (right - left) * day / lastDay;
    const y = units => bottom - (bottom - top) * units / (Math.max(capacity, peak, 1) * 1.1);
    ctx.font = "12px system-ui";
    ctx.fillStyle = "#23384d";
    ctx.textAlign = "center";
    for (let tick = 0; tick <= 4; tick++) {
      const day = lastDay * tick / 4;
      ctx.fillText(format(day), x(day), bottom + 16);
    }
    ctx.fillText("Working day", (left + right) / 2, bottom + 35);
    ctx.textAlign = "right";
    ctx.fillText("0", left - 7, bottom + 4);
    if (capacity > 0) ctx.fillText(format(capacity), left - 7, y(capacity) + 4);

    ctx.beginPath();
    ctx.moveTo(left, bottom);
    let previous = 0;
    for (const [day, units] of points) {
      ctx.lineTo(x(day), y(previous));
      ctx.lineTo(x(day), y(units));
      previous = units;
    }
    ctx.lineTo(right, bottom);
    ctx.closePath();
    ctx.fillStyle = "#a8ddd5";
    ctx.fill();
    ctx.strokeStyle = "#08776c";
    ctx.stroke();

    ctx.beginPath();
    ctx.setLineDash([6, 4]);
    ctx.moveTo(left, y(capacity));
    ctx.lineTo(right, y(capacity));
    ctx.strokeStyle = "#8b421e";
    ctx.stroke();
  }
}

async function renderSchedule(result, report, method, title, description) {
  const section = node("section");
  section.className = "schedule-preview";
  section.append(node("h3", title));
  if (description) section.append(node("p", description));
  result.append(section);
  try {
    const url = report.downloads?.[`${method}.json`];
    if (!url) throw new Error("Saved decision is unavailable.");
    const response = await fetch(url);
    if (!response.ok) throw new Error("Saved decision is unavailable.");
    const {schedule} = await response.json();
    const preview = table(["Activity", "Start (working day)", "Finish (working day)", "Duration (working days)"],
      schedule.map(({activity_id, start, completion}) => [
        activity_id, format(start), format(completion), format(completion - start),
      ]));
    preview.tabIndex = 0;
    preview.setAttribute("role", "region");
    preview.setAttribute("aria-label", title);
    section.append(preview);
  } catch {
    section.append(node("p", "The schedule preview could not load. Try opening the decision JSON under Saved files."));
  }
  renderResourceUsage(section, report.nominal[method]);
}

async function renderRun(result, report) {
  if (report.status !== "complete") {
    result.append(node("p", report.message));
    return;
  }
  const n = report.nominal;
  const r = report.risk;
  if (!r) {
    const method = report.mode;
    const measures = [["Completion (days)", "makespan"], ["Weighted milestone delay", "weighted_milestone_delay"],
      ["Late milestones", "late_milestones"], ["CPM lower bound (days)", "cpm_duration"],
      ["Gap above CPM (days)", "cpm_gap"], ["Planning runtime (seconds)", "schedule_seconds"]];
    result.append(table(["Measure", names[method]], measures.map(([label, key]) => [label, format(n[method][key])])));
    await renderSchedule(result, report, method, "Planned schedule");
    return;
  }
  const policies = [...methods, "baseline_replanning", "replanning"].filter(policy => r[policy]);
  const metrics = [
    ["Planned completion (days)", m => n[m]?.makespan],
    ["Mean completion (days)", m => r[m].makespan.mean],
    ["90th-percentile completion (days)", m => r[m].makespan.p90],
    ["On-time probability", m => r[m].probability_on_time, percent],
    ["Mean weighted milestone delay", m => r[m].weighted_milestone_delay.mean],
    ["Chance of a late milestone", m => r[m].probability_any_late_milestone, percent],
    ["Mean gap above CPM (days)", m => r[m].cpm_gap.mean],
    ["Mean starts shifted past threshold", m => r[m].starts_shifted.mean],
    ["Planning runtime (seconds)", m => n[m]?.schedule_seconds],
    ["Scenarios with violations", m => r[m].scenarios_with_violations],
    ["Scenarios replanned", m => r[m].scenarios_replanned],
  ];
  const paired = format(report.paired_comparison.probability_annealing_faster, percent);
  const policy = report.policy_recommendation;
  result.append(node("p", policy ?
    `Recommended policy · ${names[policy.policy]}. Mean savings vs. CPM: ${format(policy.mean_days_saved_against_baseline)} working days across ${policy.evidence_scenarios} scenarios.` :
    `Nominal recommendation · ${names[report.recommendation]}. Annealing finished sooner in ${paired} of paired scenarios.`),
    table(["Measure", ...policies.map(m => names[m])],
      metrics.map(([label, value, formatter]) => [label, ...policies.map(m => format(value(m), formatter))])));
  const selected = policy?.policy ?? report.recommendation;
  const replanned = selected === "baseline_replanning" || selected === "replanning";
  const method = selected === "baseline_replanning" ? "baseline" : selected === "replanning" ? "annealing" : selected;
  await renderSchedule(result, report, method,
    policy ? "Recommended schedule" : "Nominal schedule",
    replanned ? "This is the starting plan. The recommended policy revises unstarted work if an overrun triggers replanning." : "");
  if (report.downloads?.["scenario_comparison.png"]) {
    const chart = node("img");
    chart.src = report.downloads["scenario_comparison.png"] + "?inline=1";
    chart.alt = "Project completion in working days for each policy by paired scenario.";
    chart.className = "scenario-chart";
    result.append(chart);
  }
}

function renderCheck(result, report) {
  if (report.errors?.length) {
    const errors = node("ul");
    for (const error of report.errors) errors.append(node("li", error.message));
    result.append(errors);
  }
  if (report.metrics) {
    const labels = {makespan: "Project completion (days)", activities_completed: "Activities completed",
      weighted_milestone_delay: "Weighted milestone delay", late_milestones: "Late milestones",
      cpm_duration: "CPM lower bound (days)", cpm_gap: "Gap above CPM (days)"};
    const rows = Object.entries(labels).map(([key, label]) => [label, format(report.metrics[key])]);
    for (const [name, peak] of Object.entries(report.resource_peaks || {})) {
      rows.push([`Peak resource use · ${name}`, format(peak)]);
    }
    result.append(table(["Measure", "Value"], rows));
  }
  if (report.checker_seconds != null) {
    result.append(node("p", `Checker runtime · ${format(report.checker_seconds)} seconds`));
  }
}

function wireForm(form, kind, payload, render) {
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const status = document.getElementById(kind + "-status");
    const result = document.getElementById(kind + "-result");
    const button = form.querySelector("button");
    button.disabled = true;
    result.replaceChildren();
    delete status.dataset.kind;
    status.textContent = kind === "run" ? "Running the comparison. Results save when it finishes." : "Checking decision…";
    try {
      const response = await fetch("/api/" + kind, {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-Schedule-App": "local"},
        body: JSON.stringify(payload(new FormData(form))),
      });
      const report = await response.json();
      if (!response.ok) throw new Error(report.message);
      const labels = {complete: report.scenario_schedules_checked == null ? "Saved · Schedule passed the checker" :
        `Saved · ${report.scenario_schedules_checked} scenario schedules checked`,
        valid: "PASS · Feasible schedule", invalid_decision: "FAIL · Invalid decision",
        invalid_input: "FAIL · Invalid instance", infeasible_input: "FAIL · Infeasible instance",
        infeasible: "Infeasible instance", error: "Run failed"};
      status.dataset.kind = ["complete", "valid"].includes(report.status) ? "pass" : "fail";
      status.textContent = labels[report.status] || report.status;
      await render(result, report);
      downloads(result, report);
      if (kind === "run") loadCatalog().catch(() => {});
    } catch (error) {
      status.dataset.kind = "fail";
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}

const instancePath = data => data.get("case_choice") === CUSTOM ?
  data.get("custom_instance") : data.get("case_choice");

const comparisonFields = ["scenarios", "spread", "replan_iterations", "deadline", "stability_threshold"];
const searchFields = ["seed", "iterations"];

function syncRunMode() {
  const method = runForm.elements.method.value;
  for (const name of [...comparisonFields, ...searchFields]) {
    const field = runForm.elements[name];
    const hidden = comparisonFields.includes(name) ? method !== "" : method === "baseline";
    field.closest("label").hidden = hidden;
    field.disabled = hidden;
  }
  runForm.querySelector("button").textContent = method ? "Run schedule" : "Run comparison";
}
runForm.elements.method.addEventListener("change", syncRunMode);
syncRunMode();

wireForm(runForm, "run", data => {
  const settings = {};
  for (const name of [...comparisonFields, ...searchFields]) {
    const value = data.get(name);
    if (value === null || value === "") continue;
    settings[name] = name === "spread" ? Number(value) / 100 : Number(value);
  }
  return {instance: instancePath(data), method: data.get("method") || null, settings};
}, renderRun);
wireForm(checkForm, "check", data => ({
  instance: instancePath(data),
  decision: data.get("decision"),
}), renderCheck);
