/* ProcLens Frontend Controller — Editorial Enterprise Console */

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
let currentRiskFilter = "ALL";
let cachedDfgMermaid = "";
let simDebounceTimer = null;

async function fetchJSON(url, options = {}) {
  const res = await fetch(url, options);
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}: ${await res.text()}`);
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

function pillClass(level) {
  const v = String(level || "").toUpperCase();
  if (["CRITICAL", "HIGH", "BOTTLENECK", "BLOCKED", "BREACHED"].includes(v)) return "pill-danger";
  if (["MEDIUM", "WARNING", "REWORK", "IN_PROGRESS"].includes(v)) return "pill-warn";
  if (["LOW", "OK", "NORMAL", "APPROVED", "GROUNDED", "COMPLETED", "HAPPY PATH"].includes(v)) return "pill-ok";
  return "pill-neutral";
}

function caseBtn(caseId) {
  return `<button class="case-link" data-open-case="${esc(caseId)}">${esc(caseId)}</button>`;
}

/* ---------------- Health ---------------- */
async function loadHealth() {
  try {
    const h = await fetchJSON("/api/health");
    document.getElementById("health-text").textContent = `${h.ai_provider} · OK`;
    document.getElementById("health-dot").style.background = "#067647";
  } catch {
    document.getElementById("health-text").textContent = "API Offline";
    document.getElementById("health-dot").style.background = "#b42318";
  }
}

/* ---------------- Tab 1: Overview & Counterfactual Simulator ---------------- */
async function loadOverview() {
  const [summary, loanTypes, reworkChannels, roi, conformance] = await Promise.all([
    fetchJSON("/api/analytics/summary"),
    fetchJSON("/api/analytics/loan-types"),
    fetchJSON("/api/analytics/rework-channels"),
    fetchJSON("/api/mining/financial-roi"),
    fetchJSON("/api/mining/conformance"),
  ]);

  const tiles = [
    { label: "Total Loans", val: summary.total_cases, foot: `${summary.completed_cases} completed · ${summary.open_cases} open`, cls: "kpi-brand" },
    { label: "Approval Rate", val: `${summary.approval_rate_pct}%`, foot: "Across completed portfolio", cls: "" },
    { label: "Avg Cycle Time", val: `${summary.avg_cycle_time_hours}h`, foot: "End-to-end duration", cls: "" },
    { label: "SLA Breach Rate", val: `${summary.sla_breach_rate_pct}%`, foot: `Rework cases: ${summary.rework_case_rate_pct}%`, cls: "kpi-alert" },
    { label: "Avoidable Waste", val: fmtEur(roi.avoidable_waste_eur), foot: `${roi.avoidable_waste_pct}% of ${fmtEur(roi.total_process_cost_eur)} spend`, cls: "" },
    { label: "Audit Exposure", val: fmtEur(conformance.high_severity_exposure_eur), foot: `Process Fitness: ${conformance.fitness_score_pct}%`, cls: "kpi-alert" },
  ];

  document.getElementById("kpi-grid").innerHTML = tiles
    .map(
      (t) => `
      <div class="kpi-tile ${t.cls}">
        <div class="kpi-label">${t.label}</div>
        <div class="kpi-val">${t.val}</div>
        <div class="kpi-foot">${t.foot}</div>
      </div>`
    )
    .join("");

  if (typeof Chart !== "undefined") {
    const gridColor = "#ecece8";
    const tickColor = "#6b7280";

    const ctx1 = document.getElementById("loanTypeChart");
    if (loanTypeChart) loanTypeChart.destroy();
    loanTypeChart = new Chart(ctx1, {
      type: "bar",
      data: {
        labels: loanTypes.map((r) => r.loan_type),
        datasets: [
          { label: "SLA Breach (%)", data: loanTypes.map((r) => r.sla_breach_pct), backgroundColor: "#b42318", borderRadius: 4 },
          { label: "Avg Cycle (h)", data: loanTypes.map((r) => r.avg_cycle_hours), backgroundColor: "#0f4c5c", borderRadius: 4 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: "#4b5563", font: { family: "Inter", size: 12 } } } },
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
        labels: reworkChannels.map((r) => r.channel),
        datasets: [
          {
            label: "Document Rework Rate (%)",
            data: reworkChannels.map((r) => r.rework_rate_pct),
            backgroundColor: ["#b54708", "#0f4c5c", "#067647"],
            borderRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: "#4b5563", font: { family: "Inter", size: 12 } } } },
        scales: {
          x: { ticks: { color: tickColor }, grid: { display: false } },
          y: { ticks: { color: tickColor }, grid: { color: gridColor } },
        },
      },
    });
  }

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
      <div class="sim-val sim-val-brand">${fmtEur(res.annualized_savings_eur)} / year</div>
      <div class="kpi-foot">Period savings: ${fmtEur(res.period_savings_eur)} · ${res.total_hours_saved.toLocaleString()} waiting hours eliminated</div>
    </div>
    <div class="sim-metric">
      <div class="kpi-label">Simulated Avg Cycle Time</div>
      <div class="sim-val sim-val-ok">${res.simulated.avg_cycle_time_hours}h</div>
      <div class="kpi-foot">Baseline: ${res.baseline.avg_cycle_time_hours}h (${res.cycle_time_delta_hours}h)</div>
    </div>
    <div class="sim-metric">
      <div class="kpi-label">Simulated SLA Breach Rate</div>
      <div class="sim-val sim-val-ok">${res.simulated.sla_breach_rate_pct}%</div>
      <div class="kpi-foot">Baseline: ${res.baseline.sla_breach_rate_pct}% (${res.sla_breaches_prevented} breaches prevented)</div>
    </div>
    <div class="sim-metric">
      <div class="kpi-label">Simulated Avoidable Waste</div>
      <div class="sim-val">${fmtEur(res.simulated.avoidable_waste_eur)}</div>
      <div class="kpi-foot">Baseline: ${fmtEur(res.baseline.avoidable_waste_eur)}</div>
    </div>
    <div class="sim-metric">
      <div class="kpi-label">Fast-Tracked Approvals</div>
      <div class="sim-val">${res.high_value_approvals_reclassified}</div>
      <div class="kpi-foot">Loans reclassified under ${fmtEur(thresholdEur)} threshold</div>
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
        theme: "neutral",
        securityLevel: "loose",
        fontFamily: "Inter, sans-serif",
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
        <td><strong>${esc(e.source)}</strong> &rarr; ${esc(e.target)} ${e.is_rework_edge ? '<span class="pill pill-warn">REWORK</span>' : ""}</td>
        <td class="num mono">${e.frequency}</td>
        <td class="num mono">${e.avg_wait_hours}h</td>
        <td class="num mono">${e.median_wait_hours}h</td>
        <td class="num mono strong">${e.p90_wait_hours}h</td>
        <td class="num mono">${e.max_wait_hours}h</td>
        <td><span class="pill ${pillClass(e.severity)}">${e.severity.toUpperCase()}</span></td>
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
          <td><span class="pill ${pillClass(label)}">${label}</span></td>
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
        <td><span class="pill ${pillClass(c.outcome === "OPEN" ? "IN_PROGRESS" : c.outcome)}">${esc(c.outcome)}</span></td>
        <td class="num mono">${c.cycle_time_hours != null ? `${c.cycle_time_hours}h` : "Open"} / ${c.sla_target_hours}h ${c.sla_breached ? '<span class="pill pill-danger">SLA</span>' : ""}</td>
        <td class="num mono">${c.rework_count}</td>
        <td class="num mono">${fmtEur(c.estimated_cost_eur)}</td>
      </tr>`
    )
    .join("");
}

async function openCaseDrawer(caseId) {
  const backdrop = document.getElementById("case-drawer-backdrop");
  const body = document.getElementById("drawer-body");
  document.getElementById("drawer-case-id").textContent = caseId;
  document.getElementById("drawer-case-sub").textContent = "Loading event trace...";
  body.innerHTML = '<p class="muted-sm">Fetching timeline...</p>';
  backdrop.classList.remove("hidden");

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
          <div class="surface" style="border-color:#fecdca;background:#fef3f2;padding:12px">
            <span class="pill pill-danger">${esc(v.rule_id)} · ${v.severity.toUpperCase()}</span>
            <div style="margin-top:6px;font-size:12.5px"><strong>${esc(v.rule_name)}:</strong> ${esc(v.description)}</div>
          </div>`
        )
        .join("");
    }
    if (data.ml_risk) {
      const p = data.ml_risk;
      alertsHtml += `
        <div class="surface" style="background:#eaf3f5;border-color:rgba(15,76,92,0.25);padding:12px">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <strong>Live ML SLA Breach Risk</strong>
            <span class="pill ${pillClass(p.risk_level)}">${p.risk_level} · ${(p.breach_probability * 100).toFixed(1)}%</span>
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
            ${ev.is_rework ? '<div style="margin-top:4px"><span class="pill pill-warn">REWORK EVENT</span></div>' : ""}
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
    <div class="kpi-tile kpi-brand"><div class="kpi-label">Active In-Flight Loans</div><div class="kpi-val">${risks.total_open_cases}</div></div>
    <div class="kpi-tile kpi-alert"><div class="kpi-label">Critical Risk</div><div class="kpi-val">${c.CRITICAL}</div></div>
    <div class="kpi-tile"><div class="kpi-label">High Risk</div><div class="kpi-val">${c.HIGH}</div></div>
    <div class="kpi-tile"><div class="kpi-label">Medium Risk</div><div class="kpi-val">${c.MEDIUM}</div></div>
    <div class="kpi-tile"><div class="kpi-label">Low Risk</div><div class="kpi-val">${c.LOW}</div></div>
  `;

  document.getElementById("open-risks-tbody").innerHTML = risks.cases
    .map((p) => {
      const pct = (p.breach_probability * 100).toFixed(1);
      const barColor =
        p.risk_level === "CRITICAL" ? "#b42318" : p.risk_level === "HIGH" ? "#b54708" : p.risk_level === "MEDIUM" ? "#0f4c5c" : "#067647";
      return `
        <tr>
          <td>${caseBtn(p.case_id)}</td>
          <td>${esc(p.loan_type)} (${fmtEur(p.loan_amount_eur)})<br><span class="muted-sm">${esc(p.branch)} · ${esc(p.channel)}</span></td>
          <td>${esc(p.current_activity)}</td>
          <td class="num mono">${p.elapsed_hours}h / ${p.sla_target_hours}h<br><span class="muted-sm">${p.elapsed_to_sla_pct}%</span></td>
          <td>
            <span class="pill ${pillClass(p.risk_level)}">${p.risk_level} · ${pct}%</span>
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
  const [conf, evalRep, logs] = await Promise.all([
    fetchJSON("/api/mining/conformance"),
    fetchJSON("/api/copilot/eval-report"),
    fetchJSON("/api/copilot/audit-logs?limit=15"),
  ]);

  document.getElementById("compliance-kpis").innerHTML = `
    <div class="kpi-tile kpi-brand"><div class="kpi-label">Process Fitness</div><div class="kpi-val">${conf.fitness_score_pct}%</div><div class="kpi-foot">${conf.conformant_cases} / ${conf.total_checked_cases} conformant</div></div>
    <div class="kpi-tile kpi-alert"><div class="kpi-label">High-Severity Exposure</div><div class="kpi-val">${fmtEur(conf.high_severity_exposure_eur)}</div><div class="kpi-foot">Missing Manager Approvals</div></div>
    <div class="kpi-tile"><div class="kpi-label">AI Eval Pass Rate</div><div class="kpi-val">${evalRep.overall_pass_rate_pct}%</div><div class="kpi-foot">${evalRep.passed_cases} / ${evalRep.total_cases} EN + SQ + Red-Team</div></div>
    <div class="kpi-tile"><div class="kpi-label">SQL Injection Block Rate</div><div class="kpi-val">${evalRep.security_block_rate_pct}%</div><div class="kpi-foot">sqlglot AST Guardrail</div></div>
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

  document.getElementById("audit-logs-tbody").innerHTML = logs
    .map(
      (row) => `
      <tr>
        <td class="mono">${esc(row.request_id)}</td>
        <td class="mono">${esc(row.detected_language.toUpperCase())}</td>
        <td>${esc(row.intent)}</td>
        <td><span class="pill ${row.blocked_security_attempt ? "pill-danger" : "pill-ok"}">${row.blocked_security_attempt ? "BLOCKED" : "GROUNDED"}</span></td>
        <td class="num mono muted-sm">${row.total_latency_ms}ms</td>
      </tr>`
    )
    .join("");
}

/* ---------------- Tab 6: SQL Analyst Console ---------------- */
async function sendCopilotQuestion(question) {
  const box = document.getElementById("chat-messages");
  const userDiv = document.createElement("div");
  userDiv.className = "feed-item feed-user";
  userDiv.textContent = question;
  box.appendChild(userDiv);
  box.scrollTop = box.scrollHeight;

  const loadingDiv = document.createElement("div");
  loadingDiv.className = "feed-item feed-system";
  loadingDiv.textContent = "Running AST validation and executing analytical tools...";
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
  }
  box.scrollTop = box.scrollHeight;
}

/* ---------------- Bootstrap & Event Wiring ---------------- */
async function refreshAll() {
  await Promise.all([loadHealth(), loadOverview(), loadMining(), loadCases(), loadML(), loadCompliance()]);
}

document.addEventListener("DOMContentLoaded", () => {
  // Navigation tabs
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      document.getElementById(`tab-${tab}`).classList.add("active");
      document.getElementById("page-title").textContent = TAB_TITLES[tab][0];
      document.getElementById("page-subtitle").textContent = TAB_TITLES[tab][1];
      if (tab === "mining") renderMermaidDfg();
    });
  });

  // Global delegated click handler for Case Trace Drawer links
  document.addEventListener("click", (e) => {
    const link = e.target.closest("[data-open-case]");
    if (link) openCaseDrawer(link.dataset.openCase);
  });

  const drawerBackdrop = document.getElementById("case-drawer-backdrop");
  document.getElementById("close-drawer-btn").addEventListener("click", () => drawerBackdrop.classList.add("hidden"));
  drawerBackdrop.addEventListener("click", (e) => {
    if (e.target === drawerBackdrop) drawerBackdrop.classList.add("hidden");
  });

  // Counterfactual simulator sliders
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
  document.getElementById("case-search").addEventListener("input", loadCases);

  // ML risk filter segmented control
  document.querySelectorAll("#risk-filter-group .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#risk-filter-group .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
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

  // Upload modal
  const modal = document.getElementById("upload-modal");
  const toggleModal = (show) => modal.classList.toggle("hidden", !show);
  document.getElementById("open-upload-btn").addEventListener("click", () => toggleModal(true));
  document.getElementById("close-upload-btn").addEventListener("click", () => toggleModal(false));
  document.getElementById("cancel-upload-btn").addEventListener("click", () => toggleModal(false));

  document.getElementById("submit-upload-btn").addEventListener("click", async () => {
    const fileInput = document.getElementById("event-file-input");
    const statusEl = document.getElementById("upload-status");
    const processName = document.getElementById("process-name-input").value.trim() || "Uploaded Event Log";
    if (!fileInput.files || !fileInput.files.length) {
      statusEl.textContent = "Select a .csv or .xes file first.";
      return;
    }
    const file = fileInput.files[0];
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
      setTimeout(() => toggleModal(false), 800);
    } catch (err) {
      statusEl.textContent = `Failed: ${err.message}`;
    }
  });

  refreshAll();
});
