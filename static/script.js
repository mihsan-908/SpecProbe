/**
 * SpecProbe Frontend Application & Dashboard Logic
 * Contains Tailwind configuration, SSE streaming audit client,
 * scorecards, filterable table, expandable payload views, and pytest exporter.
 */

// Tailwind Configuration
if (typeof tailwind !== 'undefined') {
  tailwind.config = {
    darkMode: 'class',
    theme: {
      extend: {
        colors: {
          brand: {
            50: '#f0fdfa',
            500: '#14b8a6',
            600: '#0d9488',
            900: '#134e4a',
          }
        }
      }
    }
  };
}

// Application State
let currentScorecard = null;
let currentFilter = 'all';
let isAuditing = false;

// DOM Elements
const demoBtn = document.getElementById('demoBtn');
const tabUrlBtn = document.getElementById('tabUrlBtn');
const tabPasteBtn = document.getElementById('tabPasteBtn');
const urlInputContainer = document.getElementById('urlInputContainer');
const pasteInputContainer = document.getElementById('pasteInputContainer');
const specUrlInput = document.getElementById('specUrlInput');
const targetBaseInput = document.getElementById('targetBaseInput');
const specContentInput = document.getElementById('specContentInput');
const targetBasePasteInput = document.getElementById('targetBasePasteInput');
const safeModeToggle = document.getElementById('safeModeToggle');
const runAuditBtn = document.getElementById('runAuditBtn');
const runSpinner = document.getElementById('runSpinner');
const runBtnText = document.getElementById('runBtnText');

const progressSection = document.getElementById('progressSection');
const progressBar = document.getElementById('progressBar');
const progressPctText = document.getElementById('progressPctText');
const consoleLog = document.getElementById('consoleLog');
const logStatusText = document.getElementById('logStatusText');

const scorecardSection = document.getElementById('scorecardSection');
const scoreVal = document.getElementById('scoreVal');
const scoreBadge = document.getElementById('scoreBadge');
const totalTestsVal = document.getElementById('totalTestsVal');
const passedCountVal = document.getElementById('passedCountVal');
const failedCountVal = document.getElementById('failedCountVal');
const critical500Val = document.getElementById('critical500Val');

const criticalBanner = document.getElementById('criticalBanner');
const criticalList = document.getElementById('criticalList');

const resultsTableBody = document.getElementById('resultsTableBody');
const downloadPytestBtn = document.getElementById('downloadPytestBtn');

const cntAll = document.getElementById('cntAll');
const cnt500 = document.getElementById('cnt500');
const cntFailed = document.getElementById('cntFailed');
const cntPassed = document.getElementById('cntPassed');
const cntDry = document.getElementById('cntDry');

// Setup Tab Switching
if (tabUrlBtn && tabPasteBtn) {
  tabUrlBtn.addEventListener('click', () => {
    tabUrlBtn.classList.replace('text-slate-400', 'text-white');
    tabUrlBtn.classList.add('bg-slate-800');
    tabPasteBtn.classList.replace('text-white', 'text-slate-400');
    tabPasteBtn.classList.remove('bg-slate-800');
    urlInputContainer.classList.remove('hidden');
    pasteInputContainer.classList.add('hidden');
  });

  tabPasteBtn.addEventListener('click', () => {
    tabPasteBtn.classList.replace('text-slate-400', 'text-white');
    tabPasteBtn.classList.add('bg-slate-800');
    tabUrlBtn.classList.replace('text-white', 'text-slate-400');
    tabUrlBtn.classList.remove('bg-slate-800');
    pasteInputContainer.classList.remove('hidden');
    urlInputContainer.classList.add('hidden');
  });
}

// Setup 1-Click Demo API Button
if (demoBtn) {
  demoBtn.addEventListener('click', () => {
    if (tabUrlBtn) tabUrlBtn.click();
    specUrlInput.value = `${window.location.origin}/demo-api/openapi.json`;
    targetBaseInput.value = window.location.origin;
    startAudit();
  });
}

if (runAuditBtn) {
  runAuditBtn.addEventListener('click', () => {
    startAudit();
  });
}

// Append event to console log
function appendLog(msg, isError = false) {
  if (!consoleLog) return;
  const line = document.createElement('div');
  const now = new Date().toLocaleTimeString();
  line.className = isError ? 'text-red-400 font-semibold' : 'text-slate-300';
  line.innerHTML = `<span class="text-slate-500">[${now}]</span> ${escapeHtml(msg)}`;
  consoleLog.appendChild(line);
  consoleLog.scrollTop = consoleLog.scrollHeight;
}

function updateStepper(stage) {
  const steps = ['parsing', 'generating', 'probing', 'complete'];
  const stageIdx = steps.indexOf(stage);

  steps.forEach((s, idx) => {
    const el = document.getElementById(`step-${s}`);
    if (!el) return;
    if (idx <= stageIdx) {
      el.classList.add('border-teal-500', 'bg-teal-950/30', 'text-teal-400');
      el.classList.remove('border-slate-800', 'bg-slate-950', 'text-slate-400');
    } else {
      el.classList.remove('border-teal-500', 'bg-teal-950/30', 'text-teal-400');
      el.classList.add('border-slate-800', 'bg-slate-950', 'text-slate-400');
    }
  });
}

function setAuditingState(running) {
  isAuditing = running;
  if (running) {
    if (runAuditBtn) runAuditBtn.disabled = true;
    if (demoBtn) demoBtn.disabled = true;
    if (runSpinner) runSpinner.classList.remove('hidden');
    if (runBtnText) runBtnText.textContent = 'Auditing Target...';
    if (progressSection) progressSection.classList.remove('hidden');
    if (progressBar) progressBar.style.width = '5%';
    if (progressPctText) progressPctText.textContent = '5%';
    if (logStatusText) logStatusText.textContent = 'Connecting...';
    if (consoleLog) consoleLog.innerHTML = '';
  } else {
    if (runAuditBtn) runAuditBtn.disabled = false;
    if (demoBtn) demoBtn.disabled = false;
    if (runSpinner) runSpinner.classList.add('hidden');
    if (runBtnText) runBtnText.textContent = '🚀 Run Reliability Audit';
    if (logStatusText) logStatusText.textContent = 'Finished';
  }
}

// Start Audit Function via ReadableStream SSE
async function startAudit() {
  if (isAuditing) return;
  setAuditingState(true);

  const isPasteMode = pasteInputContainer && !pasteInputContainer.classList.contains('hidden');
  const safeMode = safeModeToggle ? safeModeToggle.checked : true;

  let requestBody = { safe_mode: safeMode };

  if (isPasteMode) {
    const content = specContentInput ? specContentInput.value.trim() : '';
    if (!content) {
      appendLog('Error: Please paste an OpenAPI specification in JSON or YAML format.', true);
      setAuditingState(false);
      return;
    }
    requestBody.spec_content = content;
    requestBody.target_base_url = (targetBasePasteInput && targetBasePasteInput.value.trim()) || 'http://127.0.0.1:8000';
  } else {
    const url = specUrlInput ? specUrlInput.value.trim() : '';
    if (!url) {
      appendLog('Error: Please provide a valid OpenAPI specification URL.', true);
      setAuditingState(false);
      return;
    }
    requestBody.spec_url = url;
    requestBody.target_base_url = (targetBaseInput && targetBaseInput.value.trim()) || 'http://127.0.0.1:8000';
  }

  appendLog(`Initiating audit stream against target: ${requestBody.target_base_url}`);

  try {
    const response = await fetch('/api/audit/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(requestBody),
    });

    if (!response.ok) {
      throw new Error(`Server returned HTTP ${response.status}: ${response.statusText}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n\n');
      buffer = lines.pop(); // keep remainder

      for (const block of lines) {
        const line = block.trim();
        if (line.startsWith('data:')) {
          const jsonStr = line.replace(/^data:\s*/, '');
          try {
            const event = JSON.parse(jsonStr);
            handleSSEEvent(event);
          } catch (e) {
            console.error('Failed to parse SSE JSON block:', jsonStr, e);
          }
        }
      }
    }
  } catch (err) {
    appendLog(`Connection / Audit error: ${err.message}`, true);
    if (logStatusText) logStatusText.textContent = 'Error';
  } finally {
    setAuditingState(false);
  }
}

// Handle Incoming SSE Events
function handleSSEEvent(event) {
  if (event.progress_pct !== undefined && progressBar && progressPctText) {
    progressBar.style.width = `${event.progress_pct}%`;
    progressPctText.textContent = `${event.progress_pct}%`;
  }

  if (event.stage) {
    updateStepper(event.stage);
    if (logStatusText) logStatusText.textContent = event.stage.toUpperCase();
  }

  if (event.message) {
    appendLog(event.message, event.stage === 'error');
  }

  if (event.stage === 'complete' && event.data) {
    currentScorecard = event.data;
    renderScorecard(event.data);
  }
}

// Render Complete Scorecard & Table
function renderScorecard(scorecard) {
  if (scorecardSection) scorecardSection.classList.remove('hidden');

  const score = scorecard.overall_score;
  if (scoreVal) scoreVal.textContent = score;

  if (scoreVal && scoreBadge) {
    if (score >= 80) {
      scoreVal.className = 'text-4xl font-extrabold text-emerald-400 font-mono';
      scoreBadge.className = 'mt-1 text-[11px] px-2.5 py-0.5 rounded-full font-semibold bg-emerald-950 text-emerald-400 border border-emerald-800';
      scoreBadge.textContent = 'High Reliability';
    } else if (score >= 50) {
      scoreVal.className = 'text-4xl font-extrabold text-amber-400 font-mono';
      scoreBadge.className = 'mt-1 text-[11px] px-2.5 py-0.5 rounded-full font-semibold bg-amber-950 text-amber-400 border border-amber-800';
      scoreBadge.textContent = 'Moderate Flaws';
    } else {
      scoreVal.className = 'text-4xl font-extrabold text-red-400 font-mono';
      scoreBadge.className = 'mt-1 text-[11px] px-2.5 py-0.5 rounded-full font-semibold bg-red-950 text-red-400 border border-red-800';
      scoreBadge.textContent = 'Critical Instability';
    }
  }

  if (totalTestsVal) totalTestsVal.textContent = scorecard.total_tests;
  if (passedCountVal) passedCountVal.textContent = scorecard.passed_count;
  if (failedCountVal) failedCountVal.textContent = scorecard.failed_count;

  const criticalCount = scorecard.results.filter(r => r.is_critical_500).length;
  if (critical500Val) critical500Val.textContent = criticalCount;

  if (cntAll) cntAll.textContent = scorecard.results.length;
  if (cnt500) cnt500.textContent = criticalCount;
  if (cntFailed) cntFailed.textContent = scorecard.failed_count;
  if (cntPassed) cntPassed.textContent = scorecard.passed_count;
  if (cntDry) cntDry.textContent = scorecard.dry_run_count || 0;

  if (criticalBanner && criticalList) {
    if (scorecard.critical_findings && scorecard.critical_findings.length > 0) {
      criticalBanner.classList.remove('hidden');
      criticalList.innerHTML = scorecard.critical_findings
        .map(item => `<li class="flex items-start space-x-2"><span>&bull;</span><span>${escapeHtml(item)}</span></li>`)
        .join('');
    } else {
      criticalBanner.classList.add('hidden');
    }
  }

  renderTableRows();
}

// Filter button clicks
document.querySelectorAll('.filter-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.filter-btn').forEach(b => {
      b.classList.replace('bg-teal-500', 'bg-slate-800');
      b.classList.replace('text-slate-950', 'text-slate-300');
    });
    btn.classList.replace('bg-slate-800', 'bg-teal-500');
    btn.classList.replace('text-slate-300', 'text-slate-950');

    currentFilter = btn.dataset.filter;
    renderTableRows();
  });
});

// Render Table Rows based on currentFilter
function renderTableRows() {
  if (!resultsTableBody || !currentScorecard || !currentScorecard.results) return;

  resultsTableBody.innerHTML = '';

  let filtered = currentScorecard.results;
  if (currentFilter === '500') {
    filtered = filtered.filter(r => r.is_critical_500);
  } else if (currentFilter === 'failed') {
    filtered = filtered.filter(r => !r.passed && !r.is_dry_run);
  } else if (currentFilter === 'passed') {
    filtered = filtered.filter(r => r.passed && !r.is_dry_run);
  } else if (currentFilter === 'dry_run') {
    filtered = filtered.filter(r => r.is_dry_run);
  }

  if (filtered.length === 0) {
    resultsTableBody.innerHTML = `
      <tr>
        <td colspan="7" class="py-8 text-center text-slate-500 italic">
          No test results match the selected filter.
        </td>
      </tr>
    `;
    return;
  }

  filtered.forEach((res, idx) => {
    const tr = document.createElement('tr');
    tr.className = 'hover:bg-slate-800/40 cursor-pointer transition select-none';
    tr.dataset.idx = idx;

    let statusBadge = '';
    if (res.is_critical_500) {
      statusBadge = '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-red-950 text-red-400 border border-red-800">CRASH 500</span>';
    } else if (res.is_dry_run) {
      statusBadge = '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-950 text-purple-400 border border-purple-800">DRY-RUN</span>';
    } else if (res.passed) {
      statusBadge = '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-950 text-emerald-400 border border-emerald-800">PASSED</span>';
    } else {
      statusBadge = '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-950 text-amber-400 border border-amber-800">FAILED</span>';
    }

    const methodColors = {
      GET: 'bg-blue-950 text-blue-400 border-blue-800',
      POST: 'bg-emerald-950 text-emerald-400 border-emerald-800',
      PUT: 'bg-amber-950 text-amber-400 border-amber-800',
      DELETE: 'bg-red-950 text-red-400 border-red-800',
      PATCH: 'bg-purple-950 text-purple-400 border-purple-800',
    };
    const mColor = methodColors[res.method.toUpperCase()] || 'bg-slate-800 text-slate-300 border-slate-700';
    const methodBadge = `<span class="px-2 py-0.5 rounded font-mono font-bold text-[10px] border ${mColor}">${res.method.toUpperCase()}</span>`;
    const catBadge = `<span class="px-2 py-0.5 rounded text-[10px] bg-slate-800 text-slate-300 font-mono">${escapeHtml(res.category)}</span>`;

    let httpPill = '<span class="text-slate-500 font-mono">--</span>';
    if (res.is_dry_run) {
      httpPill = '<span class="text-purple-400 font-mono text-[10px] font-bold">DRY-RUN</span>';
    } else if (res.actual_status_code !== null) {
      const code = res.actual_status_code;
      const pillColor = code >= 500 ? 'text-red-400 font-bold' : (code >= 400 ? 'text-teal-400' : 'text-amber-400');
      httpPill = `<span class="font-mono ${pillColor}">${code}</span>`;
    }

    tr.innerHTML = `
      <td class="py-3 px-4">${statusBadge}</td>
      <td class="py-3 px-4">
        <div class="flex items-center space-x-2">
          ${methodBadge}
          <span class="font-mono text-slate-200">${escapeHtml(res.endpoint_path)}</span>
        </div>
      </td>
      <td class="py-3 px-4">${catBadge}</td>
      <td class="py-3 px-4 max-w-xs truncate text-slate-300" title="${escapeHtml(res.description)}">
        ${escapeHtml(res.description)}
      </td>
      <td class="py-3 px-4 text-center">${httpPill}</td>
      <td class="py-3 px-4 text-right font-mono text-slate-400">${res.latency_ms.toFixed(1)}ms</td>
      <td class="py-3 px-4 text-center text-slate-500">
        <span class="toggle-icon text-xs">▼</span>
      </td>
    `;

    const detailTr = document.createElement('tr');
    detailTr.className = 'hidden bg-slate-950/80 border-b border-slate-800/80 font-sans';
    detailTr.innerHTML = `
      <td colspan="7" class="p-4">
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div class="bg-slate-900 border border-slate-800 rounded-xl p-3">
            <div class="flex items-center justify-between text-[11px] font-mono text-teal-400 pb-2 border-b border-slate-800 mb-2">
              <span>SENT EDGE-CASE PAYLOAD</span>
              <span>${escapeHtml(res.test_id)}</span>
            </div>
            <div class="space-y-2 text-xs font-mono">
              <div>
                <span class="text-slate-500">Target URL:</span>
                <span class="text-slate-300 break-all">${escapeHtml(res.request_payload?.url || res.endpoint_path)}</span>
              </div>
              <div>
                <span class="text-slate-500">Headers:</span>
                <pre class="bg-slate-950 p-2 rounded text-[11px] text-slate-300 overflow-x-auto">${escapeHtml(JSON.stringify(res.request_payload?.headers || {}, null, 2))}</pre>
              </div>
              <div>
                <span class="text-slate-500">Query Parameters:</span>
                <pre class="bg-slate-950 p-2 rounded text-[11px] text-slate-300 overflow-x-auto">${escapeHtml(JSON.stringify(res.request_payload?.query_params || {}, null, 2))}</pre>
              </div>
              <div>
                <span class="text-slate-500">JSON Body:</span>
                <pre class="bg-slate-950 p-2 rounded text-[11px] text-slate-300 overflow-x-auto custom-scrollbar max-h-40">${escapeHtml(JSON.stringify(res.request_payload?.json_body, null, 2))}</pre>
              </div>
            </div>
          </div>

          <div class="bg-slate-900 border border-slate-800 rounded-xl p-3">
            <div class="flex items-center justify-between text-[11px] font-mono text-indigo-400 pb-2 border-b border-slate-800 mb-2">
              <span>ACTUAL SERVER RESPONSE</span>
              <span>Latency: ${res.latency_ms.toFixed(1)}ms</span>
            </div>
            <div class="space-y-2 text-xs font-mono">
              <div>
                <span class="text-slate-500">Status Code:</span>
                <span class="font-bold ${res.actual_status_code >= 500 ? 'text-red-400' : (res.is_dry_run ? 'text-purple-400' : 'text-teal-400')}">
                  ${res.is_dry_run ? '0 (Dry-Run Skipped)' : (res.actual_status_code !== null ? res.actual_status_code : 'N/A')}
                </span>
              </div>
              ${res.is_dry_run ? `
                <div class="p-2 rounded bg-purple-950/40 border border-purple-800/80 text-purple-300 text-[11px]">
                  <strong>Safe Mode Dry-Run:</strong> Destructive HTTP method intercepted. Skipped live execution to prevent remote data corruption.
                </div>
              ` : res.is_critical_500 ? `
                <div class="p-2 rounded bg-red-950/40 border border-red-800/80 text-red-300 text-[11px]">
                  <strong>CRITICAL 500 SERVER CRASH:</strong> ${escapeHtml(res.failure_reason || 'Server threw unhandled exception')}
                </div>
              ` : res.failure_reason ? `
                <div class="p-2 rounded bg-amber-950/40 border border-amber-800/80 text-amber-300 text-[11px]">
                  <strong>Validation Gap:</strong> ${escapeHtml(res.failure_reason)}
                </div>
              ` : `
                <div class="p-2 rounded bg-emerald-950/40 border border-emerald-800/80 text-emerald-300 text-[11px]">
                  <strong>Passed:</strong> Server rejected or handled invalid payload safely.
                </div>
              `}
              <div>
                <span class="text-slate-500">Response Snippet:</span>
                <pre class="bg-slate-950 p-2 rounded text-[11px] text-slate-300 overflow-x-auto custom-scrollbar max-h-48 whitespace-pre-wrap">${escapeHtml(res.response_snippet)}</pre>
              </div>
            </div>
          </div>
        </div>
      </td>
    `;

    tr.addEventListener('click', () => {
      const isHidden = detailTr.classList.contains('hidden');
      detailTr.classList.toggle('hidden');
      tr.querySelector('.toggle-icon').textContent = isHidden ? '▲' : '▼';
    });

    resultsTableBody.appendChild(tr);
    resultsTableBody.appendChild(detailTr);
  });
}

// Download Pytest Suite Action
if (downloadPytestBtn) {
  downloadPytestBtn.addEventListener('click', async () => {
    if (!currentScorecard || !currentScorecard.results || currentScorecard.results.length === 0) {
      alert('Please run a reliability audit first before downloading the pytest suite.');
      return;
    }

    const testsToExport = currentScorecard.results.map(r => ({
      test_id: r.test_id,
      endpoint_path: r.endpoint_path,
      method: r.method,
      category: r.category,
      description: r.description,
      headers: r.request_payload?.headers || {},
      query_params: r.request_payload?.query_params || {},
      json_body: r.request_payload?.json_body,
      expected_status_codes: [400, 422],
    }));

    try {
      const targetBase = (targetBaseInput && targetBaseInput.value.trim()) || 'http://127.0.0.1:8000';
      const resp = await fetch('/api/export/pytest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          tests: testsToExport,
          target_base_url: targetBase,
        }),
      });

      if (!resp.ok) {
        throw new Error(`Failed to generate pytest suite: ${resp.statusText}`);
      }

      const blob = await resp.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'test_specprobe.py';
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      a.remove();
    } catch (err) {
      alert(`Export error: ${err.message}`);
    }
  });
}

// Utility to escape HTML
function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
