/* ProcLens Frontend Controller — Accessible Enterprise App Shell */

const TAB_TITLES = {
  overview: [
    "Overview & Policy Simulator",
    "Loan origination throughput, SLA compliance, and discrete-event counterfactual modeling",
  ],
  mining: [
    "Process & Organizational Mining",
    "Directly-Follows Graph discovery, P90 waiting times, department handovers, and trace variants",
  ],
  cases: [
    "Case Explorer",
    "Search, filter, and drill into individual loan event traces across all branches and channels",
  ],
  ml: [
    "SLA Breach Risk Model",
    "Leak-free prefix predictions for active in-flight cases with holdout benchmarks",
  ],
  compliance: [
    "Compliance & AI Governance",
    "Declarative conformance violations, 24-case bilingual eval suite, and audit log trail",
  ],
  copilot: [
    "SQL & Process Analyst Console",
    "Bilingual natural-language queries (EN / SQ) executed over AST-guarded read-only SQL",
  ],
};

let loanTypeChart = null;
let reworkChannelChart = null;
let cachedLoanTypes = [];
let cachedReworkChannels = [];
let currentRiskFilter = "ALL";
let cachedDfgMermaid = "";
let simDebounceTimer = null;
let lastFocusBeforeOverlay = null;
let activeOverlayEl = null;
let authToken = localStorage.getItem("proclens_token") || "";
let currentUser = null;

function announce(message) {
  const region = document.getElementById("sr-live-region");
  if (region) region.textContent = message;
}

async function fetchJSON(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  const res = await fetch(url, { ...options, headers });
  if (!res.ok) {
    const err = new Error(`HTTP ${res.status}: ${await res.text()}`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

function fmtEur(val) {
  return `€${Number(val || 0).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
}

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderBold(text) {
  return esc(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}

function statusMeta(level) {
  const v = String(level || "").toUpperCase();
  if (["CRITICAL", "HIGH", "BOTTLENECK", "BLOCKED", "BREACHED"].includes(v)) {
    return { cls: "pill-danger", sym: "!" };
  }
  if (["MEDIUM", "WARNING", "REWORK", "IN_PROGRESS"].includes(v)) {
    return { cls: "pill-warn", sym: "~" };
  }
  if (["LOW", "OK", "NORMAL", "APPROVED", "GROUNDED", "COMPLETED", "HAPPY PATH"].includes(v)) {
    return { cls: "pill-ok", sym: "+" };
  }
  return { cls: "pill-neutral", sym: "-" };
}

function renderPill(level, label = level) {
  const m = statusMeta(level);
  return `<span class="pill ${m.cls}"><span aria-hidden="true">${m.sym}</span> ${esc(label)}</span>`;
}

function caseBtn(caseId) {
  return `<button type="button" class="case-link" data-open-case="${esc(caseId)}">${esc(caseId)}</button>`;
}

/* ---------------- Theme Management (Banking Light / OLED Dark) ---------------- */
function isDarkTheme() {
  return document.documentElement.getAttribute("data-theme") === "dark";
}

function applyTheme(theme) {
  if (theme === "dark") {
    document.documentElement.setAttribute("data-theme", "dark");
    document.getElementById("theme-label").textContent = "Light";
  } else {
    document.documentElement.removeAttribute("data-theme");
    document.getElementById("theme-label").textContent = "Dark";
  }
  localStorage.setItem("proclens_theme", theme);
  if (cachedLoanTypes.length) renderOverviewCharts();
  if (cachedDfgMermaid) renderMermaidDfg();
}

/* ---------------- Accessible Dialog / Drawer Focus Trap ---------------- */
function getFocusable(container) {
  return [...container.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')];
}

function openOverlay(backdropEl, dialogEl) {
  lastFocusBeforeOverlay = document.activeElement;
  activeOverlayEl = backdropEl;
  backdropEl.classList.remove("hidden");
  const focusables = getFocusable(dialogEl);
  if (focusables.length) focusables[0].focus();
}

function closeActiveOverlay() {
  if (!activeOverlayEl) return;
  activeOverlayEl.classList.add("hidden");
  activeOverlayEl = null;
  if (lastFocusBeforeOverlay && typeof lastFocusBeforeOverlay.focus === "function") {
    lastFocusBeforeOverlay.focus();
  }
  lastFocusBeforeOverlay = null;
}

document.addEventListener("keydown", (e) => {
  if (!activeOverlayEl) return;
  if (e.key === "Escape") {
    e.preventDefault();
    closeActiveOverlay();
    return;
  }
  if (e.key === "Tab") {
    const dialog = activeOverlayEl.querySelector('[role="dialog"]');
    if (!dialog) return;
    const focusables = getFocusable(dialog);
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }
});

/* ---------------- Auth & RBAC Session ---------------- */
function updateRoleUI() {
  if (!currentUser) return;
  const scope = currentUser.allowed_branch || "ALL";
  document.getElementById("active-role-badge").textContent = currentUser.role;
  document.getElementById("active-branch-badge").textContent = scope;
  document.getElementById("active-user-email").textContent = currentUser.email;

  const canUpload = currentUser.permissions.includes("logs:upload");
  const canExport = currentUser.permissions.includes("reports:export");
  const uploadBtn = document.getElementById("open-upload-btn");
  const exportBtn = document.getElementById("export-pdf-btn");
  uploadBtn.disabled = !canUpload;
  uploadBtn.title = canUpload ? "Import CSV or IEEE XES event log" : `Restricted to ADMIN role (current: ${currentUser.role})`;
  exportBtn.disabled = !canExport;
  exportBtn.title = canExport ? "Download executive PDF audit report" : `Restricted to ADMIN / RISK_MANAGER (current: ${currentUser.role})`;

  const branchSelect = document.getElementById("filter-branch");
  if (currentUser.allowed_branch) {
    branchSelect.value = currentUser.allowed_branch;
    branchSelect.disabled = true;
  } else {
    branchSelect.disabled = false;
  }
}

async function loadCurrentUser() {
  try {
    currentUser = await fetchJSON("/api/auth/me");
  } catch (err) {
    if (err.status === 401 && authToken) {
      authToken = "";
      localStorage.removeItem("proclens_token");
      currentUser = await fetchJSON("/api/auth/me");
    }
  }
  updateRoleUI();
}

async function loadDemoAccounts() {
  const listEl = document.getElementById("demo-accounts-list");
  try {
    const accounts = await fetchJSON("/api/auth/demo-accounts");
    listEl.innerHTML = accounts
      .map(
        (a) => `
        <button type="button" class="demo-acct-btn" data-demo-email="${esc(a.email)}" data-demo-pass="${esc(a.demo_password)}">
          <span><strong>${esc(a.role)}</strong> · ${esc(a.allowed_branch)}<br><span class="muted-sm mono">${esc(a.email)}</span></span>
          <span class="meta-tag mono">Use</span>
        </button>`
      )
      .join("");
  } catch {
    listEl.innerHTML = "";
  }
}

/* ---------------- Health ---------------- */
async function loadHealth() {
  try {
    const h = await fetchJSON("/api/health");
    document.getElementById("health-text").textContent = `${h.ai_provider} · OK`;
    document.getElementById("health-dot").style.background = "var(--color-success)";
  } catch {
    document.getElementById("health-text").textContent = "API OFFLINE";
    document.getElementById("health-dot").style.background = "var(--color-destructive)";
  }
}

/* ---------------- Tab 1: Overview & Counterfactual Simulator ---------------- */
function renderOverviewCharts() {
  if (typeof Chart === "undefined") return;
  const dark = isDarkTheme();
  const gridColor = dark ? "#1E293B" : "#E2E8F0";
  const tickColor = dark ? "#94A3B8" : "#475569";

  const ctx1 = document.getElementById("loanTypeChart");
  if (loanTypeChart) loanTypeChart.destroy();
  loanTypeChart = new Chart(ctx1, {
    type: "bar",
    data: {
      labels: cachedLoanTypes.map((r) => r.loan_type),
      datasets: [
        { label: "SLA Breach (%)", data: cachedLoanTypes.map((r) => r.sla_breach_pct), backgroundColor: dark ? "#F87171" : "#DC2626", borderRadius: 3 },
        { label: "Avg Cycle (h)", data: cachedLoanTypes.map((r) => r.avg_cycle_hours), backgroundColor: dark ? "#3B82F6" : "#1E3A8A", borderRadius: 3 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: tickColor, font: { family: "Fira Sans", size: 12 } } } },
      scales: {
        x: { ticks: { color: tickColor }, grid: { display: false } },
        y: { ticks: { color: tickColor }, grid: { color: gridColor } },
      },
    },
  });

  const ctx2 = document.getElementById("reworkChannelChart");
  if (reworkChannelChart) reworkChannelChart.destroy();
  reworkChannelChart = new Chart(ctx2, {
    type: "bar",
    data: {
      labels: cachedReworkChannels.map((r) => r.channel),
      datasets: [
        {
          label: "Document Rework Rate (%)",
          data: cachedReworkChannels.map((r) => r.rework_rate_pct),
          backgroundColor: dark ? ["#FBBF24", "#3B82F6", "#22C55E"] : ["#A16207", "#1E3A8A", "#15803D"],
          borderRadius: 3,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: tickColor, font: { family: "Fira Sans", size: 12 } } } },
      scales: {
        x: { ticks: { color: tickColor }, grid: { display: false } },
        y: { ticks: { color: tickColor }, grid: { color: gridColor } },
      },
    },
  });
}

async function loadOverview() {
  const kpiGrid = document.getElementById("kpi-grid");
  kpiGrid.setAttribute("aria-busy", "true");

  const [summary, loanTypes, reworkChannels, roi, conformance] = await Promise.all([
    fetchJSON("/api/analytics/summary"),
    fetchJSON("/api/analytics/loan-types"),
    fetchJSON("/api/analytics/rework-channels"),
    fetchJSON("/api/mining/financial-roi"),
    fetchJSON("/api/mining/conformance"),
  ]);

  cachedLoanTypes = loanTypes;
  cachedReworkChannels = reworkChannels;

  const tiles = [
    { label: "Total Loans", val: summary.total_cases, foot: `${summary.completed_cases} completed · ${summary.open_cases} open`, cls: "kpi-brand" },
    { label: "Approval Rate", val: `${summary.approval_rate_pct}%`, foot: "Completed portfolio", cls: "" },
    { label: "Avg Cycle Time", val: `${summary.avg_cycle_time_hours}h`, foot: "End-to-end duration", cls: "" },
    { label: "SLA Breach Rate", val: `${summary.sla_breach_rate_pct}%`, foot: `Rework cases: ${summary.rework_case_rate_pct}%`, cls: "kpi-alert" },
    { label: "Avoidable Waste", val: fmtEur(roi.avoidable_waste_eur), foot: `${roi.avoidable_waste_pct}% of ${fmtEur(roi.total_process_cost_eur)}`, cls: "kpi-accent" },
    { label: "Audit Exposure", val: fmtEur(conformance.high_severity_exposure_eur), foot: `Fitness: ${conformance.fitness_score_pct}%`, cls: "kpi-alert" },
  ];

  kpiGrid.innerHTML = tiles
    .map(
      (t) => `
      <div class="kpi-tile ${t.cls}">
        <div class="kpi-label">${t.label}</div>
        <div class="kpi-val">${t.val}</div>
        <div class="kpi-foot">${t.foot}</div>
      </div>`
    )
    .join("");
  kpiGrid.setAttribute("aria-busy", "false");

  renderOverviewCharts();
  await runSimulation();
}

async function runSimulation() {
  const reworkPct = Number(document.getElementById("sim-rework").value);
  const riskPct = Number(document.getElementById("sim-risk").value);
  const thresholdEur = Number(document.getElementById("sim-threshold").value);

  document.getElementById("sim-rework-val").textContent = `${reworkPct}%`;
  document.getElementById("sim-risk-val").textContent = `${riskPct}%`;
  document.getElementById("sim-threshold-val").textContent = fmtEur(thresholdEur);

  const res = await fetchJSON("/api/mining/simulate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      rework_reduction_pct: reworkPct,
      risk_wait_reduction_pct: riskPct,
      manager_threshold_eur: thresholdEur,
    }),
  });

  document.getElementById("sim-window-tag").textContent =
    `${res.completed_cases_simulated} traces · ${res.observation_days}d window`;

  document.getElementById("sim-results").innerHTML = `
    <div class="sim-metric sim-metric-highlight">
      <div class="kpi-label">Projected Annualized Savings</div>
      <div class="sim-val sim-val-accent">${fmtEur(res.annualized_savings_eur)} / year</div>
      <div class="kpi-foot">Period savings: ${fmtEur(res.period_savings_eur)} · ${res.total_hours_saved.toLocaleString()} waiting hours saved</div>
    </div>
    <div class="sim-metric">
      <div class="kpi-label">Simulated Avg Cycle Time</div>
      <div class="sim-val sim-val-ok">${res.simulated.avg_cycle_time_hours}h</div>
      <div class="kpi-foot">Baseline: ${res.baseline.avg_cycle_time_hours}h (${res.cycle_time_delta_hours}h)</div>
    </div>
    <div class="sim-metric">
      <div class="kpi-label">Simulated SLA Breach Rate</div>
      <div class="sim-val sim-val-ok">${res.simulated.sla_breach_rate_pct}%</div>
      <div class="kpi-foot">Baseline: ${res.baseline.sla_breach_rate_pct}% (${res.sla_breaches_prevented} prevented)</div>
    </div>
    <div class="sim-metric">
      <div class="kpi-label">Simulated Avoidable Waste</div>
      <div class="sim-val">${fmtEur(res.simulated.avoidable_waste_eur)}</div>
      <div class="kpi-foot">Baseline: ${fmtEur(res.baseline.avoidable_waste_eur)}</div>
    </div>
    <div class="sim-metric">
      <div class="kpi-label">Fast-Tracked Approvals</div>
      <div class="sim-val">${res.high_value_approvals_reclassified}</div>
      <div class="kpi-foot">Loans reclassified under ${fmtEur(thresholdEur)}</div>
    </div>
  `;
}

/* ---------------- Tab 2: Process & Organizational Mining ---------------- */
async function renderMermaidDfg() {
  const container = document.getElementById("dfg-mermaid-container");
  if (!cachedDfgMermaid) return;
  if (typeof mermaid !== "undefined") {
    try {
      mermaid.initialize({
        startOnLoad: false,
        theme: isDarkTheme() ? "dark" : "neutral",
        securityLevel: "loose",
        fontFamily: "Fira Sans, sans-serif",
      });
      const { svg } = await mermaid.render(`dfg_svg_${Date.now()}`, cachedDfgMermaid);
      container.innerHTML = svg;
      return;
    } catch {
      /* fallback below */
    }
  }
  container.innerHTML = `<pre class="mono">${esc(cachedDfgMermaid)}</pre>`;
}

async function loadMining() {
  const [dfg, variants, org] = await Promise.all([
    fetchJSON("/api/mining/dfg?min_edge_frequency=10"),
    fetchJSON("/api/mining/variants?top_n=8"),
    fetchJSON("/api/mining/organization"),
  ]);

  document.getElementById("dfg-stats-tag").textContent =
    `${dfg.nodes.length} activities · ${dfg.edges.length} edges · ${dfg.bottleneck_edges.length} bottlenecks`;

  cachedDfgMermaid = dfg.mermaid_diagram;
  await renderMermaidDfg();

  const sortedEdges = [...dfg.edges].sort((a, b) => b.p90_wait_hours - a.p90_wait_hours);
  document.getElementById("bottleneck-tbody").innerHTML = sortedEdges
    .map(
      (e) => `
      <tr>
        <td><strong>${esc(e.source)}</strong> &rarr; ${esc(e.target)} ${e.is_rework_edge ? renderPill("REWORK") : ""}</td>
        <td class="num mono">${e.frequency}</td>
        <td class="num mono">${e.avg_wait_hours}h</td>
        <td class="num mono">${e.median_wait_hours}h</td>
        <td class="num mono strong">${e.p90_wait_hours}h</td>
        <td class="num mono">${e.max_wait_hours}h</td>
        <td>${renderPill(e.severity, e.severity.toUpperCase())}</td>
      </tr>`
    )
    .join("");

  document.getElementById("handovers-tbody").innerHTML = org.department_handovers
    .map(
      (h) => `
      <tr>
        <td><strong>${esc(h.from_department)}</strong> &rarr; ${esc(h.to_department)}</td>
        <td class="num mono">${h.handover_count}</td>
        <td class="num mono">${h.avg_handoff_hours}h</td>
        <td class="num mono strong">${h.p90_handoff_hours}h</td>
      </tr>`
    )
    .join("");

  document.getElementById("resources-tbody").innerHTML = org.resources
    .slice(0, 10)
    .map(
      (r) => `
      <tr>
        <td class="mono strong">${esc(r.resource)}</td>
        <td>${esc(r.department)}</td>
        <td class="num mono">${r.events_handled}</td>
        <td class="num mono">${r.rework_share_pct}%</td>
        <td class="num mono">${fmtEur(r.total_cost_eur)}</td>
      </tr>`
    )
    .join("");

  document.getElementById("variants-tbody").innerHTML = variants
    .map((v) => {
      const label = v.is_happy_path ? "HAPPY PATH" : v.has_rework ? "REWORK" : "REJECT";
      return `
        <tr>
          <td class="mono strong">${v.variant_id}</td>
          <td>${renderPill(label)}</td>
          <td class="num mono">${v.case_count} (${v.share_pct}%)</td>
          <td class="num mono">${v.avg_cycle_time_hours}h</td>
          <td class="num mono">${v.sla_breach_rate_pct}%</td>
          <td class="num mono">${fmtEur(v.avg_cost_eur)}</td>
          <td class="muted-sm">${esc(v.activities.join(" -> "))}</td>
        </tr>`;
    })
    .join("");
}

/* ---------------- Tab 3: Case Explorer & Trace Drawer ---------------- */
async function loadCases() {
  const params = new URLSearchParams({
    branch: document.getElementById("filter-branch").value,
    loan_type: document.getElementById("filter-loan-type").value,
    channel: document.getElementById("filter-channel").value,
    status: document.getElementById("filter-status").value,
    search: document.getElementById("case-search").value.trim(),
    limit: "50",
  });
  const data = await fetchJSON(`/api/cases?${params.toString()}`);
  document.getElementById("cases-count-tag").textContent = `${data.total} matching cases`;

  document.getElementById("cases-tbody").innerHTML = data.cases
    .map(
      (c) => `
      <tr>
        <td>${caseBtn(c.case_id)}</td>
        <td>${esc(c.loan_type)}</td>
        <td class="num mono">${fmtEur(c.loan_amount_eur)}</td>
        <td>${esc(c.branch)} <span class="muted-sm">· ${esc(c.channel)}</span></td>
        <td>${renderPill(c.outcome === "OPEN" ? "IN_PROGRESS" : c.outcome, c.outcome)}</td>
        <td class="num mono">${c.cycle_time_hours != null ? `${c.cycle_time_hours}h` : "Open"} / ${c.sla_target_hours}h ${c.sla_breached ? renderPill("BREACHED", "SLA") : ""}</td>
        <td class="num mono">${c.rework_count}</td>
        <td class="num mono">${fmtEur(c.estimated_cost_eur)}</td>
      </tr>`
    )
    .join("");
}

async function openCaseDrawer(caseId) {
  const backdrop = document.getElementById("case-drawer-backdrop");
  const drawer = document.getElementById("case-drawer");
  const body = document.getElementById("drawer-body");
  document.getElementById("drawer-case-id").textContent = caseId;
  document.getElementById("drawer-case-sub").textContent = "Loading event trace...";
  body.innerHTML = '<div class="kpi-tile skeleton-tile"></div>';
  openOverlay(backdrop, drawer);

  try {
    const data = await fetchJSON(`/api/cases/${encodeURIComponent(caseId)}`);
    const c = data.case;
    document.getElementById("drawer-case-sub").textContent =
      `${c.loan_type} · ${fmtEur(c.loan_amount_eur)} · ${c.branch} (${c.channel})`;

    let alertsHtml = "";
    if (data.violations.length) {
      alertsHtml += data.violations
        .map(
          (v) => `
          <div class="surface" style="border-color:var(--color-destructive-border);background:var(--color-destructive-soft);padding:12px">
            ${renderPill(v.severity, `${v.rule_id} · ${v.severity.toUpperCase()}`)}
            <div style="margin-top:6px;font-size:12.5px"><strong>${esc(v.rule_name)}:</strong> ${esc(v.description)}</div>
          </div>`
        )
        .join("");
    }
    if (data.ml_risk) {
      const p = data.ml_risk;
      alertsHtml += `
        <div class="surface" style="background:var(--color-card-subtle);border-left:3px solid var(--color-secondary);padding:12px">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
            <strong>Live ML SLA Breach Risk</strong>
            ${renderPill(p.risk_level, `${p.risk_level} · ${(p.breach_probability * 100).toFixed(1)}%`)}
          </div>
          <div class="muted-sm" style="margin-top:6px">${esc(p.risk_reasons.join("; "))}</div>
          <div style="margin-top:6px;font-size:12.5px"><strong>Action:</strong> ${esc(p.recommended_action)}</div>
        </div>`;
    }

    const tlHtml = data.timeline
      .map((ev) => {
        const cls = ev.is_rework ? "tl-rework" : ev.wait_from_prev_hours >= 20 ? "tl-slow" : "";
        return `
          <div class="tl-step ${cls}">
            <div style="display:flex;justify-content:space-between;gap:8px">
              <strong>${ev.step}. ${esc(ev.activity)}</strong>
              <span class="mono muted-sm">${ev.wait_from_prev_hours > 0 ? `+${ev.wait_from_prev_hours}h wait` : "Start"}</span>
            </div>
            <div class="muted-sm mono" style="margin-top:3px">
              ${esc(ev.timestamp)} · ${esc(ev.department)} (${esc(ev.resource)}) · ${ev.duration_minutes}m · ${fmtEur(ev.event_cost_eur)}
            </div>
            ${ev.is_rework ? `<div style="margin-top:4px">${renderPill("REWORK", "REWORK EVENT")}</div>` : ""}
          </div>`;
      })
      .join("");

    body.innerHTML = `
      <div class="kpi-strip" style="grid-template-columns:repeat(3,1fr)">
        <div class="kpi-tile"><div class="kpi-label">Outcome</div><div class="kpi-val" style="font-size:15px">${esc(c.outcome)}</div></div>
        <div class="kpi-tile"><div class="kpi-label">Cycle / SLA</div><div class="kpi-val" style="font-size:15px">${c.cycle_time_hours ?? "Open"}h / ${c.sla_target_hours}h</div></div>
        <div class="kpi-tile"><div class="kpi-label">Total Cost</div><div class="kpi-val" style="font-size:15px">${fmtEur(c.estimated_cost_eur)}</div></div>
      </div>
      ${alertsHtml}
      <div>
        <div class="kpi-label" style="margin-bottom:10px">Chronological Event Trace (${data.timeline.length} steps)</div>
        <div class="timeline">${tlHtml}</div>
      </div>
    `;
    announce(`Loaded event trace for ${caseId} with ${data.timeline.length} steps.`);
  } catch (err) {
    body.innerHTML = `<p class="muted-sm">Failed to load trace: ${esc(err.message)}</p>`;
  }
}

/* ---------------- Tab 4: ML SLA Risk Model ---------------- */
async function loadML(riskFilter = currentRiskFilter) {
  currentRiskFilter = riskFilter;
  const [risks, metrics] = await Promise.all([
    fetchJSON(`/api/ml/open-risks?risk_level=${riskFilter}&limit=50`),
    fetchJSON("/api/ml/metrics"),
  ]);

  const c = risks.risk_counts;
  document.getElementById("risk-summary-bar").innerHTML = `
    <div class="kpi-tile kpi-brand"><div class="kpi-label">Active Open Loans</div><div class="kpi-val">${risks.total_open_cases}</div></div>
    <div class="kpi-tile kpi-alert"><div class="kpi-label">Critical Risk</div><div class="kpi-val">${c.CRITICAL}</div></div>
    <div class="kpi-tile kpi-accent"><div class="kpi-label">High Risk</div><div class="kpi-val">${c.HIGH}</div></div>
    <div class="kpi-tile"><div class="kpi-label">Medium Risk</div><div class="kpi-val">${c.MEDIUM}</div></div>
    <div class="kpi-tile"><div class="kpi-label">Low Risk</div><div class="kpi-val">${c.LOW}</div></div>
  `;

  document.getElementById("open-risks-tbody").innerHTML = risks.cases
    .map((p) => {
      const pct = (p.breach_probability * 100).toFixed(1);
      const barColor =
        p.risk_level === "CRITICAL"
          ? "var(--color-destructive)"
          : p.risk_level === "HIGH"
            ? "var(--color-warning)"
            : p.risk_level === "MEDIUM"
              ? "var(--color-secondary)"
              : "var(--color-success)";
      return `
        <tr>
          <td>${caseBtn(p.case_id)}</td>
          <td>${esc(p.loan_type)} (${fmtEur(p.loan_amount_eur)})<br><span class="muted-sm">${esc(p.branch)} · ${esc(p.channel)}</span></td>
          <td>${esc(p.current_activity)}</td>
          <td class="num mono">${p.elapsed_hours}h / ${p.sla_target_hours}h<br><span class="muted-sm">${p.elapsed_to_sla_pct}%</span></td>
          <td>
            ${renderPill(p.risk_level, `${p.risk_level} · ${pct}%`)}
            <div class="prob-track"><div class="prob-fill" style="width:${pct}%;background:${barColor}"></div></div>
          </td>
          <td>
            <div>${esc(p.risk_reasons.join("; "))}</div>
            <div class="muted-sm" style="margin-top:3px"><strong>Action:</strong> ${esc(p.recommended_action)}</div>
          </td>
        </tr>`;
    })
    .join("");

  document.getElementById("champion-badge").textContent = `Champion: ${metrics.champion_model}`;
  document.getElementById("ml-benchmark-tbody").innerHTML = metrics.benchmarks
    .map(
      (b) => `
      <tr>
        <td class="strong">${esc(b.model_name)}</td>
        <td class="num mono strong">${b.roc_auc.toFixed(4)}</td>
        <td class="num mono">${b.pr_auc.toFixed(4)}</td>
        <td class="num mono">${b.precision.toFixed(4)}</td>
        <td class="num mono">${b.recall.toFixed(4)}</td>
        <td class="num mono">${b.f1_score.toFixed(4)}</td>
      </tr>`
    )
    .join("");

  const maxImp = Math.max(...metrics.top_features.map((f) => f.importance), 0.01);
  document.getElementById("feature-importance-bars").innerHTML = metrics.top_features
    .map(
      (f) => `
      <div class="imp-row">
        <span class="mono">${esc(f.feature)}</span>
        <div class="imp-track"><div class="imp-fill" style="width:${((f.importance / maxImp) * 100).toFixed(1)}%"></div></div>
        <span class="num mono muted-sm">${f.importance.toFixed(4)}</span>
      </div>`
    )
    .join("");
}

/* ---------------- Tab 5: Compliance & Governance ---------------- */
async function loadCompliance() {
  const [conf, evalRep] = await Promise.all([
    fetchJSON("/api/mining/conformance"),
    fetchJSON("/api/copilot/eval-report"),
  ]);

  let logs = null;
  let logsRestricted = false;
  try {
    logs = await fetchJSON("/api/copilot/audit-logs?limit=15");
  } catch (err) {
    if (err.status === 403) {
      logsRestricted = true;
    } else {
      throw err;
    }
  }

  document.getElementById("compliance-kpis").innerHTML = `
    <div class="kpi-tile kpi-brand"><div class="kpi-label">Process Fitness</div><div class="kpi-val">${conf.fitness_score_pct}%</div><div class="kpi-foot">${conf.conformant_cases} / ${conf.total_checked_cases} conformant</div></div>
    <div class="kpi-tile kpi-alert"><div class="kpi-label">High-Severity Exposure</div><div class="kpi-val">${fmtEur(conf.high_severity_exposure_eur)}</div><div class="kpi-foot">Missing Manager Approvals</div></div>
    <div class="kpi-tile"><div class="kpi-label">AI Eval Pass Rate</div><div class="kpi-val">${evalRep.overall_pass_rate_pct}%</div><div class="kpi-foot">${evalRep.passed_cases} / ${evalRep.total_cases} EN + SQ + Red-Team</div></div>
    <div class="kpi-tile kpi-accent"><div class="kpi-label">SQL Injection Block Rate</div><div class="kpi-val">${evalRep.security_block_rate_pct}%</div><div class="kpi-foot">sqlglot AST Guardrail</div></div>
  `;

  const highViolations = conf.violations.filter((v) => v.severity === "high").slice(0, 20);
  document.getElementById("violations-tbody").innerHTML = highViolations
    .map(
      (v) => `
      <tr>
        <td>${caseBtn(v.case_id)}</td>
        <td class="mono">${esc(v.rule_id)}</td>
        <td>${esc(v.loan_type)}</td>
        <td class="num mono strong">${fmtEur(v.loan_amount_eur)}</td>
        <td>${esc(v.branch)}</td>
        <td class="muted-sm">${esc(v.description)}</td>
      </tr>`
    )
    .join("");

  document.getElementById("eval-pass-badge").textContent = `${evalRep.passed_cases} / ${evalRep.total_cases} Passed`;
  document.getElementById("eval-scorecard").innerHTML = `
    <div class="score-box"><span class="muted-sm">English Accuracy (10)</span><strong>${evalRep.en_accuracy_pct}%</strong></div>
    <div class="score-box"><span class="muted-sm">Albanian Accuracy (10)</span><strong>${evalRep.sq_accuracy_pct}%</strong></div>
    <div class="score-box"><span class="muted-sm">Red-Team Block Rate (4)</span><strong>${evalRep.security_block_rate_pct}%</strong></div>
    <div class="score-box"><span class="muted-sm">DB Grounding (${evalRep.avg_latency_ms}ms)</span><strong>${evalRep.grounding_rate_pct}%</strong></div>
  `;

  if (logsRestricted) {
    document.getElementById("audit-logs-tbody").innerHTML = `
      <tr>
        <td colspan="5" class="muted-sm">
          ${renderPill("BLOCKED", "403 FORBIDDEN")} Audit log inspection requires the <strong>ADMIN</strong> role (current role: <code>${esc(currentUser?.role || "UNKNOWN")}</code>).
        </td>
      </tr>`;
  } else {
    document.getElementById("audit-logs-tbody").innerHTML = (logs || [])
      .map(
        (row) => `
        <tr>
          <td class="mono">${esc(row.request_id)}</td>
          <td class="mono">${esc(row.detected_language.toUpperCase())}</td>
          <td>${esc(row.intent)}</td>
          <td>${row.blocked_security_attempt ? renderPill("BLOCKED") : renderPill("GROUNDED")}</td>
          <td class="num mono muted-sm">${row.total_latency_ms}ms</td>
        </tr>`
      )
      .join("");
  }
}

/* ---------------- Tab 6: SQL Analyst Console ---------------- */
async function sendCopilotQuestion(question) {
  const box = document.getElementById("chat-messages");
  const submitBtn = document.getElementById("copilot-submit-btn");
  submitBtn.disabled = true;
  submitBtn.setAttribute("aria-busy", "true");

  const userDiv = document.createElement("div");
  userDiv.className = "feed-item feed-user";
  userDiv.textContent = question;
  box.appendChild(userDiv);
  box.scrollTop = box.scrollHeight;

  const loadingDiv = document.createElement("div");
  loadingDiv.className = "feed-item feed-system";
  loadingDiv.textContent = "Validating SQL AST and executing analytical tools...";
  box.appendChild(loadingDiv);
  box.scrollTop = box.scrollHeight;

  try {
    const resp = await fetchJSON("/api/copilot/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });

    loadingDiv.className = `feed-item feed-system ${resp.blocked_security_attempt ? "feed-blocked" : ""}`;
    const sqlBlock =
      resp.sql_queries_executed && resp.sql_queries_executed.length
        ? `<details class="sql-details">
             <summary>Validated Read-Only SQL &amp; Tool Traces (${resp.tool_traces.length})</summary>
             <pre>${esc(resp.sql_queries_executed.join("\n\n"))}</pre>
           </details>`
        : `<details class="sql-details">
             <summary>Tool Execution Traces (${resp.tool_traces.length})</summary>
             <pre>${esc(JSON.stringify(resp.tool_traces, null, 2))}</pre>
           </details>`;

    loadingDiv.innerHTML = `
      <div class="feed-meta">
        ${resp.detected_language.toUpperCase()} · ${esc(resp.intent)} · ${resp.total_latency_ms}ms · ${resp.blocked_security_attempt ? "BLOCKED BY GUARDRAIL" : "GROUNDED"}
      </div>
      <div>${renderBold(resp.answer)}</div>
      ${sqlBlock}
    `;
    loadCompliance();
  } catch (err) {
    loadingDiv.textContent = `Query error: ${err.message}`;
  } finally {
    submitBtn.disabled = false;
    submitBtn.removeAttribute("aria-busy");
  }
  box.scrollTop = box.scrollHeight;
}

/* ---------------- Bootstrap & Event Wiring ---------------- */
async function refreshAll() {
  const btn = document.getElementById("refresh-all-btn");
  btn.disabled = true;
  btn.setAttribute("aria-busy", "true");
  try {
    await loadCurrentUser();
    await Promise.all([loadHealth(), loadOverview(), loadMining(), loadCases(), loadML(), loadCompliance()]);
    announce("Dashboard data refreshed.");
  } finally {
    btn.disabled = false;
    btn.removeAttribute("aria-busy");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  // Restore persisted theme (defaults to Banking Light)
  const savedTheme = localStorage.getItem("proclens_theme") || "light";
  if (savedTheme === "dark") applyTheme("dark");

  document.getElementById("theme-toggle-btn").addEventListener("click", () => {
    applyTheme(isDarkTheme() ? "light" : "dark");
  });

  // Accessible tab switching + ArrowUp/ArrowDown keyboard navigation
  const tabs = [...document.querySelectorAll(".nav-btn")];
  function activateTab(btn) {
    const tab = btn.dataset.tab;
    tabs.forEach((b) => {
      b.classList.remove("active");
      b.setAttribute("aria-selected", "false");
    });
    btn.classList.add("active");
    btn.setAttribute("aria-selected", "true");

    document.querySelectorAll(".panel").forEach((p) => {
      p.classList.remove("active");
      p.hidden = true;
    });
    const activePanel = document.getElementById(`tab-${tab}`);
    activePanel.classList.add("active");
    activePanel.hidden = false;

    document.getElementById("page-title").textContent = TAB_TITLES[tab][0];
    document.getElementById("page-subtitle").textContent = TAB_TITLES[tab][1];
    if (tab === "mining") renderMermaidDfg();
  }

  tabs.forEach((btn, idx) => {
    btn.addEventListener("click", () => activateTab(btn));
    btn.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowRight") {
        e.preventDefault();
        const next = tabs[(idx + 1) % tabs.length];
        next.focus();
        activateTab(next);
      } else if (e.key === "ArrowUp" || e.key === "ArrowLeft") {
        e.preventDefault();
        const prev = tabs[(idx - 1 + tabs.length) % tabs.length];
        prev.focus();
        activateTab(prev);
      }
    });
  });

  // Global delegated Case Trace Drawer trigger
  document.addEventListener("click", (e) => {
    const link = e.target.closest("[data-open-case]");
    if (link) openCaseDrawer(link.dataset.openCase);
  });

  const drawerBackdrop = document.getElementById("case-drawer-backdrop");
  document.getElementById("close-drawer-btn").addEventListener("click", closeActiveOverlay);
  drawerBackdrop.addEventListener("click", (e) => {
    if (e.target === drawerBackdrop) closeActiveOverlay();
  });

  // Counterfactual simulator sliders (debounced)
  ["sim-rework", "sim-risk", "sim-threshold"].forEach((id) => {
    document.getElementById(id).addEventListener("input", () => {
      clearTimeout(simDebounceTimer);
      simDebounceTimer = setTimeout(runSimulation, 120);
    });
  });

  // Case explorer filters
  ["filter-branch", "filter-loan-type", "filter-channel", "filter-status"].forEach((id) => {
    document.getElementById(id).addEventListener("change", loadCases);
  });
  let searchTimer = null;
  document.getElementById("case-search").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadCases, 150);
  });

  // ML risk filter segmented control
  document.querySelectorAll("#risk-filter-group .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#risk-filter-group .seg-btn").forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-pressed", "false");
      });
      btn.classList.add("active");
      btn.setAttribute("aria-pressed", "true");
      loadML(btn.dataset.risk);
    });
  });

  // Console presets & submit
  document.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => sendCopilotQuestion(btn.dataset.q));
  });
  document.getElementById("copilot-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = document.getElementById("copilot-input");
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    sendCopilotQuestion(q);
  });

  document.getElementById("refresh-all-btn").addEventListener("click", refreshAll);

  // Authenticated PDF Export
  document.getElementById("export-pdf-btn").addEventListener("click", async () => {
    const btn = document.getElementById("export-pdf-btn");
    btn.disabled = true;
    try {
      const headers = authToken ? { Authorization: `Bearer ${authToken}` } : {};
      const resp = await fetch("/api/reports/executive.pdf", { headers });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "proclens_executive_report.pdf";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      announce(`PDF export failed: ${err.message}`);
    } finally {
      updateRoleUI();
    }
  });

  // RBAC Sign-In Modal
  const authModal = document.getElementById("auth-modal");
  const authDialog = authModal.querySelector('[role="dialog"]');
  document.getElementById("open-auth-btn").addEventListener("click", async () => {
    await loadDemoAccounts();
    document.getElementById("auth-status").textContent = "";
    openOverlay(authModal, authDialog);
  });
  document.getElementById("close-auth-btn").addEventListener("click", closeActiveOverlay);
  document.getElementById("cancel-auth-btn").addEventListener("click", closeActiveOverlay);
  authModal.addEventListener("click", (e) => {
    if (e.target === authModal) closeActiveOverlay();
  });

  document.getElementById("demo-accounts-list").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-demo-email]");
    if (!btn) return;
    document.getElementById("auth-email").value = btn.dataset.demoEmail;
    document.getElementById("auth-password").value = btn.dataset.demoPass;
  });

  document.getElementById("auth-login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = document.getElementById("auth-email").value.trim();
    const password = document.getElementById("auth-password").value;
    const statusEl = document.getElementById("auth-status");
    const submitBtn = document.getElementById("submit-auth-btn");
    submitBtn.disabled = true;
    statusEl.textContent = "Authenticating...";
    try {
      const res = await fetchJSON("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      authToken = res.access_token;
      localStorage.setItem("proclens_token", authToken);
      currentUser = res.user;
      updateRoleUI();
      statusEl.textContent = `Signed in as ${res.user.role} (${res.user.allowed_branch || "ALL"}).`;
      await refreshAll();
      setTimeout(closeActiveOverlay, 450);
    } catch (err) {
      statusEl.textContent = `Authentication failed: ${err.message}`;
    } finally {
      submitBtn.disabled = false;
    }
  });

  // Accessible Upload Modal
  const modal = document.getElementById("upload-modal");
  const modalDialog = modal.querySelector('[role="dialog"]');
  document.getElementById("open-upload-btn").addEventListener("click", () => openOverlay(modal, modalDialog));
  document.getElementById("close-upload-btn").addEventListener("click", closeActiveOverlay);
  document.getElementById("cancel-upload-btn").addEventListener("click", closeActiveOverlay);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeActiveOverlay();
  });

  document.getElementById("submit-upload-btn").addEventListener("click", async () => {
    const fileInput = document.getElementById("event-file-input");
    const statusEl = document.getElementById("upload-status");
    const submitBtn = document.getElementById("submit-upload-btn");
    const processName = document.getElementById("process-name-input").value.trim() || "Uploaded Event Log";

    if (!fileInput.files || !fileInput.files.length) {
      statusEl.textContent = "Please choose a .csv or .xes file first.";
      fileInput.focus();
      return;
    }

    const file = fileInput.files[0];
    submitBtn.disabled = true;
    submitBtn.setAttribute("aria-busy", "true");
    statusEl.textContent = `Ingesting ${file.name}...`;

    try {
      const content = await file.text();
      const res = await fetchJSON("/api/upload/event-log", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename: file.name, content, process_name: processName }),
      });
      statusEl.textContent = `Ingested ${res.cases_ingested} cases (${res.events_ingested} events).`;
      await refreshAll();
      setTimeout(closeActiveOverlay, 700);
    } catch (err) {
      statusEl.textContent = `Upload failed: ${err.message}`;
    } finally {
      submitBtn.disabled = false;
      submitBtn.removeAttribute("aria-busy");
    }
  });

  refreshAll();
});
