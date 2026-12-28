/* ProcLens AI Interactive Dashboard Controller */

const TAB_META = {
  overview: {
    title: "Executive Overview",
    subtitle: "Real-time Banking Loan Approval Process Analytics, Bottlenecks & Financial ROI",
  },
  mining: {
    title: "Process Mining & Directly-Follows Graph",
    subtitle: "Automated Process Discovery, P90 Bottlenecks & Trace Variant Clustering",
  },
  ml: {
    title: "ML SLA Breach Risk Watchlist",
    subtitle: "Leak-Free Prefix Machine Learning Predictions on Active In-Flight Loans",
  },
  compliance: {
    title: "Compliance & AI Governance",
    subtitle: "Enterprise Conformance Auditing, 24-Case AI Eval Scorecard & Audit Trail",
  },
  copilot: {
    title: "Bilingual AI Analyst Copilot (EN / SQ)",
    subtitle: "Natural Language to AST-Guarded SQL, Process Mining & ML Insights",
  },
};

let loanTypeChart = null;
let reworkChannelChart = null;
let currentRiskFilter = "ALL";
let cachedDfgMermaid = "";

async function fetchJSON(url, options = {}) {
  const resp = await fetch(url, options);
  if (!resp.ok) {
    const errText = await resp.text();
    throw new Error(`HTTP ${resp.status}: ${errText}`);
  }
  return resp.json();
}

function fmtEur(val) {
  return `€${Number(val || 0).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderMarkdownBold(text) {
  return escapeHtml(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}

function riskBadgeClass(level) {
  if (level === "CRITICAL" || level === "high" || level === "bottleneck") return "badge-danger";
  if (level === "HIGH" || level === "medium" || level === "warning") return "badge-warn";
  if (level === "MEDIUM") return "badge-info";
  return "badge-success";
}

/* ---------------- Health ---------------- */
async function loadHealth() {
  try {
    const h = await fetchJSON("/api/health");
    document.getElementById("health-text").textContent = `API Healthy · ${h.ai_provider}`;
  } catch {
    document.getElementById("health-text").textContent = "API Offline";
  }
}

/* ---------------- Tab 1: Overview ---------------- */
async function loadOverview() {
  const [summary, loanTypes, reworkChannels, roi, conformance] = await Promise.all([
    fetchJSON("/api/analytics/summary"),
    fetchJSON("/api/analytics/loan-types"),
    fetchJSON("/api/analytics/rework-channels"),
    fetchJSON("/api/mining/financial-roi"),
    fetchJSON("/api/mining/conformance"),
  ]);

  const kpis = [
    { label: "Total Loans", value: summary.total_cases, sub: `${summary.completed_cases} completed · ${summary.open_cases} active` },
    { label: "Approval Rate", value: `${summary.approval_rate_pct}%`, sub: "Completed loan portfolio" },
    { label: "Avg Cycle Time", value: `${summary.avg_cycle_time_hours}h`, sub: "End-to-end processing" },
    { label: "SLA Breach Rate", value: `${summary.sla_breach_rate_pct}%`, sub: `Rework cases: ${summary.rework_case_rate_pct}%` },
    { label: "Avoidable Waste", value: fmtEur(roi.avoidable_waste_eur), sub: `${roi.avoidable_waste_pct}% of ${fmtEur(roi.total_process_cost_eur)} spend` },
    { label: "Compliance Exposure", value: fmtEur(conformance.high_severity_exposure_eur), sub: `Fitness Score: ${conformance.fitness_score_pct}%` },
  ];

  document.getElementById("kpi-grid").innerHTML = kpis
    .map(
      (k) => `
      <div class="kpi-card">
        <div class="kpi-label">${k.label}</div>
        <div class="kpi-value">${k.value}</div>
        <div class="kpi-sub">${k.sub}</div>
      </div>`
    )
    .join("");

  document.getElementById("waste-badge").textContent =
    `${roi.observation_days}-Day Window · ${fmtEur(roi.avoidable_waste_eur)} Waste`;

  document.getElementById("roi-scenarios").innerHTML = roi.what_if_scenarios
    .map(
      (sc) => `
      <div class="roi-card">
        <strong>${escapeHtml(sc.scenario_name)}</strong>
        <div class="roi-amount">${fmtEur(sc.annualized_savings_eur)} / year</div>
        <div class="muted">Period savings: ${fmtEur(sc.period_savings_eur)} · Time saved: ${sc.hours_saved.toLocaleString()}h</div>
        <p class="muted" style="margin-top:8px">${escapeHtml(sc.assumptions)}</p>
      </div>`
    )
    .join("");

  if (typeof Chart !== "undefined") {
    const ctx1 = document.getElementById("loanTypeChart");
    if (loanTypeChart) loanTypeChart.destroy();
    loanTypeChart = new Chart(ctx1, {
      type: "bar",
      data: {
        labels: loanTypes.map((r) => r.loan_type),
        datasets: [
          {
            label: "SLA Breach %",
            data: loanTypes.map((r) => r.sla_breach_pct),
            backgroundColor: "rgba(239, 68, 68, 0.75)",
            borderRadius: 6,
          },
          {
            label: "Avg Cycle Hours",
            data: loanTypes.map((r) => r.avg_cycle_hours),
            backgroundColor: "rgba(99, 102, 241, 0.75)",
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: "#cbd5e1" } } },
        scales: {
          x: { ticks: { color: "#94a3b8" }, grid: { color: "rgba(148,163,184,0.08)" } },
          y: { ticks: { color: "#94a3b8" }, grid: { color: "rgba(148,163,184,0.08)" } },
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
            label: "Rework Rate %",
            data: reworkChannels.map((r) => r.rework_rate_pct),
            backgroundColor: ["#f59e0b", "#ef4444", "#10b981"],
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: "#cbd5e1" } } },
        scales: {
          x: { ticks: { color: "#94a3b8" }, grid: { color: "rgba(148,163,184,0.08)" } },
          y: { ticks: { color: "#94a3b8" }, grid: { color: "rgba(148,163,184,0.08)" } },
        },
      },
    });
  }
}

/* ---------------- Tab 2: Process Mining ---------------- */
async function renderMermaidDfg() {
  const container = document.getElementById("dfg-mermaid-container");
  if (!cachedDfgMermaid) return;
  if (typeof mermaid !== "undefined") {
    try {
      mermaid.initialize({ startOnLoad: false, theme: "default", securityLevel: "loose" });
      const { svg } = await mermaid.render(`dfg_svg_${Date.now()}`, cachedDfgMermaid);
      container.innerHTML = svg;
      return;
    } catch {
      /* fallback below */
    }
  }
  container.innerHTML = `<pre>${escapeHtml(cachedDfgMermaid)}</pre>`;
}

async function loadMining() {
  const [dfg, variants] = await Promise.all([
    fetchJSON("/api/mining/dfg?min_edge_frequency=10"),
    fetchJSON("/api/mining/variants?top_n=8"),
  ]);

  cachedDfgMermaid = dfg.mermaid_diagram;
  await renderMermaidDfg();

  const sortedEdges = [...dfg.edges].sort((a, b) => b.p90_wait_hours - a.p90_wait_hours);
  document.getElementById("bottleneck-tbody").innerHTML = sortedEdges
    .map(
      (e) => `
      <tr>
        <td><strong>${escapeHtml(e.source)}</strong> → ${escapeHtml(e.target)} ${e.is_rework_edge ? '<span class="badge badge-warn">REWORK</span>' : ""}</td>
        <td>${e.frequency}x</td>
        <td>${e.avg_wait_hours}h</td>
        <td>${e.median_wait_hours}h</td>
        <td><strong>${e.p90_wait_hours}h</strong></td>
        <td>${e.max_wait_hours}h</td>
        <td><span class="badge ${riskBadgeClass(e.severity)}">${e.severity.toUpperCase()}</span></td>
      </tr>`
    )
    .join("");

  document.getElementById("variants-tbody").innerHTML = variants
    .map((v) => {
      const cls = v.is_happy_path
        ? '<span class="badge badge-success">HAPPY PATH</span>'
        : v.has_rework
          ? '<span class="badge badge-danger">REWORK</span>'
          : '<span class="badge badge-info">DEVIATION/REJECT</span>';
      return `
        <tr>
          <td><strong>${v.variant_id}</strong></td>
          <td>${cls}</td>
          <td>${v.case_count} (${v.share_pct}%)</td>
          <td>${v.avg_cycle_time_hours}h</td>
          <td>${v.sla_breach_rate_pct}%</td>
          <td>${fmtEur(v.avg_cost_eur)}</td>
          <td class="muted">${escapeHtml(v.activities.join(" → "))}</td>
        </tr>`;
    })
    .join("");
}

/* ---------------- Tab 3: ML Risk Watchlist ---------------- */
async function loadML(riskFilter = currentRiskFilter) {
  currentRiskFilter = riskFilter;
  const [risks, metrics] = await Promise.all([
    fetchJSON(`/api/ml/open-risks?risk_level=${riskFilter}&limit=50`),
    fetchJSON("/api/ml/metrics"),
  ]);

  const c = risks.risk_counts;
  document.getElementById("risk-summary-bar").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Active Open Loans</div><div class="kpi-value">${risks.total_open_cases}</div></div>
    <div class="kpi-card"><div class="kpi-label">CRITICAL Risk</div><div class="kpi-value" style="color:#f87171">${c.CRITICAL}</div></div>
    <div class="kpi-card"><div class="kpi-label">HIGH Risk</div><div class="kpi-value" style="color:#f59e0b">${c.HIGH}</div></div>
    <div class="kpi-card"><div class="kpi-label">MEDIUM Risk</div><div class="kpi-value" style="color:#38bdf8">${c.MEDIUM}</div></div>
    <div class="kpi-card"><div class="kpi-label">LOW Risk</div><div class="kpi-value" style="color:#10b981">${c.LOW}</div></div>
  `;

  document.getElementById("open-risks-tbody").innerHTML = risks.cases
    .map((p) => {
      const pct = (p.breach_probability * 100).toFixed(1);
      const color =
        p.risk_level === "CRITICAL"
          ? "#ef4444"
          : p.risk_level === "HIGH"
            ? "#f59e0b"
            : p.risk_level === "MEDIUM"
              ? "#38bdf8"
              : "#10b981";
      return `
        <tr>
          <td><strong>${p.case_id}</strong></td>
          <td>${escapeHtml(p.loan_type)} (${fmtEur(p.loan_amount_eur)})<br><span class="muted">${escapeHtml(p.branch)} · ${escapeHtml(p.channel)}</span></td>
          <td>${escapeHtml(p.current_activity)}</td>
          <td>${p.elapsed_hours}h / ${p.sla_target_hours}h<br><span class="muted">${p.elapsed_to_sla_pct}% used</span></td>
          <td>
            <span class="badge ${riskBadgeClass(p.risk_level)}">${p.risk_level} · ${pct}%</span>
            <div class="prob-bar-bg"><div class="prob-bar-fill" style="width:${pct}%;background:${color}"></div></div>
          </td>
          <td>
            <div>${escapeHtml(p.risk_reasons.join("; "))}</div>
            <div class="muted" style="margin-top:4px"><strong>Action:</strong> ${escapeHtml(p.recommended_action)}</div>
          </td>
        </tr>`;
    })
    .join("");

  document.getElementById("champion-badge").textContent = `Champion: ${metrics.champion_model}`;
  document.getElementById("ml-benchmark-tbody").innerHTML = metrics.benchmarks
    .map(
      (b) => `
      <tr>
        <td><strong>${escapeHtml(b.model_name)}</strong></td>
        <td><strong>${b.roc_auc.toFixed(4)}</strong></td>
        <td>${b.pr_auc.toFixed(4)}</td>
        <td>${b.precision.toFixed(4)}</td>
        <td>${b.recall.toFixed(4)}</td>
        <td>${b.f1_score.toFixed(4)}</td>
      </tr>`
    )
    .join("");

  const maxImp = Math.max(...metrics.top_features.map((f) => f.importance), 0.01);
  document.getElementById("feature-importance-bars").innerHTML = metrics.top_features
    .map(
      (f) => `
      <div class="imp-row">
        <span>${escapeHtml(f.feature)}</span>
        <div class="imp-track"><div class="imp-fill" style="width:${((f.importance / maxImp) * 100).toFixed(1)}%"></div></div>
        <span class="muted">${f.importance.toFixed(4)}</span>
      </div>`
    )
    .join("");
}

/* ---------------- Tab 4: Compliance & Governance ---------------- */
async function loadCompliance() {
  const [conf, evalRep, logs] = await Promise.all([
    fetchJSON("/api/mining/conformance"),
    fetchJSON("/api/copilot/eval-report"),
    fetchJSON("/api/copilot/audit-logs?limit=15"),
  ]);

  document.getElementById("compliance-kpis").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Process Fitness Score</div><div class="kpi-value">${conf.fitness_score_pct}%</div><div class="kpi-sub">${conf.conformant_cases} / ${conf.total_checked_cases} conformant</div></div>
    <div class="kpi-card"><div class="kpi-label">High-Severity Exposure</div><div class="kpi-value" style="color:#f87171">${fmtEur(conf.high_severity_exposure_eur)}</div><div class="kpi-sub">Unsigned Manager Approvals</div></div>
    <div class="kpi-card"><div class="kpi-label">AI Eval Pass Rate</div><div class="kpi-value" style="color:#10b981">${evalRep.overall_pass_rate_pct}%</div><div class="kpi-sub">${evalRep.passed_cases} / ${evalRep.total_cases} EN+SQ+RedTeam</div></div>
    <div class="kpi-card"><div class="kpi-label">Security Block Rate</div><div class="kpi-value" style="color:#38bdf8">${evalRep.security_block_rate_pct}%</div><div class="kpi-sub">AST sqlglot Guardrails</div></div>
  `;

  const highViolations = conf.violations.filter((v) => v.severity === "high").slice(0, 20);
  document.getElementById("violations-tbody").innerHTML = highViolations
    .map(
      (v) => `
      <tr>
        <td><strong>${v.case_id}</strong></td>
        <td>${escapeHtml(v.rule_id)}</td>
        <td><span class="badge badge-danger">HIGH</span></td>
        <td>${escapeHtml(v.loan_type)}</td>
        <td><strong>${fmtEur(v.loan_amount_eur)}</strong></td>
        <td>${escapeHtml(v.branch)}</td>
        <td class="muted">${escapeHtml(v.description)}</td>
      </tr>`
    )
    .join("");

  document.getElementById("eval-pass-badge").textContent = `${evalRep.passed_cases}/${evalRep.total_cases} Passed`;
  document.getElementById("eval-scorecard").innerHTML = `
    <div class="score-tile"><span class="muted">English Accuracy (10 cases)</span><strong>${evalRep.en_accuracy_pct}%</strong></div>
    <div class="score-tile"><span class="muted">Albanian Accuracy (10 cases)</span><strong>${evalRep.sq_accuracy_pct}%</strong></div>
    <div class="score-tile"><span class="muted">Security Red-Team Block Rate</span><strong>${evalRep.security_block_rate_pct}%</strong></div>
    <div class="score-tile"><span class="muted">DB Grounding Rate (Avg ${evalRep.avg_latency_ms}ms)</span><strong>${evalRep.grounding_rate_pct}%</strong></div>
  `;

  document.getElementById("audit-logs-tbody").innerHTML = logs
    .map(
      (row) => `
      <tr>
        <td><code>${escapeHtml(row.request_id)}</code></td>
        <td><span class="badge badge-info">${escapeHtml(row.detected_language.toUpperCase())}</span></td>
        <td>${escapeHtml(row.intent)}</td>
        <td>${row.blocked_security_attempt ? '<span class="badge badge-danger">BLOCKED</span>' : '<span class="badge badge-success">GROUNDED</span>'}</td>
        <td class="muted">${row.total_latency_ms}ms</td>
      </tr>`
    )
    .join("");
}

/* ---------------- Tab 5: Bilingual AI Copilot ---------------- */
async function sendCopilotQuestion(question) {
  const box = document.getElementById("chat-messages");
  const userDiv = document.createElement("div");
  userDiv.className = "msg msg-user";
  userDiv.textContent = question;
  box.appendChild(userDiv);
  box.scrollTop = box.scrollHeight;

  const loadingDiv = document.createElement("div");
  loadingDiv.className = "msg msg-assistant";
  loadingDiv.textContent = "Analyzing database & running AST-guarded tools...";
  box.appendChild(loadingDiv);
  box.scrollTop = box.scrollHeight;

  try {
    const resp = await fetchJSON("/api/copilot/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });

    loadingDiv.className = `msg msg-assistant ${resp.blocked_security_attempt ? "msg-blocked" : ""}`;
    const sqlBlock =
      resp.sql_queries_executed && resp.sql_queries_executed.length
        ? `<details class="sql-details">
             <summary>View Validated Read-Only SQL &amp; Tool Traces (${resp.tool_traces.length})</summary>
             <pre>${escapeHtml(resp.sql_queries_executed.join("\n\n"))}</pre>
           </details>`
        : `<details class="sql-details">
             <summary>View Tool Traces (${resp.tool_traces.length})</summary>
             <pre>${escapeHtml(JSON.stringify(resp.tool_traces, null, 2))}</pre>
           </details>`;

    loadingDiv.innerHTML = `
      <div class="msg-meta">
        <span>${resp.detected_language.toUpperCase()}</span>
        <span>· ${escapeHtml(resp.intent)}</span>
        <span>· ${resp.total_latency_ms}ms</span>
        <span>· ${resp.blocked_security_attempt ? "🛡️ BLOCKED BY GUARDRAIL" : "✓ GROUNDED"}</span>
      </div>
      <div>${renderMarkdownBold(resp.answer)}</div>
      ${sqlBlock}
    `;
    loadCompliance();
  } catch (err) {
    loadingDiv.textContent = `Error: ${err.message}`;
  }
  box.scrollTop = box.scrollHeight;
}

/* ---------------- Navigation & Events ---------------- */
async function refreshAll() {
  await Promise.all([loadHealth(), loadOverview(), loadMining(), loadML(), loadCompliance()]);
}

document.addEventListener("DOMContentLoaded", () => {
  // Tab switching
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      document.getElementById(`tab-${tab}`).classList.add("active");
      document.getElementById("page-title").textContent = TAB_META[tab].title;
      document.getElementById("page-subtitle").textContent = TAB_META[tab].subtitle;
      if (tab === "mining") renderMermaidDfg();
    });
  });

  // Risk filter chips
  document.querySelectorAll("#risk-filter-group .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#risk-filter-group .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      loadML(chip.dataset.risk);
    });
  });

  // Prompt chips
  document.querySelectorAll(".prompt-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      sendCopilotQuestion(chip.dataset.q);
    });
  });

  // Copilot form
  document.getElementById("copilot-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = document.getElementById("copilot-input");
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    sendCopilotQuestion(q);
  });

  // Refresh button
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
      statusEl.textContent = "Please choose a .csv or .xes file first.";
      return;
    }
    const file = fileInput.files[0];
    statusEl.textContent = `Uploading & ingesting ${file.name}...`;
    try {
      const content = await file.text();
      const res = await fetchJSON("/api/upload/event-log", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename: file.name, content, process_name: processName }),
      });
      statusEl.textContent = `Success! Ingested ${res.cases_ingested} cases (${res.events_ingested} events). Refreshing...`;
      await refreshAll();
      setTimeout(() => toggleModal(false), 900);
    } catch (err) {
      statusEl.textContent = `Upload failed: ${err.message}`;
    }
  });

  refreshAll();
});
