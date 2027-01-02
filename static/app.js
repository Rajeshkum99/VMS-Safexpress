(() => {
  const state = {
    sxFile: null,
    amFile: null,
    amLiveFetched: false,
    result: null,
    filter: "ALL",
    reviewFilter: "ALL",
    reviewSearch: "",
    vmMatchFilter: "ALL",
    vmMatchSearch: "",
    search: "",
    sortKey: "serial_number",
    sortAsc: true,
    audit: null,
  };

  const el = (id) => document.getElementById(id);

  // Set default reporting date to today
  const dateInput = el("reporting-date");
  const todayStr = new Date().toISOString().slice(0, 10);
  if (dateInput) dateInput.value = todayStr;
  if (el("save-report-date")) el("save-report-date").value = todayStr;

  const fmtAmount = (val) => {
    if (val === null || val === undefined) return "—";
    return Number(val).toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  };

  const escapeHtml = (str) =>
    String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const vendorLinkHtml = (name) => {
    if (!name || name === "—") return "—";
    return `<a href="#" class="vendor-link" data-vendor="${escapeHtml(name)}" title="Click to view vendor ledger">${escapeHtml(name)}</a>`;
  };

  const showError = (msg) => {
    const banner = el("global-error");
    if (!msg) {
      banner.classList.add("hidden");
      banner.textContent = "";
      return;
    }
    banner.textContent = msg;
    banner.classList.remove("hidden");
  };
  const hideError = () => showError("");

  let _pmAutoFetched = false;
  let _cfAutoFetched = false;

  const _THEMES = [
    { cls: "", label: "Theme: 3D Indigo" },
    { cls: "theme-dark", label: "Theme: Midnight Dark" },
    { cls: "theme-emerald", label: "Theme: Emerald" },
    { cls: "theme-sunset", label: "Theme: Royal Sunset" },
  ];
  const applyTheme = (idx) => {
    const t = _THEMES[idx % _THEMES.length];
    _THEMES.forEach((x) => x.cls && document.body.classList.remove(x.cls));
    if (t.cls) document.body.classList.add(t.cls);
    if (el("btn-theme-toggle")) el("btn-theme-toggle").textContent = t.label;
    try {
      localStorage.setItem("vms_theme_idx", String(idx % _THEMES.length));
    } catch (_) {}
  };
  try {
    const savedTheme = Number(localStorage.getItem("vms_theme_idx") || 0);
    applyTheme(Number.isFinite(savedTheme) ? savedTheme : 0);
  } catch (_) {}
  if (el("btn-theme-toggle")) {
    el("btn-theme-toggle").addEventListener("click", () => {
      let cur = 0;
      try {
        cur = Number(localStorage.getItem("vms_theme_idx") || 0);
      } catch (_) {}
      applyTheme((cur + 1) % _THEMES.length);
    });
  }

  const applyDisplayPrefs = (fontVal, sizeVal) => {
    const f = fontVal || "Segoe UI";
    const s = sizeVal || "1";
    document.body.style.fontFamily = `"${f}", system-ui, -apple-system, BlinkMacSystemFont, sans-serif`;
    document.documentElement.style.zoom = s;
    if (el("sel-display-font")) el("sel-display-font").value = f;
    if (el("sel-display-size")) el("sel-display-size").value = s;
    try {
      localStorage.setItem("vms_display_font", f);
      localStorage.setItem("vms_display_size", s);
    } catch (_) {}
  };
  try {
    applyDisplayPrefs(
      localStorage.getItem("vms_display_font") || "Segoe UI",
      localStorage.getItem("vms_display_size") || "1"
    );
  } catch (_) {}
  if (el("sel-display-font")) {
    el("sel-display-font").addEventListener("change", () => {
      applyDisplayPrefs(el("sel-display-font").value, el("sel-display-size")?.value || "1");
    });
  }
  if (el("sel-display-size")) {
    el("sel-display-size").addEventListener("change", () => {
      applyDisplayPrefs(el("sel-display-font")?.value || "Segoe UI", el("sel-display-size").value);
    });
  }

  const setCfShellTab = (sub) => {
    const target = sub === "payment-master" ? "payment-master" : "cashflow";
    document.querySelectorAll(".cf-shell-tab").forEach((b) => {
      const isAct = b.dataset.cfShell === target;
      b.classList.toggle("active", isAct);
      b.classList.toggle("btn-primary", isAct);
      b.classList.toggle("btn-secondary", !isAct);
    });
    el("cf-shell-cashflow")?.classList.toggle("hidden", target !== "cashflow");
    el("cf-shell-payment-master")?.classList.toggle("hidden", target !== "payment-master");
    if (target === "payment-master" && !_pmAutoFetched && !(_pmData && (_pmData.vouchers || []).length)) {
      _pmAutoFetched = true;
      setTimeout(() => {
        if (el("pm-fetch-btn") && !el("pm-fetch-btn").disabled && !(_pmData && (_pmData.vouchers || []).length)) el("pm-fetch-btn").click();
      }, 50);
    }
  };
  document.querySelectorAll(".cf-shell-tab").forEach((btn) => {
    btn.addEventListener("click", () => setCfShellTab(btn.dataset.cfShell));
  });

  const setVdShellTab = (sub) => {
    const allowed = ["dashboard", "review", "master", "comparison", "creditors", "vendor-statements"];
    const target = allowed.includes(sub) ? sub : "dashboard";
    document.querySelectorAll(".vd-shell-tab").forEach((b) => {
      const isAct = b.dataset.vdShell === target;
      b.classList.toggle("active", isAct);
      b.classList.toggle("btn-primary", isAct);
      b.classList.toggle("btn-secondary", !isAct);
    });
    allowed.forEach((k) => {
      el(`vd-shell-${k}`)?.classList.toggle("hidden", k !== target);
    });
  };
  document.querySelectorAll(".vd-shell-tab").forEach((btn) => {
    btn.addEventListener("click", () => setVdShellTab(btn.dataset.vdShell));
  });

  const switchView = (viewName) => {
    let targetSub = null;
    let targetVdSub = null;
    if (viewName === "payment-master") {
      viewName = "cashflow";
      targetSub = "payment-master";
    } else if (viewName === "review" || viewName === "master" || viewName === "comparison" || viewName === "creditors" || viewName === "vendor-statements") {
      targetVdSub = viewName;
      viewName = "dashboard";
    }
    try {
      sessionStorage.setItem("vms_active_view", viewName);
    } catch (_) {}
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === viewName);
    });
    document.querySelectorAll(".view-panel").forEach((panel) => {
      panel.classList.toggle("hidden", panel.id !== `view-${viewName}`);
    });
    if (viewName === "dashboard") {
      setVdShellTab(targetVdSub || "dashboard");
    }
    if (targetSub) {
      setCfShellTab(targetSub);
    }
    if (viewName === "cashflow" && !_cfAutoFetched && !targetSub && !(_cfData && (_cfData.vouchers || []).length)) {
      _cfAutoFetched = true;
      setTimeout(() => {
        if (el("cf-fetch-btn") && !el("cf-fetch-btn").disabled && !(_cfData && (_cfData.vouchers || []).length)) {
          el("cf-fetch-btn").click();
        }
      }, 50);
    }
  };

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  el("btn-go-upload").addEventListener("click", () => switchView("upload"));

  const updateReconcileButton = () => {
    el("btn-reconcile").disabled = !(state.sxFile && (state.amFile || state.amLiveFetched));
  };

  const populateSelect = (selectEl, columns, selectedValue, allowEmpty) => {
    selectEl.innerHTML = "";
    if (allowEmpty) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "— None / Not available —";
      selectEl.appendChild(opt);
    }
    columns.forEach((col) => {
      const opt = document.createElement("option");
      opt.value = col;
      opt.textContent = col;
      if (col === selectedValue) opt.selected = true;
      selectEl.appendChild(opt);
    });
  };

  const inspectUploadedFile = async (sourceKey, file, sheetName = null) => {
    const prefix = sourceKey === "SafeXpress" ? "sx" : "am";
    const fd = new FormData();
    fd.append("file", file);
    fd.append("source_name", sourceKey);
    if (sheetName) fd.append("sheet_name", sheetName);

    const res = await fetch("/api/inspect", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Failed to inspect ${sourceKey} file.`);

    el(`${prefix}-dropzone`).classList.add("loaded");
    el(`${prefix}-file-label`).textContent = `${file.name} (${data.row_count} rows)`;

    const sheetRow = el(`${prefix}-sheet-row`);
    const sheetSelect = el(`${prefix}-sheet`);
    if (data.available_sheets && data.available_sheets.length > 1) {
      sheetRow.classList.remove("hidden");
      populateSelect(sheetSelect, data.available_sheets, data.sheet_name, false);
    } else {
      sheetRow.classList.add("hidden");
    }

    populateSelect(el(`${prefix}-col-num`), data.columns, data.mapping.vendor_number, true);
    populateSelect(el(`${prefix}-col-name`), data.columns, data.mapping.vendor_name, false);
    populateSelect(el(`${prefix}-col-amt`), data.columns, data.mapping.total_amount, false);
    el(`${prefix}-mapping-panel`).classList.remove("hidden");

    if (sourceKey === "SafeXpress") {
      try {
        const convRes = await fetch("/api/safexpress/convert", { method: "POST", body: fd });
        if (convRes.ok) {
          const convData = await convRes.json();
          const bar = el("sx-convert-bar");
          if (bar) bar.classList.remove("hidden");
          const st = el("sx-convert-status");
          const sec = convData.safexpress_sections || {};
          if (st) {
            st.textContent = `Auto-converted ${convData.record_count} vendor(s) — Non-Zero: ${sec.non_zero_count ?? 0}, Zero: ${sec.zero_count ?? 0}`;
          }
        }
      } catch (_) {}
    }

    if (sourceKey === "Assetmax") {
      try {
        const convRes = await fetch("/api/assetmax/convert", { method: "POST", body: fd });
        if (convRes.ok) {
          const convData = await convRes.json();
          const bar = el("am-convert-bar");
          if (bar) bar.classList.remove("hidden");
          const st = el("am-convert-status");
          const sec = convData.assetmax_sections || {};
          if (st) {
            st.textContent = `Auto-converted ${convData.record_count} ledger(s) — Non-Zero: ${sec.non_zero_count ?? 0}, Zero: ${sec.zero_count ?? 0}`;
          }
          if (sec.non_zero) renderAssetmaxSections(sec);
        }
      } catch (_) {
        // Non-fatal if user still needs to adjust column mapping manually
      }
    }
  };

  const setupFileInput = (sourceKey, prefix) => {
    const input = el(`${prefix}-file`);
    const dropzone = el(`${prefix}-dropzone`);
    const sheetSelect = el(`${prefix}-sheet`);

    const handleFile = async (file) => {
      if (!file) return;
      showError("");
      if (sourceKey === "SafeXpress") state.sxFile = file;
      else {
        state.amFile = file;
        state.amLiveFetched = false;
      }
      try {
        await inspectUploadedFile(sourceKey, file);
      } catch (err) {
        showError(err.message);
      }
      updateReconcileButton();
    };

    input.addEventListener("change", (e) => handleFile(e.target.files[0]));
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
      if (e.dataTransfer.files.length > 0) handleFile(e.dataTransfer.files[0]);
    });
    sheetSelect.addEventListener("change", async () => {
      const file = sourceKey === "SafeXpress" ? state.sxFile : state.amFile;
      if (!file) return;
      try {
        await inspectUploadedFile(sourceKey, file, sheetSelect.value);
      } catch (err) {
        showError(err.message);
      }
    });
  };

  setupFileInput("SafeXpress", "sx");
  setupFileInput("Assetmax", "am");

  const setProgress = (pct, label, show = true) => {
    const wrap = el("reconcile-progress-wrap");
    if (!wrap) return;
    wrap.classList.toggle("hidden", !show);
    el("reconcile-progress-bar").style.width = `${pct}%`;
    el("reconcile-progress-pct").textContent = `${pct}%`;
    el("reconcile-progress-label").textContent = label;
  };

  const renderDashboard = (raw) => {
    const data = el("creditors-sx-only")?.checked ? buildSafexpressScopedResult(raw) : raw;
    const s = data.summary;
    el("dashboard-empty").classList.add("hidden");
    const matchPct = s.total_rows ? Math.round((s.ai_matched_vendors / s.total_rows) * 100) : 0;
    el("header-status-pill").textContent = `Reconciled (${matchPct}% AI Matched)`;
    el("header-status-pill").className = "status-pill status-ready";

    const badge = el("nav-pending-badge");
    if (s.pending_verification_count > 0) {
      badge.textContent = s.pending_verification_count;
      badge.classList.remove("hidden");
    } else {
      badge.classList.add("hidden");
    }

    el("kpi-grid").innerHTML = `
      <div class="kpi-card kpi-jump" data-jump-view="comparison" data-jump-filter="SFX_UPLOADED" style="cursor:pointer;" title="Click to open SafeXpress Vendors list">
        <div class="kpi-label">Total SafeXpress Vendors</div>
        <div class="kpi-value">${s.total_safexpress_vendors}</div>
        <div class="kpi-sub">Oracle source records · <span class="vendor-link">Open List →</span></div>
      </div>
      <div class="kpi-card kpi-jump" data-jump-view="creditors" data-jump-filter="" style="cursor:pointer;" title="Click to open Assetmax Creditors breakdown">
        <div class="kpi-label">Total Assetmax Vendors</div>
        <div class="kpi-value">${s.total_assetmax_vendors}</div>
        <div class="kpi-sub">Tally source records · <span class="vendor-link">Open List →</span></div>
      </div>
      <div class="kpi-card kpi-green kpi-jump" data-jump-view="review" data-jump-filter="AUTO" style="cursor:pointer;" title="Click to open AI Matched Vendors list">
        <div class="kpi-label">AI Matched Vendors</div>
        <div class="kpi-value">${s.ai_matched_vendors}</div>
        <div class="kpi-sub">95–100% confidence · <span class="vendor-link">Open List →</span></div>
      </div>
      <div class="kpi-card kpi-amber kpi-jump" data-jump-view="review" data-jump-filter="PENDING" style="cursor:pointer;" title="Click to open Pending Verification list">
        <div class="kpi-label">Pending Verification</div>
        <div class="kpi-value">${s.pending_verification_count}</div>
        <div class="kpi-sub">80–94% awaiting approval · <span class="vendor-link">Open List →</span></div>
      </div>
      <div class="kpi-card kpi-red kpi-jump" data-jump-view="review" data-jump-filter="UNMATCHED" style="cursor:pointer;" title="Click to open Unmatched Vendors list">
        <div class="kpi-label">Unmatched Vendors</div>
        <div class="kpi-value">${s.unmatched_vendors_count}</div>
        <div class="kpi-sub">Below 80% / unmatched · <span class="vendor-link">Open List →</span></div>
      </div>
      <div class="kpi-card kpi-dark kpi-jump" data-jump-view="comparison" data-jump-filter="SFX_UPLOADED" style="cursor:pointer;" title="Click to open SafeXpress Outstanding list">
        <div class="kpi-label">SafeXpress Outstanding</div>
        <div class="kpi-value">₹${fmtAmount(s.safexpress_total_amount)}</div>
        <div class="kpi-sub">Extracted Balance Amount · <span class="vendor-link">Open List →</span></div>
      </div>
      <div class="kpi-card kpi-dark kpi-jump" data-jump-view="creditors" data-jump-filter="" style="cursor:pointer;" title="Click to open Assetmax Outstanding list">
        <div class="kpi-label">Assetmax Outstanding</div>
        <div class="kpi-value">₹${fmtAmount(s.assetmax_total_amount)}</div>
        <div class="kpi-sub">Extracted Closing Balance · <span class="vendor-link">Open List →</span></div>
      </div>
      <div class="kpi-card ${Math.abs(s.net_difference) > 0.01 ? "kpi-amber" : "kpi-green"} kpi-jump" data-jump-view="comparison" data-jump-filter="Disputed" style="cursor:pointer;" title="Click to open Disputed / Difference list">
        <div class="kpi-label">Net Difference</div>
        <div class="kpi-value">₹${fmtAmount(s.net_difference)}</div>
        <div class="kpi-sub">SafeXpress − Assetmax · <span class="vendor-link">Open List →</span></div>
      </div>
    `;

    const totalCompare = Math.max(1, s.total_rows);
    const by = s.by_status || {};
    const matchedCnt = (by["Matched"] || {}).count || 0;
    const mismatchCnt = (by["Amount Mismatch"] || {}).count || 0;
    const missSxCnt = (by["Missing in SafeXpress"] || {}).count || 0;
    const missAmCnt = (by["Missing in Assetmax"] || {}).count || 0;

    el("chart-matching").innerHTML = [
      ["Matched", matchedCnt, "#16a34a"],
      ["Amount Mismatch", mismatchCnt, "#d97706"],
      ["Missing in SafeXpress", missSxCnt, "#dc2626"],
      ["Missing in Assetmax", missAmCnt, "#2563eb"],
    ]
      .map(([lbl, cnt, color]) => {
        const pct = Math.round((cnt / totalCompare) * 100);
        return `
          <div class="bar-row">
            <span>${lbl}</span>
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${color};"></div></div>
            <span class="right">${cnt} (${pct}%)</span>
          </div>
        `;
      })
      .join("");

    const maxAmt = Math.max(1, Math.abs(s.safexpress_total_amount), Math.abs(s.assetmax_total_amount));
    el("chart-financial").innerHTML = [
      ["SafeXpress Total", s.safexpress_total_amount, "#1e3a8a"],
      ["Assetmax Total", s.assetmax_total_amount, "#eab308"],
    ]
      .map(([lbl, amt, color]) => {
        const pct = Math.min(100, Math.round((Math.abs(amt) / maxAmt) * 100));
        return `
          <div class="bar-row">
            <span>${lbl}</span>
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${color};"></div></div>
            <span class="right">₹${fmtAmount(amt)}</span>
          </div>
        `;
      })
      .join("");

    const alerts = s.exception_alerts || [];
    el("exception-alerts").innerHTML = alerts.length
      ? alerts
          .map(
            (a) =>
              `<div class="alert-item alert-${escapeHtml(a.severity)}"><strong>${escapeHtml(a.title)}</strong><br/>${escapeHtml(a.detail)}</div>`
          )
          .join("")
      : `<div class="alert-item alert-info">All validation checks passed with no exceptions.</div>`;

    renderValidationBoxes(data);
  };

  const renderValidationBoxes = (data) => {
    const meta = data.source_meta || {};
    const uploadedAt = data.uploaded_at ? new Date(data.uploaded_at).toLocaleString() : new Date().toLocaleString();

    [
      ["sx-validation", meta.safexpress],
      ["am-validation", meta.assetmax],
    ].forEach(([boxId, info]) => {
      const box = el(boxId);
      if (!info || !info.validation) return;
      const v = info.validation;
      box.classList.remove("hidden");
      box.innerHTML = `
        <strong>File:</strong> ${escapeHtml(info.filename)} (${escapeHtml(v.file_type)}) &nbsp;|&nbsp;
        <strong>Uploaded:</strong> ${escapeHtml(uploadedAt)}<br/>
        <strong>Records:</strong> ${v.record_count} &nbsp;|&nbsp;
        <strong>Blanks:</strong> ${v.blank_records} &nbsp;|&nbsp;
        <strong>Duplicates:</strong> ${v.duplicate_vendors} &nbsp;|&nbsp;
        <strong>Missing Bal:</strong> ${v.missing_balances} &nbsp;|&nbsp;
        <strong>Invalid Num:</strong> ${v.invalid_numerical_values} &nbsp;|&nbsp;
        <strong>Status:</strong> ${escapeHtml(v.status)}
      `;
    });
  };

  const renderReviewTable = () => {
    if (!state.result) return;
    const rq = state.reviewSearch.trim().toLowerCase();
    const rows = state.result.rows.filter((r) => {
      if (state.reviewFilter !== "ALL" && r.review_state !== state.reviewFilter) return false;
      if (!rq) return true;
      return [
        r.vendor_number,
        r.safexpress_vendor_name,
        r.assetmax_vendor_name,
        r.suggested_assetmax_name,
        r.match_method,
        ...(r.review_reasons || []),
      ]
        .join(" ")
        .toLowerCase()
        .includes(rq);
    });

    const tbody = el("review-tbody");
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="10" class="center">No records in this review category.</td></tr>`;
      return;
    }

    tbody.innerHTML = rows
      .map((r, idx) => {
        const amName = r.assetmax_vendor_name || r.suggested_assetmax_name || "—";
        const amAmt = r.assetmax_vendor_name ? r.assetmax_amount : r.suggested_assetmax_amount;
        const confCls = r.confidence >= 95 ? "conf-high" : r.confidence >= 80 ? "conf-mid" : "conf-low";
        const canDecide =
          r.safexpress_vendor_name &&
          (r.suggested_assetmax_name || (r.assetmax_vendor_name && r.review_state !== "Auto-Matched"));
        const targetAmName = r.suggested_assetmax_name || r.assetmax_vendor_name;

        const manualUpdateBtn = `<button class="btn btn-secondary btn-review-manual-update" data-key="${escapeHtml(r.record_key)}" type="button" style="padding:4px 8px;font-size:11px;white-space:nowrap;">Edit / Remarks</button>`;
        const actionHtml = canDecide
          ? `<div style="display:flex;gap:4px;justify-content:center;flex-wrap:wrap;"><button class="btn btn-success btn-approve" data-sx="${escapeHtml(r.safexpress_vendor_name)}" data-am="${escapeHtml(targetAmName)}" data-conf="${r.confidence}" type="button">Approve</button><button class="btn btn-danger btn-reject" data-sx="${escapeHtml(r.safexpress_vendor_name)}" data-am="${escapeHtml(targetAmName)}" data-conf="${r.confidence}" type="button">Reject</button>${manualUpdateBtn}</div>`
          : manualUpdateBtn;

        const manualBadge = r.manually_updated
          ? `<span class="manual-badge">Manually Updated</span>`
          : "";

        const tagsHtml = (r.accounting_tags || [])
          .map((t) => `<span class="review-tag" style="margin-top:3px;">${escapeHtml(t)}</span>`)
          .join(" ");
        const ledgerBadge = r.ledger_type
          ? `<span class="badge badge-missing-am" style="margin-left:4px;">${escapeHtml(r.ledger_type)}</span>`
          : "";
        const normLine = r.normalized_identity
          ? `<div class="notes-text" style="margin-top:3px;">Vendor: <strong>${escapeHtml(r.normalized_identity)}</strong>${ledgerBadge} ${tagsHtml}</div>`
          : "";
        const noteText = r.remarks1 || (r.review_reasons || []).join("; ") || "—";
        const remText = r.remarks || r.match_status || "—";

        return `
          <tr>
            <td class="center">${idx + 1}</td>
            <td>${escapeHtml(r.vendor_number || "—")}</td>
            <td>${vendorLinkHtml(r.safexpress_vendor_name || "—", r.record_key)}${manualBadge}</td>
            <td class="right">${fmtAmount(r.safexpress_amount)}</td>
            <td>${vendorLinkHtml(amName, r.record_key)}</td>
            <td class="right">${fmtAmount(amAmt)}</td>
            <td class="center"><span class="conf-badge ${confCls}">${r.confidence}%</span></td>
            <td><span class="notes-text"><strong>${escapeHtml(r.match_method)}</strong>: ${escapeHtml(noteText)}</span>${normLine}</td>
            <td class="center"><span class="badge badge-missing-am">${escapeHtml(remText)}</span></td>
            <td class="center">${actionHtml}</td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll(".btn-approve").forEach((btn) => {
      btn.addEventListener("click", () =>
        sendReviewDecision("APPROVED", btn.dataset.sx, btn.dataset.am, Number(btn.dataset.conf))
      );
    });
    tbody.querySelectorAll(".btn-reject").forEach((btn) => {
      btn.addEventListener("click", () =>
        sendReviewDecision("REJECTED", btn.dataset.sx, btn.dataset.am, Number(btn.dataset.conf))
      );
    });
    tbody.querySelectorAll(".btn-review-manual-update").forEach((btn) => {
      btn.addEventListener("click", () => {
        const row = state.result.rows.find((x) => x.record_key === btn.dataset.key);
        if (row) openManualUpdateModal(row);
      });
    });
  };

  const sendReviewDecision = async (action, sxName, amName, confidence) => {
    try {
      const res = await fetch("/api/review/decision", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          safexpress_vendor_name: sxName,
          assetmax_vendor_name: amName,
          confidence,
          note: `User ${action.toLowerCase()} in AI Match Review window`,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to record decision.");
      if (data.rows) displayResults(data);
    } catch (err) {
      showError(err.message);
    }
  };

  const renderAudit = (audit = state.audit) => {
    if (!audit) return;
    state.audit = audit;
    const approved = audit.approved_mappings || [];
    el("approved-mappings-tbody").innerHTML = approved.length
      ? approved
          .map(
            (m, idx) => `
          <tr>
            <td class="center">${idx + 1}</td>
            <td>${escapeHtml(m.sx_name)}</td>
            <td>${escapeHtml(m.am_name)}</td>
            <td>${escapeHtml(new Date(m.updated_at).toLocaleString())}</td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="4" class="center">No approved mappings saved yet.</td></tr>`;

    const vGroups = audit.vendor_groups || [];
    if (el("vendor-groups-tbody")) {
      el("vendor-groups-tbody").innerHTML = vGroups.length
        ? vGroups
            .map(
              (g, idx) => `
          <tr>
            <td class="center">${idx + 1}</td>
            <td>${escapeHtml(g.sx_name)}</td>
            <td><strong>${escapeHtml(g.group_name)}</strong></td>
            <td style="font-size:12px;">${escapeHtml((g.am_names || []).join(" + "))}</td>
            <td class="center"><button type="button" class="btn btn-secondary btn-sm vg-del-btn" data-gkey="${escapeHtml(g.key)}" style="padding:3px 9px;font-size:11.5px;">Remove</button></td>
          </tr>`
            )
            .join("")
        : `<tr><td colspan="5" class="center">No vendor groups saved yet.</td></tr>`;
    }

    const logs = audit.audit_log || [];
    el("recent-activity").innerHTML = logs.length
      ? logs
          .slice(0, 5)
          .map(
            (e) =>
              `<div class="alert-item">${escapeHtml(e.action)}: <strong>${escapeHtml(e.safexpress_vendor_name)}</strong> ↔ <strong>${escapeHtml(e.assetmax_vendor_name)}</strong> (${e.confidence}%)</div>`
          )
          .join("")
      : `<div class="muted-empty">No manual approvals or rejections recorded yet.</div>`;

    const masterList = audit.safexpress_vendor_master || [];
    const masterQ = (el("sx-master-search")?.value || "").trim().toLowerCase();
    const filteredMaster = masterQ
      ? masterList.filter((m) =>
          [m.vendor_number, m.vendor_name, m.contact_person, m.contact_no, m.email_id, m.gstin]
            .join(" ")
            .toLowerCase()
            .includes(masterQ)
        )
      : masterList;
    const masterHint = el("master-count-hint");
    if (masterHint) {
      masterHint.textContent = masterQ
        ? `${filteredMaster.length} of ${masterList.length} vendor(s) matched`
        : `${masterList.length} vendor(s) stored from SafeXpress`;
    }
    const masterTbody = el("sx-master-tbody");
    if (masterTbody) {
      masterTbody.innerHTML = filteredMaster.length
        ? filteredMaster
            .map(
              (m, idx) => `
            <tr data-vname="${escapeHtml(m.vendor_name || "")}" data-vnum="${escapeHtml(m.vendor_number || "")}">
              <td class="center">${idx + 1}</td>
              <td>${escapeHtml(m.vendor_number)}</td>
              <td>${escapeHtml(m.vendor_name)}</td>
              <td class="vm-col-person">${escapeHtml(m.contact_person || "—")}</td>
              <td class="vm-col-contact">${escapeHtml(m.contact_no || "—")}</td>
              <td class="vm-col-email">${escapeHtml(m.email_id || "—")}</td>
              <td class="vm-col-gstin">${escapeHtml(m.gstin || "—")}</td>
              <td>${escapeHtml(new Date(m.updated_at).toLocaleString())}</td>
              <td class="center vm-col-action">
                <button type="button" class="btn btn-secondary btn-sm vm-edit-contact-btn" style="padding:4px 10px;font-size:11.5px;">Edit</button>
              </td>
            </tr>`
            )
            .join("")
        : `<tr><td colspan="9" class="center">No SafeXpress vendors stored yet.</td></tr>`;
    }
    renderMasterNameMatching(masterList);
  };

  let _vgSelectedLedgers = [];
  const renderVgChips = () => {
    const box = el("vg-chips");
    if (!box) return;
    box.innerHTML = _vgSelectedLedgers
      .map(
        (n, idx) => `<span class="badge badge-matched" style="display:inline-flex;align-items:center;gap:6px;">${escapeHtml(n)} <button type="button" data-idx="${idx}" class="vg-chip-rm" style="border:none;background:none;cursor:pointer;font-weight:700;color:#065f46;">×</button></span>`
      )
      .join("");
  };
  if (el("vg-add-am-btn")) {
    el("vg-add-am-btn").addEventListener("click", () => {
      const val = (el("vg-am-input")?.value || "").trim();
      if (!val) return;
      if (!_vgSelectedLedgers.includes(val)) _vgSelectedLedgers.push(val);
      if (el("vg-am-input")) el("vg-am-input").value = "";
      renderVgChips();
    });
  }
  if (el("vg-chips")) {
    el("vg-chips").addEventListener("click", (ev) => {
      const rm = ev.target.closest(".vg-chip-rm");
      if (rm) {
        _vgSelectedLedgers.splice(Number(rm.dataset.idx), 1);
        renderVgChips();
      }
    });
  }
  if (el("vg-save-btn")) {
    el("vg-save-btn").addEventListener("click", async () => {
      const sxName = (el("vg-sx-input")?.value || "").trim();
      const groupName = (el("vg-group-name")?.value || "").trim() || sxName;
      const pendingAm = (el("vg-am-input")?.value || "").trim();
      if (pendingAm && !_vgSelectedLedgers.includes(pendingAm)) _vgSelectedLedgers.push(pendingAm);
      if (!sxName || !_vgSelectedLedgers.length) {
        showError("Enter SafeXpress Vendor Name and at least one Tally Ledger Name.");
        return;
      }
      const btn = el("vg-save-btn");
      btn.disabled = true;
      btn.textContent = "Grouping...";
      hideError();
      try {
        const res = await fetch("/api/vendor-groups/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sx_name: sxName, group_name: groupName, am_names: _vgSelectedLedgers }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to save vendor group.");
        _vgSelectedLedgers = [];
        if (el("vg-am-input")) el("vg-am-input").value = "";
        renderVgChips();
        if (data.rows) displayResults(data);
        else if (data.audit) renderAudit(data.audit);
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Save Group & Match";
      }
    });
  }
  if (el("vendor-groups-tbody")) {
    el("vendor-groups-tbody").addEventListener("click", async (ev) => {
      const btn = ev.target.closest(".vg-del-btn");
      if (!btn || !btn.dataset.gkey) return;
      try {
        const res = await fetch(`/api/vendor-groups/${encodeURIComponent(btn.dataset.gkey)}`, { method: "DELETE" });
        const data = await res.json();
        if (res.ok && data.audit) renderAudit(data.audit);
      } catch (_) {}
    });
  }

  if (el("sx-master-search")) {
    el("sx-master-search").addEventListener("input", () => {
      if (state.audit) renderAudit(state.audit);
    });
  }
  if (el("sx-master-search-btn")) {
    el("sx-master-search-btn").addEventListener("click", () => {
      if (state.audit) renderAudit(state.audit);
    });
  }

  if (el("btn-add-vm-vendor")) {
    el("btn-add-vm-vendor").addEventListener("click", () => {
      if (el("vm-add-vendor-panel")) {
        el("vm-add-vendor-panel").classList.toggle("hidden");
        if (!el("vm-add-vendor-panel").classList.contains("hidden") && el("vm-new-vname")) {
          el("vm-new-vname").focus();
        }
      }
    });
  }
  if (el("vm-new-cancel")) {
    el("vm-new-cancel").addEventListener("click", () => {
      if (el("vm-add-vendor-panel")) el("vm-add-vendor-panel").classList.add("hidden");
    });
  }

  // Email / Outlook Contact Extractor Tool
  if (el("btn-toggle-email-extract")) {
    el("btn-toggle-email-extract").addEventListener("click", () => {
      el("vm-email-extract-panel")?.classList.toggle("hidden");
    });
  }
  if (el("vm-em-close")) {
    el("vm-em-close").addEventListener("click", () => {
      el("vm-email-extract-panel")?.classList.add("hidden");
    });
  }
  const renderExtractedContacts = (list) => {
    const wrap = el("vm-em-results-wrap");
    const tbody = el("vm-em-tbody");
    if (!wrap || !tbody) return;
    if (!list || !list.length) {
      wrap.classList.add("hidden");
      tbody.innerHTML = "";
      return;
    }
    tbody.innerHTML = list.map((c, idx) => `
      <tr data-idx="${idx}">
        <td class="center"><input type="checkbox" class="vm-em-chk" ${c.matched_master ? "checked" : "checked"} /></td>
        <td><input type="text" class="vm-em-vname" value="${escapeHtml(c.vendor_name || "")}" style="width:165px;padding:3px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:11.5px;${c.matched_master ? "background:#ecfdf5;border-color:#86efac;font-weight:600;" : ""}" /></td>
        <td><input type="text" class="vm-em-person" value="${escapeHtml(c.contact_person || "")}" style="width:130px;padding:3px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:11.5px;" /></td>
        <td><input type="text" class="vm-em-phone" value="${escapeHtml(c.contact_no || "")}" style="width:105px;padding:3px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:11.5px;" /></td>
        <td><input type="text" class="vm-em-email" value="${escapeHtml(c.email_id || "")}" style="width:175px;padding:3px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:11.5px;" /></td>
        <td><input type="text" class="vm-em-gstin" value="${escapeHtml(c.gstin || "")}" style="width:125px;padding:3px 6px;border:1px solid #cbd5e1;border-radius:4px;font-size:11.5px;text-transform:uppercase;" /></td>
        <td style="font-size:10.5px;color:#475569;max-width:160px;">${escapeHtml(c.source || "")}</td>
      </tr>
    `).join("");
    wrap.classList.remove("hidden");
  };
  if (el("vm-em-select-all")) {
    el("vm-em-select-all").addEventListener("change", (ev) => {
      document.querySelectorAll(".vm-em-chk").forEach((chk) => { chk.checked = ev.target.checked; });
    });
  }
  if (el("vm-em-scan-btn")) {
    el("vm-em-scan-btn").addEventListener("click", async () => {
      const btn = el("vm-em-scan-btn");
      const st = el("vm-em-status");
      btn.disabled = true;
      btn.textContent = "Scanning Outlook...";
      if (st) { st.textContent = "Scanning local Microsoft Outlook mailbox (read-only)..."; st.style.color = "#1e3a8a"; }
      try {
        const res = await fetch("/api/vendor-master/scan-outlook", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            folder_name: el("vm-em-folder")?.value || "Inbox",
            max_messages: Number(el("vm-em-max")?.value || 200),
            search_filter: (el("vm-em-filter")?.value || "").trim(),
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Outlook scan failed.");
        renderExtractedContacts(data.contacts || []);
        if (st) {
          st.textContent = `Scanned ${data.scanned || 0} email(s) from "${data.folder || "Inbox"}" — found ${data.found || 0} unique contact(s). Green = matched to SafeXpress Vendor Master.`;
          st.style.color = "#065f46";
        }
      } catch (err) {
        if (st) { st.textContent = err.message; st.style.color = "#dc2626"; }
      } finally {
        btn.disabled = false;
        btn.textContent = "Scan Local Outlook";
      }
    });
  }
  if (el("vm-em-parse-btn")) {
    el("vm-em-parse-btn").addEventListener("click", async () => {
      const txt = (el("vm-em-text")?.value || "").trim();
      const st = el("vm-em-status");
      if (!txt) {
        if (st) { st.textContent = "Paste email or signature text first."; st.style.color = "#dc2626"; }
        return;
      }
      try {
        const res = await fetch("/api/vendor-master/extract-email-text", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: txt, source: "Pasted Email" }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Extraction failed.");
        renderExtractedContacts(data.contacts || []);
        if (st) {
          st.textContent = `Extracted ${data.found || 0} contact(s) from pasted text.`;
          st.style.color = "#065f46";
        }
      } catch (err) {
        if (st) { st.textContent = err.message; st.style.color = "#dc2626"; }
      }
    });
  }
  if (el("vm-em-file")) {
    el("vm-em-file").addEventListener("change", async (ev) => {
      const f = ev.target.files && ev.target.files[0];
      const st = el("vm-em-status");
      if (!f) return;
      const fd = new FormData();
      fd.append("file", f);
      try {
        const res = await fetch("/api/vendor-master/extract-email-file", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "File extraction failed.");
        renderExtractedContacts(data.contacts || []);
        if (st) {
          st.textContent = `Extracted ${data.found || 0} contact(s) from ${f.name}.`;
          st.style.color = "#065f46";
        }
      } catch (err) {
        if (st) { st.textContent = err.message; st.style.color = "#dc2626"; }
      } finally {
        ev.target.value = "";
      }
    });
  }
  if (el("vm-em-save-btn")) {
    el("vm-em-save-btn").addEventListener("click", async () => {
      const btn = el("vm-em-save-btn");
      const st = el("vm-em-status");
      const selected = [];
      document.querySelectorAll("#vm-em-tbody tr").forEach((tr) => {
        if (!tr.querySelector(".vm-em-chk")?.checked) return;
        const vname = (tr.querySelector(".vm-em-vname")?.value || "").trim();
        if (!vname) return;
        selected.push({
          vendor_name: vname,
          contact_person: (tr.querySelector(".vm-em-person")?.value || "").trim(),
          contact_no: (tr.querySelector(".vm-em-phone")?.value || "").trim(),
          email_id: (tr.querySelector(".vm-em-email")?.value || "").trim(),
          gstin: (tr.querySelector(".vm-em-gstin")?.value || "").trim().toUpperCase(),
        });
      });
      if (!selected.length) {
        if (st) { st.textContent = "Select at least one row with a Vendor Name."; st.style.color = "#dc2626"; }
        return;
      }
      btn.disabled = true;
      btn.textContent = "Saving...";
      try {
        const res = await fetch("/api/vendor-master/save-extracted-contacts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ contacts: selected }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to save contacts.");
        if (data.audit) renderAudit(data.audit);
        if (st) {
          st.textContent = `Saved ${data.saved_count || selected.length} contact(s) to SafeXpress Vendor Master!`;
          st.style.color = "#065f46";
        }
        el("vm-em-results-wrap")?.classList.add("hidden");
        if (typeof showAutoSaveToast === "function") showAutoSaveToast(`Saved ${data.saved_count || selected.length} contact(s) ✓`);
      } catch (err) {
        if (st) { st.textContent = err.message; st.style.color = "#dc2626"; }
      } finally {
        btn.disabled = false;
        btn.textContent = "Save Selected to Vendor Master";
      }
    });
  }
  if (el("vm-new-save")) {
    el("vm-new-save").addEventListener("click", async () => {
      const vName = (el("vm-new-vname")?.value || "").trim();
      const vNum = (el("vm-new-vnum")?.value || "").trim();
      const cPerson = (el("vm-new-person")?.value || "").trim();
      const cNo = (el("vm-new-contact")?.value || "").trim();
      const email = (el("vm-new-email")?.value || "").trim();
      const gstin = (el("vm-new-gstin")?.value || "").trim().toUpperCase();
      if (!vName) {
        showError("Please enter Vendor Name.");
        return;
      }
      const btn = el("vm-new-save");
      btn.disabled = true;
      btn.textContent = "Saving...";
      hideError();
      try {
        const res = await fetch("/api/vendor-master/contact", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            vendor_name: vName,
            vendor_number: vNum,
            contact_person: cPerson,
            contact_no: cNo,
            email_id: email,
            gstin,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to add vendor.");
        ["vm-new-vnum", "vm-new-vname", "vm-new-person", "vm-new-contact", "vm-new-email", "vm-new-gstin"].forEach((id) => {
          if (el(id)) el(id).value = "";
        });
        if (el("vm-add-vendor-panel")) el("vm-add-vendor-panel").classList.add("hidden");
        if (data.audit) {
          renderAudit(data.audit);
        } else if (data.vendor) {
          state.audit = state.audit || {};
          const list = state.audit.safexpress_vendor_master || [];
          const norm = (s) => (s || "").trim().replace(/\s+/g, " ").toLowerCase();
          const idx = list.findIndex((m) => norm(m.vendor_name) === norm(data.vendor.vendor_name));
          if (idx >= 0) list[idx] = data.vendor;
          else list.push(data.vendor);
          state.audit.safexpress_vendor_master = list;
          renderAudit(state.audit);
        }
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Save Vendor";
      }
    });
  }

  if (el("sx-master-tbody")) {
    el("sx-master-tbody").addEventListener("click", async (ev) => {
      const editBtn = ev.target.closest(".vm-edit-contact-btn");
      const saveBtn = ev.target.closest(".vm-save-contact-btn");
      const cancelBtn = ev.target.closest(".vm-cancel-contact-btn");
      const tr = ev.target.closest("tr");
      if (!tr) return;

      if (editBtn) {
        const curPerson = tr.querySelector(".vm-col-person")?.textContent.trim() || "";
        const curContact = tr.querySelector(".vm-col-contact")?.textContent.trim() || "";
        const curEmail = tr.querySelector(".vm-col-email")?.textContent.trim() || "";
        const curGstin = tr.querySelector(".vm-col-gstin")?.textContent.trim() || "";
        tr.querySelector(".vm-col-person").innerHTML = `<input type="text" class="vm-inp-person" value="${escapeHtml(curPerson === "—" ? "" : curPerson)}" placeholder="Contact Person" style="width:140px;padding:4px 6px;border:1px solid #94a3b8;border-radius:5px;font-size:12px;" />`;
        tr.querySelector(".vm-col-contact").innerHTML = `<input type="text" class="vm-inp-contact" value="${escapeHtml(curContact === "—" ? "" : curContact)}" placeholder="Contact No." style="width:120px;padding:4px 6px;border:1px solid #94a3b8;border-radius:5px;font-size:12px;" />`;
        tr.querySelector(".vm-col-email").innerHTML = `<input type="email" class="vm-inp-email" value="${escapeHtml(curEmail === "—" ? "" : curEmail)}" placeholder="Email ID" style="width:165px;padding:4px 6px;border:1px solid #94a3b8;border-radius:5px;font-size:12px;" />`;
        tr.querySelector(".vm-col-gstin").innerHTML = `<input type="text" class="vm-inp-gstin" value="${escapeHtml(curGstin === "—" ? "" : curGstin)}" placeholder="15-char GSTIN" style="width:140px;padding:4px 6px;border:1px solid #94a3b8;border-radius:5px;font-size:12px;text-transform:uppercase;" />`;
        tr.querySelector(".vm-col-action").innerHTML = `
          <button type="button" class="btn btn-primary btn-sm vm-save-contact-btn" style="padding:4px 9px;font-size:11.5px;">Save</button>
          <button type="button" class="btn btn-secondary btn-sm vm-cancel-contact-btn" style="padding:4px 8px;font-size:11.5px;margin-left:4px;">Cancel</button>
        `;
      } else if (cancelBtn) {
        renderAudit(state.audit);
      } else if (saveBtn) {
        const vendorName = tr.dataset.vname || "";
        const vendorNumber = tr.dataset.vnum || "";
        const contactPerson = tr.querySelector(".vm-inp-person")?.value.trim() || "";
        const contactNo = tr.querySelector(".vm-inp-contact")?.value.trim() || "";
        const emailId = tr.querySelector(".vm-inp-email")?.value.trim() || "";
        const gstin = tr.querySelector(".vm-inp-gstin")?.value.trim().toUpperCase() || "";
        saveBtn.disabled = true;
        saveBtn.textContent = "Saving...";
        try {
          const res = await fetch("/api/vendor-master/contact", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              vendor_name: vendorName,
              vendor_number: vendorNumber,
              contact_person: contactPerson,
              contact_no: contactNo,
              email_id: emailId,
              gstin,
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "Failed to save vendor contact details.");
          if (data.audit) {
            state.audit = data.audit;
            renderAudit(state.audit);
          } else if (data.vendor) {
            const v = data.vendor;
            state.audit = state.audit || {};
            const list = state.audit.safexpress_vendor_master || [];
            const norm = (s) => (s || "").trim().replace(/\s+/g, " ").toLowerCase();
            const idx = list.findIndex((m) => norm(m.vendor_name) === norm(v.vendor_name));
            if (idx >= 0) list[idx] = v;
            else list.push(v);
            state.audit.safexpress_vendor_master = list;
            tr.querySelector(".vm-col-person").textContent = v.contact_person || "—";
            tr.querySelector(".vm-col-contact").textContent = v.contact_no || "—";
            tr.querySelector(".vm-col-email").textContent = v.email_id || "—";
            tr.querySelector(".vm-col-gstin").textContent = v.gstin || "—";
            const tds = tr.querySelectorAll("td");
            if (tds[7]) tds[7].textContent = v.updated_at ? new Date(v.updated_at).toLocaleString() : "—";
            tr.querySelector(".vm-col-action").innerHTML = `<button type="button" class="btn btn-secondary btn-sm vm-edit-contact-btn" style="padding:4px 10px;font-size:11.5px;">Edit</button>`;
          } else {
            renderAudit(state.audit);
          }
        } catch (err) {
          showError(err.message);
          saveBtn.disabled = false;
          saveBtn.textContent = "Save";
        }
      }
    });
  }

  const renderMasterNameMatching = (masterList = []) => {
    const tbody = el("vm-match-tbody");
    if (!tbody) return;

    const sxDatalist = el("vm-sx-datalist");
    const amDatalist = el("vm-am-datalist");
    const rowsAll = state.result && state.result.rows ? state.result.rows : [];

    // Populate autocomplete datalists
    if (sxDatalist) {
      const sxSet = new Set();
      rowsAll.forEach((r) => { if (r.safexpress_vendor_name) sxSet.add(r.safexpress_vendor_name); });
      masterList.forEach((m) => { if (m.vendor_name) sxSet.add(m.vendor_name); });
      sxDatalist.innerHTML = Array.from(sxSet).sort().map((n) => `<option value="${escapeHtml(n)}"></option>`).join("");
    }
    if (amDatalist) {
      const amSet = new Set();
      rowsAll.forEach((r) => {
        if (r.assetmax_vendor_name) amSet.add(r.assetmax_vendor_name);
        if (r.suggested_assetmax_name) amSet.add(r.suggested_assetmax_name);
      });
      if (state.result && state.result.assetmax_sections) {
        const sec = state.result.assetmax_sections;
        [...(sec.nonzero || []), ...(sec.zero || [])].forEach((x) => {
          if (x.vendor_name) amSet.add(x.vendor_name);
        });
      }
      amDatalist.innerHTML = Array.from(amSet).sort().map((n) => `<option value="${escapeHtml(n)}"></option>`).join("");
    }

    const baseRows = rowsAll.filter((r) => r.safexpress_vendor_name);
    const vSel = el("vm-vendor-select");
    if (vSel) {
      const prevV = state.vmVendorFilter || "ALL";
      const seen = new Map();
      baseRows.forEach((r) => {
        if (r.safexpress_vendor_name && !seen.has(r.safexpress_vendor_name)) {
          seen.set(r.safexpress_vendor_name, r.vendor_number || "");
        }
      });
      const opts = Array.from(seen.entries()).sort((a, b) => a[0].localeCompare(b[0]));
      vSel.innerHTML = `<option value="ALL">Select Vendor: All (${opts.length})</option>` +
        opts.map(([vn, vno]) => `<option value="${escapeHtml(vn)}">${escapeHtml(vno ? `${vn} (${vno})` : vn)}</option>`).join("");
      vSel.value = seen.has(prevV) ? prevV : "ALL";
      state.vmVendorFilter = vSel.value;
    }

    if (!baseRows.length) {
      if (el("vm-match-summary")) el("vm-match-summary").textContent = "0 matched | 0 needs match";
      tbody.innerHTML = `<tr><td colspan="8" class="center">Upload files or load session to view vendor name matching.</td></tr>`;
      return;
    }

    const isMatchedRow = (r) => Boolean(r.assetmax_vendor_name) && (r.review_state === "Auto-Matched" || r.confidence >= 95);
    const matchedCount = baseRows.filter(isMatchedRow).length;
    const needsCount = baseRows.length - matchedCount;
    if (el("vm-match-summary")) {
      el("vm-match-summary").textContent = `${matchedCount} matched | ${needsCount} needs match`;
    }

    const q = state.vmMatchSearch.trim().toLowerCase();
    const vFilter = state.vmVendorFilter || "ALL";
    const filtered = baseRows.filter((r) => {
      if (vFilter !== "ALL" && r.safexpress_vendor_name !== vFilter) return false;
      const matched = isMatchedRow(r);
      if (state.vmMatchFilter === "MATCHED" && !matched) return false;
      if (state.vmMatchFilter === "NEEDS_MATCH" && matched) return false;
      if (!q) return true;
      return [r.vendor_number, r.safexpress_vendor_name, r.assetmax_vendor_name, r.suggested_assetmax_name, r.review_state]
        .join(" ")
        .toLowerCase()
        .includes(q);
    });

    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="center">No matching vendors found for this filter.</td></tr>`;
      return;
    }

    if (!state.vmSelectedVendors) state.vmSelectedVendors = new Set();
    const updateSelCount = () => {
      if (el("vm-selected-count")) {
        el("vm-selected-count").textContent = `${state.vmSelectedVendors.size} selected`;
      }
    };

    tbody.innerHTML = filtered
      .map((r, idx) => {
        const amName = r.assetmax_vendor_name || r.suggested_assetmax_name || "—";
        const matched = isMatchedRow(r);
        const confCls = r.confidence >= 95 ? "conf-high" : r.confidence >= 80 ? "conf-mid" : "conf-low";
        const statusCls = matched ? "badge-matched" : r.suggested_assetmax_name ? "badge-mismatch" : "badge-missing-am";
        const btnLabel = matched ? "Edit Match" : "Match Name";
        const isChecked = state.vmSelectedVendors.has(r.safexpress_vendor_name) ? "checked" : "";
        return `
          <tr>
            <td class="center"><input type="checkbox" class="vm-row-check" data-sx="${escapeHtml(r.safexpress_vendor_name)}" data-am="${escapeHtml(r.assetmax_vendor_name || r.suggested_assetmax_name || "")}" ${isChecked} /></td>
            <td class="center">${idx + 1}</td>
            <td>${escapeHtml(r.vendor_number || "—")}</td>
            <td>${vendorLinkHtml(r.safexpress_vendor_name, r.record_key)}</td>
            <td>${vendorLinkHtml(amName, r.record_key)}${!r.assetmax_vendor_name && r.suggested_assetmax_name ? ' <span class="hint">(Suggested)</span>' : ""}</td>
            <td class="center"><span class="conf-badge ${confCls}">${r.confidence}%</span></td>
            <td class="center"><span class="badge ${statusCls}">${escapeHtml(r.review_state || "Unmatched")}</span></td>
            <td class="center" style="white-space:nowrap;">
              <button class="btn btn-secondary btn-vm-pick" data-sx="${escapeHtml(r.safexpress_vendor_name)}" data-am="${escapeHtml(r.assetmax_vendor_name || r.suggested_assetmax_name || "")}" type="button" style="padding:4px 9px;font-size:11.5px;">${btnLabel}</button>
            </td>
          </tr>
        `;
      })
      .join("");
    updateSelCount();

    tbody.querySelectorAll(".vm-row-check").forEach((chk) => {
      chk.addEventListener("change", () => {
        const sx = chk.dataset.sx || "";
        if (chk.checked) {
          state.vmSelectedVendors.add(sx);
          if (state.vmSelectedVendors.size === 1) {
            if (el("vm-sx-input")) el("vm-sx-input").value = sx;
            if (el("vm-am-input") && chk.dataset.am) el("vm-am-input").value = chk.dataset.am;
          }
        } else {
          state.vmSelectedVendors.delete(sx);
        }
        updateSelCount();
      });
    });

    const selAll = el("vm-select-all");
    if (selAll) {
      selAll.checked = filtered.length > 0 && filtered.every((r) => state.vmSelectedVendors.has(r.safexpress_vendor_name));
      selAll.onchange = () => {
        tbody.querySelectorAll(".vm-row-check").forEach((chk) => {
          chk.checked = selAll.checked;
          const sx = chk.dataset.sx || "";
          if (selAll.checked) state.vmSelectedVendors.add(sx);
          else state.vmSelectedVendors.delete(sx);
        });
        updateSelCount();
      };
    }

    tbody.querySelectorAll(".btn-vm-pick").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (el("vm-sx-input")) el("vm-sx-input").value = btn.dataset.sx || "";
        if (el("vm-am-input")) {
          el("vm-am-input").value = btn.dataset.am || "";
          el("vm-am-input").focus();
        }
      });
    });
  };

  if (el("vm-save-match-btn")) {
    if (el("vm-vendor-select")) {
      el("vm-vendor-select").addEventListener("change", () => {
        state.vmVendorFilter = el("vm-vendor-select").value || "ALL";
        if (state.vmVendorFilter !== "ALL" && el("vm-sx-input")) {
          el("vm-sx-input").value = state.vmVendorFilter;
        }
        renderMasterNameMatching(state.result?.audit?.safexpress_vendor_master || []);
      });
    }
    el("vm-save-match-btn").addEventListener("click", async () => {
      const sxName = (el("vm-sx-input")?.value || "").trim();
      const amName = (el("vm-am-input")?.value || "").trim();
      const statusEl = el("vm-save-status");
      const btn = el("vm-save-match-btn");
      if (!sxName || !amName) {
        showError("Please enter or select both SafeXpress Vendor Name and Assetmax Vendor Name.");
        return;
      }
      showError("");
      btn.disabled = true;
      btn.textContent = "Saving...";
      if (statusEl) {
        statusEl.style.color = "#475569";
        statusEl.textContent = "Saving match...";
      }
      try {
        const res = await fetch("/api/review/decision", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action: "APPROVED",
            safexpress_vendor_name: sxName,
            assetmax_vendor_name: amName,
            confidence: 100,
            note: "Manual name match saved in Vendor Master Management",
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to save name match.");
        if (data.rows) displayResults(data);
        else if (data.audit) renderAudit(data.audit);
        if (el("vm-sx-input")) el("vm-sx-input").value = "";
        if (el("vm-am-input")) el("vm-am-input").value = "";
        if (statusEl) {
          statusEl.style.color = "#166534";
          statusEl.textContent = `Saved: ${sxName} ↔ ${amName}`;
        }
      } catch (err) {
        if (statusEl) statusEl.textContent = "";
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Save Name Match";
      }
    });
  }

  if (el("vm-match-search")) {
    el("vm-match-search").addEventListener("input", (e) => {
      state.vmMatchSearch = e.target.value;
      renderMasterNameMatching();
    });
  }

  if (el("vm-match-pills")) {
    el("vm-match-pills").querySelectorAll(".pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        el("vm-match-pills").querySelectorAll(".pill").forEach((p) => p.classList.remove("active"));
        pill.classList.add("active");
        state.vmMatchFilter = pill.dataset.vmfilter || "ALL";
        renderMasterNameMatching();
      });
    });
  }

  const statusClasses = (status) => {
    switch (status) {
      case "Matched":
        return { row: "row-matched", badge: "badge-matched" };
      case "Amount Mismatch":
        return { row: "row-mismatch", badge: "badge-mismatch" };
      case "Missing in SafeXpress":
        return { row: "row-missing-sx", badge: "badge-missing-sx" };
      case "Missing in Assetmax":
        return { row: "row-missing-am", badge: "badge-missing-am" };
      default:
        return { row: "", badge: "" };
    }
  };

  const remarkBadgeClass = (remarks, matchStatus) => {
    const r = String(remarks || "").trim().toLowerCase();
    if (r === "advance") return "badge-advance";
    if (r === "ledger") return "badge-ledger";
    if (r === "invoice not booked by sfx") return "badge-not-booked";
    if (r === "matched") return "badge-matched";
    if (r === "disputed") return "badge-mismatch";
    if (r === "not in books") return "badge-missing-am";
    if (r === "not in safexpress") return "badge-missing-sx";
    if (r && r !== "—") return "badge-custom";
    return statusClasses(matchStatus).badge;
  };

  const inferRemarkFromText = (text) => {
    const t = String(text || "").trim();
    if (!t) return "";
    if (/\badvance\b/i.test(t)) return "Advance";
    return "";
  };

  const bindFilterPillClick = (btn) => {
    if (!btn || btn.dataset.bound === "1") return;
    btn.dataset.bound = "1";
    btn.addEventListener("click", () => {
      state.filter = btn.dataset.filter;
      document.querySelectorAll("#filter-pills .pill").forEach((b) =>
        b.classList.toggle("active", b === btn)
      );
      renderComparisonTable();
    });
  };

  const syncFilterPills = (rows) => {
    const wrap = el("filter-pills");
    if (!wrap) return;
    const allRows = Array.isArray(rows) ? rows : [];
    const existingKeys = new Set(
      Array.from(wrap.querySelectorAll(".pill")).map((p) => String(p.dataset.filter || "").trim().toLowerCase())
    );
    const manualBtn = wrap.querySelector('.pill[data-filter="MANUAL"]');

    // Add dynamic pills for any custom remarks present in rows
    const customRemarks = [];
    allRows.forEach((r) => {
      const rm = String(r.remarks || "").trim();
      const rmLow = rm.toLowerCase();
      if (rm && !existingKeys.has(rmLow)) {
        existingKeys.add(rmLow);
        customRemarks.push(rm);
      }
    });
    customRemarks.forEach((rm) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "pill";
      btn.dataset.filter = rm;
      btn.dataset.baseLabel = rm;
      btn.textContent = rm;
      if (manualBtn) wrap.insertBefore(btn, manualBtn);
      else wrap.appendChild(btn);
      bindFilterPillClick(btn);
    });

    // Update live counts on every pill
    const counts = { all: allRows.length, sfx_uploaded: 0, manual: 0 };
    allRows.forEach((r) => {
      if (String(r.safexpress_vendor_name || "").trim()) counts.sfx_uploaded += 1;
      if (r.manually_updated) counts.manual += 1;
      const rk = String(r.remarks || "").trim().toLowerCase();
      if (rk) counts[rk] = (counts[rk] || 0) + 1;
    });
    wrap.querySelectorAll(".pill").forEach((p) => {
      if (!p.dataset.baseLabel) p.dataset.baseLabel = p.textContent.replace(/\s*\(\d+\)\s*$/, "").trim();
      const fk = String(p.dataset.filter || "").trim().toLowerCase();
      const c = counts[fk] ?? 0;
      p.textContent = `${p.dataset.baseLabel} (${c})`;
      p.classList.toggle("active", fk === String(state.filter || "ALL").trim().toLowerCase());
      bindFilterPillClick(p);
    });
  };

  const isVendorInSafexpressOracle = (name) => {
    if (!state.result || !state.result.rows) return true;
    const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
    const target = norm(name);
    if (!target) return false;
    return state.result.rows.some((r) => {
      if (!r.safexpress_vendor_name) return false;
      const sx = norm(r.safexpress_vendor_name);
      const am = norm(r.assetmax_vendor_name);
      const core = norm(r.core_identity);
      return sx === target || (am && am === target) || (core && core === target);
    });
  };

  const renderComparisonTable = () => {
    if (!state.result) return;
    syncFilterPills(state.result.rows || []);
    const q = state.search.trim().toLowerCase();
    const sxScope = Boolean(el("creditors-sx-only")?.checked);
    const activeFilterKey = String(state.filter || "ALL").trim().toLowerCase();

    const filtered = state.result.rows.filter((r) => {
      if ((sxScope && activeFilterKey === "all") || activeFilterKey === "sfx_uploaded") {
        if (!String(r.safexpress_vendor_name || "").trim()) return false;
      }
      if (activeFilterKey === "manual" && !r.manually_updated) return false;
      if (activeFilterKey !== "all" && activeFilterKey !== "manual" && activeFilterKey !== "sfx_uploaded") {
        if (String(r.remarks || "").trim().toLowerCase() !== activeFilterKey) {
          return false;
        }
      }
      if (!q) return true;
      return [
        r.vendor_number,
        r.safexpress_vendor_name,
        r.assetmax_vendor_name,
        r.remarks,
        r.remarks1,
        r.match_status,
      ]
        .join(" ")
        .toLowerCase()
        .includes(q);
    });

    filtered.sort((a, b) => {
      const k = state.sortKey;
      let va = a[k] ?? "";
      let vb = b[k] ?? "";
      if (typeof va === "number" && typeof vb === "number") {
        return state.sortAsc ? va - vb : vb - va;
      }
      const sa = String(va).toLowerCase();
      const sb = String(vb).toLowerCase();
      return sa < sb ? (state.sortAsc ? -1 : 1) : sa > sb ? (state.sortAsc ? 1 : -1) : 0;
    });

    const sumSfx = filtered.reduce((acc, r) => acc + (r.safexpress_amount ?? 0), 0);
    const sumAm = filtered.reduce((acc, r) => acc + (r.assetmax_amount ?? 0), 0);
    const sumDiff = sumSfx - sumAm;
    const uniqueSfxVendors = new Set(
      filtered
        .map((r) => String(r.safexpress_vendor_name || "").trim().toLowerCase())
        .filter(Boolean)
    ).size;
    if (el("tot-sfx-vendors")) el("tot-sfx-vendors").textContent = `${uniqueSfxVendors}`;
    if (el("tot-sfx")) el("tot-sfx").textContent = `₹${fmtAmount(sumSfx)}`;
    if (el("tot-amwpl")) el("tot-amwpl").textContent = `₹${fmtAmount(sumAm)}`;
    if (el("tot-diff")) el("tot-diff").textContent = `₹${fmtAmount(sumDiff)}`;

    el("visible-count").textContent = `Showing ${filtered.length} of ${state.result.rows.length} records`;
    const tbody = el("results-tbody");
    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="center">No matching records found.</td></tr>`;
      return;
    }

    tbody.innerHTML = filtered
      .map((r) => {
        const cls = statusClasses(r.match_status);
        const vName = r.safexpress_vendor_name || r.assetmax_vendor_name || "—";
        const remarks = r.remarks || r.match_status || "—";
        const remarks1 = r.remarks1 || (r.review_reasons || []).join("; ") || "—";
        const manualBadge = r.manually_updated
          ? `<span class="manual-badge">Manually Updated</span>`
          : "";
        const diffCls = r.difference !== null && Math.abs(r.difference) > 0.005 ? "diff-nonzero" : "";
        const billLink = r.bill_url
          ? ` <a href="${escapeHtml(r.bill_url)}" target="_blank" class="badge badge-matched" style="text-decoration:none;margin-left:4px;">Bill: ${escapeHtml(r.bill_filename || "View")}</a>`
          : "";
        return `
          <tr class="${cls.row}">
            <td>${escapeHtml(r.vendor_number || "—")}</td>
            <td>${vendorLinkHtml(vName, r.record_key)}${manualBadge}</td>
            <td class="right">${fmtAmount(r.safexpress_amount)}</td>
            <td class="right">${fmtAmount(r.assetmax_amount)}</td>
            <td class="right ${diffCls}">${fmtAmount(r.difference)}</td>
            <td class="center"><span class="badge ${remarkBadgeClass(remarks, r.match_status)}">${escapeHtml(remarks)}</span></td>
            <td>
              <input type="text" class="inline-remarks1" data-key="${escapeHtml(r.record_key)}" data-orig="${escapeHtml(remarks1 === "—" ? "" : remarks1)}" value="${escapeHtml(remarks1 === "—" ? "" : remarks1)}" placeholder="Add/Edit narration..." style="width:100%;min-width:160px;padding:4px 7px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;background:#fff;" />
              ${billLink}
            </td>
            <td class="center"><button class="btn btn-secondary btn-manual-update" data-key="${escapeHtml(r.record_key)}" type="button" style="padding:4px 9px;font-size:11.5px;white-space:nowrap;">Manual Update</button></td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll(".btn-manual-update").forEach((btn) => {
      btn.addEventListener("click", () => {
        const row = state.result.rows.find((x) => x.record_key === btn.dataset.key);
        if (row) openManualUpdateModal(row);
      });
    });
  };

  let _editingRow = null;

  const recalcModalDiff = () => {
    const sfxRaw = el("mu-sfx").value;
    const amRaw = el("mu-amwpl").value;
    const sfx = sfxRaw === "" ? null : Number(sfxRaw);
    const am = amRaw === "" ? null : Number(amRaw);
    let diff = null;
    if (sfx !== null && am !== null) diff = sfx - am;
    else if (sfx !== null) diff = sfx;
    else if (am !== null) diff = -am;
    el("mu-diff").value = diff === null ? "—" : fmtAmount(diff);
  };

  const ensureRemarkOption = (val) => {
    const sel = el("mu-remarks");
    const clean = (val || "").trim();
    if (!sel || !clean) return;
    const exists = Array.from(sel.options).some((o) => o.value.toLowerCase() === clean.toLowerCase());
    if (!exists) {
      const opt = document.createElement("option");
      opt.value = clean;
      opt.textContent = clean;
      sel.appendChild(opt);
    }
  };

  const loadCustomRemarks = () => {
    try {
      const saved = JSON.parse(localStorage.getItem("vms_custom_remarks") || "[]");
      if (Array.isArray(saved)) saved.forEach((r) => ensureRemarkOption(r));
    } catch (_) {}
  };
  loadCustomRemarks();

  const addCustomRemarkFromInput = () => {
    const inp = el("mu-custom-remark");
    const sel = el("mu-remarks");
    if (!inp || !sel) return;
    const val = inp.value.trim();
    if (!val) return;
    ensureRemarkOption(val);
    sel.value = val;
    try {
      const saved = JSON.parse(localStorage.getItem("vms_custom_remarks") || "[]");
      const list = Array.isArray(saved) ? saved : [];
      if (!list.some((x) => String(x).toLowerCase() === val.toLowerCase())) {
        list.push(val);
        localStorage.setItem("vms_custom_remarks", JSON.stringify(list));
      }
    } catch (_) {}
    inp.value = "";
  };
  if (el("mu-add-remark-btn")) {
    el("mu-add-remark-btn").addEventListener("click", addCustomRemarkFromInput);
  }
  if (el("mu-custom-remark")) {
    el("mu-custom-remark").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        addCustomRemarkFromInput();
      }
    });
  }

  let _modalInitialRemark = "";
  let _modalRemarkTouched = false;

  if (el("mu-remarks")) {
    el("mu-remarks").addEventListener("change", () => {
      _modalRemarkTouched = true;
    });
  }
  if (el("mu-remarks1")) {
    el("mu-remarks1").addEventListener("input", () => {
      if (_modalRemarkTouched) return;
      const inferred = inferRemarkFromText(el("mu-remarks1").value);
      if (inferred) {
        ensureRemarkOption(inferred);
        el("mu-remarks").value = inferred;
      }
    });
  }

  const openManualUpdateModal = (row) => {
    _editingRow = row;
    el("mu-vno").value = row.vendor_number || "";
    el("mu-vname").value = row.safexpress_vendor_name || row.assetmax_vendor_name || "";
    el("mu-sfx").value = row.safexpress_amount !== null && row.safexpress_amount !== undefined ? row.safexpress_amount : "";
    el("mu-amwpl").value = row.assetmax_amount !== null && row.assetmax_amount !== undefined ? row.assetmax_amount : "";
    loadCustomRemarks();
    const targetRemark = row.remarks || "Disputed";
    ensureRemarkOption(targetRemark);
    el("mu-remarks").value = targetRemark;
    _modalInitialRemark = targetRemark;
    _modalRemarkTouched = false;
    if (el("mu-custom-remark")) el("mu-custom-remark").value = "";
    if (el("mu-error")) { el("mu-error").classList.add("hidden"); el("mu-error").textContent = ""; }
    el("mu-remarks1").value = row.remarks1 || "";
    if (el("mu-bill-file")) el("mu-bill-file").value = "";
    if (el("mu-bill-existing")) {
      el("mu-bill-existing").innerHTML = row.bill_url
        ? `Attached: <a href="${escapeHtml(row.bill_url)}" target="_blank">${escapeHtml(row.bill_filename || "View Bill")}</a>`
        : "No bill attached yet.";
    }
    recalcModalDiff();
    el("manual-update-modal").classList.remove("hidden");
  };

  const closeManualUpdateModal = () => {
    _editingRow = null;
    el("manual-update-modal").classList.add("hidden");
  };

  el("mu-sfx").addEventListener("input", recalcModalDiff);
  el("mu-amwpl").addEventListener("input", recalcModalDiff);
  el("mu-close").addEventListener("click", closeManualUpdateModal);
  el("mu-cancel").addEventListener("click", closeManualUpdateModal);

  el("mu-save").addEventListener("click", async () => {
    if (!_editingRow) return;
    if (!window.confirm("Confirm saving this manual update? Original uploaded files remain untouched and this change will be logged in the Audit Trail.")) {
      return;
    }
    const sfxRaw = el("mu-sfx").value;
    const amRaw = el("mu-amwpl").value;
    const sfxVal = sfxRaw === "" ? null : Number(sfxRaw);
    const amVal = amRaw === "" ? null : Number(amRaw);
    let diffVal = null;
    if (sfxVal !== null && amVal !== null) diffVal = Number((sfxVal - amVal).toFixed(2));
    else if (sfxVal !== null) diffVal = Number(sfxVal.toFixed(2));
    else if (amVal !== null) diffVal = Number((-amVal).toFixed(2));

    const oldValues = {
      vendor_number: _editingRow.vendor_number || "",
      vendor_name: _editingRow.safexpress_vendor_name || _editingRow.assetmax_vendor_name || "",
      sfx_balance: _editingRow.safexpress_amount,
      amwpl_balance: _editingRow.assetmax_amount,
      difference: _editingRow.difference,
      remarks: _editingRow.remarks || "",
      remarks1: _editingRow.remarks1 || "",
    };

      const rem1Val = el("mu-remarks1").value.trim();
      let selectedRemark = el("mu-remarks").value.trim();
      if (!_modalRemarkTouched && selectedRemark.toLowerCase() === _modalInitialRemark.toLowerCase()) {
        const inferred = inferRemarkFromText(rem1Val);
        if (inferred) selectedRemark = inferred;
      }

      const newPayload = {
      record_key: _editingRow.record_key,
      vendor_number: el("mu-vno").value.trim(),
      vendor_name: el("mu-vname").value.trim(),
      sfx_balance: sfxVal,
      amwpl_balance: amVal,
      difference: diffVal,
      remarks: selectedRemark,
      remarks1: rem1Val,
      updated_by: el("mu-user").value.trim() || "Finance User",
      old_values: oldValues,
    };

    const hasFieldChanges = [
      "vendor_number",
      "vendor_name",
      "sfx_balance",
      "amwpl_balance",
      "difference",
      "remarks",
      "remarks1",
    ].some((k) => oldValues[k] !== newPayload[k]);

    const billInput = el("mu-bill-file");
    const hasBill = billInput && billInput.files && billInput.files.length > 0;

    const saveBtn = el("mu-save");
    const errEl = el("mu-error");
    if (errEl) { errEl.classList.add("hidden"); errEl.textContent = ""; }
    if (!hasFieldChanges && !hasBill) {
      closeManualUpdateModal();
      return;
    }
    if (saveBtn) { saveBtn.disabled = true; saveBtn.textContent = "Saving..."; }
    try {
      let latestData = null;
      if (hasFieldChanges) {
        const res = await fetch("/api/reconciliation/manual-update", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(newPayload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Manual update failed.");
        latestData = data;
      }

      if (hasBill) {
        const bfd = new FormData();
        bfd.append("record_key", _editingRow.record_key);
        bfd.append("vendor_name", newPayload.vendor_name || oldValues.vendor_name);
        bfd.append("file", billInput.files[0]);
        const bRes = await fetch("/api/reconciliation/upload-bill", { method: "POST", body: bfd });
        const bData = await bRes.json();
        if (!bRes.ok) throw new Error(bData.detail || "Bill upload failed.");
        latestData = bData;
      }

      closeManualUpdateModal();
      if (latestData && latestData.rows) {
        displayResults(latestData);
        const movedTo = latestData.updated_remarks || newPayload.remarks || "Updated";
        if (typeof showAutoSaveToast === "function") {
          showAutoSaveToast(`Saved & moved to "${movedTo}" ✓`);
        }
      }
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      } else {
        showError(err.message);
      }
    } finally {
      if (saveBtn) { saveBtn.disabled = false; saveBtn.textContent = "Save Changes"; }
    }
  });

  const renderAssetmaxSections = (sec) => {
    if (!sec) return;
    const nzMeta = el("nz-section-meta");
    if (nzMeta) nzMeta.textContent = `${sec.non_zero_count} vendor(s) | Total: ₹${fmtAmount(sec.non_zero_total)}`;

    const nzTbody = el("amwpl-nonzero-tbody");
    if (nzTbody) {
      nzTbody.innerHTML = (sec.non_zero || []).length
        ? sec.non_zero
            .map(
              (r) => `
            <tr>
              <td class="center">${r.serial_number}</td>
              <td>${escapeHtml(r.vendor_name)}</td>
              <td></td>
              <td class="right">${fmtAmount(r.amount)}</td>
            </tr>`
            )
            .join("")
        : `<tr><td colspan="4" class="center">No non-zero closing balance records.</td></tr>`;
    }
  };

  const renderApproxMatchedSection = (rows) => {
    const zMeta = el("z-section-meta");
    const zTbody = el("amwpl-zero-tbody");
    if (!zTbody) return;

    const matchedOrApprox = (rows || []).filter(
      (r) =>
        r.safexpress_amount !== null &&
        r.safexpress_amount !== undefined &&
        r.assetmax_amount !== null &&
        r.assetmax_amount !== undefined &&
        r.difference !== null &&
        r.difference !== undefined &&
        Math.abs(Number(r.difference)) <= 50
    );

    const sumSfx = matchedOrApprox.reduce((acc, r) => acc + Number(r.safexpress_amount || 0), 0);
    const sumAm = matchedOrApprox.reduce((acc, r) => acc + Number(r.assetmax_amount || 0), 0);
    const netDiff = sumSfx - sumAm;

    if (zMeta) {
      zMeta.textContent = `${matchedOrApprox.length} vendor(s) | SFX: ₹${fmtAmount(sumSfx)} | AMWPL: ₹${fmtAmount(sumAm)} | Diff: ₹${fmtAmount(netDiff)}`;
    }

    zTbody.innerHTML = matchedOrApprox.length
      ? matchedOrApprox
          .map((r, idx) => {
            const d = Number(r.difference);
            const isExact = Math.abs(d) <= 0.005;
            const badge = isExact
              ? `<span class="badge badge-matched">Exact Match</span>`
              : `<span class="badge badge-mismatch">Approx (±50)</span>`;
            const vName = r.safexpress_vendor_name || r.assetmax_vendor_name || "—";
            return `
              <tr>
                <td class="center">${idx + 1}</td>
                <td>${escapeHtml(vName)}</td>
                <td class="right">${fmtAmount(r.safexpress_amount)}</td>
                <td class="right">${fmtAmount(r.assetmax_amount)}</td>
                <td class="right ${isExact ? "" : "diff-nonzero"}">${fmtAmount(d)}</td>
                <td class="center">${badge}</td>
              </tr>`;
          })
          .join("")
      : `<tr><td colspan="6" class="center">No exact or approximate (±50) matches found.</td></tr>`;
  };

  const renderBothZeroSection = (rows) => {
    const bzMeta = el("bz-section-meta");
    const bzTbody = el("both-zero-tbody");
    if (!bzTbody) return;

    const bothZero = (rows || []).filter(
      (r) =>
        Math.abs(Number(r.safexpress_amount || 0)) < 0.005 &&
        Math.abs(Number(r.assetmax_amount || 0)) < 0.005
    );

    if (bzMeta) {
      bzMeta.textContent = `${bothZero.length} vendor(s) | Both Sides Zero (SFX = 0 & AMWPL = 0)`;
    }

    bzTbody.innerHTML = bothZero.length
      ? bothZero
          .map((r, idx) => {
            const vNo = r.vendor_number || "—";
            const vName = r.safexpress_vendor_name || r.assetmax_vendor_name || "—";
            const sfx = r.safexpress_amount !== null && r.safexpress_amount !== undefined ? fmtAmount(r.safexpress_amount) : "0.00";
            const am = r.assetmax_amount !== null && r.assetmax_amount !== undefined ? fmtAmount(r.assetmax_amount) : "0.00";
            const remark = r.remarks || "Zero Balance";
            return `
              <tr>
                <td class="center">${idx + 1}</td>
                <td>${escapeHtml(vNo)}</td>
                <td><span class="vendor-link bz-vendor-jump" data-vendor="${escapeHtml(vName)}">${escapeHtml(vName)}</span></td>
                <td class="right">${sfx}</td>
                <td class="right">${am}</td>
                <td class="right">0.00</td>
                <td class="center"><span class="badge ${statusClasses(remark).badge || "badge-matched"}">${escapeHtml(remark)}</span></td>
              </tr>`;
          })
          .join("")
      : `<tr><td colspan="7" class="center">No both-side zero balance vendors found.</td></tr>`;
  };

  if (el("both-zero-tbody")) {
    el("both-zero-tbody").addEventListener("click", (ev) => {
      const link = ev.target.closest(".bz-vendor-jump");
      if (link && link.dataset.vendor) {
        openVendorLedger(link.dataset.vendor);
      }
    });
  }

  const buildSafexpressScopedResult = (data) => {
    const sxRows = (data.rows || [])
      .filter((r) => String(r.safexpress_vendor_name || "").trim() !== "")
      .map((r, idx) => ({ ...r, serial_no: idx + 1 }));
    const byStatus = {};
    const statusCats = ["Matched", "Amount Mismatch", "Missing in SafeXpress", "Missing in Assetmax"];
    statusCats.forEach((c) => {
      byStatus[c] = { count: 0, safexpress_total: 0, assetmax_total: 0 };
    });
    let sfxTot = 0;
    let amTot = 0;
    let aiMatched = 0;
    let pendingVer = 0;
    let unmatchedCnt = 0;
    const sfxSet = new Set();
    const amSet = new Set();
    sxRows.forEach((r) => {
      const st = r.match_status || "Matched";
      if (!byStatus[st]) byStatus[st] = { count: 0, safexpress_total: 0, assetmax_total: 0 };
      byStatus[st].count += 1;
      byStatus[st].safexpress_total += Number(r.safexpress_amount || 0);
      byStatus[st].assetmax_total += Number(r.assetmax_amount || 0);
      sfxTot += Number(r.safexpress_amount || 0);
      amTot += Number(r.assetmax_amount || 0);
      if (r.safexpress_vendor_name) sfxSet.add(r.safexpress_vendor_name.trim().toLowerCase());
      if (r.assetmax_vendor_name) amSet.add(r.assetmax_vendor_name.trim().toLowerCase());
      const conf = Number(r.confidence || 0);
      if (r.match_status === "Missing in Assetmax" || conf < 80) {
        unmatchedCnt += 1;
      } else if (r.needs_review || (conf >= 80 && conf < 95)) {
        pendingVer += 1;
      } else {
        aiMatched += 1;
      }
    });
    const baseSum = data.summary || {};
    return {
      ...data,
      rows: sxRows,
      summary: {
        ...baseSum,
        total_rows: sxRows.length,
        total_safexpress_vendors: sfxSet.size,
        total_assetmax_vendors: amSet.size,
        safexpress_vendor_count: sfxSet.size,
        assetmax_vendor_count: amSet.size,
        ai_matched_vendors: aiMatched,
        pending_verification_count: pendingVer,
        unmatched_vendors_count: unmatchedCnt,
        safexpress_total_amount: Math.round(sfxTot * 100) / 100,
        assetmax_total_amount: Math.round(amTot * 100) / 100,
        net_difference: Math.round((sfxTot - amTot) * 100) / 100,
        matched_count: byStatus["Matched"].count,
        mismatch_count: byStatus["Amount Mismatch"].count,
        missing_in_assetmax_count: byStatus["Missing in Assetmax"].count,
        missing_in_safexpress_count: 0,
        by_status: byStatus,
      },
    };
  };

  const renderCreditorsReport = (data) => {
    const sxOnly = Boolean(el("creditors-sx-only")?.checked);
    const scoped = sxOnly ? buildSafexpressScopedResult(data) : data;
    const s = scoped.summary || {};
    const by = s.by_status || {};
    const scopeMeta = el("creditors-scope-meta");
    if (scopeMeta) {
      scopeMeta.textContent = sxOnly
        ? `Scoped to SafeXpress Oracle Data: ${s.safexpress_vendor_count || s.total_rows || 0} SafeXpress vendor(s)`
        : `Tally Grand Total Validation & Company-wise Totals (${s.total_rows || 0} total rows)`;
    }
    const tbody = el("creditors-summary-tbody");
    if (tbody) {
      const cats = sxOnly
        ? ["Matched", "Amount Mismatch", "Missing in Assetmax"]
        : ["Matched", "Amount Mismatch", "Missing in SafeXpress", "Missing in Assetmax"];
      const catToCompFilter = {
        "Matched": "Matched",
        "Amount Mismatch": "Disputed",
        "Missing in SafeXpress": "Not in SafeXpress",
        "Missing in Assetmax": "Not in Books",
      };
      tbody.innerHTML =
        cats
          .map((cat, idx) => {
            const info = by[cat] || { count: 0, safexpress_total: 0, assetmax_total: 0 };
            const diff = (info.safexpress_total || 0) - (info.assetmax_total || 0);
            const fKey = catToCompFilter[cat] || "ALL";
            return `
              <tr>
                <td class="center">${idx + 1}</td>
                <td><span class="vendor-link dash-cat-jump" data-jump-filter="${escapeHtml(fKey)}">${escapeHtml(cat)}</span></td>
                <td class="center"><span class="vendor-link dash-cat-jump" data-jump-filter="${escapeHtml(fKey)}">${info.count}</span></td>
                <td class="right">${fmtAmount(info.safexpress_total)}</td>
                <td class="right">${fmtAmount(info.assetmax_total)}</td>
                <td class="right">${fmtAmount(diff)}</td>
              </tr>`;
          })
          .join("") +
        `<tr style="background:#f1f5f9;font-weight:700;">
          <td class="center">—</td>
          <td><span class="vendor-link dash-cat-jump" data-jump-filter="${sxOnly ? "SFX_UPLOADED" : "ALL"}">Grand Total</span></td>
          <td class="center"><span class="vendor-link dash-cat-jump" data-jump-filter="${sxOnly ? "SFX_UPLOADED" : "ALL"}">${s.total_rows || 0}</span></td>
          <td class="right">${fmtAmount(s.safexpress_total_amount)}</td>
          <td class="right">${fmtAmount(s.assetmax_total_amount)}</td>
          <td class="right">${fmtAmount(s.net_difference)}</td>
        </tr>`;
    }

    const filterByAmountMode = (amt, mode) => {
      const val = Number(amt || 0);
      if (mode === "gt50") return val > 50 || val < -50;
      if (mode === "within50") return val >= -50 && val <= 50;
      if (mode === "nonzero") return Math.abs(val) > 0.005;
      return true;
    };

    const sxFilterMode = el("unmatched-sx-filter") ? el("unmatched-sx-filter").value : "all";
    const sxUnmatchedAll = (data.rows || []).filter((r) => r.match_status === "Missing in Assetmax");
    const sxUnmatched = sxUnmatchedAll.filter((r) => filterByAmountMode(r.safexpress_amount, sxFilterMode));
    const sxMeta = el("unmatched-sx-meta");
    if (sxMeta) {
      const sxSum = sxUnmatched.reduce((acc, r) => acc + Number(r.safexpress_amount || 0), 0);
      sxMeta.textContent = `${sxUnmatched.length} of ${sxUnmatchedAll.length} vendor(s) | Total: ₹${fmtAmount(sxSum)}`;
    }
    const sxTbody = el("unmatched-sx-tbody");
    if (sxTbody) {
      sxTbody.innerHTML = sxUnmatched.length
        ? sxUnmatched
            .map(
              (r, idx) => `
            <tr>
              <td class="center">${idx + 1}</td>
              <td>${escapeHtml(r.vendor_number || "—")}</td>
              <td>${escapeHtml(r.safexpress_vendor_name || "—")}</td>
              <td class="right">${fmtAmount(r.safexpress_amount)}</td>
            </tr>`
            )
            .join("")
        : `<tr><td colspan="4" class="center">No unmatched SafeXpress records for selected filter.</td></tr>`;
    }

    const amFilterMode = el("unmatched-am-filter") ? el("unmatched-am-filter").value : "all";
    const amUnmatchedAll = (data.rows || []).filter((r) => r.match_status === "Missing in SafeXpress");
    const amUnmatched = amUnmatchedAll.filter((r) => filterByAmountMode(r.assetmax_amount, amFilterMode));
    const amMeta = el("unmatched-am-meta");
    if (amMeta) {
      const amSum = amUnmatched.reduce((acc, r) => acc + Number(r.assetmax_amount || 0), 0);
      amMeta.textContent = `${amUnmatched.length} of ${amUnmatchedAll.length} vendor(s) | Total: ₹${fmtAmount(amSum)}`;
    }
    const amTbody = el("unmatched-am-tbody");
    if (amTbody) {
      amTbody.innerHTML = amUnmatched.length
        ? amUnmatched
            .map(
              (r, idx) => `
            <tr>
              <td class="center">${idx + 1}</td>
              <td>${escapeHtml(r.assetmax_vendor_name || "—")}</td>
              <td class="right">${fmtAmount(r.assetmax_amount)}</td>
            </tr>`
            )
            .join("")
        : `<tr><td colspan="3" class="center">No unmatched Assetmax records for selected filter.</td></tr>`;
    }
  };

  if (el("unmatched-sx-filter")) {
    el("unmatched-sx-filter").addEventListener("change", () => {
      if (state.result) renderCreditorsReport(state.result);
    });
  }
  if (el("unmatched-am-filter")) {
    el("unmatched-am-filter").addEventListener("change", () => {
      if (state.result) renderCreditorsReport(state.result);
    });
  }
  if (el("creditors-sx-only")) {
    el("creditors-sx-only").addEventListener("change", () => {
      if (state.result) {
        renderDashboard(state.result);
        renderCreditorsReport(state.result);
        renderComparisonTable();
      }
    });
  }

  const renderAssumptions = (data) => {
    const container = el("assumptions-list");
    if (!container) return;
    const meta = data.source_meta || {};
    const sx = meta.safexpress || {};
    const am = meta.assetmax || {};
    const sxMap = sx.mapping || {};
    const amMap = am.mapping || {};

    const extraNotes = (data.assumptions || []).filter(
      (a) => a.startsWith("Excluded") || a.startsWith("Skipped")
    );

    container.innerHTML = `
      <div class="assumptions-grid">
        <div class="assumption-box" style="border-top:3px solid #2563eb;">
          <div class="assumption-box-head">
            <span><span class="dot dot-sx"></span> SafeXpress (Oracle)</span>
            <span class="badge badge-missing-am">${escapeHtml(sx.filename || "—")} ${sx.sheet_name ? `(${escapeHtml(sx.sheet_name)})` : ""}</span>
          </div>
          <div class="assumption-kv"><span>VENDOR NUMBER</span><strong>${escapeHtml(sxMap.vendor_number || "Not mapped")}</strong></div>
          <div class="assumption-kv"><span>VENDOR_NAME</span><strong>${escapeHtml(sxMap.vendor_name || "—")}</strong></div>
          <div class="assumption-kv"><span>BALANCE AMOUNT</span><strong>${escapeHtml(sxMap.total_amount || "—")}</strong></div>
        </div>

        <div class="assumption-box" style="border-top:3px solid #eab308;">
          <div class="assumption-box-head">
            <span><span class="dot dot-am"></span> Assetmax (Tally)</span>
            <span class="badge badge-mismatch">${escapeHtml(am.filename || "—")} ${am.sheet_name ? `(${escapeHtml(am.sheet_name)})` : ""}</span>
          </div>
          <div class="assumption-kv"><span>VENDOR NUMBER</span><strong>${escapeHtml(amMap.vendor_number || "Not available")}</strong></div>
          <div class="assumption-kv"><span>VENDOR_NAME</span><strong>${escapeHtml(amMap.vendor_name || "—")}</strong></div>
          <div class="assumption-kv"><span>Closing Balance</span><strong>${escapeHtml(amMap.total_amount || "—")}</strong></div>
        </div>
      </div>

      <div class="assumption-rules">
        <div class="rule-pill-card" style="border-left-color:#16a34a;">
          <strong>AI Matching Thresholds</strong><br/>
          <span class="badge badge-matched">95–100%</span> Auto-Matched &nbsp;
          <span class="badge badge-mismatch">80–94%</span> Pending Approval &nbsp;
          <span class="badge badge-missing-sx">&lt;80%</span> Manual
        </div>
        <div class="rule-pill-card" style="border-left-color:#2563eb;">
          <strong>Configured Report Headings</strong><br/>
          Always outputs <strong>SafeXpress</strong> (left) &amp; <strong>Assetmax</strong> (right), ignoring printed Tally company headers.
        </div>
        <div class="rule-pill-card" style="border-left-color:#0f172a;">
          <strong>Closing Balance &amp; Sign Rule</strong><br/>
          Excludes Opening/Debit/Credit columns. Tally <strong>Cr</strong> treated as negative (<strong>−</strong>) and <strong>Dr</strong> as positive (<strong>+</strong>).
        </div>
      </div>
      ${
        extraNotes.length
          ? `<div style="margin-top:10px;font-size:12px;color:#475569;background:#f8fafc;padding:8px 12px;border-radius:6px;border:1px solid var(--border);">${extraNotes.map(escapeHtml).join("<br/>")}</div>`
          : ""
      }
    `;
  };

  const displayResults = (data) => {
    state.result = data;
    if (el("btn-export")) el("btn-export").disabled = false;
    if (el("btn-save-report")) el("btn-save-report").disabled = false;
    if (el("btn-save-report-panel")) el("btn-save-report-panel").disabled = false;
    if (el("btn-header-save-data")) el("btn-header-save-data").classList.remove("hidden");
    const modExport = el("btn-export-module");
    if (modExport) modExport.disabled = false;
    renderDashboard(data);
    renderAssumptions(data);
    renderReviewTable();
    renderComparisonTable();
    renderCreditorsReport(data);
    renderApproxMatchedSection(data.rows || []);
    renderBothZeroSection(data.rows || []);
    if (data.assetmax_sections) renderAssetmaxSections(data.assetmax_sections);
    if (data.audit) renderAudit(data.audit);
    renderMasterNameMatching(data.audit?.safexpress_vendor_master || []);
  };

  const renderSavedReports = (reports) => {
    const tbody = el("saved-reports-tbody");
    if (!tbody) return;
    if (!reports || !reports.length) {
      tbody.innerHTML = `<tr><td colspan="9" class="center">No reports saved for this filter.</td></tr>`;
      return;
    }
    tbody.innerHTML = reports
      .map(
        (r, idx) => `
        <tr>
          <td class="center">${idx + 1}</td>
          <td>${escapeHtml(r.report_date)}</td>
          <td>${escapeHtml(r.report_month)}</td>
          <td>${escapeHtml(r.title)}</td>
          <td class="center">${r.total_rows}</td>
          <td class="right">${fmtAmount(r.safexpress_total_amount)}</td>
          <td class="right">${fmtAmount(r.assetmax_total_amount)}</td>
          <td class="right">${fmtAmount(r.net_difference)}</td>
          <td class="center" style="white-space:nowrap;">
            <button class="btn btn-primary btn-load-report" data-id="${escapeHtml(r.report_id)}" type="button" style="padding:4px 9px;font-size:11.5px;">Load</button>
            <a class="btn btn-secondary" href="/api/reports/${encodeURIComponent(r.report_id)}/excel" style="text-decoration:none;padding:4px 9px;font-size:11.5px;">Excel</a>
            <button class="btn btn-danger btn-del-report" data-id="${escapeHtml(r.report_id)}" type="button" style="padding:4px 9px;font-size:11.5px;">Delete</button>
          </td>
        </tr>`
      )
      .join("");

    tbody.querySelectorAll(".btn-load-report").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await fetch(`/api/reports/${encodeURIComponent(btn.dataset.id)}`);
          if (!res.ok) throw new Error("Failed to load saved report.");
          const data = await res.json();
          displayResults(data);
          switchView("dashboard");
        } catch (err) {
          showError(err.message);
        }
      });
    });

    tbody.querySelectorAll(".btn-del-report").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!window.confirm("Delete this saved report?")) return;
        try {
          const res = await fetch(`/api/reports/${encodeURIComponent(btn.dataset.id)}`, {
            method: "DELETE",
          });
          if (!res.ok) throw new Error("Failed to delete report.");
          const data = await res.json();
          renderSavedReports(data.reports);
        } catch (err) {
          showError(err.message);
        }
      });
    });
  };

  const fetchSavedReports = async () => {
    try {
      const m = el("filter-report-month") ? el("filter-report-month").value : "";
      const d = el("filter-report-date") ? el("filter-report-date").value : "";
      const params = new URLSearchParams();
      if (m) params.set("month", m);
      if (d) params.set("date", d);
      const res = await fetch(`/api/reports?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        renderSavedReports(data.reports);
      }
    } catch (_) {}
  };

  const saveCurrentReport = async () => {
    if (!state.result) return;
    const rDate =
      (el("save-report-date") && el("save-report-date").value) ||
      (el("reporting-date") && el("reporting-date").value) ||
      new Date().toISOString().slice(0, 10);
    const title = (el("save-report-title") && el("save-report-title").value.trim()) || "";
    try {
      const res = await fetch("/api/reports/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          report_date: rDate,
          title,
          payload: state.result,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to save report.");
      renderSavedReports(data.reports);
      if (el("save-report-title")) el("save-report-title").value = "";
      switchView("reports");
    } catch (err) {
      showError(err.message);
    }
  };

  if (el("btn-save-report")) el("btn-save-report").addEventListener("click", saveCurrentReport);
  if (el("btn-save-report-panel")) el("btn-save-report-panel").addEventListener("click", saveCurrentReport);
  if (el("filter-report-month")) el("filter-report-month").addEventListener("change", fetchSavedReports);
  if (el("filter-report-date")) el("filter-report-date").addEventListener("change", fetchSavedReports);
  if (el("btn-clear-report-filter")) {
    el("btn-clear-report-filter").addEventListener("click", () => {
      if (el("filter-report-month")) el("filter-report-month").value = "";
      if (el("filter-report-date")) el("filter-report-date").value = "";
      fetchSavedReports();
    });
  }

  if (el("tally-fy")) {
    el("tally-fy").addEventListener("change", () => {
      const val = el("tally-fy").value;
      if (!val) {
        if (el("tally-from-date")) el("tally-from-date").value = "";
        if (el("tally-to-date")) el("tally-to-date").value = "";
      } else {
        const [f, t] = val.split("|");
        if (el("tally-from-date")) el("tally-from-date").value = f || "";
        if (el("tally-to-date")) el("tally-to-date").value = t || "";
      }
    });
  }

  if (el("btn-tally-fetch-all")) {
    el("btn-tally-fetch-all").addEventListener("click", () => {
      if (el("tally-fy")) el("tally-fy").value = "";
      if (el("tally-from-date")) el("tally-from-date").value = "";
      if (el("tally-to-date")) el("tally-to-date").value = "";
      if (el("btn-tally-fetch")) el("btn-tally-fetch").click();
    });
  }

  if (el("btn-tally-fetch")) {
    el("btn-tally-fetch").addEventListener("click", async () => {
      showError("");
      const btn = el("btn-tally-fetch");
      const statusEl = el("tally-fetch-status");
      btn.disabled = true;
      btn.textContent = "Connecting...";
      if (statusEl) statusEl.textContent = "Connecting to TallyPrime XML Server...";

      try {
        const res = await fetch("/api/tally/fetch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            tally_url: (el("tally-url") && el("tally-url").value.trim()) || "http://localhost:9000",
            company_name: (el("tally-company") && el("tally-company").value.trim()) || "",
            from_date: (el("tally-from-date") && el("tally-from-date").value) || "",
            to_date: (el("tally-to-date") && el("tally-to-date").value) || "",
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "TallyPrime fetch failed.");

        state.amLiveFetched = true;
        state.amFile = null;
        el("am-dropzone").classList.add("loaded");
        el("am-file-label").textContent = `${data.filename} (${data.record_count} ledgers fetched live)`;
        if (statusEl) statusEl.textContent = `Fetched ${data.record_count} Sundry Creditors ledgers from TallyPrime!`;

        const bar = el("am-convert-bar");
        if (bar) bar.classList.remove("hidden");
        const sec = data.assetmax_sections || {};
        if (el("am-convert-status")) {
          el("am-convert-status").textContent = `Auto-converted ${data.record_count} ledger(s) — Non-Zero: ${sec.non_zero_count ?? 0}, Zero: ${sec.zero_count ?? 0}`;
        }
        if (sec.non_zero) renderAssetmaxSections(sec);
        updateReconcileButton();
      } catch (err) {
        if (statusEl) statusEl.textContent = "";
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Fetch from TallyPrime";
      }
    });
  }

  el("btn-reconcile").addEventListener("click", async () => {
    if (!state.sxFile || (!state.amFile && !state.amLiveFetched)) return;
    showError("");
    const btn = el("btn-reconcile");
    btn.disabled = true;
    btn.textContent = "Reconciling...";
    setProgress(15, "Reading SafeXpress & Assetmax files...", true);

    const timer1 = setTimeout(() => setProgress(45, "Extracting Vendor Names & Closing Balances...", true), 180);
    const timer2 = setTimeout(() => setProgress(75, "Running AI Vendor Matching & Validation...", true), 420);

    try {
      const fd = new FormData();
      fd.append("safexpress_file", state.sxFile);
      if (state.amLiveFetched && !state.amFile) {
        fd.append("use_tally_live", "true");
      } else if (state.amFile) {
        fd.append("assetmax_file", state.amFile);
      }
      const vmInput = el("vm-file");
      if (vmInput && vmInput.files.length > 0) {
        fd.append("vendor_master_file", vmInput.files[0]);
      }
      if (el("sx-sheet").value) fd.append("safexpress_sheet", el("sx-sheet").value);
      if (el("am-sheet").value) fd.append("assetmax_sheet", el("am-sheet").value);
      fd.append(
        "safexpress_mapping",
        JSON.stringify({
          vendor_number: el("sx-col-num").value || null,
          vendor_name: el("sx-col-name").value || null,
          total_amount: el("sx-col-amt").value || null,
        })
      );
      fd.append(
        "assetmax_mapping",
        JSON.stringify({
          vendor_number: el("am-col-num").value || null,
          vendor_name: el("am-col-name").value || null,
          total_amount: el("am-col-amt").value || null,
        })
      );

      const res = await fetch("/api/reconcile", { method: "POST", body: fd });
      clearTimeout(timer1);
      clearTimeout(timer2);
      setProgress(92, "Building comparison & KPIs...", true);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Reconciliation failed.");
      setProgress(100, "Reconciliation Complete!", true);
      displayResults(data);
      switchView("dashboard");
    } catch (err) {
      clearTimeout(timer1);
      clearTimeout(timer2);
      setProgress(0, "Reconciliation failed", false);
      showError(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Run AI Reconciliation";
    }
  });

  el("btn-load-sample").addEventListener("click", async () => {
    showError("");
    setProgress(35, "Loading sample SafeXpress & Assetmax data...", true);
    try {
      const res = await fetch("/api/sample");
      setProgress(85, "Running AI Vendor Matching...", true);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to load sample data.");
      setProgress(100, "Reconciliation Complete!", true);
      displayResults(data);
      switchView("dashboard");
    } catch (err) {
      setProgress(0, "", false);
      showError(err.message);
    }
  });

  const triggerExport = async (forceSxOnly = false) => {
    if (!state.result) return;
    try {
      const useSxOnly = forceSxOnly || state.filter === "SFX_UPLOADED" || Boolean(el("creditors-sx-only")?.checked);
      const payload = useSxOnly ? buildSafexpressScopedResult(state.result) : state.result;
      const res = await fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error("Failed to generate Excel export.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = useSxOnly
        ? "VMS_SafeXpress_Only_Reconciliation.xlsx"
        : "VMS_Sundry_Creditors_Reconciliation.xlsx";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      showError(err.message);
    }
  };

  el("btn-export").addEventListener("click", () => triggerExport(false));
  const modExportBtn = el("btn-export-module");
  if (modExportBtn) modExportBtn.addEventListener("click", () => triggerExport(false));
  const sxOnlyExportBtn = el("btn-export-sx-only");
  if (sxOnlyExportBtn) sxOnlyExportBtn.addEventListener("click", () => triggerExport(true));

  const triggerPrint = () => window.print();
  if (el("btn-print")) el("btn-print").addEventListener("click", triggerPrint);
  if (el("btn-print-module")) el("btn-print-module").addEventListener("click", triggerPrint);

  const resetEmptyUI = () => {
    state.sxFile = null;
    state.amFile = null;
    state.result = null;

    if (el("sx-file")) el("sx-file").value = "";
    if (el("am-file")) el("am-file").value = "";
    if (el("sx-dropzone")) el("sx-dropzone").classList.remove("loaded");
    if (el("am-dropzone")) el("am-dropzone").classList.remove("loaded");
    if (el("sx-file-label")) el("sx-file-label").textContent = "Drop SafeXpress Excel / CSV here or browse";
    if (el("am-file-label")) el("am-file-label").textContent = "Drop Assetmax Tally Excel / CSV here or browse";
    if (el("sx-mapping-panel")) el("sx-mapping-panel").classList.add("hidden");
    if (el("am-mapping-panel")) el("am-mapping-panel").classList.add("hidden");
    if (el("sx-validation")) el("sx-validation").classList.add("hidden");
    if (el("am-validation")) el("am-validation").classList.add("hidden");
    if (el("sx-convert-bar")) el("sx-convert-bar").classList.add("hidden");
    if (el("am-convert-bar")) el("am-convert-bar").classList.add("hidden");
    setProgress(0, "", false);
    updateReconcileButton();

    el("dashboard-empty").classList.remove("hidden");
    el("header-status-pill").textContent = "Awaiting Upload";
    el("header-status-pill").className = "status-pill status-idle";
    el("nav-pending-badge").classList.add("hidden");
    el("btn-export").disabled = true;
    if (el("btn-save-report")) el("btn-save-report").disabled = true;
    if (el("btn-save-report-panel")) el("btn-save-report-panel").disabled = true;
    if (el("btn-export-module")) el("btn-export-module").disabled = true;

    el("kpi-grid").innerHTML = [
      "Total SafeXpress Vendors",
      "Total Assetmax Vendors",
      "AI Matched Vendors",
      "Pending Verification",
      "Unmatched Vendors",
      "SafeXpress Outstanding",
      "Assetmax Outstanding",
      "Net Difference",
    ]
      .map(
        (lbl) => `
        <div class="kpi-card">
          <div class="kpi-label">${lbl}</div>
          <div class="kpi-value">0</div>
          <div class="kpi-sub">Awaiting upload</div>
        </div>`
      )
      .join("");

    el("chart-matching").innerHTML = "";
    el("chart-financial").innerHTML = "";
    el("exception-alerts").innerHTML = `<div class="muted-empty">Upload files to run validation checks.</div>`;
    el("review-tbody").innerHTML = `<tr><td colspan="10" class="center">Upload files to inspect AI match scores.</td></tr>`;
    el("results-tbody").innerHTML = `<tr><td colspan="8" class="center">Upload files to generate reconciliation table.</td></tr>`;
    if (el("creditors-summary-tbody")) {
      el("creditors-summary-tbody").innerHTML = `<tr><td colspan="6" class="center">Run reconciliation to view Sundry Creditors summary.</td></tr>`;
    }
    if (el("unmatched-sx-tbody")) el("unmatched-sx-tbody").innerHTML = `<tr><td colspan="4" class="center">No unmatched SafeXpress records.</td></tr>`;
    if (el("unmatched-am-tbody")) el("unmatched-am-tbody").innerHTML = `<tr><td colspan="3" class="center">No unmatched Assetmax records.</td></tr>`;
    if (el("amwpl-nonzero-tbody")) el("amwpl-nonzero-tbody").innerHTML = `<tr><td colspan="4" class="center">Upload Assetmax Tally file to classify balances.</td></tr>`;
    if (el("amwpl-zero-tbody")) el("amwpl-zero-tbody").innerHTML = `<tr><td colspan="6" class="center">No exact or approximate (±50) matches found.</td></tr>`;
    if (el("both-zero-tbody")) el("both-zero-tbody").innerHTML = `<tr><td colspan="7" class="center">No both-side zero balance vendors found.</td></tr>`;
    if (el("bz-section-meta")) el("bz-section-meta").textContent = "0 vendor(s) | Both Sides Zero";
    if (el("tot-sfx")) el("tot-sfx").textContent = "₹0.00";
    if (el("tot-amwpl")) el("tot-amwpl").textContent = "₹0.00";
    if (el("tot-diff")) el("tot-diff").textContent = "₹0.00";
    if (el("visible-count")) el("visible-count").textContent = "Showing 0 records";
  };

  if (el("btn-clear-session")) {
    el("btn-clear-session").addEventListener("click", async () => {
      if (!window.confirm("Clear pre-filled / current reconciliation data and start fresh?")) return;
      showError("");
      try {
        const res = await fetch("/api/session/clear", { method: "POST" });
        if (!res.ok) throw new Error("Failed to clear session.");
        resetEmptyUI();
        switchView("upload");
      } catch (err) {
        showError(err.message);
      }
    });
  }

  el("search-input").addEventListener("input", (e) => {
    state.search = e.target.value;
    renderComparisonTable();
  });

  const revSearch = el("review-search-input");
  if (revSearch) {
    revSearch.addEventListener("input", (e) => {
      state.reviewSearch = e.target.value;
      renderReviewTable();
    });
  }

  document.querySelectorAll("#filter-pills .pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.filter = btn.dataset.filter;
      document.querySelectorAll("#filter-pills .pill").forEach((b) =>
        b.classList.toggle("active", b === btn)
      );
      renderComparisonTable();
    });
  });

  document.querySelectorAll("#review-filter-pills .pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.reviewFilter = btn.dataset.rfilter;
      document.querySelectorAll("#review-filter-pills .pill").forEach((b) =>
        b.classList.toggle("active", b === btn)
      );
      renderReviewTable();
    });
  });

  document.querySelectorAll("#results-table th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (state.sortKey === key) state.sortAsc = !state.sortAsc;
      else {
        state.sortKey = key;
        state.sortAsc = true;
      }
      renderComparisonTable();
    });
  });

  let _activeLedgerVendor = "";
  let _activeLedgerData = null;

  const _MONTH_MAP = {
    JAN: 1, FEB: 2, MAR: 3, APR: 4, MAY: 5, JUN: 6,
    JUL: 7, AUG: 8, SEP: 9, OCT: 10, NOV: 11, DEC: 12,
  };

  const parseLedgerDateObj = (dateStr, fallbackText = "") => {
    const raw = String(dateStr || "").trim();
    const tryParse = (s) => {
      if (!s) return null;
      // YYYY-MM-DD
      let m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
      if (m) return { y: +m[1], m: +m[2], d: +m[3], iso: s };
      // YYYYMMDD
      m = s.match(/^(\d{4})(\d{2})(\d{2})$/);
      if (m) return { y: +m[1], m: +m[2], d: +m[3], iso: `${m[1]}-${m[2]}-${m[3]}` };
      // DD-MMM-YYYY or D-MMM-YY
      m = s.match(/^(\d{1,2})[-/\s]([A-Za-z]{3})[-/\s](\d{2,4})$/);
      if (m && _MONTH_MAP[m[2].toUpperCase()]) {
        const d = +m[1];
        const mo = _MONTH_MAP[m[2].toUpperCase()];
        const yr = m[3].length === 2 ? 2000 + +m[3] : +m[3];
        return { y: yr, m: mo, d, iso: `${yr}-${String(mo).padStart(2, "0")}-${String(d).padStart(2, "0")}` };
      }
      // DD/MM/YYYY or DD-MM-YYYY
      m = s.match(/^(\d{1,2})[-/](\d{1,2})[-/](\d{2,4})$/);
      if (m) {
        const d = +m[1];
        const mo = +m[2];
        const yr = m[3].length === 2 ? 2000 + +m[3] : +m[3];
        if (mo >= 1 && mo <= 12) {
          return { y: yr, m: mo, d, iso: `${yr}-${String(mo).padStart(2, "0")}-${String(d).padStart(2, "0")}` };
        }
      }
      return null;
    };
    const exact = tryParse(raw);
    if (exact) return exact;

    // Fallback: extract MMM-YY or MMM-YYYY from invoice number (e.g. PP/LKKS/SEP-25)
    const fb = String(fallbackText || "");
    const mf = fb.match(/\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[-/\s]?(\d{2,4})\b/i);
    if (mf) {
      const mo = _MONTH_MAP[mf[1].toUpperCase()];
      const yr = mf[2].length === 2 ? 2000 + +mf[2] : +mf[2];
      return { y: yr, m: mo, d: 1, iso: `${yr}-${String(mo).padStart(2, "0")}-01` };
    }
    return null;
  };

  const getActivePeriodRange = () => {
    const mode = el("vl-filter-mode") ? el("vl-filter-mode").value : "all";
    if (mode === "period") {
      return {
        mode,
        fromDate: el("vl-from-date") ? el("vl-from-date").value : "",
        toDate: el("vl-to-date") ? el("vl-to-date").value : "",
      };
    }
    if (mode === "month") {
      const mv = el("vl-month") ? el("vl-month").value : "";
      if (!mv) return { mode, fromDate: "", toDate: "" };
      const [y, m] = mv.split("-").map(Number);
      const lastDay = new Date(y, m, 0).getDate();
      return {
        mode,
        fromDate: `${mv}-01`,
        toDate: `${mv}-${String(lastDay).padStart(2, "0")}`,
      };
    }
    if (mode === "year") {
      const yv = el("vl-year") ? el("vl-year").value : "";
      if (!yv) return { mode, fromDate: "", toDate: "" };
      if (yv.startsWith("FY:")) {
        const fy = +yv.slice(3);
        return { mode, fromDate: `${fy}-04-01`, toDate: `${fy + 1}-03-31` };
      }
      if (yv.startsWith("CAL:")) {
        const cy = +yv.slice(4);
        return { mode, fromDate: `${cy}-01-01`, toDate: `${cy}-12-31` };
      }
    }
    return { mode: "all", fromDate: "", toDate: "" };
  };

  const populateYearFilterOptions = (data) => {
    const sel = el("vl-year");
    if (!sel) return;
    const prev = sel.value;
    const calYears = new Set();
    const fyYears = new Set();
    const collect = (dtObj) => {
      if (!dtObj) return;
      calYears.add(dtObj.y);
      fyYears.add(dtObj.m >= 4 ? dtObj.y : dtObj.y - 1);
    };
    (data.safexpress_lines || []).forEach((ln) =>
      collect(parseLedgerDateObj(ln.accounting_date || ln.invoice_date, `${ln.invoice_number || ""} ${ln.description || ""}`))
    );
    (data.tally_vouchers || []).forEach((v) => collect(parseLedgerDateObj(v.date, v.particulars || "")));

    const opts = [`<option value="">All Years</option>`];
    Array.from(fyYears)
      .sort((a, b) => b - a)
      .forEach((fy) => opts.push(`<option value="FY:${fy}">FY ${fy}-${String(fy + 1).slice(-2)} (Apr ${fy} – Mar ${fy + 1})</option>`));
    Array.from(calYears)
      .sort((a, b) => b - a)
      .forEach((cy) => opts.push(`<option value="CAL:${cy}">Year ${cy} (Jan – Dec)</option>`));
    sel.innerHTML = opts.join("");
    if (prev && Array.from(sel.options).some((o) => o.value === prev)) sel.value = prev;
  };

  const renderFilteredVendorLedger = () => {
    const data = _activeLedgerData;
    if (!data) return;

    const { mode, fromDate, toDate } = getActivePeriodRange();
    const search = (el("vl-search") ? el("vl-search").value.trim().toLowerCase() : "");

    const matchesFilter = (dtObj, textBlob) => {
      if (search && !textBlob.toLowerCase().includes(search)) return false;
      if (mode !== "all" && (fromDate || toDate)) {
        if (!dtObj) return false;
        if (fromDate && dtObj.iso < fromDate) return false;
        if (toDate && dtObj.iso > toDate) return false;
      }
      return true;
    };

    const allSx = data.safexpress_lines || [];
    const filtSx = allSx.filter((ln) => {
      const dtObj = parseLedgerDateObj(ln.accounting_date || ln.invoice_date, `${ln.invoice_number || ""} ${ln.description || ""}`);
      const blob = `${ln.accounting_date || ""} ${ln.invoice_type || ""} ${ln.invoice_status || ""} ${ln.vendor_site || ""} ${ln.invoice_number || ""} ${ln.description || ""}`;
      return matchesFilter(dtObj, blob);
    });

    const sxCount = el("vl-sx-count");
    if (sxCount) {
      sxCount.textContent = allSx.length ? `(${filtSx.length} of ${allSx.length} lines)` : "";
    }

    const sxTbody = el("vl-sx-tbody");
    sxTbody.innerHTML = filtSx.length
      ? filtSx
          .map((ln, i) => {
            const dt = ln.accounting_date || ln.invoice_date || "—";
            const typeStatus = [ln.invoice_type, ln.invoice_status].filter(Boolean).join(" / ") || (ln.vendor_number ? `#${ln.vendor_number}` : "—");
            const drVal = ln.dr_val !== undefined ? ln.dr_val : ln.invoice_amount;
            const crVal = ln.cr_val !== undefined ? ln.cr_val : ln.applied_amount;
            return `
          <tr>
            <td class="center">${i + 1}</td>
            <td>${escapeHtml(dt)}</td>
            <td>${escapeHtml(typeStatus)}</td>
            <td>${escapeHtml(ln.vendor_site || "—")}</td>
            <td>${escapeHtml(ln.invoice_number || "—")}</td>
            <td class="right">${fmtAmount(drVal)}</td>
            <td class="right">${fmtAmount(crVal)}</td>
            <td class="right"><strong>${fmtAmount(ln.balance_amount)}</strong></td>
            <td><span class="notes-text">${escapeHtml(ln.description || "—")}</span></td>
          </tr>`;
          })
          .join("")
      : `<tr><td colspan="9" class="center">No SafeXpress records match the selected period/filter.</td></tr>`;

    const allV = data.tally_vouchers || [];
    const filtV = allV.filter((v) => {
      const dtObj = parseLedgerDateObj(v.date, v.particulars || "");
      const blob = `${v.date || ""} ${v.voucher_type || ""} ${v.particulars || ""}`;
      return matchesFilter(dtObj, blob);
    });

    const vCount = el("vl-vouchers-count");
    if (vCount) {
      vCount.textContent = allV.length ? `(${filtV.length} of ${allV.length} vouchers)` : "";
    }

    const vWrap = el("vl-vouchers-wrap");
    const vTbody = el("vl-vouchers-tbody");
    if (vWrap && vTbody) {
      vWrap.classList.remove("hidden");
      if (allV.length) {
        vTbody.innerHTML = filtV.length
          ? filtV
              .map(
                (v) => `
          <tr>
            <td>${escapeHtml(v.date || "—")}</td>
            <td>${escapeHtml(v.voucher_type || "—")}</td>
            <td>${escapeHtml(v.particulars || "—")}</td>
            <td class="right">${fmtAmount(v.debit)}</td>
            <td class="right">${fmtAmount(v.credit)}</td>
          </tr>`
              )
              .join("")
          : `<tr><td colspan="5" class="center">No TallyPrime vouchers match the selected period/filter.</td></tr>`;
      } else if (data.tally_live_error) {
        vTbody.innerHTML = `<tr><td colspan="5" class="center" style="color:#b91c1c;">TallyPrime connection note: ${escapeHtml(data.tally_live_error)}</td></tr>`;
      } else {
        vTbody.innerHTML = `<tr><td colspan="5" class="center">0 vouchers in TallyPrime for this period (balance is Opening / Carry-forward balance).</td></tr>`;
      }
    }

    // Filtered Period Match Summary (SafeXpress Ledger vs TallyPrime Vouchers)
    let sxDr = 0;
    let sxCr = 0;
    let sxNet = 0;
    let hasDrCr = false;
    filtSx.forEach((ln) => {
      if (ln.dr_val !== undefined || ln.cr_val !== undefined) {
        hasDrCr = true;
        sxDr += Number(ln.dr_val || 0);
        sxCr += Number(ln.cr_val || 0);
      } else {
        sxDr += Number(ln.invoice_amount || 0);
        sxCr += Number(ln.applied_amount || 0);
        sxNet += Number(ln.balance_amount || 0);
      }
    });
    if (hasDrCr) sxNet = sxDr - sxCr;

    let tpDr = 0;
    let tpCr = 0;
    filtV.forEach((v) => {
      tpDr += Number(v.debit || 0);
      tpCr += Number(v.credit || 0);
    });
    const tpNet = tpDr - tpCr;

    if (el("vl-f-sx-summary")) {
      el("vl-f-sx-summary").textContent = `${filtSx.length} lines | Dr ₹${fmtAmount(sxDr)} | Cr ₹${fmtAmount(sxCr)} | Net ₹${fmtAmount(sxNet)}`;
    }
    if (el("vl-f-tp-summary")) {
      el("vl-f-tp-summary").textContent = allV.length
        ? `${filtV.length} vouchers | Dr ₹${fmtAmount(tpDr)} | Cr ₹${fmtAmount(tpCr)} | Net ₹${fmtAmount(tpNet)}`
        : data.tally_live_error
          ? `TallyPrime offline (${data.tally_live_error})`
          : `0 vouchers (Opening / Carry-forward balance: ₹${fmtAmount(data.assetmax_total || 0)})`;
    }
    if (el("vl-f-match-status")) {
      if (!allV.length) {
        const amTotal = Number(data.assetmax_total || 0);
        const diff = sxNet - amTotal;
        el("vl-f-match-status").innerHTML =
          Math.abs(diff) < 0.01
            ? `<span class="badge badge-matched">Matched (₹0.00)</span>`
            : `<span class="badge badge-disputed">vs AM Closing: Diff ₹${fmtAmount(diff)}</span>`;
      } else {
        const pDiff = sxNet - tpNet;
        el("vl-f-match-status").innerHTML =
          Math.abs(pDiff) < 0.01
            ? `<span class="badge badge-matched">Period Matched (₹0.00)</span>`
            : `<span class="badge badge-disputed">Period Diff: ₹${fmtAmount(pDiff)}</span>`;
      }
    }

    // AI Match & Why Difference Analysis
    const aiBody = el("vl-ai-diff-body");
    const aiBox = el("vl-ai-diff-box");
    if (aiBody && aiBox) {
      const amTotal = Number(data.assetmax_total || 0);
      const diffVsClosing = sxNet - amTotal;
      const reasons = [];

      const voidedCount = filtSx.filter((ln) =>
        `${ln.invoice_status || ""} ${ln.invoice_type || ""}`.toLowerCase().includes("void")
      ).length;
      const tdsLines = filtSx.filter((ln) =>
        `${ln.invoice_type || ""} ${ln.description || ""}`.toLowerCase().includes("tds")
      );
      const tdsAmt = tdsLines.reduce((acc, ln) => acc + Number(ln.dr_val || ln.balance_amount || 0), 0);

      if (Math.abs(diffVsClosing) < 0.01 && (!allV.length || Math.abs(sxNet - tpNet) < 0.01)) {
        aiBox.style.background = "linear-gradient(135deg,#ecfdf5 0%,#dcfce7 100%)";
        aiBox.style.borderColor = "#86efac";
        aiBox.style.color = "#14532d";
        reasons.push("Exact match: SafeXpress Net matches Assetmax Closing Balance (₹0.00 difference).");
      } else {
        aiBox.style.background = "linear-gradient(135deg,#fffbeb 0%,#fef3c7 100%)";
        aiBox.style.borderColor = "#fcd34d";
        aiBox.style.color = "#78350f";

        if (!allV.length) {
          reasons.push(
            `TallyPrime has 0 current-period vouchers for "${data.vendor_name}", meaning the Assetmax balance of ₹${fmtAmount(amTotal)} is an Opening / Carry-forward balance (or booked in another period/ledger).`
          );
        } else {
          // Compare individual amounts between SafeXpress and TallyPrime
          const tpPool = filtV.map((v) => Math.abs(Number(v.debit || 0) - Number(v.credit || 0)));
          let matchedAmtCount = 0;
          filtSx.forEach((ln) => {
            const amt = Math.abs(Number(ln.dr_val || 0) - Number(ln.cr_val || 0)) || Math.abs(Number(ln.balance_amount || 0));
            if (amt > 0.01) {
              const idx = tpPool.findIndex((x) => Math.abs(x - amt) <= 1.0);
              if (idx >= 0) {
                matchedAmtCount += 1;
                tpPool.splice(idx, 1);
              }
            }
          });
          reasons.push(
            `Matched ${matchedAmtCount} transaction(s) by amount between SafeXpress (${filtSx.length} lines, Net ₹${fmtAmount(sxNet)}) and TallyPrime (${filtV.length} vouchers, Net ₹${fmtAmount(tpNet)}).`
          );
        }
        if (data.manual_ledger_filename) {
          reasons.push(
            `Uploaded ledger "${data.manual_ledger_filename}" shows Net ₹${fmtAmount(sxNet)}, while Assetmax Tally Closing is ₹${fmtAmount(amTotal)} (Diff: ₹${fmtAmount(diffVsClosing)} — likely partial period export or missing prior-period invoices in this file).`
          );
        } else {
          reasons.push(`Net difference of ₹${fmtAmount(diffVsClosing)} between SafeXpress (₹${fmtAmount(sxNet)}) and Assetmax (₹${fmtAmount(amTotal)}).`);
        }
      }
      if (voidedCount > 0) {
        reasons.push(`Contains ${voidedCount} VOIDED payment line(s) in Oracle (net zero impact after reversal).`);
      }
      if (tdsLines.length > 0) {
        reasons.push(`Includes ${tdsLines.length} TDS line(s) totaling ₹${fmtAmount(tdsAmt)} — verify if TDS is booked in a separate Tally ledger.`);
      }
      aiBody.innerHTML = `<ul style="margin:0;padding-left:18px;">${reasons.map((r) => `<li>${escapeHtml(r)}</li>`).join("")}</ul>`;
    }
  };

  const renderVendorLedgerData = (data) => {
    _activeLedgerData = data;
    _activeLedgerVendor = data.vendor_name || "";
    el("vl-title").textContent = `Vendor Ledger — ${data.vendor_name}${data.vendor_number ? ` (#${data.vendor_number})` : ""}`;
    el("vl-core").textContent = data.core_identity || data.vendor_name;
    el("vl-sx-total").textContent = `₹${fmtAmount(data.safexpress_total)}`;
    el("vl-am-total").textContent = `₹${fmtAmount(data.assetmax_total)}`;
    el("vl-net-diff").textContent = `₹${fmtAmount(data.net_difference)}`;

    const manBadge = el("vl-manual-badge");
    if (manBadge) {
      if (data.manual_ledger_filename) {
        const upd = data.manual_ledger_updates > 1 ? ` (${data.manual_ledger_updates} updates)` : "";
        manBadge.textContent = `Saved: ${data.manual_ledger_filename}${upd}`;
        manBadge.classList.remove("hidden");
      } else {
        manBadge.classList.add("hidden");
      }
    }

    const dlBtn = el("vl-download-btn");
    if (dlBtn) {
      dlBtn.href = `/api/vendor-ledger/download?vendor_name=${encodeURIComponent(data.vendor_name || "")}`;
    }

    const amTbody = el("vl-am-tbody");
    const activeTallyLed = data.active_tally_ledger || (data.assetmax_ledgers && data.assetmax_ledgers[0] ? data.assetmax_ledgers[0].vendor_name : "");
    amTbody.innerHTML = (data.assetmax_ledgers || []).length
      ? data.assetmax_ledgers
          .map((l, i) => {
            const isSel = activeTallyLed && l.vendor_name.toLowerCase() === activeTallyLed.toLowerCase();
            return `
          <tr style="${isSel ? "background:#eff6ff;" : ""}">
            <td class="center">${i + 1}</td>
            <td>
              <span class="vendor-link vl-tally-ledger-pick" data-ledger="${escapeHtml(l.vendor_name)}" title="Click to load TallyPrime statement for this ledger">${escapeHtml(l.vendor_name)}</span>
              ${isSel ? `<span class="manual-badge" style="margin-left:6px;">Active Statement</span>` : ""}
            </td>
            <td class="center"><span class="badge badge-missing-am">${escapeHtml(l.ledger_type)}</span></td>
            <td class="right"><strong>${fmtAmount(l.closing_balance)}</strong></td>
          </tr>`;
          })
          .join("")
      : `<tr><td colspan="4" class="center">No Assetmax ledgers found for this vendor.</td></tr>`;

    const tStatus = el("vl-tally-status");
    if (tStatus) {
      tStatus.textContent = data.tally_live_error
        ? `(${data.tally_live_error})`
        : (activeTallyLed ? `(Statement: ${activeTallyLed})` : "");
    }

    populateYearFilterOptions(data);
    renderFilteredVendorLedger();
  };

  if (el("vl-filter-mode")) {
    el("vl-filter-mode").addEventListener("change", () => {
      const m = el("vl-filter-mode").value;
      el("vl-period-inputs")?.classList.toggle("hidden", m !== "period");
      el("vl-month-inputs")?.classList.toggle("hidden", m !== "month");
      el("vl-year-inputs")?.classList.toggle("hidden", m !== "year");
      renderFilteredVendorLedger();
    });
  }
  if (el("vl-apply-filter")) {
    el("vl-apply-filter").addEventListener("click", renderFilteredVendorLedger);
  }
  if (el("vl-reset-filter")) {
    el("vl-reset-filter").addEventListener("click", () => {
      if (el("vl-filter-mode")) el("vl-filter-mode").value = "all";
      if (el("vl-from-date")) el("vl-from-date").value = "";
      if (el("vl-to-date")) el("vl-to-date").value = "";
      if (el("vl-month")) el("vl-month").value = "";
      if (el("vl-year")) el("vl-year").value = "";
      if (el("vl-search")) el("vl-search").value = "";
      el("vl-period-inputs")?.classList.add("hidden");
      el("vl-month-inputs")?.classList.add("hidden");
      el("vl-year-inputs")?.classList.add("hidden");
      renderFilteredVendorLedger();
    });
  }
  if (el("vl-search")) {
    el("vl-search").addEventListener("input", renderFilteredVendorLedger);
  }
  if (el("vl-month")) {
    el("vl-month").addEventListener("change", renderFilteredVendorLedger);
  }
  if (el("vl-year")) {
    el("vl-year").addEventListener("change", renderFilteredVendorLedger);
  }
  if (el("vl-expand-btn")) {
    el("vl-expand-btn").addEventListener("click", () => {
      const card = el("vl-modal-card");
      if (!card) return;
      const isFull = card.dataset.fullscreen === "1";
      if (isFull) {
        card.style.width = "96vw";
        card.style.maxWidth = "1380px";
        card.style.height = "92vh";
        card.style.maxHeight = "92vh";
        card.style.borderRadius = "";
        card.dataset.fullscreen = "0";
        el("vl-expand-btn").textContent = "Full Screen";
      } else {
        card.style.width = "100vw";
        card.style.maxWidth = "100vw";
        card.style.height = "100vh";
        card.style.maxHeight = "100vh";
        card.style.borderRadius = "0";
        card.dataset.fullscreen = "1";
        el("vl-expand-btn").textContent = "Exit Full Screen";
      }
    });
  }

  if (el("vl-tally-refresh-btn")) {
    el("vl-tally-refresh-btn").addEventListener("click", async () => {
      if (!_activeLedgerVendor) return;
      const btn = el("vl-tally-refresh-btn");
      btn.disabled = true;
      btn.textContent = "Fetching TallyPrime...";
      try {
        const tUrl = (el("tally-url") && el("tally-url").value.trim()) || "http://127.0.0.1:9000";
        const tComp = (el("tally-company") && el("tally-company").value.trim()) || "";
        const { fromDate, toDate } = getActivePeriodRange();
        const dateQs = `${fromDate ? `&from_date=${encodeURIComponent(fromDate)}` : ""}${toDate ? `&to_date=${encodeURIComponent(toDate)}` : ""}`;
        const res = await fetch(
          `/api/vendor-ledger?vendor_name=${encodeURIComponent(_activeLedgerVendor)}&live_tally=true&tally_url=${encodeURIComponent(tUrl)}&company_name=${encodeURIComponent(tComp)}${dateQs}`
        );
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "TallyPrime refresh failed.");
        renderVendorLedgerData(data);
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Refresh Live from TallyPrime";
      }
    });
  }

  const loadSpecificTallyLedgerStatement = async (tallyLedgerName) => {
    if (!_activeLedgerVendor || !tallyLedgerName) return;
    const tStatus = el("vl-tally-status");
    if (tStatus) tStatus.textContent = `(Loading ${tallyLedgerName}...)`;
    try {
      const tUrl = (el("tally-url") && el("tally-url").value.trim()) || "http://127.0.0.1:9000";
      const tComp = (el("tally-company") && el("tally-company").value.trim()) || "";
      const { fromDate, toDate } = getActivePeriodRange();
      const dateQs = `${fromDate ? `&from_date=${encodeURIComponent(fromDate)}` : ""}${toDate ? `&to_date=${encodeURIComponent(toDate)}` : ""}`;
      const res = await fetch(
        `/api/vendor-ledger?vendor_name=${encodeURIComponent(_activeLedgerVendor)}&tally_ledger_name=${encodeURIComponent(tallyLedgerName)}&live_tally=true&tally_url=${encodeURIComponent(tUrl)}&company_name=${encodeURIComponent(tComp)}${dateQs}`
      );
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to load Tally ledger statement.");
      renderVendorLedgerData(data);
    } catch (err) {
      showError(err.message);
    }
  };

  if (el("vl-am-tbody")) {
    el("vl-am-tbody").addEventListener("click", (ev) => {
      const pick = ev.target.closest(".vl-tally-ledger-pick");
      if (pick && pick.dataset.ledger) {
        ev.preventDefault();
        ev.stopPropagation();
        loadSpecificTallyLedgerStatement(pick.dataset.ledger);
      }
    });
  }

  const openVendorLedger = async (vendorName) => {
    try {
      const tUrl = (el("tally-url") && el("tally-url").value.trim()) || "http://127.0.0.1:9000";
      const tComp = (el("tally-company") && el("tally-company").value.trim()) || "";
      const url = `/api/vendor-ledger?vendor_name=${encodeURIComponent(vendorName)}&live_tally=true&tally_url=${encodeURIComponent(tUrl)}&company_name=${encodeURIComponent(tComp)}`;
      const res = await fetch(url);
      if (!res.ok) throw new Error("Failed to load vendor ledger.");
      const data = await res.json();
      if (el("vl-upload-file")) el("vl-upload-file").value = "";
      renderVendorLedgerData(data);
      el("vendor-ledger-modal").classList.remove("hidden");
    } catch (err) {
      showError(err.message);
    }
  };

  if (el("vl-upload-btn")) {
    el("vl-upload-btn").addEventListener("click", async () => {
      const fInput = el("vl-upload-file");
      if (!_activeLedgerVendor || !fInput || !fInput.files.length) {
        showError("Please choose an Excel/CSV ledger file first.");
        return;
      }
      const btn = el("vl-upload-btn");
      btn.disabled = true;
      btn.textContent = "Uploading...";
      try {
        const fd = new FormData();
        fd.append("vendor_name", _activeLedgerVendor);
        fd.append("merge", el("vl-upload-mode") ? el("vl-upload-mode").value : "true");
        fd.append("file", fInput.files[0]);
        const res = await fetch("/api/vendor-ledger/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Vendor ledger upload failed.");
        fInput.value = "";
        renderVendorLedgerData(data);
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Upload & Save";
      }
    });
  }

  if (el("vl-save-btn")) {
    el("vl-save-btn").addEventListener("click", async () => {
      if (!_activeLedgerVendor || !_activeLedgerData) return;
      const btn = el("vl-save-btn");
      btn.disabled = true;
      btn.textContent = "Saving...";
      try {
        const res = await fetch("/api/vendor-ledger/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            vendor_name: _activeLedgerVendor,
            lines: _activeLedgerData.safexpress_lines || [],
            total: Number(_activeLedgerData.safexpress_total || 0),
            filename: _activeLedgerData.manual_ledger_filename || "Saved SafeXpress Ledger",
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Save ledger failed.");
        renderVendorLedgerData(data);
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Save Ledger";
      }
    });
  }

  if (el("vl-close")) el("vl-close").addEventListener("click", () => el("vendor-ledger-modal").classList.add("hidden"));
  if (el("vl-close-btn")) el("vl-close-btn").addEventListener("click", () => el("vendor-ledger-modal").classList.add("hidden"));

  const showAutoSaveToast = (msg = "Auto-saved ✓") => {
    let toast = document.getElementById("vms-autosave-toast");
    if (!toast) {
      toast = document.createElement("div");
      toast.id = "vms-autosave-toast";
      toast.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:99999;background:#065f46;color:#fff;padding:7px 14px;border-radius:999px;font-size:12px;font-weight:600;box-shadow:0 6px 18px rgba(0,0,0,0.22);opacity:0;transition:opacity 0.2s ease;pointer-events:none;";
      document.body.appendChild(toast);
    }
    toast.textContent = msg;
    toast.style.opacity = "1";
    clearTimeout(toast._hideTimer);
    toast._hideTimer = setTimeout(() => { toast.style.opacity = "0"; }, 1800);
  };

  const _autoSaveRemarksTimers = new WeakMap();
  const saveInlineRemarks1 = async (inp) => {
    if (!inp || !state.result) return;
    const key = inp.dataset.key;
    const newVal = inp.value.trim();
    const origVal = inp.dataset.orig || "";
    if (newVal === origVal) return;
    const row = (state.result.rows || []).find((r) => r.record_key === key);
    if (!row) return;
    inp.style.borderColor = "#f59e0b";
    const inferred = inferRemarkFromText(newVal);
    const oldRem = row.remarks || row.match_status || "Matched";
    const nextRem = inferred || oldRem;
    try {
      const res = await fetch("/api/reconciliation/manual-update", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          record_key: key,
          vendor_number: row.vendor_number || "",
          vendor_name: row.safexpress_vendor_name || row.assetmax_vendor_name || "",
          sfx_balance: row.safexpress_amount,
          amwpl_balance: row.assetmax_amount,
          difference: row.difference,
          remarks: nextRem,
          remarks1: newVal,
          updated_by: "Auto-Save",
          old_values: { remarks: oldRem, remarks1: origVal },
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to save remarks.");
      inp.dataset.orig = newVal;
      inp.style.borderColor = "#16a34a";
      if (data && data.rows) {
        state.result = data;
        renderComparisonTable();
      }
      const movedTo = data.updated_remarks || nextRem;
      showAutoSaveToast(inferred && inferred !== oldRem ? `Saved & moved to "${movedTo}" ✓` : "Remarks auto-saved ✓");
    } catch (err) {
      inp.style.borderColor = "#dc2626";
      showError(err.message);
    }
  };

  el("results-tbody").addEventListener("change", (e) => {
    const inp = e.target.closest(".inline-remarks1");
    if (!inp) return;
    clearTimeout(_autoSaveRemarksTimers.get(inp));
    saveInlineRemarks1(inp);
  });
  el("results-tbody").addEventListener("input", (e) => {
    const inp = e.target.closest(".inline-remarks1");
    if (!inp) return;
    inp.style.borderColor = "#f59e0b";
    clearTimeout(_autoSaveRemarksTimers.get(inp));
    _autoSaveRemarksTimers.set(inp, setTimeout(() => saveInlineRemarks1(inp), 900));
  });

  // Editable Table Headings in Comparison View
  const _HEADINGS_STORAGE_KEY = "vms_custom_headings";
  let _editingHeadings = false;

  const applySavedHeadings = () => {
    try {
      const saved = JSON.parse(localStorage.getItem(_HEADINGS_STORAGE_KEY) || "{}");
      document.querySelectorAll("#results-table thead th[data-col-id]").forEach((th) => {
        const cid = th.dataset.colId;
        if (!th.dataset.defaultLabel) th.dataset.defaultLabel = th.textContent.trim();
        if (saved[cid]) th.textContent = saved[cid];
      });
    } catch (_) {}
  };
  applySavedHeadings();

  if (el("btn-edit-headings")) {
    el("btn-edit-headings").addEventListener("click", () => {
      const ths = Array.from(document.querySelectorAll("#results-table thead th[data-col-id]"));
      if (!_editingHeadings) {
        _editingHeadings = true;
        el("btn-edit-headings").textContent = "Save Headings";
        el("btn-edit-headings").classList.remove("btn-secondary");
        el("btn-edit-headings").classList.add("btn-success");
        ths.forEach((th) => {
          const cur = th.textContent.trim();
          th.dataset.wasSortable = th.classList.contains("sortable") ? "1" : "0";
          th.classList.remove("sortable");
          th.innerHTML = `<input type="text" class="th-heading-inp" value="${escapeHtml(cur)}" style="width:100%;min-width:75px;padding:3px 6px;border-radius:5px;border:1px solid #93c5fd;font-size:12px;font-weight:700;color:#0f172a;background:#fff;" />`;
          th.querySelector("input")?.addEventListener("click", (ev) => ev.stopPropagation());
        });
      } else {
        _editingHeadings = false;
        el("btn-edit-headings").textContent = "Edit Headings";
        el("btn-edit-headings").classList.remove("btn-success");
        el("btn-edit-headings").classList.add("btn-secondary");
        const saved = {};
        ths.forEach((th) => {
          const inp = th.querySelector(".th-heading-inp");
          const val = (inp ? inp.value.trim() : th.textContent.trim()) || th.dataset.defaultLabel || "";
          th.textContent = val;
          if (th.dataset.wasSortable === "1") th.classList.add("sortable");
          saved[th.dataset.colId] = val;
        });
        try {
          localStorage.setItem(_HEADINGS_STORAGE_KEY, JSON.stringify(saved));
        } catch (_) {}
      }
    });
  }

  if (el("btn-fetch-tally-narrations")) {
    el("btn-fetch-tally-narrations").addEventListener("click", async () => {
      const btn = el("btn-fetch-tally-narrations");
      btn.disabled = true;
      btn.textContent = "Fetching Narrations...";
      hideError();
      try {
        const tUrl = (el("tally-url")?.value || "http://127.0.0.1:9000").trim();
        const tComp = (el("tally-company")?.value || "").trim();
        const res = await fetch("/api/reconciliation/fetch-tally-narrations", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tally_url: tUrl, company_name: tComp, overwrite_existing: false }),
        });
        const rawText = await res.text();
        let data;
        try {
          data = JSON.parse(rawText);
        } catch (_) {
          throw new Error(rawText.slice(0, 200) || `Server returned HTTP ${res.status}`);
        }
        if (!res.ok) throw new Error(data.detail || "Failed to fetch Tally narrations.");
        displayResults(data);
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Fetch Tally Narrations";
      }
    });
  }

  const openDashboardDrilldown = (targetView, filterKey) => {
    if (!state.result) return;
    if (targetView === "comparison") {
      state.filter = filterKey || "ALL";
      document.querySelectorAll("#filter-pills .pill").forEach((p) => {
        p.classList.toggle("active", p.dataset.filter === state.filter);
      });
      renderComparisonTable();
      switchView("comparison");
    } else if (targetView === "review") {
      state.reviewFilter = filterKey || "ALL";
      document.querySelectorAll("#review-filter-pills .pill").forEach((p) => {
        p.classList.toggle("active", p.dataset.rfilter === state.reviewFilter);
      });
      renderReviewTable();
      switchView("review");
    } else if (targetView === "creditors") {
      switchView("creditors");
    }
  };

  if (el("kpi-grid")) {
    el("kpi-grid").addEventListener("click", (ev) => {
      const card = ev.target.closest(".kpi-jump");
      if (card) {
        ev.preventDefault();
        ev.stopPropagation();
        openDashboardDrilldown(card.dataset.jumpView, card.dataset.jumpFilter);
      }
    });
  }

  if (el("creditors-summary-tbody")) {
    el("creditors-summary-tbody").addEventListener("click", (ev) => {
      const lnk = ev.target.closest(".dash-cat-jump");
      if (lnk) {
        ev.preventDefault();
        ev.stopPropagation();
        openDashboardDrilldown("comparison", lnk.dataset.jumpFilter);
      }
    });
  }

  document.addEventListener("click", (e) => {
    const link = e.target.closest(".vendor-link");
    if (link && !link.classList.contains("dash-cat-jump") && !link.closest(".kpi-jump") && !link.classList.contains("vl-tally-ledger-pick") && link.dataset.vendor) {
      e.preventDefault();
      openVendorLedger(link.dataset.vendor);
    }
  });

  // Initial empty KPIs (0s, never hardcoded demo numbers)
  el("kpi-grid").innerHTML = [
    "Total SafeXpress Vendors",
    "Total Assetmax Vendors",
    "AI Matched Vendors",
    "Pending Verification",
    "Unmatched Vendors",
    "SafeXpress Outstanding",
    "Assetmax Outstanding",
    "Net Difference",
  ]
    .map(
      (lbl) => `
      <div class="kpi-card">
        <div class="kpi-label">${lbl}</div>
        <div class="kpi-value">0</div>
        <div class="kpi-sub">Awaiting upload</div>
      </div>`
    )
    .join("");

  // Payment Master (TallyPrime Bank Ledger)
  let _pmData = null;
  let _pmVtypeFilter = "all";

  const _PM_MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const _parsePmMonthKey = (dateStr) => {
    const s = String(dateStr || "").trim();
    if (!s) return null;
    // Matches "2-Dec-26", "02-Dec-2026", "2 Dec 26"
    let m = s.match(/^(\d{1,2})[-\s/]([A-Za-z]{3})[-\s/](\d{2,4})$/);
    if (m) {
      const mIdx = _PM_MONTH_NAMES.findIndex((x) => x.toLowerCase() === m[2].toLowerCase());
      if (mIdx >= 0) {
        const yr = m[3].length === 2 ? 2000 + Number(m[3]) : Number(m[3]);
        return `${yr}-${String(mIdx + 1).padStart(2, "0")}`;
      }
    }
    // Matches "YYYY-MM-DD"
    m = s.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
    if (m) {
      return `${m[1]}-${String(Number(m[2])).padStart(2, "0")}`;
    }
    // Matches "DD-MM-YYYY" or "DD/MM/YYYY"
    m = s.match(/^(\d{1,2})[-/](\d{1,2})[-/](\d{2,4})$/);
    if (m) {
      const yr = m[3].length === 2 ? 2000 + Number(m[3]) : Number(m[3]);
      return `${yr}-${String(Number(m[2])).padStart(2, "0")}`;
    }
    return null;
  };

  const populatePaymentMasterMonths = () => {
    const sel = el("pm-month-filter");
    if (!sel) return;
    const prev = sel.value || "all";
    const counts = new Map();
    ((_pmData && _pmData.vouchers) || []).forEach((v) => {
      const key = _parsePmMonthKey(v.date);
      if (key) counts.set(key, (counts.get(key) || 0) + 1);
    });
    const keys = Array.from(counts.keys()).sort();
    sel.innerHTML = `<option value="all">All Months (${((_pmData && _pmData.vouchers) || []).length})</option>` +
      keys.map((k) => {
        const [yr, mo] = k.split("-");
        const label = `${_PM_MONTH_NAMES[Number(mo) - 1] || mo} ${yr} (${counts.get(k)})`;
        return `<option value="${k}">${escapeHtml(label)}</option>`;
      }).join("");
    sel.value = keys.includes(prev) ? prev : "all";
  };

  const renderPaymentMasterTable = () => {
    const tbody = el("pm-tbody");
    if (!tbody) return;
    if (!_pmData || !(_pmData.vouchers || []).length) {
      tbody.innerHTML = `<tr><td colspan="7" class="center">No vouchers found for ${escapeHtml((_pmData && _pmData.ledger_name) || "Axis Bank Ltd ( Corporate Office )")}.</td></tr>`;
      return;
    }
    const vtypeMatches = (vt, filter) => {
      if (filter === "all") return true;
      const low = String(vt || "").toLowerCase();
      const f = filter.toLowerCase();
      if (f === "payment") return low === "payment" || low === "pymt";
      if (f === "receipt") return low === "receipt" || low === "rcpt";
      if (f === "contra") return low === "contra" || low === "cont";
      return low === f;
    };

    const q = (el("pm-search") ? el("pm-search").value.trim().toLowerCase() : "");
    const monthFilter = el("pm-month-filter")?.value || "all";
    const filtered = _pmData.vouchers.filter((v) => {
      if (!vtypeMatches(v.voucher_type, _pmVtypeFilter)) {
        return false;
      }
      if (monthFilter !== "all" && _parsePmMonthKey(v.date) !== monthFilter) {
        return false;
      }
      if (q) {
        const blob = `${v.date || ""} ${v.voucher_type || ""} ${v.voucher_no || ""} ${v.particulars || ""}`.toLowerCase();
        if (!blob.includes(q)) return false;
      }
      return true;
    });
    const isFiltered = monthFilter !== "all" || _pmVtypeFilter !== "all" || Boolean(q);
    if (el("pm-kpi-dr")) {
      const drSum = isFiltered ? filtered.reduce((acc, v) => acc + (Number(v.debit) || 0), 0) : _pmData.total_debit;
      el("pm-kpi-dr").textContent = `₹${fmtAmount(drSum)}`;
    }
    if (el("pm-kpi-cr")) {
      const crSum = isFiltered ? filtered.reduce((acc, v) => acc + (Number(v.credit) || 0), 0) : _pmData.total_credit;
      el("pm-kpi-cr").textContent = `₹${fmtAmount(crSum)}`;
    }
    if (el("pm-kpi-count")) {
      el("pm-kpi-count").textContent = `${filtered.length} of ${_pmData.voucher_count || _pmData.vouchers.length} voucher(s)`;
    }

    tbody.innerHTML = filtered.length
      ? filtered
          .map(
            (v, idx) => `
          <tr>
            <td class="center">${idx + 1}</td>
            <td>${escapeHtml(v.date || "—")}</td>
            <td><span class="badge ${vtypeMatches(v.voucher_type, "payment") ? "badge-missing-sx" : "badge-matched"}">${escapeHtml(v.voucher_type || "—")}</span></td>
            <td>${escapeHtml(v.voucher_no || "—")}</td>
            <td><span class="vendor-link pm-vendor-jump" data-vendor="${escapeHtml(v.particulars || "")}">${escapeHtml(v.particulars || "—")}</span></td>
            <td class="right">${fmtAmount(v.debit)}</td>
            <td class="right"><strong>${fmtAmount(v.credit)}</strong></td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="7" class="center">No vouchers match the current search/filter.</td></tr>`;
  };

  if (el("pm-tbody")) {
    el("pm-tbody").addEventListener("click", (ev) => {
      const link = ev.target.closest(".pm-vendor-jump");
      if (link && link.dataset.vendor) {
        openVendorLedger(link.dataset.vendor);
      }
    });
  }

  document.querySelectorAll(".pm-type-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".pm-type-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      _pmVtypeFilter = pill.dataset.vtype || "all";
      renderPaymentMasterTable();
    });
  });

  if (el("pm-search")) {
    el("pm-search").addEventListener("input", renderPaymentMasterTable);
  }
  if (el("pm-month-filter")) {
    el("pm-month-filter").addEventListener("change", renderPaymentMasterTable);
  }

  document.querySelectorAll(".pm-fy-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".pm-fy-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      if (el("pm-from-date")) el("pm-from-date").value = btn.dataset.from || "";
      if (el("pm-to-date")) el("pm-to-date").value = btn.dataset.to || "";
      if (el("pm-fetch-btn")) el("pm-fetch-btn").click();
    });
  });

  if (el("pm-fetch-all-banks")) {
    el("pm-fetch-all-banks").addEventListener("click", async () => {
      const btn = el("pm-fetch-all-banks");
      const tallyUrl = (el("pm-tally-url")?.value || el("tally-url")?.value || "http://localhost:9000").trim();
      const companyName = (el("pm-tally-company")?.value || el("tally-company")?.value || "").trim();
      const fromDate = el("pm-from-date")?.value || "";
      const toDate = el("pm-to-date")?.value || "";
      btn.disabled = true;
      btn.textContent = "Fetching All Banks...";
      hideError();
      try {
        const qs = new URLSearchParams({ tally_url: tallyUrl, company_name: companyName, from_date: fromDate, to_date: toDate });
        const res = await fetch(`/api/payment-master/tally-banks?${qs.toString()}`);
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to fetch TallyPrime bank accounts.");
        const wrap = el("pm-all-banks-wrap");
        const tbody = el("pm-all-banks-tbody");
        if (el("pm-all-banks-meta")) {
          el("pm-all-banks-meta").textContent = `${data.bank_count || 0} bank(s) | Total Closing: ₹${fmtAmount(data.total_closing || 0)}`;
        }
        const pmSel = el("pm-ledger-name");
        if (pmSel && (data.banks || []).length) {
          const prev = pmSel.value;
          pmSel.innerHTML = data.banks
            .map((b) => `<option value="${escapeHtml(b.ledger_name)}">${escapeHtml(b.ledger_name)}</option>`)
            .join("");
          if (prev && Array.from(pmSel.options).some((o) => o.value === prev)) {
            pmSel.value = prev;
          }
        }
        if (wrap && tbody) {
          wrap.classList.remove("hidden");
          tbody.innerHTML = (data.banks || []).length
            ? data.banks
                .map(
                  (b, i) => `
                <tr>
                  <td class="center">${i + 1}</td>
                  <td><span class="vendor-link pm-bank-select-row" data-bank="${escapeHtml(b.ledger_name)}">${escapeHtml(b.ledger_name)}</span></td>
                  <td>${escapeHtml(b.parent || "Bank Accounts")}</td>
                  <td class="right">${fmtAmount(b.opening_balance)}</td>
                  <td class="right"><strong>${fmtAmount(b.closing_balance)}</strong></td>
                </tr>`
                )
                .join("")
            : `<tr><td colspan="5" class="center">No Bank Accounts ledgers found in TallyPrime.</td></tr>`;
        }
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Fetch All Bank Ledgers";
      }
    });
  }

  if (el("pm-ledger-name")) {
    el("pm-ledger-name").addEventListener("change", () => {
      const bName = el("pm-ledger-name").value;
      if (el("pm-kpi-ledger")) el("pm-kpi-ledger").textContent = bName;
      if (el("pm-fetch-btn")) el("pm-fetch-btn").click();
    });
  }

  if (el("pm-all-banks-tbody")) {
    el("pm-all-banks-tbody").addEventListener("click", (ev) => {
      const link = ev.target.closest(".pm-bank-select-row");
      if (link && link.dataset.bank) {
        ev.preventDefault();
        ev.stopPropagation();
        const bName = link.dataset.bank;
        const pmSel = el("pm-ledger-name");
        if (pmSel) {
          if (!Array.from(pmSel.options).some((o) => o.value === bName)) {
            const opt = document.createElement("option");
            opt.value = bName;
            opt.textContent = bName;
            pmSel.appendChild(opt);
          }
          pmSel.value = bName;
        }
        if (el("pm-kpi-ledger")) el("pm-kpi-ledger").textContent = bName;
        if (el("pm-fetch-btn")) el("pm-fetch-btn").click();
      }
    });
  }

  if (el("pm-fetch-btn")) {
    el("pm-fetch-btn").addEventListener("click", async () => {
      const btn = el("pm-fetch-btn");
      const ledgerName = (el("pm-ledger-name")?.value || "Axis Bank Ltd ( Corporate Office )").trim();
      const tallyUrl = (el("pm-tally-url")?.value || el("tally-url")?.value || "http://localhost:9000").trim();
      const companyName = (el("pm-tally-company")?.value || el("tally-company")?.value || "").trim();
      const fromDate = el("pm-from-date")?.value || "";
      const toDate = el("pm-to-date")?.value || "";

      btn.disabled = true;
      btn.textContent = "Fetching from TallyPrime...";
      if (el("pm-kpi-status")) el("pm-kpi-status").textContent = "Connecting to TallyPrime...";
      hideError();

      try {
        const qs = new URLSearchParams({
          ledger_name: ledgerName,
          tally_url: tallyUrl,
          company_name: companyName,
          from_date: fromDate,
          to_date: toDate,
        });
        const ac = new AbortController();
        const timer = setTimeout(() => ac.abort(), 45000);
        const res = await fetch(`/api/payment-master/tally-bank?${qs.toString()}`, { signal: ac.signal });
        clearTimeout(timer);
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to fetch bank ledger from TallyPrime.");

        _pmData = data;
        if (el("pm-kpi-ledger")) el("pm-kpi-ledger").textContent = data.ledger_name || ledgerName;
        if (el("pm-kpi-status")) {
          if (data.cached) {
            const ts = data.cache_saved_at ? data.cache_saved_at.slice(0, 16).replace("T", " ") : "saved";
            el("pm-kpi-status").textContent = `Offline Cache (${ts}) — TallyPrime offline/busy`;
            el("pm-kpi-status").style.color = "#b45309";
          } else {
            el("pm-kpi-status").textContent = `Live from TallyPrime${data.company_name ? ` (${data.company_name})` : ""}`;
            el("pm-kpi-status").style.color = "";
          }
        }
        if (el("pm-kpi-dr")) el("pm-kpi-dr").textContent = `₹${fmtAmount(data.total_debit)}`;
        if (el("pm-kpi-cr")) el("pm-kpi-cr").textContent = `₹${fmtAmount(data.total_credit)}`;
        if (el("pm-kpi-closing")) el("pm-kpi-closing").textContent = `₹${fmtAmount(data.closing_balance)}`;
        if (el("pm-kpi-count")) el("pm-kpi-count").textContent = `${data.voucher_count || 0} voucher(s)`;
        if (el("pm-download-btn")) el("pm-download-btn").classList.remove("hidden");
        if (el("pm-save-btn")) el("pm-save-btn").classList.remove("hidden");
        if (el("btn-header-save-data")) el("btn-header-save-data").classList.remove("hidden");
        populatePaymentMasterMonths();
        renderPaymentMasterTable();
      } catch (err) {
        const msg = err.name === "AbortError"
          ? "TallyPrime request timed out — try a single Financial Year (e.g. FY 2026-27) or check TallyPrime."
          : err.message;
        if (el("pm-kpi-status")) {
          el("pm-kpi-status").textContent = msg;
          el("pm-kpi-status").style.color = "#b91c1c";
        }
        showError(msg);
      } finally {
        btn.disabled = false;
        btn.textContent = "Fetch from TallyPrime";
      }
    });
  }

  if (el("pm-upload-btn")) {
    el("pm-upload-btn").addEventListener("click", async () => {
      const fInput = el("pm-upload-file");
      if (!fInput || !fInput.files.length) {
        showError("Please choose an Excel/CSV payment bank file first.");
        return;
      }
      const btn = el("pm-upload-btn");
      const ledgerName = (el("pm-ledger-name")?.value || "Uploaded Payment Bank").trim();
      btn.disabled = true;
      btn.textContent = "Uploading...";
      hideError();

      try {
        const fd = new FormData();
        fd.append("file", fInput.files[0]);
        fd.append("ledger_name", ledgerName);
        const res = await fetch("/api/payment-master/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Payment bank upload failed.");

        _pmData = data;
        fInput.value = "";
        if (el("pm-kpi-ledger")) el("pm-kpi-ledger").textContent = data.ledger_name || ledgerName;
        const opText = data.opening_balance != null ? ` | Opening: ₹${fmtAmount(data.opening_balance)}` : "";
        if (el("pm-kpi-status")) el("pm-kpi-status").textContent = `${data.company_name || "Uploaded file"}${opText}`;
        if (el("pm-kpi-dr")) el("pm-kpi-dr").textContent = `₹${fmtAmount(data.total_debit)}`;
        if (el("pm-kpi-cr")) el("pm-kpi-cr").textContent = `₹${fmtAmount(data.total_credit)}`;
        if (el("pm-kpi-closing")) el("pm-kpi-closing").textContent = `₹${fmtAmount(data.closing_balance)}`;
        if (el("pm-kpi-count")) el("pm-kpi-count").textContent = `${data.voucher_count || 0} voucher(s)`;
        if (el("pm-download-btn")) el("pm-download-btn").classList.remove("hidden");
        if (el("pm-save-btn")) el("pm-save-btn").classList.remove("hidden");
        if (el("btn-header-save-data")) el("btn-header-save-data").classList.remove("hidden");
        populatePaymentMasterMonths();
        renderPaymentMasterTable();
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Upload Payment Bank";
      }
    });
  }

  // Cashflow Report (Axis Bank + TDS on Contractor + TDS U/s 194Q@0.10%)
  let _cfData = null;
  let _cfActiveTab = "pagewise";
  let _cfPage = 1;

  const cfMonthLabel = (dateStr) => {
    const dt = parseLedgerDateObj(dateStr);
    if (!dt) return { key: "Unspecified", sort: "9999-99" };
    const names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return {
      key: `${names[dt.m] || dt.m}-${dt.y}`,
      sort: `${dt.y}-${String(dt.m).padStart(2, "0")}`,
    };
  };

  const cfClassifySource = (src) => {
    const low = String(src || "").toLowerCase();
    if (low.includes("194q")) return "tdsq";
    if (low.includes("prof")) return "tdsp";
    if (low.includes("contractor") || low.includes("tds")) return "tdsc";
    return "bank";
  };

  const getFilteredCashflowVouchers = () => {
    if (!_cfData) return [];
    const srcFilter = el("cf-source-filter")?.value || "all";
    const stFilter = el("cf-state-filter")?.value || "all";
    const monthFilter = el("cf-month-filter")?.value || "all";
    const q = (el("cf-search")?.value || "").trim().toLowerCase();
    return (_cfData.vouchers || []).filter((v) => {
      if (srcFilter !== "all" && cfClassifySource(v.source_ledger) !== srcFilter) return false;
      if (stFilter !== "all" && (v.state || "Unspecified") !== stFilter) return false;
      if (monthFilter !== "all" && cfMonthLabel(v.date).sort !== monthFilter) return false;
      if (q) {
        const ml = cfMonthLabel(v.date).key;
        const blob = `${v.date || ""} ${ml} ${v.source_ledger || ""} ${v.voucher_type || ""} ${v.particulars || ""} ${v.state || ""}`.toLowerCase();
        if (!blob.includes(q)) return false;
      }
      return true;
    });
  };

  const renderCashflowView = () => {
    const rows = getFilteredCashflowVouchers();

    // 1. Pagewise
    const pageSize = Number(el("cf-page-size")?.value || 50);
    const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
    if (_cfPage > totalPages) _cfPage = totalPages;
    if (_cfPage < 1) _cfPage = 1;
    const startIdx = (_cfPage - 1) * pageSize;
    const pageRows = rows.slice(startIdx, startIdx + pageSize);

    if (el("cf-page-meta")) {
      el("cf-page-meta").textContent = `Page ${_cfPage} of ${totalPages} (${rows.length} record(s))`;
    }
    if (el("cf-prev-page")) el("cf-prev-page").disabled = _cfPage <= 1;
    if (el("cf-next-page")) el("cf-next-page").disabled = _cfPage >= totalPages;

    const pwBody = el("cf-pagewise-tbody");
    if (pwBody) {
      pwBody.innerHTML = pageRows.length
        ? pageRows
            .map((v, i) => {
              const ml = cfMonthLabel(v.date).key;
              const cls = cfClassifySource(v.source_ledger);
              const badgeCls = cls === "bank" ? "badge-missing-am" : cls === "tdsc" ? "badge-mismatch" : "badge-matched";
              return `
            <tr>
              <td class="center">${startIdx + i + 1}</td>
              <td>${escapeHtml(v.date || "—")}</td>
              <td>${escapeHtml(ml)}</td>
              <td><span class="badge ${badgeCls}">${escapeHtml(v.source_ledger)}</span></td>
              <td>${escapeHtml(v.voucher_type || "—")}</td>
              <td><span class="vendor-link cf-vendor-jump" data-vendor="${escapeHtml(v.particulars || "")}">${escapeHtml(v.particulars || "—")}</span></td>
              <td>${escapeHtml(v.state || "Unspecified")}</td>
              <td class="right">${fmtAmount(v.debit)}</td>
              <td class="right"><strong>${fmtAmount(v.credit)}</strong></td>
            </tr>`;
            })
            .join("")
        : `<tr><td colspan="9" class="center">No Cashflow records match the selected filters.</td></tr>`;
    }

    // 2. Monthwise
    const byMonth = {};
    rows.forEach((v) => {
      const ml = cfMonthLabel(v.date);
      if (!byMonth[ml.key]) {
        byMonth[ml.key] = { month: ml.key, sort: ml.sort, count: 0, bank: 0, tdsc: 0, tdsq: 0, dr: 0, cr: 0 };
      }
      const b = byMonth[ml.key];
      b.count += 1;
      const dr = Number(v.debit || 0);
      const cr = Number(v.credit || 0);
      b.dr += dr;
      b.cr += cr;
      const cls = cfClassifySource(v.source_ledger);
      b[cls] += cr - dr;
    });
    const mArr = Object.values(byMonth).sort((a, b) => a.sort.localeCompare(b.sort));
    const mwBody = el("cf-monthwise-tbody");
    if (mwBody) {
      mwBody.innerHTML = mArr.length
        ? mArr
            .map(
              (b, i) => `
          <tr>
            <td class="center">${i + 1}</td>
            <td><strong>${escapeHtml(b.month)}</strong></td>
            <td class="center">${b.count}</td>
            <td class="right">${fmtAmount(b.bank)}</td>
            <td class="right">${fmtAmount(b.tdsc)}</td>
            <td class="right">${fmtAmount(b.tdsq)}</td>
            <td class="right">${fmtAmount(b.dr)}</td>
            <td class="right"><strong>${fmtAmount(b.cr)}</strong></td>
            <td class="right">${fmtAmount(b.dr - b.cr)}</td>
          </tr>`
            )
            .join("")
        : `<tr><td colspan="9" class="center">No monthwise data available.</td></tr>`;
    }

    // 3. Vendorwise
    const byVendor = {};
    rows.forEach((v) => {
      const vn = (v.particulars || "Unspecified").trim() || "Unspecified";
      if (!byVendor[vn]) {
        byVendor[vn] = { vendor: vn, state: v.state || "Unspecified", count: 0, bank: 0, tdsc: 0, tdsq: 0, dr: 0, cr: 0 };
      }
      const b = byVendor[vn];
      b.count += 1;
      const dr = Number(v.debit || 0);
      const cr = Number(v.credit || 0);
      b.dr += dr;
      b.cr += cr;
      const cls = cfClassifySource(v.source_ledger);
      b[cls] += cr - dr;
    });
    const vArr = Object.values(byVendor).sort((a, b) => b.cr - a.cr);
    const vwBody = el("cf-vendorwise-tbody");
    if (vwBody) {
      vwBody.innerHTML = vArr.length
        ? vArr
            .map(
              (b, i) => `
          <tr>
            <td class="center">${i + 1}</td>
            <td><span class="vendor-link cf-vendor-jump" data-vendor="${escapeHtml(b.vendor)}">${escapeHtml(b.vendor)}</span></td>
            <td class="right">${fmtAmount(b.bank)}</td>
            <td class="right">${fmtAmount(b.tdsc)}</td>
            <td class="right">${fmtAmount(b.tdsq)}</td>
            <td class="right">${fmtAmount(b.dr)}</td>
            <td class="right"><strong>${fmtAmount(b.cr)}</strong></td>
          </tr>`
            )
            .join("")
        : `<tr><td colspan="7" class="center">No vendorwise data available.</td></tr>`;
    }

    // 4. Statewise
    const byState = {};
    rows.forEach((v) => {
      const st = (v.state || "Unspecified").trim() || "Unspecified";
      if (!byState[st]) {
        byState[st] = { state: st, vendors: new Set(), count: 0, bank: 0, tdsc: 0, tdsq: 0, dr: 0, cr: 0 };
      }
      const b = byState[st];
      b.count += 1;
      b.vendors.add((v.particulars || "").trim());
      const dr = Number(v.debit || 0);
      const cr = Number(v.credit || 0);
      b.dr += dr;
      b.cr += cr;
      const cls = cfClassifySource(v.source_ledger);
      b[cls] += cr - dr;
    });
    const sArr = Object.values(byState).sort((a, b) => b.cr - a.cr);
    const swBody = el("cf-statewise-tbody");
    if (swBody) {
      swBody.innerHTML = sArr.length
        ? sArr
            .map(
              (b, i) => `
          <tr>
            <td class="center">${i + 1}</td>
            <td><strong>${escapeHtml(b.state)}</strong></td>
            <td class="right">${fmtAmount(b.bank)}</td>
            <td class="right">${fmtAmount(b.tdsc)}</td>
            <td class="right">${fmtAmount(b.tdsq)}</td>
            <td class="right">${fmtAmount(b.dr)}</td>
            <td class="right"><strong>${fmtAmount(b.cr)}</strong></td>
            <td class="right">${fmtAmount(b.dr - b.cr)}</td>
          </tr>`
            )
            .join("")
        : `<tr><td colspan="8" class="center">No statewise data available.</td></tr>`;
    }

    // Build sorted month columns for Vendorwise+Monthly and Statewise+Monthly
    const mColsMap = new Map();
    rows.forEach((v) => {
      const m = cfMonthLabel(v.date);
      if (m.sort && m.sort !== "0000-00" && !mColsMap.has(m.sort)) {
        mColsMap.set(m.sort, m.key);
      }
    });
    const mCols = Array.from(mColsMap.entries())
      .sort((a, b) => a[0].localeCompare(b[0]))
      .map(([sort, key]) => ({ sort, key }));

    // 5. Vendorwise + Monthly Columns
    const vmHead = el("cf-vm-thead");
    const vmBody = el("cf-vm-tbody");
    if (vmHead && vmBody) {
      vmHead.innerHTML = `<tr>
        <th class="center">Sr. No.</th>
        <th>Vendor / Particulars</th>
        ${mCols.map((m) => `<th class="right">${escapeHtml(m.key)} (₹)</th>`).join("")}
        <th class="right">Grand Total (₹)</th>
      </tr>`;

      const vmMap = new Map();
      const vmColTotals = new Map();
      let vmGrand = 0;
      rows.forEach((v) => {
        const vend = v.particulars || "Unspecified";
        const m = cfMonthLabel(v.date);
        const amt = Number(v.credit) || 0;
        if (!vmMap.has(vend)) {
          vmMap.set(vend, { vendor: vend, months: new Map(), total: 0 });
        }
        const b = vmMap.get(vend);
        b.total += amt;
        vmGrand += amt;
        if (m.sort && m.sort !== "0000-00") {
          b.months.set(m.sort, (b.months.get(m.sort) || 0) + amt);
          vmColTotals.set(m.sort, (vmColTotals.get(m.sort) || 0) + amt);
        }
      });
      const vmRows = Array.from(vmMap.values()).sort((a, b) => Math.abs(b.total) - Math.abs(a.total));
      vmBody.innerHTML = vmRows.length
        ? vmRows
            .map(
              (b, i) => `
          <tr>
            <td class="center">${i + 1}</td>
            <td><span class="vendor-link cf-vendor-jump" data-vendor="${escapeHtml(b.vendor)}">${escapeHtml(b.vendor)}</span></td>
            ${mCols.map((m) => `<td class="right">${fmtAmount(b.months.get(m.sort) || 0)}</td>`).join("")}
            <td class="right"><strong>${fmtAmount(b.total)}</strong></td>
          </tr>`
            )
            .join("") +
          `<tr class="totals-row">
            <td class="center">—</td>
            <td><strong>Grand Total (${vmRows.length} vendors)</strong></td>
            ${mCols.map((m) => `<td class="right"><strong>${fmtAmount(vmColTotals.get(m.sort) || 0)}</strong></td>`).join("")}
            <td class="right"><strong>${fmtAmount(vmGrand)}</strong></td>
          </tr>`
        : `<tr><td colspan="${3 + mCols.length}" class="center">No vendorwise monthly data available.</td></tr>`;
    }

    // 6. Statewise + City + Monthly Pivot (Excel Pivot Format)
    const smHead = el("cf-sm-thead");
    const smBody = el("cf-sm-tbody");
    if (smHead && smBody) {
      const fmtCellOpt = (val) => (Math.abs(val) > 0.005 ? `₹${fmtAmount(val)}` : "");
      const inferCity = (v) => {
        if (v.voucher_no && String(v.voucher_no).trim()) return String(v.voucher_no).trim();
        if (v.city && v.city !== "General") return v.city;
        const p = String(v.particulars || "").trim();
        const m = p.match(/[-–]\s*([A-Za-z][A-Za-z\s]{2,25})$/);
        if (m && !/^(pvt ltd|private limited|ltd|llp|emd|retention|india)$/i.test(m[1].trim())) {
          return m[1].trim();
        }
        return v.city || "General";
      };

      smHead.innerHTML = `<tr>
        <th style="min-width:170px;">State</th>
        <th style="min-width:150px;">City</th>
        ${mCols.map((m) => `<th class="right">${escapeHtml(m.key)}</th>`).join("")}
        <th class="right">Grand Total</th>
      </tr>`;

      const stateGroups = new Map();
      const smColTotals = new Map();
      let smGrand = 0;
      rows.forEach((v) => {
        const st = v.state || "Unspecified";
        const ct = inferCity(v);
        const m = cfMonthLabel(v.date);
        const amt = Number(v.credit) || 0;
        if (!stateGroups.has(st)) {
          stateGroups.set(st, { state: st, cities: new Map(), months: new Map(), total: 0 });
        }
        const sg = stateGroups.get(st);
        sg.total += amt;
        smGrand += amt;
        if (!sg.cities.has(ct)) {
          sg.cities.set(ct, { city: ct, months: new Map(), total: 0 });
        }
        const cg = sg.cities.get(ct);
        cg.total += amt;
        if (m.sort && m.sort !== "0000-00") {
          sg.months.set(m.sort, (sg.months.get(m.sort) || 0) + amt);
          cg.months.set(m.sort, (cg.months.get(m.sort) || 0) + amt);
          smColTotals.set(m.sort, (smColTotals.get(m.sort) || 0) + amt);
        }
      });

      const sortedStates = Array.from(stateGroups.values()).sort((a, b) => a.state.localeCompare(b.state));
      if (!sortedStates.length) {
        smBody.innerHTML = `<tr><td colspan="${3 + mCols.length}" class="center">No statewise monthly data available.</td></tr>`;
      } else {
        let html = "";
        sortedStates.forEach((sg, sIdx) => {
          const cities = Array.from(sg.cities.values()).sort((a, b) => a.city.localeCompare(b.city));
          const grpCls = `cf-sm-grp-${sIdx}`;
          cities.forEach((cg, cIdx) => {
            const stateCell = cIdx === 0
              ? `<td style="background:#64748b;color:#fff;font-weight:700;cursor:pointer;" class="cf-sm-toggle" data-grp="${grpCls}">[−] ${escapeHtml(sg.state)}</td>`
              : `<td style="background:#94a3b8;" class="${grpCls}"></td>`;
            html += `<tr class="${cIdx > 0 ? grpCls : ""}">
              ${stateCell}
              <td>${escapeHtml(cg.city)}</td>
              ${mCols.map((m) => `<td class="right">${fmtCellOpt(cg.months.get(m.sort) || 0)}</td>`).join("")}
              <td class="right"><strong>${fmtCellOpt(cg.total)}</strong></td>
            </tr>`;
          });
          html += `<tr style="background:#64748b;color:#fff;font-weight:700;">
            <td>${escapeHtml(sg.state)} Total</td>
            <td></td>
            ${mCols.map((m) => `<td class="right">${fmtCellOpt(sg.months.get(m.sort) || 0)}</td>`).join("")}
            <td class="right">${fmtCellOpt(sg.total)}</td>
          </tr>`;
        });
        html += `<tr class="totals-row">
          <td><strong>Grand Total</strong></td>
          <td></td>
          ${mCols.map((m) => `<td class="right"><strong>${fmtCellOpt(smColTotals.get(m.sort) || 0)}</strong></td>`).join("")}
          <td class="right"><strong>₹${fmtAmount(smGrand)}</strong></td>
        </tr>`;
        smBody.innerHTML = html;

        smBody.querySelectorAll(".cf-sm-toggle").forEach((cell) => {
          cell.addEventListener("click", () => {
            const grp = cell.dataset.grp;
            const collapsed = cell.textContent.startsWith("[+]");
            cell.textContent = (collapsed ? "[−] " : "[+] ") + cell.textContent.slice(4);
            smBody.querySelectorAll(`tr.${grp}`).forEach((tr) => {
              tr.style.display = collapsed ? "" : "none";
            });
          });
        });
      }
    }
  };

  let _cfPopupTab = "vendor-monthly";
  const openCashflowPopup = (tabKey) => {
    _cfPopupTab = tabKey || "vendor-monthly";
    const panel = el(`cf-panel-${tabKey}`);
    const modal = el("cf-popup-modal");
    const body = el("cf-popup-body");
    const title = el("cf-popup-title");
    if (!panel || !modal || !body) return;
    const tabLabels = {
      pagewise: "Pagewise Transactions",
      monthwise: "Monthwise Cashflow",
      vendorwise: "Vendorwise Cashflow",
      statewise: "Statewise Cashflow",
      "vendor-monthly": "Vendorwise + Monthly Pivot",
      "state-monthly": "Statewise + Monthly (State → City Pivot)",
    };
    if (title) title.textContent = `Cashflow Report — ${tabLabels[tabKey] || tabKey}`;
    body.innerHTML = panel.innerHTML;
    const wrap = body.querySelector(".table-wrap");
    if (wrap) {
      wrap.style.maxHeight = "72vh";
      wrap.style.overflow = "auto";
    }
    body.querySelectorAll(".cf-sm-toggle").forEach((cell) => {
      cell.addEventListener("click", () => {
        const grp = cell.dataset.grp;
        const collapsed = cell.textContent.startsWith("[+]");
        cell.textContent = (collapsed ? "[−] " : "[+] ") + cell.textContent.slice(4);
        body.querySelectorAll(`tr.${grp}`).forEach((tr) => {
          tr.style.display = collapsed ? "" : "none";
        });
      });
    });
    body.addEventListener("click", (ev) => {
      const link = ev.target.closest(".cf-vendor-jump");
      if (link && link.dataset.vendor) {
        modal.classList.add("hidden");
        openVendorLedger(link.dataset.vendor);
      }
    });
    modal.classList.remove("hidden");
  };

  document.querySelectorAll(".cf-tab-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".cf-tab-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      _cfActiveTab = pill.dataset.cftab || "pagewise";
      ["pagewise", "monthwise", "vendorwise", "statewise", "vendor-monthly", "state-monthly"].forEach((t) => {
        el(`cf-panel-${t}`)?.classList.toggle("hidden", t !== _cfActiveTab);
      });
      renderCashflowView();
      openCashflowPopup(_cfActiveTab);
    });
  });
  ["cf-popup-close", "cf-popup-ok"].forEach((id) => {
    if (el(id)) {
      el(id).addEventListener("click", () => {
        if (el("cf-popup-modal")) el("cf-popup-modal").classList.add("hidden");
      });
    }
  });
  if (el("cf-popup-download")) {
    el("cf-popup-download").addEventListener("click", () => {
      window.open(`/api/cashflow/download-view?tab=${encodeURIComponent(_cfPopupTab)}`, "_blank", "noopener");
    });
  }
  const renderCfSnapshots = (snapshots, activeId = "") => {
    const sel = el("cf-snapshot-select");
    if (!sel) return;
    const list = Array.isArray(snapshots) ? snapshots : [];
    sel.innerHTML = `<option value="">Latest Saved Cashflow</option>` + list.map((s) => {
      const label = `${s.report_date} | ${s.from_date || ""} to ${s.to_date || ""} (${s.voucher_count} vch | ₹${fmtAmount(s.total_credit || 0)})`;
      return `<option value="${escapeHtml(s.snapshot_id)}" ${s.snapshot_id === activeId ? "selected" : ""}>${escapeHtml(label)}</option>`;
    }).join("");
  };
  const loadCfSnapshots = async (activeId = "") => {
    try {
      const res = await fetch("/api/cashflow/snapshots");
      const data = await res.json();
      if (res.ok && data.snapshots) renderCfSnapshots(data.snapshots, activeId);
    } catch (_) {}
  };
  if (el("cf-snap-date") && !el("cf-snap-date").value) {
    el("cf-snap-date").value = new Date().toISOString().slice(0, 10);
  }
  loadCfSnapshots();

  if (el("cf-snapshot-load-btn")) {
    el("cf-snapshot-load-btn").addEventListener("click", async () => {
      const sid = el("cf-snapshot-select")?.value || "";
      try {
        const url = sid ? `/api/cashflow/snapshots/${encodeURIComponent(sid)}` : "/api/cashflow/saved";
        const res = await fetch(url);
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to load Cashflow snapshot.");
        if (data.vouchers) {
          _cfData = data;
          if (el("cf-download-btn")) el("cf-download-btn").classList.remove("hidden");
          if (el("cf-save-btn")) el("cf-save-btn").classList.remove("hidden");
          renderCashflowView();
          if (data.snapshots) renderCfSnapshots(data.snapshots, sid);
          if (typeof showAutoSaveToast === "function") showAutoSaveToast("Cashflow snapshot loaded ✓");
        }
      } catch (err) {
        showError(err.message);
      }
    });
  }
  if (el("cf-snapshot-save-btn")) {
    el("cf-snapshot-save-btn").addEventListener("click", async () => {
      const dt = el("cf-snap-date")?.value || new Date().toISOString().slice(0, 10);
      try {
        const res = await fetch(`/api/cashflow/snapshots/save?report_date=${encodeURIComponent(dt)}`, { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to save Cashflow snapshot.");
        if (data.snapshots) renderCfSnapshots(data.snapshots, data.snapshot?.snapshot_id || "");
        if (typeof showAutoSaveToast === "function") showAutoSaveToast(`Cashflow snapshot saved (${dt}) ✓`);
      } catch (err) {
        showError(err.message);
      }
    });
  }
  if (el("cf-snapshot-del-btn")) {
    el("cf-snapshot-del-btn").addEventListener("click", async () => {
      const sid = el("cf-snapshot-select")?.value || "";
      if (!sid) return;
      try {
        const res = await fetch(`/api/cashflow/snapshots/${encodeURIComponent(sid)}`, { method: "DELETE" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to delete Cashflow snapshot.");
        renderCfSnapshots(data.snapshots || [], "");
      } catch (err) {
        showError(err.message);
      }
    });
  }

  if (el("cf-popup-print")) {
    el("cf-popup-print").addEventListener("click", () => window.print());
  }

  ["cf-source-filter", "cf-state-filter", "cf-page-size", "cf-month-filter"].forEach((id) => {
    if (el(id)) {
      el(id).addEventListener("change", () => {
        _cfPage = 1;
        renderCashflowView();
      });
    }
  });
  if (el("cf-search")) {
    el("cf-search").addEventListener("input", () => {
      _cfPage = 1;
      renderCashflowView();
    });
  }
  if (el("cf-prev-page")) {
    el("cf-prev-page").addEventListener("click", () => {
      _cfPage -= 1;
      renderCashflowView();
    });
  }
  if (el("cf-next-page")) {
    el("cf-next-page").addEventListener("click", () => {
      _cfPage += 1;
      renderCashflowView();
    });
  }
  if (el("view-cashflow")) {
    el("view-cashflow").addEventListener("click", (ev) => {
      const link = ev.target.closest(".cf-vendor-jump");
      if (link && link.dataset.vendor) {
        openVendorLedger(link.dataset.vendor);
      }
    });
  }

  document.querySelectorAll(".cf-fy-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".cf-fy-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      if (el("cf-from-date")) el("cf-from-date").value = btn.dataset.from || "";
      if (el("cf-to-date")) el("cf-to-date").value = btn.dataset.to || "";
      if (el("cf-fetch-btn")) el("cf-fetch-btn").click();
    });
  });

  if (el("cf-fetch-btn")) {
    el("cf-fetch-btn").addEventListener("click", async () => {
      const btn = el("cf-fetch-btn");
      btn.disabled = true;
      btn.textContent = "Fetching Bank + TDS...";
      hideError();

      try {
        const qs = new URLSearchParams({
          tally_url: (el("cf-tally-url")?.value || "http://127.0.0.1:9000").trim(),
          company_name: (el("cf-tally-company")?.value || "").trim(),
          bank_ledger: (el("cf-bank-ledger")?.value || "Axis Bank Ltd ( Corporate Office )").trim(),
          tds_contractor_ledger: (el("cf-tds-contractor")?.value || "TDS on Contractor").trim(),
          tds_194q_ledger: (el("cf-tds-194q")?.value || "TDS U/s 194Q@0.10%").trim(),
          tds_professional_ledger: (el("cf-tds-professional")?.value || "Tds Professional").trim(),
          from_date: el("cf-from-date")?.value || "",
          to_date: el("cf-to-date")?.value || "",
        });
        const ac = new AbortController();
        const timer = setTimeout(() => ac.abort(), 60000);
        const res = await fetch(`/api/cashflow/fetch?${qs.toString()}`, { signal: ac.signal });
        clearTimeout(timer);
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Cashflow fetch failed.");

        _cfData = data;
        _cfPage = 1;

        const sums = data.ledger_summaries || [];
        const bSum = sums[0] || {};
        const cSum = sums[1] || {};
        const qSum = sums[2] || {};
        const pSum = sums[3] || {};
        if (el("cf-kpi-bank")) el("cf-kpi-bank").textContent = `₹${fmtAmount(bSum.closing_balance || 0)}`;
        if (el("cf-kpi-bank-sub")) el("cf-kpi-bank-sub").textContent = `${bSum.voucher_count || 0} voucher(s)`;
        if (el("cf-kpi-tdsc")) el("cf-kpi-tdsc").textContent = `₹${fmtAmount(cSum.total_credit || 0)}`;
        if (el("cf-kpi-tdsc-sub")) el("cf-kpi-tdsc-sub").textContent = `${cSum.voucher_count || 0} voucher(s)`;
        if (el("cf-kpi-tdsq")) el("cf-kpi-tdsq").textContent = `₹${fmtAmount(qSum.total_credit || 0)}`;
        if (el("cf-kpi-tdsq-sub")) el("cf-kpi-tdsq-sub").textContent = `${qSum.voucher_count || 0} voucher(s)`;
        if (el("cf-kpi-tdsp")) el("cf-kpi-tdsp").textContent = `₹${fmtAmount(pSum.total_credit || 0)}`;
        if (el("cf-kpi-tdsp-sub")) el("cf-kpi-tdsp-sub").textContent = `${pSum.voucher_count || 0} voucher(s)`;
        if (el("cf-kpi-cr")) el("cf-kpi-cr").textContent = `₹${fmtAmount(data.total_credit || 0)}`;
        if (el("cf-kpi-dr-sub")) el("cf-kpi-dr-sub").textContent = `Inflow (Dr): ₹${fmtAmount(data.total_debit || 0)} | ${data.voucher_count || 0} total`;

        const stSel = el("cf-state-filter");
        if (stSel) {
          const states = Array.from(new Set((data.vouchers || []).map((v) => v.state || "Unspecified"))).sort();
          stSel.innerHTML = `<option value="all">All States</option>` + states.map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");
        }

        const moSel = el("cf-month-filter");
        if (moSel) {
          const mMap = new Map();
          (data.vouchers || []).forEach((v) => {
            const m = cfMonthLabel(v.date);
            if (m.sort && m.sort !== "0000-00") {
              const cur = mMap.get(m.sort) || { key: m.key, count: 0 };
              cur.count += 1;
              mMap.set(m.sort, cur);
            }
          });
          const sortedMonths = Array.from(mMap.entries()).sort((a, b) => a[0].localeCompare(b[0]));
          moSel.innerHTML = `<option value="all">Monthwise: All Months (${(data.vouchers || []).length})</option>` +
            sortedMonths.map(([sKey, info]) => `<option value="${escapeHtml(sKey)}">${escapeHtml(info.key)} (${info.count})</option>`).join("");
        }

        if (el("cf-download-btn")) el("cf-download-btn").classList.remove("hidden");
        if (el("cf-save-btn")) el("cf-save-btn").classList.remove("hidden");
        if (el("btn-header-save-data")) el("btn-header-save-data").classList.remove("hidden");
        renderCashflowView();

        if ((data.warnings || []).length) {
          showError(`Partial TallyPrime warning: ${data.warnings.join(" | ")}`);
        }
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Fetch Cashflow from TallyPrime";
      }
    });
  }

  // Vendor Statements (Any Format, Listed by Vendor)
  let _vsStatements = [];

  const renderVendorStatements = () => {
    const tbody = el("vs-tbody");
    if (!tbody) return;
    const q = (el("vs-search")?.value || "").trim().toLowerCase();
    const filtered = _vsStatements.filter((s) => {
      if (!q) return true;
      return `${s.vendor_name || ""} ${s.filename || ""} ${s.file_format || ""}`.toLowerCase().includes(q);
    });
    if (el("vs-count-meta")) {
      el("vs-count-meta").textContent = `${filtered.length} of ${_vsStatements.length} vendor statement(s)`;
    }
    tbody.innerHTML = filtered.length
      ? filtered
          .map((s, idx) => {
            const dtStr = s.uploaded_at ? new Date(s.uploaded_at).toLocaleString() : "—";
            return `
          <tr>
            <td class="center">${idx + 1}</td>
            <td><span class="vendor-link vs-open-modal" data-vendor="${escapeHtml(s.vendor_name)}">${escapeHtml(s.vendor_name)}</span></td>
            <td>${escapeHtml(s.filename)}</td>
            <td><span class="badge badge-missing-am">${escapeHtml(s.file_format || "FILE")}</span></td>
            <td>${escapeHtml(dtStr)}</td>
            <td class="center">${s.line_count || 0}</td>
            <td class="right">${fmtAmount(s.total_dr)}</td>
            <td class="right">${fmtAmount(s.total_cr)}</td>
            <td class="right"><strong>${fmtAmount(s.closing_balance)}</strong></td>
            <td class="center" style="white-space:nowrap;">
              ${(s.lines || []).length ? `<button class="btn btn-primary vs-view-lines" data-key="${escapeHtml(s.vendor_key)}" type="button" style="padding:4px 8px;font-size:11px;">View Lines</button>` : ""}
              <a class="btn btn-secondary" href="/api/vendor-statements/file/${encodeURIComponent(s.stored_filename || "")}" target="_blank" style="padding:4px 8px;font-size:11px;text-decoration:none;">Download</a>
              <button class="btn btn-danger vs-del-btn" data-key="${escapeHtml(s.vendor_key)}" type="button" style="padding:4px 8px;font-size:11px;">Delete</button>
            </td>
          </tr>`;
          })
          .join("")
      : `<tr><td colspan="10" class="center">No vendor statements found.</td></tr>`;
  };

  const loadVendorStatements = async () => {
    try {
      const res = await fetch("/api/vendor-statements");
      if (!res.ok) return;
      const data = await res.json();
      _vsStatements = data.statements || [];
      renderVendorStatements();
    } catch (_) {}
  };

  if (el("vs-upload-btn")) {
    el("vs-upload-btn").addEventListener("click", async () => {
      const fInput = el("vs-upload-file");
      if (!fInput || !fInput.files.length) {
        showError("Please choose a vendor statement file first.");
        return;
      }
      const btn = el("vs-upload-btn");
      btn.disabled = true;
      btn.textContent = "Uploading...";
      hideError();
      try {
        const fd = new FormData();
        fd.append("file", fInput.files[0]);
        fd.append("vendor_name", (el("vs-vendor-name")?.value || "").trim());
        const res = await fetch("/api/vendor-statements/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Vendor statement upload failed.");
        _vsStatements = data.statements || [];
        fInput.value = "";
        if (el("vs-vendor-name")) el("vs-vendor-name").value = "";
        renderVendorStatements();
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Upload Statement";
      }
    });
  }

  if (el("vs-search")) el("vs-search").addEventListener("input", renderVendorStatements);
  if (el("vs-lines-close")) el("vs-lines-close").addEventListener("click", () => el("vs-lines-card")?.classList.add("hidden"));

  if (el("vs-tbody")) {
    el("vs-tbody").addEventListener("click", async (ev) => {
      const viewBtn = ev.target.closest(".vs-view-lines");
      if (viewBtn) {
        const item = _vsStatements.find((s) => s.vendor_key === viewBtn.dataset.key);
        if (item && el("vs-lines-card") && el("vs-lines-tbody")) {
          el("vs-lines-title").textContent = `Statement Lines — ${item.vendor_name}`;
          el("vs-lines-meta").textContent = `${(item.lines || []).length} line(s) | Dr ₹${fmtAmount(item.total_dr)} | Cr ₹${fmtAmount(item.total_cr)} | Closing ₹${fmtAmount(item.closing_balance)}`;
          el("vs-lines-tbody").innerHTML = (item.lines || []).length
            ? item.lines
                .map(
                  (ln, i) => `
                <tr>
                  <td class="center">${i + 1}</td>
                  <td>${escapeHtml(ln.accounting_date || ln.invoice_date || "—")}</td>
                  <td>${escapeHtml([ln.invoice_type, ln.invoice_status].filter(Boolean).join(" / ") || "—")}</td>
                  <td>${escapeHtml(ln.invoice_number || "—")}</td>
                  <td class="right">${fmtAmount(ln.dr_val !== undefined ? ln.dr_val : ln.invoice_amount)}</td>
                  <td class="right">${fmtAmount(ln.cr_val !== undefined ? ln.cr_val : ln.applied_amount)}</td>
                  <td class="right"><strong>${fmtAmount(ln.balance_amount)}</strong></td>
                  <td>${escapeHtml(ln.description || "—")}</td>
                </tr>`
                )
                .join("")
            : `<tr><td colspan="8" class="center">Attachment stored (no tabular rows).</td></tr>`;
          el("vs-lines-card").classList.remove("hidden");
        }
        return;
      }

      const delBtn = ev.target.closest(".vs-del-btn");
      if (delBtn) {
        try {
          const res = await fetch(`/api/vendor-statements/${encodeURIComponent(delBtn.dataset.key)}`, { method: "DELETE" });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "Delete failed.");
          _vsStatements = data.statements || [];
          renderVendorStatements();
        } catch (err) {
          showError(err.message);
        }
      }
    });
  }

  // Global Sorting Buttons Everywhere (for all tables except #results-table which has its own custom sorter)
  const enableGlobalTableSorting = () => {
    const parseSortVal = (txt) => {
      const s = String(txt || "").replace(/[₹,\s]/g, "").trim();
      if (/^-?\d+(\.\d+)?$/.test(s)) return { type: "num", val: parseFloat(s) };
      const dt = parseLedgerDateObj(txt);
      if (dt) return { type: "str", val: dt.iso };
      return { type: "str", val: String(txt || "").trim().toLowerCase() };
    };

    document.querySelectorAll("table").forEach((tbl) => {
      if (tbl.id === "results-table") return;
      const thead = tbl.querySelector("thead");
      const tbody = tbl.querySelector("tbody");
      if (!thead || !tbody) return;
      const rows = Array.from(thead.querySelectorAll("tr"));
      const hdrRow = rows[rows.length - 1];
      if (!hdrRow) return;

      const hdrCells = Array.from(hdrRow.querySelectorAll("th"));
      const srColIdx = hdrCells.findIndex((h) => {
        const lbl = h.textContent.replace(/[⇅▲▼]/g, "").trim().toLowerCase();
        return /^(sr\.?\s*no\.?|serial\s*no\.?|sr\.?|#)$/.test(lbl);
      });

      hdrCells.forEach((th, colIdx) => {
        if (th.hasAttribute("colspan") && Number(th.getAttribute("colspan")) > 1) return;
        if (colIdx === srColIdx) return;
        if (th.dataset.sortWired === "1") return;
        th.dataset.sortWired = "1";
        th.classList.add("th-sortable");
        const ind = document.createElement("span");
        ind.className = "sort-ind";
        ind.textContent = "⇅";
        th.appendChild(ind);

        th.addEventListener("click", () => {
          const cur = th.dataset.sortDir === "asc" ? "desc" : "asc";
          hdrCells.forEach((other) => {
            other.removeAttribute("data-sort-dir");
            const oi = other.querySelector(".sort-ind");
            if (oi) oi.textContent = "⇅";
          });
          th.dataset.sortDir = cur;
          ind.textContent = cur === "asc" ? "▲" : "▼";

          const allTrs = Array.from(tbody.querySelectorAll("tr")).filter((tr) => tr.children.length > 1);
          const normalTrs = allTrs.filter((tr) => !tr.classList.contains("totals-row"));
          const totalTrs = allTrs.filter((tr) => tr.classList.contains("totals-row"));
          if (!normalTrs.length) return;
          normalTrs.sort((a, b) => {
            const va = parseSortVal(a.children[colIdx]?.innerText || "");
            const vb = parseSortVal(b.children[colIdx]?.innerText || "");
            let cmp = 0;
            if (va.type === "num" && vb.type === "num") {
              cmp = va.val - vb.val;
            } else {
              cmp = String(va.val).localeCompare(String(vb.val));
            }
            return cur === "asc" ? cmp : -cmp;
          });
          normalTrs.forEach((tr, idx) => {
            if (srColIdx >= 0 && tr.children[srColIdx]) {
              tr.children[srColIdx].textContent = String(idx + 1);
            }
            tbody.appendChild(tr);
          });
          totalTrs.forEach((tr) => tbody.appendChild(tr));
        });
      });
    });
  };
  enableGlobalTableSorting();

  // Authentication / Login Page
  const showLoginScreen = () => {
    el("login-screen")?.classList.remove("hidden");
    el("erp-shell")?.classList.add("hidden");
    try {
      const lastUser = localStorage.getItem("vms_last_user");
      if (lastUser && el("login-username") && !el("login-username").value) {
        el("login-username").value = lastUser;
      }
    } catch (_) {}
  };

  const showAppShell = (user) => {
    state.currentUser = user || null;
    el("login-screen")?.classList.add("hidden");
    el("erp-shell")?.classList.remove("hidden");
    if (user && user.username) {
      try { localStorage.setItem("vms_last_user", user.username); } catch (_) {}
    }
    if (el("auth-user-pill") && user) {
      const uname = user.username || "";
      const dname = user.display_name || "";
      el("auth-user-pill").textContent = dname && dname.toLowerCase() !== uname.toLowerCase()
        ? `${dname} (${uname})`
        : (uname || "Admin");
    }
  };

  if (el("login-toggle-pw") && el("login-password")) {
    el("login-toggle-pw").addEventListener("click", () => {
      const inp = el("login-password");
      const isPw = inp.type === "password";
      inp.type = isPw ? "text" : "password";
      el("login-toggle-pw").textContent = isPw ? "Hide" : "Show";
    });
  }

  if (el("login-form")) {
    el("login-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const errEl = el("login-error");
      const btn = el("login-submit");
      if (errEl) errEl.classList.add("hidden");
      if (btn) {
        btn.disabled = true;
        btn.textContent = "Signing in...";
      }
      try {
        const res = await fetch("/api/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username: el("login-username")?.value || "",
            password: el("login-password")?.value || "",
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Login failed.");
        if (el("login-password")) el("login-password").value = "";
        showAppShell(data);
      } catch (err) {
        if (errEl) {
          errEl.textContent = err.message;
          errEl.classList.remove("hidden");
        }
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.textContent = "Sign In to VMS";
        }
      }
    });
  }

  if (el("btn-logout")) {
    el("btn-logout").addEventListener("click", async () => {
      try {
        await fetch("/api/auth/logout", { method: "POST" });
      } catch (_) {}
      showLoginScreen();
    });
  }

  const renderAuthUsers = (users) => {
    const tbody = el("cpw-users-tbody");
    if (!tbody) return;
    const me = (state.currentUser?.username || "").toLowerCase();
    tbody.innerHTML = (users || []).map((u) => {
      const isMe = (u.username || "").toLowerCase() === me;
      return `<tr>
        <td style="padding:4px 7px;border-top:1px solid #e2e8f0;font-weight:600;">${escapeHtml(u.username)}</td>
        <td style="padding:4px 7px;border-top:1px solid #e2e8f0;">${escapeHtml(u.display_name || "—")}</td>
        <td style="padding:4px 7px;border-top:1px solid #e2e8f0;">${escapeHtml(u.role || "User")}</td>
        <td style="padding:4px 7px;border-top:1px solid #e2e8f0;text-align:center;">
          ${isMe ? `<span class="hint" style="font-size:10.5px;">Current</span>` : `<button type="button" class="btn btn-danger btn-sm cpw-del-user-btn" data-uid="${escapeHtml(u.username)}" style="padding:2px 8px;font-size:10.5px;">Remove</button>`}
        </td>
      </tr>`;
    }).join("") || `<tr><td colspan="4" style="padding:6px;text-align:center;">No users found.</td></tr>`;
  };
  const loadAuthUsers = async () => {
    try {
      const res = await fetch("/api/auth/users");
      const data = await res.json();
      if (res.ok && data.users) renderAuthUsers(data.users);
    } catch (_) {}
  };
  if (el("cpw-add-user-btn")) {
    el("cpw-add-user-btn").addEventListener("click", async () => {
      const msgEl = el("cpw-users-msg");
      const uid = (el("cpw-new-uid")?.value || "").trim();
      const dname = (el("cpw-new-dname")?.value || "").trim();
      const upass = el("cpw-new-upass")?.value || "";
      const urole = el("cpw-new-urole")?.value || "User";
      if (!uid || upass.length < 4) {
        if (msgEl) { msgEl.textContent = "Enter User ID and Password (min 4 chars)."; msgEl.style.color = "#dc2626"; }
        return;
      }
      try {
        const res = await fetch("/api/auth/users", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username: uid, display_name: dname, password: upass, role: urole }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to add user.");
        if (el("cpw-new-uid")) el("cpw-new-uid").value = "";
        if (el("cpw-new-dname")) el("cpw-new-dname").value = "";
        if (el("cpw-new-upass")) el("cpw-new-upass").value = "";
        renderAuthUsers(data.users || []);
        if (msgEl) { msgEl.textContent = `User '${data.user.username}' added!`; msgEl.style.color = "#065f46"; }
      } catch (err) {
        if (msgEl) { msgEl.textContent = err.message; msgEl.style.color = "#dc2626"; }
      }
    });
  }
  if (el("cpw-users-tbody")) {
    el("cpw-users-tbody").addEventListener("click", async (ev) => {
      const delBtn = ev.target.closest(".cpw-del-user-btn");
      if (!delBtn) return;
      const uid = delBtn.dataset.uid || "";
      const msgEl = el("cpw-users-msg");
      if (!uid) return;
      delBtn.disabled = true;
      try {
        const res = await fetch(`/api/auth/users/${encodeURIComponent(uid)}`, { method: "DELETE" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to remove user.");
        renderAuthUsers(data.users || []);
        if (msgEl) { msgEl.textContent = `User '${uid}' removed.`; msgEl.style.color = "#065f46"; }
      } catch (err) {
        if (msgEl) { msgEl.textContent = err.message; msgEl.style.color = "#dc2626"; }
        delBtn.disabled = false;
      }
    });
  }

  if (el("auth-user-pill")) {
    el("auth-user-pill").addEventListener("click", () => {
      el("cpw-msg")?.classList.add("hidden");
      el("cpw-success")?.classList.add("hidden");
      if (el("cpw-users-msg")) el("cpw-users-msg").textContent = "";
      if (el("cpw-username")) el("cpw-username").value = state.currentUser?.username || "";
      if (el("cpw-old")) el("cpw-old").value = "";
      if (el("cpw-new")) el("cpw-new").value = "";
      if (el("cpw-confirm")) el("cpw-confirm").value = "";
      if (el("cpw-recovery-key")) el("cpw-recovery-key").textContent = state.currentUser?.recovery_key || "—";
      el("change-pw-modal")?.classList.remove("hidden");
      loadAuthUsers();
    });
  }
  if (el("cpw-copy-recovery")) {
    el("cpw-copy-recovery").addEventListener("click", async () => {
      const k = el("cpw-recovery-key")?.textContent?.trim() || "";
      if (k && k !== "—" && navigator.clipboard) {
        try { await navigator.clipboard.writeText(k); } catch (_) {}
        if (typeof showAutoSaveToast === "function") showAutoSaveToast("Recovery Key copied ✓");
      }
    });
  }
  if (el("cpw-regen-recovery")) {
    el("cpw-regen-recovery").addEventListener("click", async () => {
      try {
        const res = await fetch("/api/auth/regenerate-recovery-key", { method: "POST" });
        const data = await res.json();
        if (res.ok && data.recovery_key) {
          if (state.currentUser) state.currentUser.recovery_key = data.recovery_key;
          if (el("cpw-recovery-key")) el("cpw-recovery-key").textContent = data.recovery_key;
          if (typeof showAutoSaveToast === "function") showAutoSaveToast("New Recovery Key generated ✓");
        }
      } catch (_) {}
    });
  }

  // Forgot Password / Reset Password flow on Login Screen
  if (el("login-forgot-btn")) {
    el("login-forgot-btn").addEventListener("click", () => {
      el("login-error")?.classList.add("hidden");
      el("reset-msg")?.classList.add("hidden");
      el("reset-success")?.classList.add("hidden");
      if (el("reset-username")) el("reset-username").value = el("login-username")?.value || "";
      if (el("reset-recovery-key")) el("reset-recovery-key").value = "";
      if (el("reset-new-password")) el("reset-new-password").value = "";
      if (el("reset-confirm-password")) el("reset-confirm-password").value = "";
      el("login-form")?.classList.add("hidden");
      el("login-reset-panel")?.classList.remove("hidden");
    });
  }
  if (el("reset-back-btn")) {
    el("reset-back-btn").addEventListener("click", () => {
      el("login-reset-panel")?.classList.add("hidden");
      el("login-form")?.classList.remove("hidden");
    });
  }
  if (el("reset-submit-btn")) {
    el("reset-submit-btn").addEventListener("click", async () => {
      const msgEl = el("reset-msg");
      const okEl = el("reset-success");
      const btn = el("reset-submit-btn");
      if (msgEl) msgEl.classList.add("hidden");
      if (okEl) okEl.classList.add("hidden");
      const username = (el("reset-username")?.value || "").trim();
      const recoveryKey = (el("reset-recovery-key")?.value || "").trim().toUpperCase();
      const newPassword = el("reset-new-password")?.value || "";
      const confirmPassword = el("reset-confirm-password")?.value || "";
      if (!recoveryKey) {
        if (msgEl) { msgEl.textContent = "Please enter your Recovery Key."; msgEl.classList.remove("hidden"); }
        return;
      }
      if (newPassword.length < 4) {
        if (msgEl) { msgEl.textContent = "New password must be at least 4 characters."; msgEl.classList.remove("hidden"); }
        return;
      }
      if (newPassword !== confirmPassword) {
        if (msgEl) { msgEl.textContent = "New Password and Confirm New Password do not match."; msgEl.classList.remove("hidden"); }
        return;
      }
      btn.disabled = true;
      btn.textContent = "Resetting...";
      try {
        const res = await fetch("/api/auth/reset-password", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username, recovery_key: recoveryKey, new_password: newPassword }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Password reset failed.");
        if (okEl) {
          okEl.textContent = data.message || "Password reset successfully! Please sign in.";
          okEl.classList.remove("hidden");
        }
        if (el("login-username") && data.username) el("login-username").value = data.username;
        setTimeout(() => {
          el("login-reset-panel")?.classList.add("hidden");
          el("login-form")?.classList.remove("hidden");
        }, 1200);
      } catch (err) {
        if (msgEl) { msgEl.textContent = err.message; msgEl.classList.remove("hidden"); }
      } finally {
        btn.disabled = false;
        btn.textContent = "Reset Password";
      }
    });
  }
  if (el("cpw-close")) el("cpw-close").addEventListener("click", () => el("change-pw-modal")?.classList.add("hidden"));
  if (el("cpw-cancel")) el("cpw-cancel").addEventListener("click", () => el("change-pw-modal")?.classList.add("hidden"));
  if (el("cpw-save")) {
    el("cpw-save").addEventListener("click", async () => {
      const msgEl = el("cpw-msg");
      const okEl = el("cpw-success");
      const btn = el("cpw-save");
      if (msgEl) msgEl.classList.add("hidden");
      if (okEl) okEl.classList.add("hidden");

      const newUsername = (el("cpw-username")?.value || "").trim();
      const oldPassword = el("cpw-old")?.value || "";
      const newPassword = el("cpw-new")?.value || "";
      const confirmPassword = el("cpw-confirm")?.value || "";

      if (!oldPassword) {
        if (msgEl) { msgEl.textContent = "Please enter your current password."; msgEl.classList.remove("hidden"); }
        return;
      }
      if (newPassword && newPassword !== confirmPassword) {
        if (msgEl) { msgEl.textContent = "New Password and Confirm New Password do not match."; msgEl.classList.remove("hidden"); }
        return;
      }

      if (btn) { btn.disabled = true; btn.textContent = "Saving..."; }
      try {
        const res = await fetch("/api/auth/change-password", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            new_username: newUsername,
            old_password: oldPassword,
            new_password: newPassword,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Credentials update failed.");
        if (data.user) showAppShell(data.user);
        if (okEl) {
          okEl.textContent = data.message || "User ID & Password updated successfully.";
          okEl.classList.remove("hidden");
        }
        setTimeout(() => {
          el("change-pw-modal")?.classList.add("hidden");
        }, 800);
      } catch (err) {
        if (msgEl) {
          msgEl.textContent = err.message;
          msgEl.classList.remove("hidden");
        }
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = "Save Credentials"; }
      }
    });
  }

  // Restore auth session + last active reconciliation session & tab on page refresh
  (async () => {
    try {
      const authRes = await fetch("/api/auth/me");
      const authData = await authRes.json();
      if (authData && authData.authenticated) {
        showAppShell(authData);
      } else {
        showLoginScreen();
      }
    } catch (_) {
      showLoginScreen();
    }
    try {
      const savedView = sessionStorage.getItem("vms_active_view");
      if (savedView && el(`view-${savedView}`)) {
        switchView(savedView);
      }
    } catch (_) {}

    try {
      const res = await fetch("/api/session");
      if (!res.ok) return;
      const data = await res.json();
      if (data.has_session && data.rows) {
        displayResults(data);
        if (data.source_meta && data.source_meta.safexpress) {
          const sbar = el("sx-convert-bar");
          if (sbar) sbar.classList.remove("hidden");
        }
        if (data.source_meta && data.source_meta.assetmax) {
          const bar = el("am-convert-bar");
          if (bar) bar.classList.remove("hidden");
        }
      } else if (data.audit) {
        renderAudit(data.audit);
      }
      fetchSavedReports();
      loadVendorStatements();
      loadGstMismatch();
      loadSavedPmAndCf();
    } catch (_) {}
  })();

  async function loadSavedPmAndCf() {
    try {
      const rPm = await fetch("/api/payment-master/saved");
      if (rPm.ok) {
        const d = await rPm.json();
        if (d.has_data && (d.vouchers || []).length && !_pmData) {
          _pmData = d;
          if (el("pm-kpi-ledger")) el("pm-kpi-ledger").textContent = d.ledger_name || "Axis Bank Ltd ( Corporate Office )";
          if (el("pm-kpi-status")) el("pm-kpi-status").textContent = `Saved (${d.saved_at ? new Date(d.saved_at).toLocaleString() : "local"})`;
          if (el("pm-kpi-dr")) el("pm-kpi-dr").textContent = `₹${fmtAmount(d.total_debit)}`;
          if (el("pm-kpi-cr")) el("pm-kpi-cr").textContent = `₹${fmtAmount(d.total_credit)}`;
          if (el("pm-kpi-closing")) el("pm-kpi-closing").textContent = `₹${fmtAmount(d.closing_balance)}`;
          if (el("pm-kpi-count")) el("pm-kpi-count").textContent = `${d.voucher_count || 0} voucher(s)`;
          if (el("pm-download-btn")) el("pm-download-btn").classList.remove("hidden");
          if (el("pm-save-btn")) el("pm-save-btn").classList.remove("hidden");
          populatePaymentMasterMonths();
          renderPaymentMasterTable();
        }
      }
    } catch (_) {}
    try {
      const rCf = await fetch("/api/cashflow/saved");
      if (rCf.ok) {
        const d = await rCf.json();
        if (d.has_data && (d.vouchers || []).length && !_cfData) {
          _cfData = d;
          _cfPage = 1;
          const sums = d.ledger_summaries || [];
          if (el("cf-kpi-bank")) el("cf-kpi-bank").textContent = `₹${fmtAmount((sums[0] || {}).closing_balance || 0)}`;
          if (el("cf-kpi-bank-sub")) el("cf-kpi-bank-sub").textContent = `${(sums[0] || {}).voucher_count || 0} voucher(s)`;
          if (el("cf-kpi-tdsc")) el("cf-kpi-tdsc").textContent = `₹${fmtAmount((sums[1] || {}).total_credit || 0)}`;
          if (el("cf-kpi-tdsc-sub")) el("cf-kpi-tdsc-sub").textContent = `${(sums[1] || {}).voucher_count || 0} voucher(s)`;
          if (el("cf-kpi-tdsq")) el("cf-kpi-tdsq").textContent = `₹${fmtAmount((sums[2] || {}).total_credit || 0)}`;
          if (el("cf-kpi-tdsq-sub")) el("cf-kpi-tdsq-sub").textContent = `${(sums[2] || {}).voucher_count || 0} voucher(s)`;
          if (el("cf-kpi-tdsp")) el("cf-kpi-tdsp").textContent = `₹${fmtAmount((sums[3] || {}).total_credit || 0)}`;
          if (el("cf-kpi-tdsp-sub")) el("cf-kpi-tdsp-sub").textContent = `${(sums[3] || {}).voucher_count || 0} voucher(s)`;
          if (el("cf-kpi-cr")) el("cf-kpi-cr").textContent = `₹${fmtAmount(d.total_credit || 0)}`;
          if (el("cf-kpi-dr-sub")) el("cf-kpi-dr-sub").textContent = `Inflow (Dr): ₹${fmtAmount(d.total_debit || 0)} | ${d.voucher_count || 0} total`;
          if (el("cf-download-btn")) el("cf-download-btn").classList.remove("hidden");
          if (el("cf-save-btn")) el("cf-save-btn").classList.remove("hidden");
          renderCashflowView();
        }
      }
    } catch (_) {}
  }

  if (el("btn-header-save-data")) {
    el("btn-header-save-data").addEventListener("click", async () => {
      const btn = el("btn-header-save-data");
      btn.disabled = true;
      btn.textContent = "Saving...";
      hideError();
      try {
        const tasks = [];
        if (state.result && state.result.rows) tasks.push(saveCurrentReport());
        if (_pmData && (_pmData.vouchers || []).length) tasks.push(fetch("/api/payment-master/save", { method: "POST" }));
        if (_cfData && (_cfData.vouchers || []).length) tasks.push(fetch("/api/cashflow/save", { method: "POST" }));
        await Promise.all(tasks);
        btn.textContent = "Saved!";
        setTimeout(() => { btn.textContent = "Save Data"; }, 1400);
      } catch (err) {
        showError(err.message);
        btn.textContent = "Save Data";
      } finally {
        btn.disabled = false;
      }
    });
  }

  if (el("pm-save-btn")) {
    el("pm-save-btn").addEventListener("click", async () => {
      const btn = el("pm-save-btn");
      btn.disabled = true;
      btn.textContent = "Saving...";
      hideError();
      try {
        const res = await fetch("/api/payment-master/save", { method: "POST" });
        const d = await res.json();
        if (!res.ok) throw new Error(d.detail || "Failed to save Payment Master.");
        if (el("pm-kpi-status")) el("pm-kpi-status").textContent = `Saved (${new Date(d.saved_at).toLocaleString()})`;
        btn.textContent = "Saved!";
        setTimeout(() => { btn.textContent = "Save Data"; }, 1400);
      } catch (err) {
        showError(err.message);
        btn.textContent = "Save Data";
      } finally {
        btn.disabled = false;
      }
    });
  }

  if (el("cf-save-btn")) {
    el("cf-save-btn").addEventListener("click", async () => {
      const btn = el("cf-save-btn");
      btn.disabled = true;
      btn.textContent = "Saving...";
      hideError();
      try {
        const res = await fetch("/api/cashflow/save", { method: "POST" });
        const d = await res.json();
        if (!res.ok) throw new Error(d.detail || "Failed to save Cashflow.");
        btn.textContent = "Saved!";
        setTimeout(() => { btn.textContent = "Save Data"; }, 1400);
      } catch (err) {
        showError(err.message);
        btn.textContent = "Save Data";
      } finally {
        btn.disabled = false;
      }
    });
  }

  // GST Mismatch Report (Oracle GSTR 2B)
  let _gstData = null;
  let _gstFollowups = {};
  let _gstPage = 1;

  const _GST_MONTH_LABELS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const _extractGstYearMonth = (r) => {
    let yr = String(r.year || "").replace(/\.0$/, "").trim();
    let moRaw = String(r.month || "").replace(/\.0$/, "").trim();
    let mo = "";
    if (/^\d{1,2}$/.test(moRaw)) {
      const n = Number(moRaw);
      if (n >= 1 && n <= 12) mo = String(n).padStart(2, "0");
    } else if (moRaw) {
      const idx = _GST_MONTH_LABELS.findIndex((m) => m && m.toLowerCase() === moRaw.slice(0, 3).toLowerCase());
      if (idx >= 1) mo = String(idx).padStart(2, "0");
    }
    if (!yr || !mo) {
      const dtStr = String(r.invoice_date || r.accounting_doc_date || "").trim();
      let m = dtStr.match(/^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})/);
      if (m) {
        if (!mo) mo = String(Number(m[2])).padStart(2, "0");
        if (!yr) yr = m[3];
      } else {
        m = dtStr.match(/^(\d{4})[\/\-](\d{1,2})[\/\-](\d{1,2})/);
        if (m) {
          if (!yr) yr = m[1];
          if (!mo) mo = String(Number(m[2])).padStart(2, "0");
        }
      }
    }
    return { yr, mo };
  };

  const getFilteredGstRows = () => {
    if (!_gstData || !(_gstData.rows || []).length) return [];
    const q = (el("gst-search")?.value || "").trim().toLowerCase();
    const cat = el("gst-category-filter")?.value || "all";
    const st = el("gst-state-filter")?.value || "all";
    const yrFilter = el("gst-year-filter")?.value || "all";
    const moFilter = el("gst-month-filter")?.value || "all";
    return _gstData.rows.filter((r) => {
      if (cat !== "all" && (r.category || "") !== cat) return false;
      if (st !== "all" && (r.state || "") !== st) return false;
      if (yrFilter !== "all" || moFilter !== "all") {
        const ym = _extractGstYearMonth(r);
        if (yrFilter !== "all" && ym.yr !== yrFilter) return false;
        if (moFilter !== "all" && ym.mo !== moFilter) return false;
      }
      if (q) {
        const blob = `${r.supplier_name} ${r.supplier_gstin} ${r.invoice_no} ${r.category} ${r.sub_category} ${r.mismatch_reason} ${r.error_message} ${r.state} ${r.vendor_type}`.toLowerCase();
        if (!blob.includes(q)) return false;
      }
      return true;
    });
  };

  const renderGstMismatchView = () => {
    const tbody = el("gst-tbody");
    if (!tbody) return;
    if (!_gstData || !(_gstData.rows || []).length) {
      tbody.innerHTML = `<tr><td colspan="19" class="center">Upload an Oracle GST Mismatch Excel/CSV file to view details here.</td></tr>`;
      return;
    }

    const filtered = getFilteredGstRows();
    const uniqSup = new Set(filtered.map((r) => r.supplier_name).filter(Boolean)).size;
    const sumTax = filtered.reduce((a, r) => a + (Number(r.taxable_value) || 0), 0);
    const sumIgst = filtered.reduce((a, r) => a + (Number(r.igst_amt) || 0), 0);
    const sumCgst = filtered.reduce((a, r) => a + (Number(r.cgst_amt) || 0), 0);
    const sumSgst = filtered.reduce((a, r) => a + (Number(r.sgst_amt) || 0), 0);
    const sumInv = filtered.reduce((a, r) => a + (Number(r.invoice_value) || 0), 0);

    if (el("gst-kpi-count")) el("gst-kpi-count").textContent = filtered.length.toLocaleString("en-IN");
    if (el("gst-kpi-suppliers")) el("gst-kpi-suppliers").textContent = `${uniqSup} unique supplier(s)`;
    if (el("gst-kpi-taxable")) el("gst-kpi-taxable").textContent = `₹${fmtAmount(sumTax)}`;
    if (el("gst-kpi-gst")) el("gst-kpi-gst").textContent = `₹${fmtAmount(sumIgst + sumCgst + sumSgst)}`;
    if (el("gst-kpi-gst-break")) el("gst-kpi-gst-break").textContent = `IGST: ₹${fmtAmount(sumIgst)} | CGST+SGST: ₹${fmtAmount(sumCgst + sumSgst)}`;
    if (el("gst-kpi-inv")) el("gst-kpi-inv").textContent = `₹${fmtAmount(sumInv)}`;
    if (el("gst-kpi-period-sub")) el("gst-kpi-period-sub").textContent = _gstData.filename || "Oracle GST Mismatch";

    const pageSize = Number(el("gst-page-size")?.value || 100);
    const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
    if (_gstPage > totalPages) _gstPage = totalPages;
    if (_gstPage < 1) _gstPage = 1;
    const startIdx = (_gstPage - 1) * pageSize;
    const pageRows = filtered.slice(startIdx, startIdx + pageSize);

    if (el("gst-page-meta")) {
      el("gst-page-meta").textContent = `Page ${_gstPage} of ${totalPages} (${filtered.length} record(s))`;
    }
    if (el("gst-prev-page")) el("gst-prev-page").disabled = _gstPage <= 1;
    if (el("gst-next-page")) el("gst-next-page").disabled = _gstPage >= totalPages;

    tbody.innerHTML = pageRows.length
      ? pageRows
          .map((r, i) => {
            const globalIdx = startIdx + i;
            const catCls = String(r.category || "").toLowerCase().includes("not in gstn") ? "badge-missing-sx" : "badge-mismatch";
            return `
              <tr>
                <td class="center">${globalIdx + 1}</td>
                <td class="center"><button type="button" class="btn btn-secondary btn-sm gst-view-btn" data-idx="${globalIdx}" style="padding:3px 8px;font-size:11px;">View</button></td>
                <td><span class="badge ${catCls}">${escapeHtml(r.category || "—")}</span></td>
                <td>${escapeHtml(r.sub_category || "—")}</td>
                <td>${escapeHtml(r.mismatch_reason || "—")}</td>
                <td>${r.supplier_gstin ? `<span class="vendor-link gstin-check-link" data-gstin="${escapeHtml(r.supplier_gstin)}" title="Click to check GSTIN &amp; Return Filing status">${escapeHtml(r.supplier_gstin)}</span>` : "—"}</td>
                <td><span class="vendor-link gst-vendor-jump" data-vendor="${escapeHtml(r.supplier_name || "")}">${escapeHtml(r.supplier_name || "—")}</span></td>
                <td>${escapeHtml(r.invoice_no || "—")}</td>
                <td>${escapeHtml(r.invoice_date || "—")}</td>
                <td class="right">${fmtAmount(r.invoice_value)}</td>
                <td class="right">${fmtAmount(r.taxable_value)}</td>
                <td class="center">${escapeHtml(r.gst_rate || "—")}</td>
                <td class="right">${fmtAmount(r.igst_amt)}</td>
                <td class="right">${fmtAmount(r.cgst_amt)}</td>
                <td class="right">${fmtAmount(r.sgst_amt)}</td>
                <td>${escapeHtml(r.state || "—")}</td>
                <td>${escapeHtml(r.period || "—")}</td>
              </tr>`;
          })
          .join("")
      : `<tr><td colspan="17" class="center">No GST mismatch rows match the current filter.</td></tr>`;
    renderGstVendorSummary();
  };

  const renderGstVendorSummary = () => {
    const tbody = el("gst-summary-tbody");
    const meta = el("gst-summary-meta");
    if (!tbody) return;
    const yrFilter = el("gst-year-filter")?.value || "all";
    const moFilter = el("gst-month-filter")?.value || "all";
    const rows = (_gstData && _gstData.rows ? _gstData.rows : []).filter((r) => {
      if (yrFilter !== "all" || moFilter !== "all") {
        const ym = _extractGstYearMonth(r);
        if (yrFilter !== "all" && ym.yr !== yrFilter) return false;
        if (moFilter !== "all" && ym.mo !== moFilter) return false;
      }
      return true;
    });
    const tfoot = el("gst-summary-tfoot");
    if (!rows.length) {
      if (meta) meta.textContent = "0 supplier(s)";
      tbody.innerHTML = `<tr><td colspan="11" class="center">Upload GST Mismatch sheet to view vendor-wise follow-up summary.</td></tr>`;
      if (tfoot) tfoot.innerHTML = "";
      return;
    }

    const masterList = (state.audit && state.audit.safexpress_vendor_master) || [];
    const masterByName = new Map();
    masterList.forEach((m) => {
      if (m.vendor_name) masterByName.set(m.vendor_name.trim().toLowerCase(), m);
    });

    const grouped = new Map();
    rows.forEach((r) => {
      const sName = r.supplier_name || "Unknown";
      const gstin = r.supplier_gstin || "";
      const key = `${sName.trim().toLowerCase()}|${gstin.trim().toUpperCase()}`;
      if (!grouped.has(key)) {
        grouped.set(key, {
          key,
          supplier_name: sName,
          supplier_gstin: gstin,
          state: r.state || "",
          count: 0,
          taxable: 0,
          gst: 0,
          inv: 0,
        });
      }
      const g = grouped.get(key);
      g.count += 1;
      g.taxable += Number(r.taxable_value) || 0;
      g.gst += (Number(r.igst_amt) || 0) + (Number(r.cgst_amt) || 0) + (Number(r.sgst_amt) || 0);
      g.inv += Number(r.invoice_value) || 0;
    });

    const q = (el("gst-summary-search")?.value || "").trim().toLowerCase();
    const stFilter = el("gst-summary-status-filter")?.value || "all";

    const list = Array.from(grouped.values())
      .map((g) => {
        const fu = _gstFollowups[g.key] || {};
        return {
          ...g,
          status: fu.status || "Pending Follow-up",
          remarks: fu.remarks || "",
        };
      })
      .filter((g) => {
        if (stFilter !== "all" && g.status !== stFilter) return false;
        if (q) {
          const blob = `${g.supplier_name} ${g.supplier_gstin} ${g.state} ${g.status} ${g.remarks}`.toLowerCase();
          if (!blob.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => Math.abs(b.gst) - Math.abs(a.gst));

    const totDocs = list.reduce((a, g) => a + g.count, 0);
    const totTaxable = list.reduce((a, g) => a + g.taxable, 0);
    const totGst = list.reduce((a, g) => a + g.gst, 0);
    const totInv = list.reduce((a, g) => a + g.inv, 0);

    if (meta) {
      meta.textContent = `${list.length} supplier(s) | ${totDocs} doc(s) | Taxable ₹${fmtAmount(totTaxable)} | GST ₹${fmtAmount(totGst)} | Total ₹${fmtAmount(totInv)}`;
    }

    const statusBadge = (st) => {
      if (st === "Resolved / Corrected") return "badge-matched";
      if (st === "Hold Payment") return "badge-missing-sx";
      if (st === "Vendor Promised GSTR-1" || st === "Email/Call Sent") return "badge-mismatch";
      return "badge-missing-am";
    };

    tbody.innerHTML = list.length
      ? list
          .map((g, idx) => {
            const vm = masterByName.get(g.supplier_name.trim().toLowerCase());
            const contactParts = [];
            if (vm && vm.contact_person) contactParts.push(vm.contact_person);
            if (vm && vm.contact_no) contactParts.push(vm.contact_no);
            if (vm && vm.email_id) contactParts.push(vm.email_id);
            const contactStr = contactParts.length ? contactParts.join(" | ") : "—";
            return `
              <tr data-gkey="${escapeHtml(g.key)}" data-sname="${escapeHtml(g.supplier_name)}" data-gstin="${escapeHtml(g.supplier_gstin)}">
                <td class="center" style="padding:6px 4px;font-size:12px;">${idx + 1}</td>
                <td style="padding:6px 6px;word-break:break-word;font-size:12.5px;"><span class="vendor-link gst-sum-filter-vendor" data-vendor="${escapeHtml(g.supplier_name)}" title="Click to filter invoices above" style="font-weight:700;">${escapeHtml(g.supplier_name)}</span></td>
                <td style="padding:6px 5px;word-break:break-all;font-size:11.5px;">${g.supplier_gstin ? `<span class="vendor-link gstin-check-link" data-gstin="${escapeHtml(g.supplier_gstin)}" title="Click to check GSTIN &amp; Return Filing status">${escapeHtml(g.supplier_gstin)}</span>` : "—"}</td>
                <td style="padding:6px 6px;font-size:11.5px;white-space:normal;word-break:break-word;line-height:1.3;">${escapeHtml(contactStr)}</td>
                <td class="center" style="padding:6px 3px;font-size:13px;"><strong>${g.count}</strong></td>
                <td class="right" style="padding:6px 6px;font-size:13px;font-variant-numeric:tabular-nums;white-space:nowrap;">${fmtAmount(g.taxable)}</td>
                <td class="right" style="padding:6px 6px;font-size:13px;font-variant-numeric:tabular-nums;white-space:nowrap;"><strong>${fmtAmount(g.gst)}</strong></td>
                <td class="right" style="padding:6px 6px;font-size:13px;font-variant-numeric:tabular-nums;white-space:nowrap;">${fmtAmount(g.inv)}</td>
                <td class="center gst-fu-status-cell" style="padding:6px 4px;"><span class="badge ${statusBadge(g.status)}" style="font-size:10.5px;padding:3px 7px;white-space:nowrap;">${escapeHtml(g.status)}</span></td>
                <td class="gst-fu-remarks-cell" style="padding:6px 6px;font-size:11.5px;white-space:normal;word-break:break-word;line-height:1.3;">${escapeHtml(g.remarks || "—")}</td>
                <td class="center gst-fu-action-cell" style="padding:6px 4px;white-space:nowrap;">
                  <button type="button" class="btn btn-secondary btn-sm gst-fu-edit-btn" style="padding:4px 9px;font-size:11.5px;">Edit</button>
                </td>
              </tr>`;
          })
          .join("")
      : `<tr><td colspan="11" class="center">No suppliers match the current follow-up filter.</td></tr>`;

    if (tfoot) {
      tfoot.innerHTML = list.length
        ? `<tr style="background:#f1f5f9;font-weight:800;border-top:2px solid #cbd5e1;position:sticky;bottom:0;font-size:12.5px;">
            <td colspan="4" class="right" style="padding:8px 10px;color:#0f172a;">TOTAL (${list.length} supplier${list.length === 1 ? "" : "s"})</td>
            <td class="center" style="padding:8px 4px;color:#0f172a;font-size:13px;">${totDocs}</td>
            <td class="right" style="padding:8px 6px;color:#0f172a;white-space:nowrap;font-size:13px;">₹${fmtAmount(totTaxable)}</td>
            <td class="right" style="padding:8px 6px;color:#b91c1c;white-space:nowrap;font-size:13px;">₹${fmtAmount(totGst)}</td>
            <td class="right" style="padding:8px 6px;color:#0f172a;white-space:nowrap;font-size:13px;">₹${fmtAmount(totInv)}</td>
            <td colspan="3" style="padding:8px 6px;font-size:11px;color:#475569;">Filtered Total</td>
          </tr>`
        : "";
    }
  };

  const renderGstSnapshots = (snapshots, activeId = "") => {
    const sel = el("gst-snapshot-select");
    if (!sel) return;
    const list = Array.isArray(snapshots) ? snapshots : [];
    sel.innerHTML = `<option value="">Latest Active Sheet</option>` + list.map((s) => {
      const label = `${s.report_date} | ${s.filename} (${s.record_count} rows | GST ₹${fmtAmount(s.total_gst || 0)})`;
      return `<option value="${escapeHtml(s.snapshot_id)}" ${s.snapshot_id === activeId ? "selected" : ""}>${escapeHtml(label)}</option>`;
    }).join("");
  };

  const applyGstPayload = (data) => {
    _gstData = data;
    _gstFollowups = data.followups || _gstFollowups || {};
    _gstPage = 1;
    if (el("gst-upload-date") && !el("gst-upload-date").value) {
      el("gst-upload-date").value = new Date().toISOString().slice(0, 10);
    }
    if (data.snapshots) {
      renderGstSnapshots(data.snapshots, data.snapshot_meta?.snapshot_id || "");
    }
    if (el("gst-file-meta") && data.filename) {
      const ts = data.uploaded_at ? new Date(data.uploaded_at).toLocaleString() : "";
      const snapDate = data.snapshot_meta?.report_date ? `Snapshot: ${data.snapshot_meta.report_date} | ` : "";
      el("gst-file-meta").textContent = `${snapDate}Loaded: ${data.filename} (${data.record_count || 0} rows${ts ? ` | ${ts}` : ""})`;
    }
    if (el("gst-download-btn")) el("gst-download-btn").classList.remove("hidden");

    const catSel = el("gst-category-filter");
    if (catSel) {
      catSel.innerHTML = `<option value="all">All Categories</option>` +
        (data.categories || []).map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
    }
    const stSel = el("gst-state-filter");
    if (stSel) {
      stSel.innerHTML = `<option value="all">All States</option>` +
        (data.states || []).map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");
    }
    const ySel = el("gst-year-filter");
    const mSel = el("gst-month-filter");
    if (ySel || mSel) {
      const yCounts = new Map();
      const mCounts = new Map();
      (data.rows || []).forEach((r) => {
        const ym = _extractGstYearMonth(r);
        if (ym.yr) yCounts.set(ym.yr, (yCounts.get(ym.yr) || 0) + 1);
        if (ym.mo) mCounts.set(ym.mo, (mCounts.get(ym.mo) || 0) + 1);
      });
      if (ySel) {
        const years = Array.from(yCounts.keys()).sort((a, b) => b.localeCompare(a));
        ySel.innerHTML = `<option value="all">All Years (${(data.rows || []).length})</option>` +
          years.map((y) => `<option value="${escapeHtml(y)}">${escapeHtml(y)} (${yCounts.get(y)})</option>`).join("");
      }
      if (mSel) {
        const months = Array.from(mCounts.keys()).sort();
        mSel.innerHTML = `<option value="all">All Months (${(data.rows || []).length})</option>` +
          months.map((m) => {
            const lbl = `${_GST_MONTH_LABELS[Number(m)] || m} (${mCounts.get(m)})`;
            return `<option value="${escapeHtml(m)}">${escapeHtml(lbl)}</option>`;
          }).join("");
      }
    }
    renderGstMismatchView();
  };

  async function loadGstMismatch() {
    try {
      const res = await fetch("/api/gst-mismatch");
      if (!res.ok) return;
      const data = await res.json();
      if (data.has_data && (data.rows || []).length) {
        applyGstPayload(data);
      }
    } catch (_) {}
  }

  if (el("gst-upload-btn")) {
    el("gst-upload-btn").addEventListener("click", async () => {
      const fInp = el("gst-file");
      if (!fInp || !fInp.files.length) {
        showError("Please select an Oracle GST Mismatch Excel/CSV file first.");
        return;
      }
      const btn = el("gst-upload-btn");
      btn.disabled = true;
      btn.textContent = "Uploading...";
      hideError();
      try {
        const fd = new FormData();
        fd.append("file", fInp.files[0]);
        if (el("gst-upload-date")?.value) fd.append("report_date", el("gst-upload-date").value);
        const res = await fetch("/api/gst-mismatch/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "GST Mismatch upload failed.");
        fInp.value = "";
        applyGstPayload(data);
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Upload GST Mismatch";
      }
    });
  }

  ["gst-category-filter", "gst-state-filter", "gst-year-filter", "gst-month-filter", "gst-page-size"].forEach((id) => {
    if (el(id)) {
      el(id).addEventListener("change", () => {
        _gstPage = 1;
        renderGstMismatchView();
      });
    }
  });
  if (el("gst-snapshot-load-btn")) {
    el("gst-snapshot-load-btn").addEventListener("click", async () => {
      const sid = el("gst-snapshot-select")?.value || "";
      try {
        const url = sid ? `/api/gst-mismatch/snapshots/${encodeURIComponent(sid)}` : "/api/gst-mismatch";
        const res = await fetch(url);
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to load snapshot.");
        if (data.has_data) applyGstPayload(data);
      } catch (err) {
        showError(err.message);
      }
    });
  }
  if (el("gst-snapshot-save-btn")) {
    el("gst-snapshot-save-btn").addEventListener("click", async () => {
      const dt = el("gst-upload-date")?.value || new Date().toISOString().slice(0, 10);
      try {
        const res = await fetch(`/api/gst-mismatch/snapshots/save?report_date=${encodeURIComponent(dt)}`, { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to save snapshot.");
        if (data.snapshots) renderGstSnapshots(data.snapshots, data.snapshot?.snapshot_id || "");
        if (typeof showAutoSaveToast === "function") showAutoSaveToast(`GST snapshot saved (${dt}) ✓`);
      } catch (err) {
        showError(err.message);
      }
    });
  }
  if (el("gst-snapshot-del-btn")) {
    el("gst-snapshot-del-btn").addEventListener("click", async () => {
      const sid = el("gst-snapshot-select")?.value || "";
      if (!sid) return;
      try {
        const res = await fetch(`/api/gst-mismatch/snapshots/${encodeURIComponent(sid)}`, { method: "DELETE" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to delete snapshot.");
        renderGstSnapshots(data.snapshots || [], "");
      } catch (err) {
        showError(err.message);
      }
    });
  }

  if (el("gst-search")) {
    el("gst-search").addEventListener("input", () => {
      _gstPage = 1;
      renderGstMismatchView();
    });
  }
  if (el("gst-prev-page")) {
    el("gst-prev-page").addEventListener("click", () => {
      _gstPage -= 1;
      renderGstMismatchView();
    });
  }
  if (el("gst-next-page")) {
    el("gst-next-page").addEventListener("click", () => {
      _gstPage += 1;
      renderGstMismatchView();
    });
  }
  if (el("gst-tbody")) {
    el("gst-tbody").addEventListener("click", (ev) => {
      const vBtn = ev.target.closest(".gst-view-btn");
      if (vBtn) {
        const idx = Number(vBtn.dataset.idx);
        const filtered = getFilteredGstRows();
        const row = filtered[idx];
        if (row && el("gst-detail-modal") && el("gst-detail-body")) {
          if (el("gst-detail-title")) {
            el("gst-detail-title").textContent = `${row.supplier_name || "Vendor"} — ${row.invoice_no || "Doc Details"}`;
          }
          const raw = row.raw || {};
          const entries = Object.entries(raw);
          el("gst-detail-body").innerHTML = `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;">` +
            entries.map(([k, v]) => `
              <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:8px 10px;">
                <div style="font-size:11px;font-weight:700;color:#64748b;text-transform:uppercase;">${escapeHtml(k)}</div>
                <div style="font-size:13px;font-weight:600;color:#0f172a;margin-top:2px;word-break:break-word;">${escapeHtml(v || "—")}</div>
              </div>`).join("") +
            `</div>`;
          el("gst-detail-modal").classList.remove("hidden");
        }
        return;
      }
      const vLink = ev.target.closest(".gst-vendor-jump");
      if (vLink && vLink.dataset.vendor) {
        openVendorLedger(vLink.dataset.vendor);
        return;
      }
      const gLink = ev.target.closest(".gstin-check-link");
      if (gLink && gLink.dataset.gstin) {
        openGstinLookupModal(gLink.dataset.gstin);
      }
    });
  }
  ["gst-detail-close", "gst-detail-ok"].forEach((id) => {
    if (el(id)) {
      el(id).addEventListener("click", () => {
        if (el("gst-detail-modal")) el("gst-detail-modal").classList.add("hidden");
      });
    }
  });

  let _activeLookupGstin = "";
  async function openGstinLookupModal(gstin) {
    const modal = el("gstin-modal");
    const body = el("gstin-modal-body");
    const title = el("gstin-modal-title");
    if (!modal || !body) return;
    _activeLookupGstin = gstin.trim().toUpperCase();
    if (title) title.textContent = `GSTIN: ${_activeLookupGstin} — Return Filing & Taxpayer Details`;
    body.innerHTML = `<div class="center" style="padding:20px;">Checking GSTIN &amp; GSTR-2B return status...</div>`;
    modal.classList.remove("hidden");

    try {
      const res = await fetch(`/api/gstin/lookup/${encodeURIComponent(_activeLookupGstin)}`);
      const d = await res.json();
      if (!res.ok) throw new Error(d.detail || "GSTIN lookup failed.");
      window._activeLookupData = d;
      const validBadge = d.valid_format && d.checksum_ok
        ? `<span class="badge badge-matched">Valid GSTIN (Checksum OK)</span>`
        : d.valid_format
          ? `<span class="badge badge-mismatch">Format OK (Checksum Warning)</span>`
          : `<span class="badge badge-missing-sx">Invalid GSTIN Format</span>`;
      const retBadgeCls = d.not_filed_count > 0 || d.cancelled_notes.length ? "badge-missing-sx" : d.mismatch_count > 0 ? "badge-mismatch" : "badge-matched";

      const docRows = (d.docs || []).map((x, idx) => `
        <tr>
          <td class="center">${idx + 1}</td>
          <td>${escapeHtml(x.invoice_no || "—")}</td>
          <td>${escapeHtml(x.invoice_date)}</td>
          <td>${escapeHtml(x.sub_category || x.category)}</td>
          <td class="right">${fmtAmount(x.taxable_value)}</td>
          <td class="right">${fmtAmount(x.gst_amt)}</td>
        </tr>`).join("");

      const primaryContact = (d.vendor_master_contacts || [])[0] || {};
      const defaultVName = primaryContact.vendor_name || (d.suppliers && d.suppliers[0]) || "";
      const defaultVNum = primaryContact.vendor_number || "";
      const defaultPerson = primaryContact.contact_person || "";
      const defaultPhone = primaryContact.contact_no || "";
      const defaultEmail = primaryContact.email_id || "";
      const defaultGstin = primaryContact.gstin || _activeLookupGstin || "";
      const defaultCPerson = primaryContact.concern_person || "";
      const defaultCMobile = primaryContact.concern_mobile || "";
      const defaultCEmail = primaryContact.concern_email || "";

      const contactFormHtml = `
        <div id="gstin-contact-form" class="hidden" style="margin-top:8px;padding-top:8px;border-top:1px dashed #93c5fd;">
          <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;">
            <input type="text" id="gstin-c-vname" value="${escapeHtml(defaultVName)}" placeholder="Vendor Name *" style="padding:5px 7px;border:1px solid #94a3b8;border-radius:6px;font-size:12px;" />
            <input type="text" id="gstin-c-vnum" value="${escapeHtml(defaultVNum)}" placeholder="Vendor No. (optional)" style="padding:5px 7px;border:1px solid #94a3b8;border-radius:6px;font-size:12px;" />
            <input type="text" id="gstin-c-person" value="${escapeHtml(defaultPerson)}" placeholder="Contact Person" style="padding:5px 7px;border:1px solid #94a3b8;border-radius:6px;font-size:12px;" />
            <input type="text" id="gstin-c-phone" value="${escapeHtml(defaultPhone)}" placeholder="Contact No." style="padding:5px 7px;border:1px solid #94a3b8;border-radius:6px;font-size:12px;" />
            <input type="email" id="gstin-c-email" value="${escapeHtml(defaultEmail)}" placeholder="Email ID" style="padding:5px 7px;border:1px solid #94a3b8;border-radius:6px;font-size:12px;" />
            <input type="text" id="gstin-c-gstin" value="${escapeHtml(defaultGstin)}" placeholder="GSTIN" style="padding:5px 7px;border:1px solid #94a3b8;border-radius:6px;font-size:12px;text-transform:uppercase;" />
          </div>
          <div style="margin-top:8px;padding:7px 8px;background:#fff7ed;border:1px dashed #fdba74;border-radius:6px;">
            <div style="font-size:11px;font-weight:700;color:#9a3412;margin-bottom:5px;">RELATED / CONCERN PERSON (OPTIONAL)</div>
            <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;">
              <input type="text" id="gstin-c-cperson" value="${escapeHtml(defaultCPerson)}" placeholder="Concern Person Name" style="padding:5px 7px;border:1px solid #fdba74;border-radius:6px;font-size:12px;background:#ffffff;" />
              <input type="text" id="gstin-c-cmobile" value="${escapeHtml(defaultCMobile)}" placeholder="Concern Mobile No." style="padding:5px 7px;border:1px solid #fdba74;border-radius:6px;font-size:12px;background:#ffffff;" />
              <input type="email" id="gstin-c-cemail" value="${escapeHtml(defaultCEmail)}" placeholder="Concern Email ID" style="padding:5px 7px;border:1px solid #fdba74;border-radius:6px;font-size:12px;background:#ffffff;" />
            </div>
          </div>
          <div style="display:flex;gap:8px;margin-top:7px;align-items:center;">
            <button type="button" id="gstin-c-save-btn" class="btn btn-primary btn-sm" style="padding:4px 12px;font-size:12px;">Save Contact</button>
            <button type="button" id="gstin-c-cancel-btn" class="btn btn-secondary btn-sm" style="padding:4px 10px;font-size:12px;">Cancel</button>
            <span id="gstin-c-msg" class="hint" style="font-size:11.5px;"></span>
          </div>
        </div>`;

      const contactCards = (d.vendor_master_contacts || []).length
        ? `<div style="grid-column:span 2;background:#eff6ff;border:1px solid #bfdbfe;border-radius:8px;padding:10px 12px;">
             <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:4px;">
               <div style="font-size:11.5px;font-weight:700;color:#1e40af;">SAFEXPRESS VENDOR MASTER — CONTACT DETAILS</div>
               <button type="button" id="gstin-c-toggle-btn" class="btn btn-secondary btn-sm" style="padding:3px 10px;font-size:11.5px;">Edit Contact Details</button>
             </div>
             ${d.vendor_master_contacts.map((c) => `
               <div style="display:flex;flex-wrap:wrap;gap:10px 14px;font-size:12px;color:#0f172a;padding:2px 0;">
                 <span><strong>Vendor No:</strong> ${escapeHtml(c.vendor_number || "—")}</span>
                 <span><strong>Name:</strong> ${escapeHtml(c.vendor_name || "—")}</span>
                 <span><strong>Contact Person:</strong> ${escapeHtml(c.contact_person || "—")}</span>
                 <span><strong>Contact No:</strong> ${escapeHtml(c.contact_no || "—")}</span>
                 <span><strong>Email:</strong> ${escapeHtml(c.email_id || "—")}</span>
                 <span><strong>Master GSTIN:</strong> ${escapeHtml(c.gstin || "—")}</span>
               </div>
               ${(c.concern_person || c.concern_mobile || c.concern_email) ? `
               <div style="display:flex;flex-wrap:wrap;gap:10px 14px;font-size:12px;color:#9a3412;margin-top:4px;padding:4px 8px;background:#fff7ed;border:1px solid #fed7aa;border-radius:6px;">
                 <span><strong>Concern Person:</strong> ${escapeHtml(c.concern_person || "—")}</span>
                 <span><strong>Mobile:</strong> ${escapeHtml(c.concern_mobile || "—")}</span>
                 <span><strong>Email:</strong> ${escapeHtml(c.concern_email || "—")}</span>
               </div>` : ""}`).join("")}
             ${contactFormHtml}
           </div>`
        : `<div style="grid-column:span 2;background:#f8fafc;border:1px dashed #cbd5e1;border-radius:8px;padding:10px 12px;font-size:12px;color:#64748b;">
             <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
               <span>No Contact Details saved yet in SafeXpress Vendor Master for this supplier.</span>
               <button type="button" id="gstin-c-toggle-btn" class="btn btn-primary btn-sm" style="padding:4px 12px;font-size:11.5px;">+ Add Contact Details</button>
             </div>
             ${contactFormHtml}
           </div>`;

      body.innerHTML = `
        <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-bottom:12px;">
          <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:10px;">
            <div class="hint">GSTIN Status</div>
            <div style="margin-top:4px;">${validBadge}</div>
          </div>
          <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:10px;">
            <div class="hint">Return Filing Status (GSTR-2B)</div>
            <div style="margin-top:4px;"><span class="badge ${retBadgeCls}" style="white-space:normal;word-break:break-word;display:inline-block;line-height:1.35;">${escapeHtml(d.return_status)}</span></div>
          </div>
          <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:10px;">
            <div class="hint">PAN &amp; Entity Type</div>
            <div style="font-weight:700;margin-top:3px;">${escapeHtml(d.pan || "—")}</div>
            <div class="hint">${escapeHtml(d.entity_type || "—")}</div>
          </div>
          <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:10px;">
            <div class="hint">Registered State</div>
            <div style="font-weight:700;margin-top:3px;">${escapeHtml(d.state_name)} (${escapeHtml(d.state_code)})</div>
            <div class="hint">Docs: ${d.doc_count} | GST: ₹${fmtAmount(d.total_gst)}</div>
          </div>
          ${contactCards}
        </div>
        ${d.suppliers && d.suppliers.length ? `<div style="margin-bottom:10px;font-size:12.5px;"><strong>Supplier(s):</strong> ${escapeHtml(d.suppliers.join(", "))}</div>` : ""}
        <div class="table-wrap" style="max-height:440px;overflow:auto;">
          <table>
            <thead>
              <tr>
                <th class="center">Sr.</th>
                <th>Invoice No.</th>
                <th>Date</th>
                <th>GSTR-2B Category</th>
                <th class="right">Taxable (₹)</th>
                <th class="right">GST (₹)</th>
              </tr>
            </thead>
            <tbody>${docRows || `<tr><td colspan="6" class="center">No mismatch invoices for this GSTIN.</td></tr>`}</tbody>
          </table>
        </div>
        <div style="margin-top:10px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;padding:9px 12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <div style="font-size:12px;font-weight:700;color:#0f172a;">
              RETURN FILING EVIDENCE ${(d.evidence || []).length ? `<span class="badge badge-matched" style="margin-left:6px;">${(d.evidence || []).length} file(s)</span>` : `<span class="hint" style="font-weight:400;margin-left:4px;">(None uploaded)</span>`}
            </div>
            <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer;font-size:12px;font-weight:600;color:#1e3a8a;">
              <input type="checkbox" id="gstin-ev-switch" style="width:15px;height:15px;cursor:pointer;" />
              <span>Upload Return Filing Evidence</span>
            </label>
          </div>
          <div id="gstin-ev-form" class="hidden" style="margin-top:8px;padding-top:8px;border-top:1px dashed #cbd5e1;">
            <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
              <input type="file" id="gstin-ev-file" accept=".pdf,.png,.jpg,.jpeg,.webp,.xlsx,.xls,.csv" style="font-size:12px;" />
              <input type="text" id="gstin-ev-note" placeholder="Note / ARN / Period (optional)" style="flex:1;min-width:160px;padding:5px 8px;border:1px solid #94a3b8;border-radius:6px;font-size:12px;" />
              <button type="button" id="gstin-ev-upload-btn" class="btn btn-primary btn-sm" style="padding:5px 12px;font-size:12px;">Upload Evidence</button>
            </div>
            <div id="gstin-ev-msg" class="hint" style="margin-top:4px;font-size:11.5px;"></div>
          </div>
          <div id="gstin-ev-list" style="margin-top:6px;">
            ${(d.evidence || []).length
              ? (d.evidence || []).map((ev) => `
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:5px 8px;margin-top:4px;background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;font-size:12px;flex-wrap:wrap;">
                  <div>
                    <a href="/api/gstin/evidence/file/${encodeURIComponent(ev.stored_filename)}" target="_blank" rel="noopener" style="font-weight:600;color:#1d4ed8;">${escapeHtml(ev.filename)}</a>
                    ${ev.note ? `<span style="color:#475569;"> — ${escapeHtml(ev.note)}</span>` : ""}
                    <span class="hint" style="margin-left:6px;font-size:10.5px;">${ev.uploaded_at ? escapeHtml(new Date(ev.uploaded_at).toLocaleString()) : ""}</span>
                  </div>
                  <div style="display:flex;gap:6px;">
                    <a href="/api/gstin/evidence/file/${encodeURIComponent(ev.stored_filename)}" target="_blank" rel="noopener" class="btn btn-secondary btn-sm" style="padding:2px 8px;font-size:11px;text-decoration:none;">View</a>
                    <button type="button" class="btn btn-danger btn-sm gstin-ev-del-btn" data-sf="${escapeHtml(ev.stored_filename)}" style="padding:2px 8px;font-size:11px;">Delete</button>
                  </div>
                </div>`).join("")
              : ""}
          </div>
        </div>
        <div id="gstin-vendor-mail-box" class="hidden" style="margin-top:10px;background:#fffbeb;border:1px solid #fcd34d;border-radius:8px;padding:10px 12px;">
          <div style="font-size:12px;font-weight:700;color:#92400e;margin-bottom:6px;">Follow-up with Vendor — Request GSTR-1 Filing / Filed Snapshot (Auto-attaches Follow-Up Excel)</div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            <input type="email" id="gstin-vm-to" value="${escapeHtml(primaryContact.email_id || "")}" placeholder="Vendor Email ID (To)..." style="flex:1;min-width:210px;padding:5px 8px;border:1px solid #f59e0b;border-radius:6px;font-size:12px;" />
            <input type="email" id="gstin-vm-cc" value="${escapeHtml(primaryContact.concern_email || "")}" placeholder="CC Email (optional)" style="flex:1;min-width:170px;padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;" />
            <label style="display:inline-flex;align-items:center;gap:5px;font-size:11.5px;color:#1e293b;cursor:pointer;">
              <input type="checkbox" id="gstin-vm-mark" checked />
              <span>Mark "Email/Call Sent"</span>
            </label>
            <button type="button" id="gstin-vm-send-btn" class="btn btn-primary btn-sm" style="background:#d97706;border-color:#b45309;padding:5px 12px;font-size:12px;">Open Vendor Follow-up Draft</button>
          </div>
          <div id="gstin-vm-mail-msg" class="hint" style="margin-top:5px;font-size:11.5px;font-weight:600;"></div>
        </div>
        <div id="gstin-sfx-mail-box" class="hidden" style="margin-top:10px;background:#eef2ff;border:1px solid #a5b4fc;border-radius:8px;padding:10px 12px;">
          <div style="font-size:12px;font-weight:700;color:#312e81;margin-bottom:6px;">Send GST Return Evidence Mail to SafeXpress (Attaches uploaded evidence in Outlook)</div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            <input type="email" id="gstin-sfx-to" placeholder="SafeXpress Email ID (To)..." style="flex:1;min-width:210px;padding:5px 8px;border:1px solid #818cf8;border-radius:6px;font-size:12px;" />
            <input type="email" id="gstin-sfx-cc" placeholder="CC Email (optional)" style="flex:1;min-width:170px;padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:12px;" />
            <label style="display:inline-flex;align-items:center;gap:5px;font-size:11.5px;color:#1e293b;cursor:pointer;">
              <input type="checkbox" id="gstin-sfx-resolve" checked />
              <span>Mark Resolved / Cleared</span>
            </label>
            <button type="button" id="gstin-sfx-send-btn" class="btn btn-primary btn-sm" style="background:#4f46e5;border-color:#4338ca;padding:5px 12px;font-size:12px;">Open Mail Draft with Evidence</button>
          </div>
          <div id="gstin-sfx-mail-msg" class="hint" style="margin-top:5px;font-size:11.5px;font-weight:600;"></div>
        </div>
        <div class="hint" style="margin-top:8px;">Tip: Click <strong>Copy GSTIN &amp; Open Official GST Portal</strong> below to verify live Filing Table (GSTR-1 / GSTR-3B) directly on <code>services.gst.gov.in</code>.</div>
      `;

      const evSwitch = el("gstin-ev-switch");
      const evForm = el("gstin-ev-form");
      const evUploadBtn = el("gstin-ev-upload-btn");
      if (evSwitch && evForm) {
        evSwitch.addEventListener("change", () => {
          evForm.classList.toggle("hidden", !evSwitch.checked);
        });
      }
      if (evUploadBtn) {
        evUploadBtn.addEventListener("click", async () => {
          const fInp = el("gstin-ev-file");
          const nInp = el("gstin-ev-note");
          const msgEl = el("gstin-ev-msg");
          if (!fInp || !fInp.files || !fInp.files.length) {
            if (msgEl) { msgEl.textContent = "Please choose a file first."; msgEl.style.color = "#dc2626"; }
            return;
          }
          const fd = new FormData();
          fd.append("gstin", _activeLookupGstin);
          fd.append("note", (nInp?.value || "").trim());
          fd.append("file", fInp.files[0]);
          evUploadBtn.disabled = true;
          evUploadBtn.textContent = "Uploading...";
          try {
            const ur = await fetch("/api/gstin/evidence/upload", { method: "POST", body: fd });
            const uOut = await ur.json();
            if (!ur.ok) throw new Error(uOut.detail || "Upload failed.");
            openGstinLookupModal(_activeLookupGstin);
          } catch (err) {
            if (msgEl) { msgEl.textContent = err.message; msgEl.style.color = "#dc2626"; }
            evUploadBtn.disabled = false;
            evUploadBtn.textContent = "Upload Evidence";
          }
        });
      }
      const vmSendBtn = el("gstin-vm-send-btn");
      if (vmSendBtn) {
        vmSendBtn.addEventListener("click", async () => {
          const toEmail = (el("gstin-vm-to")?.value || "").trim();
          const ccEmail = (el("gstin-vm-cc")?.value || "").trim();
          const markSent = !!el("gstin-vm-mark")?.checked;
          const msgEl = el("gstin-vm-mail-msg");
          vmSendBtn.disabled = true;
          vmSendBtn.textContent = "Opening Draft...";
          if (msgEl) { msgEl.textContent = "Preparing vendor GSTR-1 follow-up draft with Excel notice..."; msgEl.style.color = "#92400e"; }
          try {
            const mr = await fetch("/api/gstin/draft-vendor-followup-email", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                gstin: _activeLookupGstin,
                to_email: toEmail,
                cc_email: ccEmail,
                mark_resolved: markSent,
              }),
            });
            const out = await mr.json();
            if (!mr.ok) throw new Error(out.detail || "Failed to prepare vendor follow-up email.");
            if (out.followups) {
              _gstFollowups = out.followups;
              if (typeof renderGstVendorSummary === "function") renderGstVendorSummary();
            }
            if (navigator.clipboard && out.body) {
              try { await navigator.clipboard.writeText(out.body); } catch (_) {}
            }
            if (out.mode === "outlook") {
              if (msgEl) {
                msgEl.textContent = `Outlook draft opened to ${out.to_email || "vendor"} with GST Follow-Up Excel attached! Review & click Send.`;
                msgEl.style.color = "#065f46";
              }
              if (typeof showAutoSaveToast === "function") showAutoSaveToast("Vendor follow-up draft ready ✓");
            } else {
              const mailtoUrl = `mailto:${encodeURIComponent(toEmail)}?cc=${encodeURIComponent(ccEmail)}&subject=${encodeURIComponent(out.subject || "")}&body=${encodeURIComponent(out.body || "")}`;
              window.open(mailtoUrl, "_blank", "noopener");
              if (msgEl) {
                msgEl.textContent = "Opened email client. Mail body copied to clipboard (attach Follow-Up Excel manually if needed).";
                msgEl.style.color = "#92400e";
              }
            }
          } catch (err) {
            if (msgEl) { msgEl.textContent = err.message; msgEl.style.color = "#dc2626"; }
          } finally {
            vmSendBtn.disabled = false;
            vmSendBtn.textContent = "Open Vendor Follow-up Draft";
          }
        });
      }
      const sfxSendBtn = el("gstin-sfx-send-btn");
      if (el("gstin-sfx-to")) {
        try { el("gstin-sfx-to").value = localStorage.getItem("vms_sfx_mail_to") || ""; } catch (_) {}
      }
      if (el("gstin-sfx-cc")) {
        try { el("gstin-sfx-cc").value = localStorage.getItem("vms_sfx_mail_cc") || ""; } catch (_) {}
      }
      if (sfxSendBtn) {
        sfxSendBtn.addEventListener("click", async () => {
          const toEmail = (el("gstin-sfx-to")?.value || "").trim();
          const ccEmail = (el("gstin-sfx-cc")?.value || "").trim();
          const markResolved = !!el("gstin-sfx-resolve")?.checked;
          const msgEl = el("gstin-sfx-mail-msg");
          try {
            if (toEmail) localStorage.setItem("vms_sfx_mail_to", toEmail);
            if (ccEmail) localStorage.setItem("vms_sfx_mail_cc", ccEmail);
          } catch (_) {}
          sfxSendBtn.disabled = true;
          sfxSendBtn.textContent = "Opening Draft...";
          if (msgEl) { msgEl.textContent = "Creating email draft with attached evidence..."; msgEl.style.color = "#312e81"; }
          try {
            const mr = await fetch("/api/gstin/draft-safexpress-email", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                gstin: _activeLookupGstin,
                to_email: toEmail,
                cc_email: ccEmail,
                mark_resolved: markResolved,
              }),
            });
            const out = await mr.json();
            if (!mr.ok) throw new Error(out.detail || "Failed to prepare SafeXpress email.");
            if (out.followups) {
              _gstFollowups = out.followups;
              if (typeof renderGstVendorSummary === "function") renderGstVendorSummary();
            }
            if (navigator.clipboard && out.body) {
              try { await navigator.clipboard.writeText(out.body); } catch (_) {}
            }
            if (out.mode === "outlook") {
              if (msgEl) {
                msgEl.textContent = `Outlook draft opened with ${out.attached_count || 0} evidence file(s) attached! Review & click Send in Outlook.`;
                msgEl.style.color = "#065f46";
              }
              if (typeof showAutoSaveToast === "function") showAutoSaveToast("Outlook draft ready with evidence ✓");
            } else {
              const mailtoUrl = `mailto:${encodeURIComponent(toEmail)}?subject=${encodeURIComponent(out.subject || "")}&body=${encodeURIComponent(out.body || "")}`;
              window.open(mailtoUrl, "_blank", "noopener");
              if (msgEl) {
                msgEl.textContent = "Opened email client (please attach the downloaded evidence file manually). Mail body also copied to clipboard.";
                msgEl.style.color = "#92400e";
              }
            }
          } catch (err) {
            if (msgEl) { msgEl.textContent = err.message; msgEl.style.color = "#dc2626"; }
          } finally {
            sfxSendBtn.disabled = false;
            sfxSendBtn.textContent = "Open Mail Draft with Evidence";
          }
        });
      }
      body.querySelectorAll(".gstin-ev-del-btn").forEach((delBtn) => {
        delBtn.addEventListener("click", async () => {
          const sf = delBtn.dataset.sf || "";
          if (!sf) return;
          delBtn.disabled = true;
          try {
            const dr = await fetch(`/api/gstin/evidence/${encodeURIComponent(_activeLookupGstin)}/${encodeURIComponent(sf)}`, { method: "DELETE" });
            if (!dr.ok) throw new Error("Failed to delete evidence.");
            openGstinLookupModal(_activeLookupGstin);
          } catch (err) {
            delBtn.disabled = false;
          }
        });
      });

      const toggleBtn = el("gstin-c-toggle-btn");
      const formEl = el("gstin-contact-form");
      const cancelBtn = el("gstin-c-cancel-btn");
      const saveBtn = el("gstin-c-save-btn");
      if (toggleBtn && formEl) {
        toggleBtn.addEventListener("click", () => {
          formEl.classList.toggle("hidden");
        });
      }
      if (cancelBtn && formEl) {
        cancelBtn.addEventListener("click", () => {
          formEl.classList.add("hidden");
        });
      }
      if (saveBtn) {
        saveBtn.addEventListener("click", async () => {
          const vName = (el("gstin-c-vname")?.value || "").trim();
          const vNum = (el("gstin-c-vnum")?.value || "").trim();
          const cPerson = (el("gstin-c-person")?.value || "").trim();
          const cPhone = (el("gstin-c-phone")?.value || "").trim();
          const cEmail = (el("gstin-c-email")?.value || "").trim();
          const cGstin = (el("gstin-c-gstin")?.value || "").trim().toUpperCase();
          const concernPerson = (el("gstin-c-cperson")?.value || "").trim();
          const concernMobile = (el("gstin-c-cmobile")?.value || "").trim();
          const concernEmail = (el("gstin-c-cemail")?.value || "").trim();
          const msgEl = el("gstin-c-msg");
          if (!vName) {
            if (msgEl) { msgEl.textContent = "Vendor Name is required."; msgEl.style.color = "#dc2626"; }
            return;
          }
          saveBtn.disabled = true;
          saveBtn.textContent = "Saving...";
          try {
            const r = await fetch("/api/vendor-master/contact", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                vendor_name: vName,
                vendor_number: vNum,
                contact_person: cPerson,
                contact_no: cPhone,
                email_id: cEmail,
                gstin: cGstin,
                concern_person: concernPerson,
                concern_mobile: concernMobile,
                concern_email: concernEmail,
              }),
            });
            const out = await r.json();
            if (!r.ok) throw new Error(out.detail || "Failed to save contact details.");
            if (out.vendor) {
              state.audit = state.audit || {};
              const list = state.audit.safexpress_vendor_master || [];
              const norm = (s) => (s || "").trim().replace(/\s+/g, " ").toLowerCase();
              const idx = list.findIndex((m) => norm(m.vendor_name) === norm(out.vendor.vendor_name));
              if (idx >= 0) list[idx] = out.vendor;
              else list.push(out.vendor);
              state.audit.safexpress_vendor_master = list;
              renderAudit(state.audit);
            }
            openGstinLookupModal(_activeLookupGstin);
          } catch (err) {
            if (msgEl) { msgEl.textContent = err.message; msgEl.style.color = "#dc2626"; }
            saveBtn.disabled = false;
            saveBtn.textContent = "Save Contact";
          }
        });
      }
    } catch (err) {
      body.innerHTML = `<div class="error-banner">${escapeHtml(err.message)}</div>`;
    }
  }

  if (el("gstin-download-excel-btn")) {
    el("gstin-download-excel-btn").addEventListener("click", () => {
      if (!_activeLookupGstin) return;
      window.open(`/api/gstin/download/${encodeURIComponent(_activeLookupGstin)}`, "_blank", "noopener");
    });
  }
  if (el("gstin-whatsapp-btn")) {
    el("gstin-whatsapp-btn").addEventListener("click", async () => {
      const d = window._activeLookupData || {};
      const gstin = (_activeLookupGstin || d.gstin || "").trim();
      if (!gstin) return;
      const contacts = d.vendor_master_contacts || [];
      const primary = contacts[0] || {};
      const supplierName = (d.suppliers && d.suppliers[0]) || primary.vendor_name || "Sir/Madam";
      const greetingName = primary.contact_person ? `${primary.contact_person} (${supplierName})` : supplierName;
      const docs = d.docs || [];
      const docLines = docs.slice(0, 15).map((x, idx) =>
        `${idx + 1}. Inv: ${x.invoice_no || "-"} | Dt: ${x.invoice_date || "-"} | Taxable: Rs.${fmtAmount(x.taxable_value)} | GST: Rs.${fmtAmount(x.gst_amt)} (${x.sub_category || x.category || "Mismatch"})`
      );
      if (docs.length > 15) {
        docLines.push(`...and ${docs.length - 15} more invoice(s).`);
      }
      const msgLines = [
        `Dear ${greetingName},`,
        "",
        "Gentle reminder regarding pending GST Return Filing / GSTR-2B Mismatch:",
        `GSTIN: ${gstin}`,
        `Status: ${d.return_status || "Pending in GSTR-2B"}`,
        `Pending Invoices: ${d.doc_count || docs.length}`,
        `Total Taxable: Rs.${fmtAmount(d.total_taxable || 0)}`,
        `Total GST: Rs.${fmtAmount(d.total_gst || 0)}`,
        "",
        ...(docLines.length ? ["Invoice Details:", ...docLines, ""] : []),
        "Kindly file/rectify these invoices in your GSTR-1 return at the earliest so ITC reflects in our GSTR-2B, and confirm once done.",
        "",
        "Regards,",
        "Accounts & Finance Team",
      ];
      const text = msgLines.join("\n");
      if (navigator.clipboard) {
        try { await navigator.clipboard.writeText(text); } catch (_) {}
      }
      // Normalize Indian phone number from Vendor Master (primary or concern person) if available
      const rawPhone = String(primary.contact_no || primary.concern_mobile || "").replace(/\D+/g, "");
      let waPhone = "";
      if (rawPhone.length === 10) waPhone = `91${rawPhone}`;
      else if (rawPhone.length === 12 && rawPhone.startsWith("91")) waPhone = rawPhone;
      else if (rawPhone.length === 11 && rawPhone.startsWith("0")) waPhone = `91${rawPhone.slice(1)}`;
      else if (rawPhone.length >= 10) waPhone = rawPhone.slice(-12);

      const url = waPhone
        ? `https://wa.me/${waPhone}?text=${encodeURIComponent(text)}`
        : `https://wa.me/?text=${encodeURIComponent(text)}`;
      window.open(url, "_blank", "noopener");
    });
  }
  if (el("gstin-email-vendor-btn")) {
    el("gstin-email-vendor-btn").addEventListener("click", () => {
      const box = el("gstin-vendor-mail-box");
      if (box) {
        box.classList.toggle("hidden");
        if (!box.classList.contains("hidden")) {
          box.scrollIntoView({ behavior: "smooth", block: "center" });
          el("gstin-vm-to")?.focus();
        }
      }
    });
  }
  if (el("gstin-email-sfx-btn")) {
    el("gstin-email-sfx-btn").addEventListener("click", () => {
      const box = el("gstin-sfx-mail-box");
      if (box) {
        box.classList.toggle("hidden");
        if (!box.classList.contains("hidden")) {
          box.scrollIntoView({ behavior: "smooth", block: "center" });
          el("gstin-sfx-to")?.focus();
        }
      }
    });
  }
  if (el("gstin-open-portal-btn")) {
    el("gstin-open-portal-btn").addEventListener("click", async () => {
      if (_activeLookupGstin && navigator.clipboard) {
        try { await navigator.clipboard.writeText(_activeLookupGstin); } catch (_) {}
      }
      window.open("https://services.gst.gov.in/services/searchtp", "_blank", "noopener");
    });
  }
  ["gstin-modal-close", "gstin-modal-ok"].forEach((id) => {
    if (el(id)) {
      el(id).addEventListener("click", () => {
        if (el("gstin-modal")) el("gstin-modal").classList.add("hidden");
      });
    }
  });

  document.querySelectorAll(".gst-tab-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".gst-tab-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      const tab = pill.dataset.gsttab || "records";
      if (el("gst-panel-records")) el("gst-panel-records").classList.toggle("hidden", tab !== "records");
      if (el("gst-panel-summary")) el("gst-panel-summary").classList.toggle("hidden", tab !== "summary");
      if (tab === "summary") renderGstVendorSummary();
    });
  });

  if (el("gst-summary-search")) {
    el("gst-summary-search").addEventListener("input", () => renderGstVendorSummary());
  }
  if (el("gst-summary-status-filter")) {
    el("gst-summary-status-filter").addEventListener("change", () => renderGstVendorSummary());
  }
  if (el("gst-summary-tbody")) {
    el("gst-summary-tbody").addEventListener("click", async (ev) => {
      const gLink = ev.target.closest(".gstin-check-link");
      if (gLink && gLink.dataset.gstin) {
        openGstinLookupModal(gLink.dataset.gstin);
        return;
      }
      const vJump = ev.target.closest(".gst-sum-filter-vendor");
      if (vJump && vJump.dataset.vendor) {
        if (el("gst-snapshot-load-btn")) {
    el("gst-snapshot-load-btn").addEventListener("click", async () => {
      const sid = el("gst-snapshot-select")?.value || "";
      try {
        const url = sid ? `/api/gst-mismatch/snapshots/${encodeURIComponent(sid)}` : "/api/gst-mismatch";
        const res = await fetch(url);
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to load snapshot.");
        if (data.has_data) applyGstPayload(data);
      } catch (err) {
        showError(err.message);
      }
    });
  }
  if (el("gst-snapshot-save-btn")) {
    el("gst-snapshot-save-btn").addEventListener("click", async () => {
      const dt = el("gst-upload-date")?.value || new Date().toISOString().slice(0, 10);
      try {
        const res = await fetch(`/api/gst-mismatch/snapshots/save?report_date=${encodeURIComponent(dt)}`, { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to save snapshot.");
        if (data.snapshots) renderGstSnapshots(data.snapshots, data.snapshot?.snapshot_id || "");
        if (typeof showAutoSaveToast === "function") showAutoSaveToast(`GST snapshot saved (${dt}) ✓`);
      } catch (err) {
        showError(err.message);
      }
    });
  }
  if (el("gst-snapshot-del-btn")) {
    el("gst-snapshot-del-btn").addEventListener("click", async () => {
      const sid = el("gst-snapshot-select")?.value || "";
      if (!sid) return;
      try {
        const res = await fetch(`/api/gst-mismatch/snapshots/${encodeURIComponent(sid)}`, { method: "DELETE" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to delete snapshot.");
        renderGstSnapshots(data.snapshots || [], "");
      } catch (err) {
        showError(err.message);
      }
    });
  }

  if (el("gst-search")) {
          el("gst-search").value = vJump.dataset.vendor;
          _gstPage = 1;
          renderGstMismatchView();
        }
        document.querySelectorAll(".gst-tab-pill").forEach((p) => {
          p.classList.toggle("active", p.dataset.gsttab === "records");
        });
        if (el("gst-panel-records")) el("gst-panel-records").classList.remove("hidden");
        if (el("gst-panel-summary")) el("gst-panel-summary").classList.add("hidden");
        return;
      }
      const editBtn = ev.target.closest(".gst-fu-edit-btn");
      const saveBtn = ev.target.closest(".gst-fu-save-btn");
      const cancelBtn = ev.target.closest(".gst-fu-cancel-btn");
      const tr = ev.target.closest("tr");
      if (!tr) return;

      if (editBtn) {
        const curStatus = tr.querySelector(".gst-fu-status-cell")?.textContent.trim() || "Pending Follow-up";
        const curRemarks = tr.querySelector(".gst-fu-remarks-cell")?.textContent.trim() || "";
        const statuses = [
          "Pending Follow-up",
          "Email/Call Sent",
          "Vendor Promised GSTR-1",
          "Resolved / Corrected",
          "Hold Payment",
        ];
        tr.querySelector(".gst-fu-status-cell").innerHTML = `<select class="gst-fu-inp-status" style="padding:4px 6px;border:1px solid #94a3b8;border-radius:5px;font-size:11.5px;">` +
          statuses.map((s) => `<option value="${escapeHtml(s)}" ${s === curStatus ? "selected" : ""}>${escapeHtml(s)}</option>`).join("") +
          `</select>`;
        tr.querySelector(".gst-fu-remarks-cell").innerHTML = `<input type="text" class="gst-fu-inp-remarks" value="${escapeHtml(curRemarks === "—" ? "" : curRemarks)}" placeholder="Enter follow-up remarks..." style="width:210px;padding:4px 6px;border:1px solid #94a3b8;border-radius:5px;font-size:12px;" />`;
        tr.querySelector(".gst-fu-action-cell").innerHTML = `
          <button type="button" class="btn btn-primary btn-sm gst-fu-save-btn" style="padding:4px 9px;font-size:11.5px;">Save</button>
          <button type="button" class="btn btn-secondary btn-sm gst-fu-cancel-btn" style="padding:4px 8px;font-size:11.5px;margin-left:4px;">Cancel</button>
        `;
      } else if (cancelBtn) {
        renderGstVendorSummary();
      } else if (saveBtn) {
        const key = tr.dataset.gkey || "";
        const sName = tr.dataset.sname || "";
        const gstin = tr.dataset.gstin || "";
        const status = tr.querySelector(".gst-fu-inp-status")?.value || "Pending Follow-up";
        const remarks = tr.querySelector(".gst-fu-inp-remarks")?.value.trim() || "";
        saveBtn.disabled = true;
        saveBtn.textContent = "Saving...";
        try {
          const res = await fetch("/api/gst-mismatch/followup", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ supplier_key: key, supplier_name: sName, gstin, status, remarks }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "Failed to save follow-up.");
          _gstFollowups = data.followups || _gstFollowups;
          renderGstVendorSummary();
        } catch (err) {
          showError(err.message);
          saveBtn.disabled = false;
          saveBtn.textContent = "Save";
        }
      }
    });
  }

  if (el("btn-header-reports")) {
    el("btn-header-reports").addEventListener("click", () => switchView("reports"));
  }

  // Fixed Deposit Management System (Multi-Company, One Window)
  let _fdData = { fds: [], companies: [], summary: {} };
  const fdBadgeClass = (st) => {
    if (st === "Maturing Soon") return "badge-mismatch";
    if (st === "Matured") return "badge-missing-sx";
    if (st === "Closed / Redeemed" || st === "Renewed") return "badge-missing-am";
    return "badge-matched";
  };
  const updateFdCalcPreview = () => {
    const p = parseFloat(el("fd-principal")?.value || "0") || 0;
    const r = parseFloat(el("fd-rate")?.value || "0") || 0;
    const s = el("fd-start")?.value || "";
    const m = el("fd-maturity-date")?.value || "";
    const prev = el("fd-calc-preview");
    if (!prev) return;
    if (p > 0 && r > 0 && s && m) {
      const days = Math.max(0, Math.round((new Date(m) - new Date(s)) / 86400000));
      const mat = p * Math.pow(1 + r / 400, 4 * (days / 365));
      prev.textContent = `Auto Estimate: Maturity ₹${fmtAmount(mat)} | Interest ₹${fmtAmount(mat - p)} (${days} days)`;
    } else {
      prev.textContent = "";
    }
  };
  ["fd-principal", "fd-rate", "fd-start", "fd-maturity-date"].forEach((id) => {
    if (el(id)) el(id).addEventListener("input", updateFdCalcPreview);
  });

  const renderFds = () => {
    const tbody = el("fd-tbody");
    if (!tbody) return;
    const fySel = el("fd-fy-filter");
    const coSel = el("fd-company-filter");
    const dl = el("fd-company-datalist");
    const companies = _fdData.companies || [];
    const fys = _fdData.financial_years || [];
    if (fySel) {
      const prevFy = fySel.value || "all";
      fySel.innerHTML = `<option value="all">All FYs (${fys.length})</option>` +
        fys.map((y) => `<option value="${escapeHtml(y)}" ${y === prevFy ? "selected" : ""}>FY ${escapeHtml(y)}</option>`).join("");
    }
    if (coSel) {
      const prev = coSel.value || "all";
      coSel.innerHTML = `<option value="all">All Companies (${companies.length})</option>` +
        companies.map((c) => `<option value="${escapeHtml(c)}" ${c === prev ? "selected" : ""}>${escapeHtml(c)}</option>`).join("");
    }
    if (dl) {
      dl.innerHTML = companies.map((c) => `<option value="${escapeHtml(c)}"></option>`).join("");
    }

    const fyFilter = el("fd-fy-filter")?.value || "all";
    const coFilter = el("fd-company-filter")?.value || "all";
    const stFilter = el("fd-status-filter")?.value || "all";
    const q = (el("fd-search")?.value || "").trim().toLowerCase();

    const rows = (_fdData.fds || []).filter((x) => {
      if (fyFilter !== "all" && (x.financial_year || "") !== fyFilter) return false;
      if (coFilter !== "all" && (x.company_name || "") !== coFilter) return false;
      if (stFilter !== "all" && (x.computed_status || "") !== stFilter) return false;
      if (q) {
        const blob = `${x.financial_year || ""} ${x.company_name} ${x.bank_name} ${x.branch} ${x.fd_number} ${x.cid || ""} ${x.lien_or_purpose} ${x.remarks} ${x.computed_status}`.toLowerCase();
        if (!blob.includes(q)) return false;
      }
      return true;
    });

    const active = rows.filter((x) => x.computed_status !== "Closed / Redeemed");
    const sumP = active.reduce((a, x) => a + (Number(x.principal_amount) || 0), 0);
    const sumM = active.reduce((a, x) => a + (Number(x.maturity_amount) || 0), 0);
    const sumI = active.reduce((a, x) => a + (Number(x.interest_earned) || 0), 0);
    const soon = active.filter((x) => x.computed_status === "Maturing Soon").length;
    const matured = active.filter((x) => x.computed_status === "Matured").length;
    if (el("fd-kpi-principal")) el("fd-kpi-principal").textContent = `₹${fmtAmount(sumP)}`;
    if (el("fd-kpi-maturity")) el("fd-kpi-maturity").textContent = `₹${fmtAmount(sumM)}`;
    if (el("fd-kpi-interest")) el("fd-kpi-interest").textContent = `₹${fmtAmount(sumI)}`;
    if (el("fd-kpi-count")) el("fd-kpi-count").textContent = `${active.length} active FD(s)`;
    if (el("fd-kpi-soon")) el("fd-kpi-soon").textContent = String(soon);
    if (el("fd-kpi-matured")) el("fd-kpi-matured").textContent = `${matured} matured`;

    const tfoot = el("fd-tfoot");
    const sumRowP = rows.reduce((a, x) => a + (Number(x.principal_amount) || 0), 0);
    const sumRowI = rows.reduce((a, x) => a + (Number(x.interest_earned) || 0), 0);
    const sumRowT = rows.reduce((a, x) => a + (Number(x.tds_deducted) || 0), 0);
    const sumRowM = rows.reduce((a, x) => a + (Number(x.maturity_amount) || 0), 0);

    tbody.innerHTML = rows.length
      ? rows.map((x, idx) => {
          const fyTxt = x.financial_year ? x.financial_year : "—";
          const tdsSub = Number(x.tds_deducted || 0) > 0 ? `<div style="font-size:9px;color:#64748b;font-weight:500;">TDS ${fmtAmount(x.tds_deducted)}</div>` : "";
          const recdSub = Number(x.received_during || 0) > 0 ? `<div style="font-size:9px;color:#0f766e;font-weight:600;">Recd</div>` : "";
          const effSub = x.effective_yield_pct && Math.abs(x.effective_yield_pct - x.interest_rate) > 0.01
            ? `<div style="font-size:9px;color:#475569;">Eff ${Number(x.effective_yield_pct).toFixed(2)}%</div>`
            : "";
          const scanIcon = x.scan_url ? `<span title="Bank Scan Attached" style="display:inline-block;margin-left:3px;font-size:8.5px;background:#dcfce7;color:#166534;padding:0 4px;border-radius:999px;font-weight:700;">PDF</span>` : "";
          const statusShort = x.computed_status === "Closed / Redeemed" ? "Closed" : (x.computed_status === "Maturing Soon" ? "Soon" : x.computed_status);
          return `<tr data-fdid="${escapeHtml(x.fd_id)}" style="transition:background 0.12s;">
            <td class="center" style="padding:4px 3px;color:#64748b;font-weight:600;font-size:10.5px;">${idx + 1}</td>
            <td style="padding:4px 6px;line-height:1.2;">
              <a href="javascript:void(0)" class="fd-deep-link" data-fdid="${escapeHtml(x.fd_id)}" style="color:#0f172a;font-weight:700;text-decoration:none;border-bottom:1px dashed #cbd5e1;font-size:11px;">${escapeHtml(x.company_name)}</a>${scanIcon}
              <div style="font-size:9.5px;color:#475569;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:210px;" title="${escapeHtml(x.bank_name)}${x.cid ? ` · CID ${escapeHtml(x.cid)}` : ""}">${escapeHtml(x.bank_name)}${x.cid ? ` · ${escapeHtml(x.cid)}` : ""}</div>
            </td>
            <td style="padding:4px 5px;white-space:nowrap;">
              <a href="javascript:void(0)" class="fd-deep-link" data-fdid="${escapeHtml(x.fd_id)}" style="font-family:ui-monospace,Consolas,monospace;font-size:10.5px;color:#1d4ed8;font-weight:600;text-decoration:none;">${escapeHtml(x.fd_number || "—")}</a>
            </td>
            <td class="right" style="padding:5px 6px;font-variant-numeric:tabular-nums;white-space:nowrap;font-weight:700;font-size:12.5px;">${fmtAmount(x.principal_amount)}</td>
            <td class="center" style="padding:5px 4px;line-height:1.15;white-space:nowrap;" title="${escapeHtml(x.rate_source || "Manual")} | Eff. FY Yield: ${Number(x.effective_yield_pct || 0).toFixed(2)}%">
              <strong style="color:#1e3a8a;font-size:11.5px;">${Number(x.interest_rate || 0).toFixed(2)}%</strong>${effSub}
            </td>
            <td class="right" style="padding:5px 6px;font-variant-numeric:tabular-nums;white-space:nowrap;color:#047857;font-weight:700;line-height:1.15;font-size:12.5px;">
              ${fmtAmount(x.interest_earned)}${tdsSub}
            </td>
            <td class="right" style="padding:5px 6px;font-variant-numeric:tabular-nums;white-space:nowrap;line-height:1.15;font-size:12.5px;">
              <strong style="color:#0f172a;">${fmtAmount(x.maturity_amount)}</strong>${recdSub}
            </td>
            <td class="center" style="padding:4px 4px;white-space:nowrap;">
              <span class="badge ${fdBadgeClass(x.computed_status)}" style="font-size:9.5px;padding:2px 6px;" title="${escapeHtml(x.computed_status)}">${escapeHtml(statusShort)}</span>
            </td>
            <td class="center" style="padding:4px 4px;white-space:nowrap;">
              <button type="button" class="btn btn-sm fd-actions-toggle" data-fdid="${escapeHtml(x.fd_id)}" style="padding:3px 9px;font-size:10px;background:#0f172a;color:#fff;border:none;font-weight:600;border-radius:6px;cursor:pointer;">Actions ▾</button>
            </td>
          </tr>`;
        }).join("")
      : `<tr><td colspan="9" class="center" style="padding:20px;color:#64748b;">No Fixed Deposits found. Click <strong>+ Add Fixed Deposit</strong>, <strong>Upload FD Excel</strong>, or <strong>Scan FD Copy (AI)</strong>.</td></tr>`;

    if (tfoot) {
      tfoot.innerHTML = rows.length
        ? `<tr style="background:#f1f5f9;font-weight:800;border-top:2px solid #cbd5e1;position:sticky;bottom:0;font-size:10.5px;">
            <td colspan="3" class="right" style="padding:6px 6px;color:#0f172a;">TOTAL (${rows.length})</td>
            <td class="right" style="padding:6px 6px;color:#0f172a;font-variant-numeric:tabular-nums;white-space:nowrap;font-size:12px;">₹${fmtAmount(sumRowP)}</td>
            <td class="center" style="padding:6px 4px;color:#1e3a8a;white-space:nowrap;font-size:11.5px;">${sumRowP > 0 ? ((sumRowI / sumRowP) * 100).toFixed(2) + "%" : "—"}</td>
            <td class="right" style="padding:6px 6px;color:#047857;font-variant-numeric:tabular-nums;white-space:nowrap;font-size:12px;">₹${fmtAmount(sumRowI)}<div style="font-size:9.5px;color:#64748b;font-weight:600;">TDS ₹${fmtAmount(sumRowT)}</div></td>
            <td class="right" style="padding:6px 6px;color:#0f172a;font-variant-numeric:tabular-nums;white-space:nowrap;font-size:12px;">₹${fmtAmount(sumRowM)}</td>
            <td colspan="2" class="center" style="padding:6px 4px;font-size:9.5px;color:#475569;font-weight:600;">Click View</td>
          </tr>`
        : "";
    }
  };

  const loadFds = async () => {
    try {
      const res = await fetch("/api/fds");
      const data = await res.json();
      if (res.ok) {
        _fdData = data;
        renderFds();
      }
    } catch (_) {}
  };
  loadFds();

  const clearFdForm = () => {
    if (el("fd-edit-id")) el("fd-edit-id").value = "";
    if (el("fd-form-title")) el("fd-form-title").textContent = "Add New Fixed Deposit";
    ["fd-company", "fd-bank", "fd-branch", "fd-number", "fd-principal", "fd-rate", "fd-start", "fd-maturity-date", "fd-maturity-amt", "fd-tds", "fd-lien", "fd-remarks", "fd-scan-filename", "fd-scan-stored-name", "fd-scan-url", "fd-fy", "fd-cid", "fd-rate-source"].forEach((id) => {
      if (el(id)) el(id).value = "";
    });
    if (el("fd-type")) el("fd-type").value = "Cumulative";
    if (el("fd-status")) el("fd-status").value = "Active";
    if (el("fd-form-err")) el("fd-form-err").classList.add("hidden");
    if (el("fd-calc-preview")) el("fd-calc-preview").textContent = "";
    if (el("fd-scan-preview")) el("fd-scan-preview").innerHTML = "";
  };

  if (el("fd-add-toggle-btn")) {
    el("fd-add-toggle-btn").addEventListener("click", () => {
      clearFdForm();
      el("fd-form-panel")?.classList.remove("hidden");
      el("fd-company")?.focus();
    });
  }
  ["fd-form-close", "fd-cancel-btn"].forEach((id) => {
    if (el(id)) el(id).addEventListener("click", () => el("fd-form-panel")?.classList.add("hidden"));
  });
  const renderBankwiseSummaryInModal = () => {
    const fyFilter = el("fd-fy-filter")?.value || "all";
    const coFilter = el("fd-company-filter")?.value || "all";
    const scoped = (_fdData.fds || []).filter((x) => {
      if (fyFilter !== "all" && (x.financial_year || "") !== fyFilter) return false;
      if (coFilter !== "all" && (x.company_name || "") !== coFilter) return false;
      return true;
    });
    const byBank = {};
    scoped.forEach((x) => {
      const b = (x.bank_name || "Unspecified").trim();
      if (!byBank[b]) byBank[b] = { cnt: 0, p: 0, i: 0, t: 0, m: 0, companies: new Set() };
      byBank[b].cnt += 1;
      byBank[b].p += Number(x.principal_amount) || 0;
      byBank[b].i += Number(x.interest_earned) || 0;
      byBank[b].t += Number(x.tds_deducted) || 0;
      byBank[b].m += Number(x.maturity_amount) || 0;
      if (x.company_name) byBank[b].companies.add(x.company_name);
    });
    const entries = Object.entries(byBank).sort((a, b) => b[1].p - a[1].p);
    let totCnt = 0, totP = 0, totI = 0, totT = 0, totM = 0;
    const rowsHtml = entries.map(([bank, b], idx) => {
      totCnt += b.cnt; totP += b.p; totI += b.i; totT += b.t; totM += b.m;
      const yieldPct = b.p > 0 ? ((b.i / b.p) * 100).toFixed(2) + "%" : "—";
      return `<tr>
        <td class="center" style="padding:6px 5px;color:#64748b;">${idx + 1}</td>
        <td style="padding:6px 8px;">
          <a href="javascript:void(0)" class="fdbw-pick-bank" data-bank="${escapeHtml(bank)}" style="color:#0f766e;font-weight:700;text-decoration:none;border-bottom:1px dashed #14b8a6;">${escapeHtml(bank)}</a>
          <div style="font-size:10px;color:#64748b;">${b.companies.size} company(s)</div>
        </td>
        <td class="center" style="padding:6px 6px;font-weight:700;">${b.cnt}</td>
        <td class="right" style="padding:6px 8px;font-variant-numeric:tabular-nums;white-space:nowrap;">₹${fmtAmount(b.p)}</td>
        <td class="center" style="padding:6px 6px;color:#1e3a8a;font-weight:700;">${yieldPct}</td>
        <td class="right" style="padding:6px 8px;font-variant-numeric:tabular-nums;white-space:nowrap;color:#047857;font-weight:600;">₹${fmtAmount(b.i)}<div style="font-size:9.5px;color:#64748b;font-weight:500;">TDS ₹${fmtAmount(b.t)}</div></td>
        <td class="right" style="padding:6px 8px;font-variant-numeric:tabular-nums;white-space:nowrap;font-weight:700;">₹${fmtAmount(b.m)}</td>
      </tr>`;
    }).join("");
    const subTxt = `${entries.length} Bank(s)  •  ${totCnt} FD(s)  •  ${fyFilter === "all" ? "All FYs" : `FY ${fyFilter}`}  •  ${coFilter === "all" ? "All Companies" : coFilter}`;
    if (el("fdbw-sub")) el("fdbw-sub").textContent = subTxt;
    if (el("fdbw-clear-btn")) el("fdbw-clear-btn").textContent = "Show All Banks";
    if (el("fdbw-body")) {
      el("fdbw-body").innerHTML = entries.length
        ? `<table class="gst-summary-table" style="width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border-radius:10px;overflow:hidden;border:1px solid #e2e8f0;">
            <thead>
              <tr>
                <th class="center" style="padding:7px 5px;width:36px;">#</th>
                <th style="padding:7px 8px;">Bank Name (click to view FDs inside popup)</th>
                <th class="center" style="padding:7px 6px;width:62px;">FDs</th>
                <th class="right" style="padding:7px 8px;">Total Principal</th>
                <th class="center" style="padding:7px 6px;width:72px;">Yield %</th>
                <th class="right" style="padding:7px 8px;">Total Interest</th>
                <th class="right" style="padding:7px 8px;">Maturity / Bal</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
            <tfoot>
              <tr style="background:#f0fdfa;font-weight:800;border-top:2px solid #99f6e4;">
                <td colspan="2" class="right" style="padding:8px;">GRAND TOTAL</td>
                <td class="center" style="padding:8px 6px;">${totCnt}</td>
                <td class="right" style="padding:8px;white-space:nowrap;">₹${fmtAmount(totP)}</td>
                <td class="center" style="padding:8px 6px;color:#1e3a8a;">${totP > 0 ? ((totI / totP) * 100).toFixed(2) + "%" : "—"}</td>
                <td class="right" style="padding:8px;color:#047857;white-space:nowrap;">₹${fmtAmount(totI)}<div style="font-size:9.5px;color:#64748b;font-weight:600;">TDS ₹${fmtAmount(totT)}</div></td>
                <td class="right" style="padding:8px;white-space:nowrap;">₹${fmtAmount(totM)}</td>
              </tr>
            </tfoot>
          </table>`
        : `<div class="center" style="padding:24px;color:#64748b;">No Fixed Deposit data found for current filters.</div>`;
      el("fdbw-body").querySelectorAll(".fdbw-pick-bank").forEach((a) => {
        a.addEventListener("click", () => renderBankDetailInModal(a.dataset.bank || ""));
      });
    }
  };

  const renderBankDetailInModal = (bankName) => {
    const fyFilter = el("fd-fy-filter")?.value || "all";
    const coFilter = el("fd-company-filter")?.value || "all";
    const bankRows = (_fdData.fds || []).filter((x) => {
      if ((x.bank_name || "Unspecified").trim() !== bankName) return false;
      if (fyFilter !== "all" && (x.financial_year || "") !== fyFilter) return false;
      if (coFilter !== "all" && (x.company_name || "") !== coFilter) return false;
      return true;
    });
    let totP = 0, totI = 0, totT = 0, totM = 0;
    const rowsHtml = bankRows.map((x, idx) => {
      totP += Number(x.principal_amount) || 0;
      totI += Number(x.interest_earned) || 0;
      totT += Number(x.tds_deducted) || 0;
      totM += Number(x.maturity_amount) || 0;
      const statusShort = x.computed_status === "Closed / Redeemed" ? "Closed" : (x.computed_status === "Maturing Soon" ? "Soon" : x.computed_status);
      return `<tr>
        <td class="center" style="padding:5px 4px;color:#64748b;">${idx + 1}</td>
        <td style="padding:5px 7px;">
          <a href="javascript:void(0)" class="fdbw-open-deep" data-fdid="${escapeHtml(x.fd_id)}" style="color:#0f172a;font-weight:700;text-decoration:none;border-bottom:1px dashed #cbd5e1;">${escapeHtml(x.company_name)}</a>
          ${x.cid ? `<div style="font-size:9.5px;color:#64748b;">CID ${escapeHtml(x.cid)}</div>` : ""}
        </td>
        <td style="padding:5px 6px;font-family:ui-monospace,Consolas,monospace;font-size:10.5px;color:#1d4ed8;font-weight:600;white-space:nowrap;">${escapeHtml(x.fd_number || "—")}</td>
        <td class="right" style="padding:5px 7px;white-space:nowrap;font-variant-numeric:tabular-nums;">₹${fmtAmount(x.principal_amount)}</td>
        <td class="center" style="padding:5px 5px;color:#1e3a8a;font-weight:700;white-space:nowrap;">${Number(x.interest_rate || 0).toFixed(2)}%${x.effective_yield_pct && Math.abs(x.effective_yield_pct - x.interest_rate) > 0.01 ? `<div style="font-size:9px;color:#475569;">Eff ${Number(x.effective_yield_pct).toFixed(2)}%</div>` : ""}</td>
        <td class="right" style="padding:5px 7px;color:#047857;font-weight:600;white-space:nowrap;">₹${fmtAmount(x.interest_earned)}<div style="font-size:9px;color:#64748b;font-weight:500;">TDS ₹${fmtAmount(x.tds_deducted)}</div></td>
        <td class="right" style="padding:5px 7px;font-weight:700;white-space:nowrap;">₹${fmtAmount(x.maturity_amount)}</td>
        <td class="center" style="padding:5px 5px;white-space:nowrap;"><span class="badge ${fdBadgeClass(x.computed_status)}" style="font-size:9.5px;padding:2px 6px;">${escapeHtml(statusShort)}</span></td>
      </tr>`;
    }).join("");
    if (el("fdbw-sub")) el("fdbw-sub").textContent = `${bankName}  •  ${bankRows.length} FD(s)  •  ${fyFilter === "all" ? "All FYs" : `FY ${fyFilter}`}`;
    if (el("fdbw-clear-btn")) el("fdbw-clear-btn").textContent = "← Back to All Banks";
    if (el("fdbw-body")) {
      el("fdbw-body").innerHTML = `
        <table class="gst-summary-table" style="width:100%;border-collapse:collapse;font-size:11px;background:#fff;border-radius:10px;overflow:hidden;border:1px solid #e2e8f0;">
          <thead>
            <tr>
              <th class="center" style="padding:6px 4px;width:32px;">#</th>
              <th style="padding:6px 7px;">Company</th>
              <th style="padding:6px 6px;">FD No.</th>
              <th class="right" style="padding:6px 7px;">Principal (₹)</th>
              <th class="center" style="padding:6px 5px;">Rate %</th>
              <th class="right" style="padding:6px 7px;">Interest (₹)</th>
              <th class="right" style="padding:6px 7px;">Maturity / Bal (₹)</th>
              <th class="center" style="padding:6px 5px;">Status</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
          <tfoot>
            <tr style="background:#f0fdfa;font-weight:800;border-top:2px solid #99f6e4;">
              <td colspan="3" class="right" style="padding:7px;">TOTAL (${bankRows.length})</td>
              <td class="right" style="padding:7px;white-space:nowrap;">₹${fmtAmount(totP)}</td>
              <td class="center" style="padding:7px 5px;color:#1e3a8a;">${totP > 0 ? ((totI / totP) * 100).toFixed(2) + "%" : "—"}</td>
              <td class="right" style="padding:7px;color:#047857;white-space:nowrap;">₹${fmtAmount(totI)}<div style="font-size:9px;color:#64748b;font-weight:600;">TDS ₹${fmtAmount(totT)}</div></td>
              <td class="right" style="padding:7px;white-space:nowrap;">₹${fmtAmount(totM)}</td>
              <td></td>
            </tr>
          </tfoot>
        </table>`;
      el("fdbw-body").querySelectorAll(".fdbw-open-deep").forEach((a) => {
        a.addEventListener("click", () => openFdDeepView(a.dataset.fdid));
      });
    }
  };

  if (el("fd-bankwise-btn")) {
    el("fd-bankwise-btn").addEventListener("click", () => {
      renderBankwiseSummaryInModal();
      el("fd-bankwise-modal")?.classList.remove("hidden");
    });
  }
  ["fdbw-close", "fdbw-close-2"].forEach((id) => {
    if (el(id)) el(id).addEventListener("click", () => el("fd-bankwise-modal")?.classList.add("hidden"));
  });
  if (el("fdbw-clear-btn")) {
    el("fdbw-clear-btn").addEventListener("click", () => renderBankwiseSummaryInModal());
  }

  if (el("fd-download-btn")) {
    el("fd-download-btn").addEventListener("click", (ev) => {
      ev.stopPropagation();
      closeFdActionMenu();
      const btn = el("fd-download-btn");
      const rect = btn.getBoundingClientRect();
      const co = encodeURIComponent(el("fd-company-filter")?.value || "all");
      const fy = encodeURIComponent(el("fd-fy-filter")?.value || "all");
      const menu = document.createElement("div");
      menu.id = "fd-floating-menu";
      menu.style.cssText = "position:fixed;z-index:1500;min-width:195px;background:#fff;border:1px solid #cbd5e1;border-radius:9px;box-shadow:0 10px 28px rgba(15,23,42,0.18);padding:5px;font-size:12px;";
      const mkItem = (label, color, url) => {
        const a = document.createElement("a");
        a.href = url;
        a.target = "_blank";
        a.textContent = label;
        a.style.cssText = `display:block;padding:7px 11px;color:${color};font-weight:700;border-radius:6px;text-decoration:none;font-size:12px;`;
        a.onmouseenter = () => { a.style.background = "#f1f5f9"; };
        a.onmouseleave = () => { a.style.background = "transparent"; };
        a.onclick = () => closeFdActionMenu();
        return a;
      };
      menu.appendChild(mkItem("Download Excel (.xlsx)", "#047857", `/api/fds/download?company=${co}&fy=${fy}`));
      menu.appendChild(mkItem("Download PDF (.pdf)", "#b91c1c", `/api/fds/download-pdf?company=${co}&fy=${fy}`));
      document.body.appendChild(menu);
      menu.style.left = `${Math.min(window.innerWidth - 205, Math.max(8, rect.right - 195))}px`;
      menu.style.top = `${rect.bottom + 5}px`;
      _fdMenuEl = menu;
    });
  }

  ["fd-fy-filter", "fd-company-filter", "fd-status-filter"].forEach((id) => {
    if (el(id)) el(id).addEventListener("change", renderFds);
  });
  if (el("fd-search")) el("fd-search").addEventListener("input", renderFds);

  if (el("fd-ai-scan-btn") && el("fd-ai-scan-input")) {
    el("fd-ai-scan-btn").addEventListener("click", () => {
      el("fd-ai-scan-input").value = "";
      el("fd-ai-scan-input").click();
    });
    el("fd-ai-scan-input").addEventListener("change", async (ev) => {
      const file = ev.target.files?.[0];
      if (!file) return;
      const btn = el("fd-ai-scan-btn");
      const statusEl = el("fd-upload-status");
      btn.disabled = true;
      btn.textContent = "Scanning with AI...";
      if (statusEl) {
        statusEl.classList.remove("hidden");
        statusEl.style.background = "#f5f3ff";
        statusEl.style.color = "#5b21b6";
        statusEl.style.borderColor = "#ddd6fe";
        statusEl.textContent = `Storing "${file.name}" and extracting FD figures via Gemini AI...`;
      }
      try {
        const fd = new FormData();
        fd.append("file", file);
        const res = await fetch("/api/fds/scan-extract", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "FD scan extraction failed.");
        const ex = data.extracted || {};
        clearFdForm();
        if (el("fd-form-title")) el("fd-form-title").textContent = `AI Extracted FD — Review & Save (${data.extractor_mode || "AI"})`;
        if (el("fd-company")) el("fd-company").value = ex.company_name || "";
        if (el("fd-bank")) el("fd-bank").value = ex.bank_name || "";
        if (el("fd-branch")) el("fd-branch").value = ex.branch || "";
        if (el("fd-number")) el("fd-number").value = ex.fd_number || "";
        if (el("fd-type")) el("fd-type").value = ex.fd_type || "Cumulative";
        if (el("fd-principal")) el("fd-principal").value = ex.principal_amount || "";
        if (el("fd-rate")) el("fd-rate").value = ex.interest_rate || "";
        if (el("fd-start")) el("fd-start").value = ex.start_date || "";
        if (el("fd-maturity-date")) el("fd-maturity-date").value = ex.maturity_date || "";
        if (el("fd-maturity-amt")) el("fd-maturity-amt").value = ex.maturity_amount ?? "";
        if (el("fd-tds")) el("fd-tds").value = ex.tds_deducted || "";
        if (el("fd-lien")) el("fd-lien").value = ex.lien_or_purpose || "";
        if (el("fd-remarks")) el("fd-remarks").value = ex.remarks || "";
        if (el("fd-fy")) el("fd-fy").value = ex.financial_year || "";
        if (el("fd-cid")) el("fd-cid").value = ex.cid || "";
        if (el("fd-rate-source")) el("fd-rate-source").value = data.extractor_mode || "AI";
        if (el("fd-scan-filename")) el("fd-scan-filename").value = data.scan_filename || "";
        if (el("fd-scan-stored-name")) el("fd-scan-stored-name").value = data.scan_stored_name || "";
        if (el("fd-scan-url")) el("fd-scan-url").value = data.scan_url || "";
        if (el("fd-scan-preview") && data.scan_url) {
          el("fd-scan-preview").innerHTML = `Scan Stored: <a href="${escapeHtml(data.scan_url)}" target="_blank" style="color:#1d4ed8;text-decoration:underline;">${escapeHtml(data.scan_filename || "View Copy")}</a>`;
        }
        updateFdCalcPreview();
        el("fd-form-panel")?.classList.remove("hidden");
        if (statusEl) {
          statusEl.style.background = "#ecfdf5";
          statusEl.style.color = "#065f46";
          statusEl.style.borderColor = "#a7f3d0";
          const note = ex.confidence_note ? ` | ${ex.confidence_note}` : "";
          statusEl.textContent = `Stored "${data.scan_filename}" and auto-filled figures via ${data.extractor_mode}.${note} Verify below & click "Save Fixed Deposit".`;
        }
      } catch (err) {
        if (statusEl) {
          statusEl.style.background = "#fef2f2";
          statusEl.style.color = "#991b1b";
          statusEl.style.borderColor = "#fecaca";
          statusEl.textContent = `Scan failed: ${err.message}`;
        }
      } finally {
        btn.disabled = false;
        btn.textContent = "Scan FD Copy (AI)";
      }
    });
  }

  if (el("fd-upload-btn") && el("fd-upload-input")) {
    el("fd-upload-btn").addEventListener("click", () => {
      el("fd-upload-input").value = "";
      el("fd-upload-input").click();
    });
    el("fd-upload-input").addEventListener("change", async (ev) => {
      const fileList = Array.from(ev.target.files || []);
      if (!fileList.length) return;
      const btn = el("fd-upload-btn");
      const statusEl = el("fd-upload-status");
      btn.disabled = true;
      btn.textContent = "Uploading & Calculating...";
      if (statusEl) {
        statusEl.classList.remove("hidden");
        statusEl.style.background = "#eff6ff";
        statusEl.style.color = "#1e3a8a";
        statusEl.style.borderColor = "#bfdbfe";
        statusEl.textContent = `Parsing ${fileList.length} file(s) and calculating quarterly-compounded interest rates...`;
      }
      try {
        const fd = new FormData();
        fileList.forEach((f) => fd.append("files", f));
        const res = await fetch("/api/fds/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "FD Excel upload failed.");
        _fdData = data;
        renderFds();
        const sm = data.import_summary || {};
        if (statusEl) {
          statusEl.style.background = "#ecfdf5";
          statusEl.style.color = "#065f46";
          statusEl.style.borderColor = "#a7f3d0";
          const skipTxt = sm.sheets_skipped?.length ? ` | Skipped ref sheets: ${sm.sheets_skipped.join(", ")}` : "";
          const coNew = sm.companies_created?.length ? ` | Auto-created ${sm.companies_created.length} new company(s) (Total: ${sm.companies_total || 0})` : (sm.companies_total ? ` | Companies: ${sm.companies_total}` : "");
          statusEl.textContent = `Imported ${sm.total_processed || 0} FD records from ${sm.files_count || 1} file(s) (${sm.added || 0} added, ${sm.updated || 0} updated): ${(sm.sheets_imported || []).join(", ")}. Auto-calculated ${sm.rates_calculated || 0} rate(s)${coNew}${skipTxt}.`;
        }
      } catch (err) {
        if (statusEl) {
          statusEl.style.background = "#fef2f2";
          statusEl.style.color = "#991b1b";
          statusEl.style.borderColor = "#fecaca";
          statusEl.textContent = `Upload failed: ${err.message}`;
        }
      } finally {
        btn.disabled = false;
        btn.textContent = "Upload FD Excel";
      }
    });
  }

  if (el("fd-save-btn")) {
    el("fd-save-btn").addEventListener("click", async () => {
      const errEl = el("fd-form-err");
      if (errEl) errEl.classList.add("hidden");
      const editId = (el("fd-edit-id")?.value || "").trim();
      const matRaw = (el("fd-maturity-amt")?.value || "").trim();
      const payload = {
        company_name: (el("fd-company")?.value || "").trim(),
        bank_name: (el("fd-bank")?.value || "").trim(),
        branch: (el("fd-branch")?.value || "").trim(),
        fd_number: (el("fd-number")?.value || "").trim(),
        fd_type: el("fd-type")?.value || "Cumulative",
        principal_amount: parseFloat(el("fd-principal")?.value || "0") || 0,
        interest_rate: parseFloat(el("fd-rate")?.value || "0") || 0,
        start_date: el("fd-start")?.value || "",
        maturity_date: el("fd-maturity-date")?.value || "",
        maturity_amount: matRaw ? parseFloat(matRaw) : null,
        tds_deducted: parseFloat(el("fd-tds")?.value || "0") || 0,
        status: el("fd-status")?.value || "Active",
        lien_or_purpose: (el("fd-lien")?.value || "").trim(),
        remarks: (el("fd-remarks")?.value || "").trim(),
        scan_filename: (el("fd-scan-filename")?.value || "").trim(),
        scan_stored_name: (el("fd-scan-stored-name")?.value || "").trim(),
        scan_url: (el("fd-scan-url")?.value || "").trim(),
        financial_year: (el("fd-fy")?.value || "").trim(),
        cid: (el("fd-cid")?.value || "").trim(),
        rate_source: (el("fd-rate-source")?.value || "").trim(),
      };
      if (!payload.company_name || !payload.bank_name) {
        if (errEl) { errEl.textContent = "Company Name and Bank Name are required."; errEl.classList.remove("hidden"); }
        return;
      }
      const btn = el("fd-save-btn");
      btn.disabled = true;
      btn.textContent = "Saving...";
      try {
        const res = await fetch(editId ? `/api/fds/${encodeURIComponent(editId)}` : "/api/fds", {
          method: editId ? "PUT" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to save Fixed Deposit.");
        _fdData = data;
        renderFds();
        el("fd-form-panel")?.classList.add("hidden");
        if (typeof showAutoSaveToast === "function") showAutoSaveToast(editId ? "FD updated ✓" : "FD saved ✓");
      } catch (err) {
        if (errEl) { errEl.textContent = err.message; errEl.classList.remove("hidden"); }
      } finally {
        btn.disabled = false;
        btn.textContent = "Save Fixed Deposit";
      }
    });
  }

  let _deepFdId = "";
  const openFdDeepView = (id) => {
    const rec = (_fdData.fds || []).find((x) => x.fd_id === id);
    if (!rec || !el("fd-deep-modal")) return;
    _deepFdId = rec.fd_id;
    if (el("fdd-company")) el("fdd-company").textContent = rec.company_name || "—";
    if (el("fdd-fy-badge")) el("fdd-fy-badge").textContent = rec.financial_year ? `FY ${rec.financial_year}` : "FD Record";
    if (el("fdd-status-badge")) {
      el("fdd-status-badge").textContent = rec.computed_status || "Active";
      el("fdd-status-badge").className = `badge ${fdBadgeClass(rec.computed_status)}`;
    }
    const subParts = [rec.bank_name, rec.branch ? `Branch: ${rec.branch}` : "", rec.fd_number ? `FD No: ${rec.fd_number}` : "", rec.cid ? `CID: ${rec.cid}` : ""].filter(Boolean);
    if (el("fdd-sub")) el("fdd-sub").textContent = subParts.join("  •  ");

    const netInt = Number(rec.interest_earned || 0) - Number(rec.tds_deducted || 0);
    const isPdf = String(rec.scan_url || "").toLowerCase().endsWith(".pdf");
    const scanHtml = rec.scan_url
      ? `<div style="background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:12px;margin-top:12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
            <strong style="font-size:12.5px;color:#0f172a;">Stored Bank FD Scan Copy (${escapeHtml(rec.scan_filename || "Scan")})</strong>
            <a href="${escapeHtml(rec.scan_url)}" target="_blank" class="btn btn-success btn-sm" style="text-decoration:none;padding:4px 10px;font-size:11.5px;">Open Full Screen ↗</a>
          </div>
          ${isPdf
            ? `<iframe src="${escapeHtml(rec.scan_url)}" style="width:100%;height:340px;border:1px solid #e2e8f0;border-radius:8px;background:#f8fafc;"></iframe>`
            : `<img src="${escapeHtml(rec.scan_url)}" alt="FD Scan" style="max-width:100%;max-height:360px;border-radius:8px;border:1px solid #e2e8f0;display:block;margin:0 auto;" />`}
        </div>`
      : `<div style="background:#fff;border:1.5px dashed #cbd5e1;border-radius:10px;padding:16px;margin-top:12px;text-align:center;color:#64748b;font-size:12px;">
          No bank FD scan copy attached yet. Click <strong>Attach / Replace Scan (AI)</strong> below to store the bank copy and auto-extract figures.
        </div>`;

    const tile = (label, val, sub, color) => `
      <div style="background:#fff;border:1px solid #e2e8f0;border-top:3px solid ${color};border-radius:9px;padding:10px 12px;">
        <div style="font-size:10px;font-weight:700;text-transform:uppercase;color:#64748b;letter-spacing:0.04em;">${label}</div>
        <div style="font-size:16px;font-weight:800;color:#0f172a;margin-top:3px;font-variant-numeric:tabular-nums;">${val}</div>
        ${sub ? `<div style="font-size:10.5px;color:#475569;margin-top:2px;">${sub}</div>` : ""}
      </div>`;

    const detailItem = (k, v) => `
      <div style="padding:7px 10px;border-bottom:1px solid #f1f5f9;display:flex;justify-content:space-between;gap:10px;">
        <span style="color:#64748b;font-weight:600;font-size:11.5px;">${k}</span>
        <span style="color:#0f172a;font-weight:600;font-size:11.5px;text-align:right;">${escapeHtml(v || "—")}</span>
      </div>`;

    if (el("fdd-body")) {
      el("fdd-body").innerHTML = `
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;margin-bottom:12px;">
          ${tile("Principal Amount", `₹${fmtAmount(rec.principal_amount)}`, rec.fd_type || "Cumulative", "#1d4ed8")}
          ${tile("Rate % p.a.", `${Number(rec.interest_rate || 0).toFixed(2)}%`, `Eff. FY Yield: ${Number(rec.effective_yield_pct || 0).toFixed(2)}%`, "#7c3aed")}
          ${tile("Total Interest", `₹${fmtAmount(rec.interest_earned)}`, `Paid ₹${fmtAmount(rec.interest_paid)} | Accr. ₹${fmtAmount(rec.interest_accrued)}`, "#059669")}
          ${tile("TDS Deducted", `₹${fmtAmount(rec.tds_deducted)}`, `Net Int: ₹${fmtAmount(netInt)}`, "#d97706")}
          ${tile("Maturity / Balance", `₹${fmtAmount(rec.maturity_amount)}`, rec.received_during ? `Recd: ₹${fmtAmount(rec.received_during)}` : "Closing Balance", "#0f172a")}
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;">
          <div style="background:#fff;border:1px solid #e2e8f0;border-radius:10px;overflow:hidden;">
            <div style="background:#f1f5f9;padding:7px 10px;font-size:11.5px;font-weight:800;color:#1e293b;">Deposit &amp; Bank Details</div>
            ${detailItem("Company Name", rec.company_name)}
            ${detailItem("Bank Name", rec.bank_name)}
            ${detailItem("Branch / Code", rec.branch)}
            ${detailItem("CID / CIF", rec.cid)}
            ${detailItem("FD / Receipt No.", rec.fd_number)}
            ${detailItem("Rate Source", rec.rate_source)}
          </div>
          <div style="background:#fff;border:1px solid #e2e8f0;border-radius:10px;overflow:hidden;">
            <div style="background:#f1f5f9;padding:7px 10px;font-size:11.5px;font-weight:800;color:#1e293b;">Tenure, Balance &amp; Remarks</div>
            ${detailItem("Financial Year", rec.financial_year ? `FY ${rec.financial_year}` : "")}
            ${detailItem("Start Date", rec.start_date)}
            ${detailItem("Maturity Date", rec.maturity_date)}
            ${detailItem("Received During FY", Number(rec.received_during || 0) > 0 ? `₹${fmtAmount(rec.received_during)}` : "₹0.00")}
            ${detailItem("Statement Balance", Number(rec.statement_balance || 0) > 0 ? `₹${fmtAmount(rec.statement_balance)} (Diff ₹${fmtAmount(rec.statement_difference || 0)})` : "—")}
            ${detailItem("Lien / Purpose", rec.lien_or_purpose)}
          </div>
        </div>
        ${rec.remarks ? `<div style="background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px;margin-top:12px;font-size:12px;color:#334155;"><strong>Notes / Audit Trail:</strong> ${escapeHtml(rec.remarks)}</div>` : ""}
        ${scanHtml}
      `;
    }
    el("fd-deep-modal").classList.remove("hidden");
  };
  const closeFdDeepView = () => el("fd-deep-modal")?.classList.add("hidden");
  ["fdd-close", "fdd-close-2"].forEach((id) => {
    if (el(id)) el(id).addEventListener("click", closeFdDeepView);
  });
  let _fdMenuEl = null;
  const closeFdActionMenu = () => {
    if (_fdMenuEl) { _fdMenuEl.remove(); _fdMenuEl = null; }
  };
  document.addEventListener("click", (ev) => {
    if (_fdMenuEl && !ev.target.closest(".fd-actions-toggle") && !ev.target.closest("#fd-floating-menu")) {
      closeFdActionMenu();
    }
  });

  const triggerFdEdit = (id) => {
    const rec = (_fdData.fds || []).find((x) => x.fd_id === id);
    if (!rec) return;
    clearFdForm();
    if (el("fd-edit-id")) el("fd-edit-id").value = rec.fd_id;
    if (el("fd-form-title")) el("fd-form-title").textContent = `Edit Fixed Deposit — ${rec.company_name}`;
    if (el("fd-company")) el("fd-company").value = rec.company_name || "";
    if (el("fd-bank")) el("fd-bank").value = rec.bank_name || "";
    if (el("fd-branch")) el("fd-branch").value = rec.branch || "";
    if (el("fd-number")) el("fd-number").value = rec.fd_number || "";
    if (el("fd-type")) el("fd-type").value = rec.fd_type || "Cumulative";
    if (el("fd-principal")) el("fd-principal").value = rec.principal_amount ?? "";
    if (el("fd-rate")) el("fd-rate").value = rec.interest_rate ?? "";
    if (el("fd-start")) el("fd-start").value = rec.start_date || "";
    if (el("fd-maturity-date")) el("fd-maturity-date").value = rec.maturity_date || "";
    if (el("fd-maturity-amt")) el("fd-maturity-amt").value = rec.maturity_amount ?? "";
    if (el("fd-tds")) el("fd-tds").value = rec.tds_deducted ?? "";
    if (el("fd-status")) el("fd-status").value = rec.status || "Active";
    if (el("fd-lien")) el("fd-lien").value = rec.lien_or_purpose || "";
    if (el("fd-remarks")) el("fd-remarks").value = rec.remarks || "";
    if (el("fd-scan-filename")) el("fd-scan-filename").value = rec.scan_filename || "";
    if (el("fd-scan-stored-name")) el("fd-scan-stored-name").value = rec.scan_stored_name || "";
    if (el("fd-scan-url")) el("fd-scan-url").value = rec.scan_url || "";
    if (el("fd-fy")) el("fd-fy").value = rec.financial_year || "";
    if (el("fd-cid")) el("fd-cid").value = rec.cid || "";
    if (el("fd-rate-source")) el("fd-rate-source").value = rec.rate_source || "";
    if (el("fd-scan-preview")) {
      el("fd-scan-preview").innerHTML = rec.scan_url
        ? `Scan Stored: <a href="${escapeHtml(rec.scan_url)}" target="_blank" style="color:#1d4ed8;text-decoration:underline;">${escapeHtml(rec.scan_filename || "View Copy")}</a>`
        : "";
    }
    updateFdCalcPreview();
    el("fd-form-panel")?.classList.remove("hidden");
  };

  const triggerFdScan = (id) => {
    if (!id) return;
    const inp = document.createElement("input");
    inp.type = "file";
    inp.accept = ".pdf,.png,.jpg,.jpeg,.webp";
    inp.addEventListener("change", async () => {
      const f = inp.files?.[0];
      if (!f) return;
      const statusEl = el("fd-upload-status");
      if (statusEl) {
        statusEl.classList.remove("hidden");
        statusEl.style.background = "#f5f3ff";
        statusEl.style.color = "#5b21b6";
        statusEl.style.borderColor = "#ddd6fe";
        statusEl.textContent = `Uploading "${f.name}" & extracting figures via Gemini AI...`;
      }
      try {
        const fd = new FormData();
        fd.append("file", f);
        fd.append("auto_fill", "true");
        const res = await fetch(`/api/fds/${encodeURIComponent(id)}/scan`, { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Failed to attach scan.");
        _fdData = data;
        renderFds();
        if (statusEl) {
          statusEl.style.background = "#ecfdf5";
          statusEl.style.color = "#065f46";
          statusEl.style.borderColor = "#a7f3d0";
          statusEl.textContent = `Stored scan copy "${f.name}" on FD & updated figures via ${data.extractor_mode || "AI"}.`;
        }
      } catch (err) {
        if (statusEl) {
          statusEl.style.background = "#fef2f2";
          statusEl.style.color = "#991b1b";
          statusEl.style.borderColor = "#fecaca";
          statusEl.textContent = `Scan failed: ${err.message}`;
        }
      }
    });
    inp.click();
  };

  const triggerFdDelete = async (id) => {
    if (!id || !confirm("Delete this Fixed Deposit record?")) return;
    try {
      const res = await fetch(`/api/fds/${encodeURIComponent(id)}`, { method: "DELETE" });
      const data = await res.json();
      if (res.ok) {
        _fdData = data;
        renderFds();
        if (typeof showAutoSaveToast === "function") showAutoSaveToast("FD deleted ✓");
      }
    } catch (_) {}
  };

  const openFdActionMenu = (btn, id) => {
    closeFdActionMenu();
    const rec = (_fdData.fds || []).find((x) => x.fd_id === id);
    if (!rec) return;
    const rect = btn.getBoundingClientRect();
    const menu = document.createElement("div");
    menu.id = "fd-floating-menu";
    menu.style.cssText = "position:fixed;z-index:1500;min-width:165px;background:#fff;border:1px solid #cbd5e1;border-radius:9px;box-shadow:0 10px 28px rgba(15,23,42,0.18);padding:4px;font-size:12px;";
    const mkBtn = (label, color, onClick) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      b.style.cssText = `display:block;width:100%;text-align:left;padding:6px 10px;border:none;background:transparent;color:${color};font-weight:600;border-radius:6px;cursor:pointer;font-size:11.5px;`;
      b.onmouseenter = () => { b.style.background = "#f1f5f9"; };
      b.onmouseleave = () => { b.style.background = "transparent"; };
      b.onclick = () => { closeFdActionMenu(); onClick(); };
      return b;
    };
    menu.appendChild(mkBtn("View (Deep View)", "#0f172a", () => openFdDeepView(id)));
    if (rec.scan_url) {
      menu.appendChild(mkBtn("Open Stored Scan ↗", "#047857", () => window.open(rec.scan_url, "_blank")));
    }
    menu.appendChild(mkBtn("Scan / AI Extract", "#6d28d9", () => triggerFdScan(id)));
    menu.appendChild(mkBtn("Edit FD Details", "#1d4ed8", () => triggerFdEdit(id)));
    const sep = document.createElement("div");
    sep.style.cssText = "height:1px;background:#e2e8f0;margin:3px 4px;";
    menu.appendChild(sep);
    menu.appendChild(mkBtn("Delete FD", "#b91c1c", () => triggerFdDelete(id)));

    document.body.appendChild(menu);
    const mw = 170;
    const mh = menu.offsetHeight || 150;
    const left = Math.min(window.innerWidth - mw - 8, Math.max(8, rect.right - mw));
    const top = rect.bottom + mh + 8 > window.innerHeight ? Math.max(8, rect.top - mh - 4) : rect.bottom + 4;
    menu.style.left = `${left}px`;
    menu.style.top = `${top}px`;
    _fdMenuEl = menu;
  };

  if (el("fdd-edit-btn")) {
    el("fdd-edit-btn").addEventListener("click", () => {
      closeFdDeepView();
      triggerFdEdit(_deepFdId);
    });
  }
  if (el("fdd-del-btn")) {
    el("fdd-del-btn").addEventListener("click", () => {
      const id = _deepFdId;
      closeFdDeepView();
      triggerFdDelete(id);
    });
  }
  if (el("fdd-scan-btn")) {
    el("fdd-scan-btn").addEventListener("click", () => {
      const id = _deepFdId;
      closeFdDeepView();
      triggerFdScan(id);
    });
  }

  if (el("fd-tbody")) {
    el("fd-tbody").addEventListener("click", async (ev) => {
      const toggleBtn = ev.target.closest(".fd-actions-toggle");
      if (toggleBtn) {
        ev.stopPropagation();
        openFdActionMenu(toggleBtn, toggleBtn.dataset.fdid);
        return;
      }
      const deepEl = ev.target.closest(".fd-deep-btn, .fd-deep-link");
      if (deepEl) {
        openFdDeepView(deepEl.dataset.fdid);
        return;
      }
    });
  }
  // ---------------------------------------------------------------------------
  // GST Reco — Sub-tabs: OUTPUT | INPUT | ITC Invoices | Statutory 3-Way Audit
  // ---------------------------------------------------------------------------
  const GRM_MONTHS = ["April","May","June","July","August","September","October","November","December","January","February","March"];
  const GRM_OUT_FIELDS = ["b3_taxable","b3_cgst","b3_sgst","b3_igst","b1_taxable","b1_cgst","b1_sgst","b1_igst"];
  const GRM_IN_FIELDS = ["p3_cgst","p3_sgst","p3_igst","bk_cgst","bk_sgst","bk_igst"];
  let _grmActive = { company_name: "", fy: "2026-27", book_rows: [], portal_rows: [], input_rows: [], itc_invoices: [] };
  let _grmSaveTimer = null;

  document.querySelectorAll(".grg-subtab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      document.querySelectorAll(".grg-subtab").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".grg-tab-pane").forEach((p) => p.classList.toggle("hidden", p.id !== `grg-tab-${tab}`));
      const ctrl = el("grg-monthly-controls");
      if (ctrl) ctrl.classList.toggle("hidden", tab === "audit" || tab === "logins");
      if (tab === "logins") loadGstLogins();
    });
  });

  const grmFmt = (n) => {
    const v = Number(n || 0);
    if (Math.abs(v) < 0.005) return "-";
    return fmtAmount(v);
  };

  const grmUpdateTitles = () => {
    const co = el("grm-company")?.value || _grmActive.company_name || "—";
    const fy = el("grm-fy")?.value || _grmActive.fy || "2026-27";
    const lbl = `${co} • FY ${fy}`;
    if (el("grm-out-title")) el("grm-out-title").textContent = lbl;
    if (el("grm-in-title")) el("grm-in-title").textContent = lbl;
    if (el("grm-inv-title")) el("grm-inv-title").textContent = lbl;
    if (el("grm-download-btn")) el("grm-download-btn").href = `/api/gst-reco-monthly/download?company=${encodeURIComponent(co)}&fy=${encodeURIComponent(fy)}`;
  };

  const grmRenderOutputMatrix = (kind, tbodyId, tfootId) => {
    const tbody = el(tbodyId);
    const tfoot = el(tfootId);
    if (!tbody || !tfoot) return;
    const rows = kind === "book" ? _grmActive.book_rows : _grmActive.portal_rows;
    const sums = new Array(13).fill(0);
    tbody.innerHTML = GRM_MONTHS.map((mo, i) => {
      const r = rows[i] || { month: mo };
      const vals = GRM_OUT_FIELDS.map((k) => Number(r[k] || 0));
      const d = [vals[0] - vals[4], vals[1] - vals[5], vals[2] - vals[6], vals[3] - vals[7]];
      const taxDiff = d[1] + d[2] + d[3];
      vals.forEach((v, idx) => { sums[idx] += v; });
      d.forEach((v, idx) => { sums[8 + idx] += v; });
      sums[12] += taxDiff;
      const inputs = GRM_OUT_FIELDS.map((k, idx) => `<td><input type="number" step="0.01" class="grm-in grm-out-inp" data-kind="${kind}" data-idx="${i}" data-field="${k}" value="${vals[idx] ? vals[idx] : ""}" placeholder="-" /></td>`).join("");
      const diffs = d.map((v) => `<td class="grm-calc ${Math.abs(v) > 0.5 ? "grm-calc-nz" : ""}">${grmFmt(v)}</td>`).join("");
      return `<tr><td class="grm-mo">${mo.toUpperCase()}</td>${inputs}${diffs}<td class="grm-tot ${Math.abs(taxDiff) > 0.5 ? "grm-calc-nz" : ""}">${grmFmt(taxDiff)}</td><td class="center" style="white-space:nowrap;"><button type="button" class="btn btn-danger btn-sm grm-out-clr" data-kind="${kind}" data-idx="${i}" title="Clear ${mo} row" style="padding:1px 6px;font-size:10px;">✕</button></td></tr>`;
    }).join("");
    tfoot.innerHTML = `<tr><td class="grm-mo">TOTAL</td>${sums.map((s, idx) => `<td class="${idx >= 8 && Math.abs(s) > 0.5 ? "grm-calc-nz" : ""}">${grmFmt(s)}</td>`).join("")}<td></td></tr>`;
  };

  const grmRenderInputMatrix = () => {
    const tbody = el("grm-input-tbody");
    const tfoot = el("grm-input-tfoot");
    if (!tbody || !tfoot) return;
    const rows = _grmActive.input_rows || [];
    const sums = new Array(10).fill(0);
    tbody.innerHTML = GRM_MONTHS.map((mo, i) => {
      const r = rows[i] || { month: mo };
      const vals = GRM_IN_FIELDS.map((k) => Number(r[k] || 0));
      const d = [vals[0] - vals[3], vals[1] - vals[4], vals[2] - vals[5]];
      const taxDiff = d[0] + d[1] + d[2];
      vals.forEach((v, idx) => { sums[idx] += v; });
      d.forEach((v, idx) => { sums[6 + idx] += v; });
      sums[9] += taxDiff;
      const inputs = GRM_IN_FIELDS.map((k, idx) => `<td><input type="number" step="0.01" class="grm-in grm-in-inp" data-idx="${i}" data-field="${k}" value="${vals[idx] ? vals[idx] : ""}" placeholder="-" /></td>`).join("");
      const diffs = d.map((v) => `<td class="grm-calc ${Math.abs(v) > 0.5 ? "grm-calc-nz" : ""}">${grmFmt(v)}</td>`).join("");
      return `<tr><td class="grm-mo">${mo.toUpperCase()}</td>${inputs}${diffs}<td class="grm-tot ${Math.abs(taxDiff) > 0.5 ? "grm-calc-nz" : ""}">${grmFmt(taxDiff)}</td><td class="center" style="white-space:nowrap;"><button type="button" class="btn btn-danger btn-sm grm-in-clr" data-idx="${i}" title="Clear ${mo} row" style="padding:1px 6px;font-size:10px;">✕</button></td></tr>`;
    }).join("");
    tfoot.innerHTML = `<tr><td class="grm-mo">TOTAL</td>${sums.map((s, idx) => `<td class="${idx >= 6 && Math.abs(s) > 0.5 ? "grm-calc-nz" : ""}">${grmFmt(s)}</td>`).join("")}<td></td></tr>`;
  };

  const grmRenderItcInvoices = () => {
    const tbody = el("grm-inv-tbody");
    const tfoot = el("grm-inv-tfoot");
    if (!tbody || !tfoot) return;
    const invs = _grmActive.itc_invoices || [];
    let sTax = 0, sC = 0, sS = 0, sI = 0;
    tbody.innerHTML = invs.length
      ? invs.map((iv, i) => {
          sTax += Number(iv.taxable || 0); sC += Number(iv.cgst || 0); sS += Number(iv.sgst || 0); sI += Number(iv.igst || 0);
          const moOpts = GRM_MONTHS.map((m) => `<option value="${m}" ${(iv.month || "") === m ? "selected" : ""}>${m}</option>`).join("");
          return `<tr>
            <td><select class="grm-txt grm-inv-inp" data-idx="${i}" data-field="month">${moOpts}</select></td>
            <td><input type="date" class="grm-txt grm-inv-inp" data-idx="${i}" data-field="inv_date" value="${escapeHtml(iv.inv_date || "")}" /></td>
            <td><input type="text" class="grm-txt grm-inv-inp" data-idx="${i}" data-field="inv_no" value="${escapeHtml(iv.inv_no || "")}" placeholder="INV-001" /></td>
            <td><input type="text" class="grm-txt grm-inv-inp" data-idx="${i}" data-field="supplier_name" value="${escapeHtml(iv.supplier_name || "")}" placeholder="Supplier Name" /></td>
            <td><input type="text" class="grm-txt grm-inv-inp" data-idx="${i}" data-field="gstin" value="${escapeHtml(iv.gstin || "")}" placeholder="GSTIN" style="text-transform:uppercase;" /></td>
            <td><input type="number" step="0.01" class="grm-in grm-inv-inp" data-idx="${i}" data-field="taxable" value="${iv.taxable || ""}" placeholder="0" /></td>
            <td><input type="number" step="0.01" class="grm-in grm-inv-inp" data-idx="${i}" data-field="cgst" value="${iv.cgst || ""}" placeholder="0" /></td>
            <td><input type="number" step="0.01" class="grm-in grm-inv-inp" data-idx="${i}" data-field="sgst" value="${iv.sgst || ""}" placeholder="0" /></td>
            <td><input type="number" step="0.01" class="grm-in grm-inv-inp" data-idx="${i}" data-field="igst" value="${iv.igst || ""}" placeholder="0" /></td>
            <td><input type="text" class="grm-txt grm-inv-inp" data-idx="${i}" data-field="remarks" value="${escapeHtml(iv.remarks || "")}" placeholder="Notes" /></td>
            <td class="center"><button type="button" class="btn btn-danger btn-sm grm-inv-del" data-idx="${i}" style="padding:1px 6px;font-size:10px;">✕</button></td>
          </tr>`;
        }).join("")
      : `<tr><td colspan="11" class="center" style="padding:18px;color:#64748b;">No ITC invoices added yet. Click <strong>+ Add ITC Invoice</strong> to begin.</td></tr>`;
    tfoot.innerHTML = invs.length
      ? `<tr><td colspan="5" class="grm-mo" style="text-align:right;">TOTAL (${invs.length} invoice${invs.length === 1 ? "" : "s"})</td><td>${grmFmt(sTax)}</td><td>${grmFmt(sC)}</td><td>${grmFmt(sS)}</td><td>${grmFmt(sI)}</td><td colspan="2"></td></tr>`
      : "";
  };

  const grmRenderAll = () => {
    grmUpdateTitles();
    grmRenderOutputMatrix("book", "grm-book-tbody", "grm-book-tfoot");
    grmRenderOutputMatrix("portal", "grm-portal-tbody", "grm-portal-tfoot");
    grmRenderInputMatrix();
    grmRenderItcInvoices();
  };

  const grmSaveNow = async () => {
    const co = (el("grm-company")?.value || "").trim();
    const fy = (el("grm-fy")?.value || "2026-27").trim();
    if (!co) return;
    if (el("grm-save-status")) el("grm-save-status").textContent = "Saving...";
    try {
      const res = await fetch("/api/gst-reco-monthly/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          company_name: co,
          fy,
          gstin: _grmActive.gstin || "",
          book_rows: _grmActive.book_rows,
          portal_rows: _grmActive.portal_rows,
          input_rows: _grmActive.input_rows,
          itc_invoices: _grmActive.itc_invoices,
        }),
      });
      if (!res.ok) throw new Error("Save failed");
      if (el("grm-save-status")) el("grm-save-status").textContent = "Saved ✓";
      setTimeout(() => { if (el("grm-save-status")?.textContent === "Saved ✓") el("grm-save-status").textContent = ""; }, 2000);
    } catch (_) {
      if (el("grm-save-status")) el("grm-save-status").textContent = "Save error";
    }
  };
  const grmScheduleSave = () => {
    clearTimeout(_grmSaveTimer);
    if (el("grm-save-status")) el("grm-save-status").textContent = "Unsaved...";
    _grmSaveTimer = setTimeout(grmSaveNow, 750);
  };

  const _mergeUniqueCompanies = (...lists) => {
    const seen = new Map();
    lists.flat().forEach((c) => {
      const clean = String(c || "").replace(/\s+/g, " ").trim();
      if (clean && !seen.has(clean.toLowerCase())) seen.set(clean.toLowerCase(), clean);
    });
    return Array.from(seen.values()).sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
  };

  const loadGrm = async (company = "", fy = "") => {
    const targetFy = fy || el("grm-fy")?.value || "2026-27";
    const targetCo = company || el("grm-company")?.value || "";
    let apiCos = [];
    let activeRec = null;
    try {
      const res = await fetch(`/api/gst-reco-monthly?company=${encodeURIComponent(targetCo)}&fy=${encodeURIComponent(targetFy)}`);
      if (res.ok) {
        const data = await res.json();
        apiCos = data.companies || [];
        activeRec = data.active || null;
      }
    } catch (_) {}

    // Always also pull companies from FDs, GST Reco Group, and GST Logins so dropdown is never empty
    let fdCos = (_fdData && Array.isArray(_fdData.companies)) ? _fdData.companies : [];
    if (!fdCos.length) {
      try {
        const r = await fetch("/api/fds");
        if (r.ok) { const fd = await r.json(); fdCos = fd.companies || []; }
      } catch (_) {}
    }
    const glCos = (_glData && Array.isArray(_glData.companies)) ? _glData.companies : [];
    const grgCos = (_grgStore && Array.isArray(_grgStore.companies)) ? _grgStore.companies : [];
    const mergedCos = _mergeUniqueCompanies(apiCos, fdCos, glCos, grgCos);

    const sel = el("grm-company");
    const chosen = targetCo || (activeRec?.company_name || mergedCos[0] || "");
    if (sel) {
      sel.innerHTML = mergedCos.length
        ? mergedCos.map((c) => `<option value="${escapeHtml(c)}" ${c === chosen ? "selected" : ""}>${escapeHtml(c)}</option>`).join("")
        : `<option value="">-- Click + Add to add company --</option>`;
      if (chosen) sel.value = chosen;
    }
    const dl = el("grg-company-list");
    if (dl && mergedCos.length) {
      dl.innerHTML = mergedCos.map((c) => `<option value="${escapeHtml(c)}"></option>`).join("");
    }
    if (activeRec) {
      _grmActive = activeRec;
    } else {
      _grmActive.company_name = chosen;
      _grmActive.fy = targetFy;
      if (!_grmActive.book_rows?.length) _grmActive.book_rows = GRM_MONTHS.map((m) => ({ month: m }));
      if (!_grmActive.portal_rows?.length) _grmActive.portal_rows = GRM_MONTHS.map((m) => ({ month: m }));
      if (!_grmActive.input_rows?.length) _grmActive.input_rows = GRM_MONTHS.map((m) => ({ month: m }));
    }
    grmRenderAll();
  };
  // Editable Headings for Monthly GST-RECO (OUTPUT & INPUT) — persisted in localStorage
  const _GRM_HDR_KEY = "vms_grm_custom_headings";
  const _grmHeaderEls = () => Array.from(document.querySelectorAll("#grm-book-table thead th, #grm-portal-table thead th, #grm-input-table thead th"));
  const _applyGrmSavedHeadings = () => {
    try {
      const saved = JSON.parse(localStorage.getItem(_GRM_HDR_KEY) || "{}");
      _grmHeaderEls().forEach((th, idx) => {
        const key = `${th.closest("table")?.id || "t"}_${idx}`;
        if (saved[key]) th.textContent = saved[key];
        th.setAttribute("contenteditable", "true");
        th.setAttribute("spellcheck", "false");
        th.title = "Click to edit heading (auto-saved)";
        th.style.cursor = "text";
        th.addEventListener("click", (ev) => ev.stopPropagation());
        th.addEventListener("blur", () => {
          try {
            const cur = JSON.parse(localStorage.getItem(_GRM_HDR_KEY) || "{}");
            cur[key] = th.textContent.trim();
            localStorage.setItem(_GRM_HDR_KEY, JSON.stringify(cur));
            if (typeof showAutoSaveToast === "function") showAutoSaveToast("Heading saved ✓");
          } catch (_) {}
        });
        th.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") { ev.preventDefault(); th.blur(); }
        });
      });
    } catch (_) {}
  };
  _applyGrmSavedHeadings();

  // Always render all 12 months immediately so the grid is never blank
  _grmActive.book_rows = GRM_MONTHS.map((m) => ({ month: m }));
  _grmActive.portal_rows = GRM_MONTHS.map((m) => ({ month: m }));
  _grmActive.input_rows = GRM_MONTHS.map((m) => ({ month: m }));
  grmRenderAll();
  loadGrm();

  if (el("grm-upload-btn") && el("grm-upload-input")) {
    el("grm-upload-btn").addEventListener("click", () => { el("grm-upload-input").value = ""; el("grm-upload-input").click(); });
    el("grm-upload-input").addEventListener("change", async (ev) => {
      const f = ev.target.files?.[0];
      if (!f) return;
      const btn = el("grm-upload-btn");
      btn.disabled = true;
      btn.textContent = "Reading...";
      if (el("grm-save-status")) el("grm-save-status").textContent = "Parsing Excel...";
      try {
        const fd = new FormData();
        fd.append("file", f);
        fd.append("company", el("grm-company")?.value || "");
        fd.append("fy", el("grm-fy")?.value || "2026-27");
        const res = await fetch("/api/gst-reco-monthly/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Upload failed");
        if (data.active) {
          _grmActive = data.active;
          const sel = el("grm-company");
          if (sel && _grmActive.company_name) {
            if (!Array.from(sel.options).some((o) => o.value === _grmActive.company_name)) {
              const opt = document.createElement("option");
              opt.value = _grmActive.company_name; opt.textContent = _grmActive.company_name;
              sel.appendChild(opt);
            }
            sel.value = _grmActive.company_name;
          }
          grmRenderAll();
        }
        const pc = data.parsed_counts || {};
        if (el("grm-save-status")) el("grm-save-status").textContent = `Loaded: Book ${pc.output_book || 0}m, Portal ${pc.output_portal || 0}m, Input ${pc.input || 0}m, ITC ${pc.itc_invoices || 0} inv ✓`;
      } catch (err) {
        if (el("grm-save-status")) el("grm-save-status").textContent = `Error: ${err.message}`;
        alert(`Upload failed: ${err.message}`);
      } finally {
        btn.disabled = false;
        btn.textContent = "Upload Excel";
      }
    });
  }

  if (el("grm-add-btn")) {
    el("grm-add-btn").addEventListener("click", () => {
      const name = prompt("Enter new Group Company Name to add:");
      if (!name || !name.trim()) return;
      const clean = name.trim();
      const sel = el("grm-company");
      if (sel && !Array.from(sel.options).some((o) => o.value.toLowerCase() === clean.toLowerCase())) {
        const opt = document.createElement("option");
        opt.value = clean; opt.textContent = clean;
        sel.appendChild(opt);
      }
      if (sel) sel.value = clean;
      _grmActive = {
        company_name: clean,
        fy: el("grm-fy")?.value || "2026-27",
        gstin: "",
        book_rows: GRM_MONTHS.map((m) => ({ month: m })),
        portal_rows: GRM_MONTHS.map((m) => ({ month: m })),
        input_rows: GRM_MONTHS.map((m) => ({ month: m })),
        itc_invoices: [],
      };
      grmRenderAll();
      grmSaveNow();
    });
  }
  if (el("grm-edit-btn")) {
    el("grm-edit-btn").addEventListener("click", () => {
      const firstInput = document.querySelector("#grg-tab-output .grm-out-inp, #grg-tab-input .grm-in-inp");
      if (firstInput) { firstInput.focus(); firstInput.select(); }
      if (typeof showAutoSaveToast === "function") showAutoSaveToast("Edit mode active — type in any cell (auto-saves)");
    });
  }
  if (el("grm-remove-btn")) {
    el("grm-remove-btn").addEventListener("click", () => {
      const co = el("grm-company")?.value || "this company";
      const fy = el("grm-fy")?.value || "";
      if (!confirm(`Clear all figures for "${co}" (FY ${fy})?`)) return;
      _grmActive.book_rows = GRM_MONTHS.map((m) => ({ month: m }));
      _grmActive.portal_rows = GRM_MONTHS.map((m) => ({ month: m }));
      _grmActive.input_rows = GRM_MONTHS.map((m) => ({ month: m }));
      _grmActive.itc_invoices = [];
      grmRenderAll();
      grmSaveNow();
    });
  }

  if (el("grm-company")) el("grm-company").addEventListener("change", () => loadGrm(el("grm-company").value, el("grm-fy")?.value));
  if (el("grm-fy")) el("grm-fy").addEventListener("change", () => loadGrm(el("grm-company")?.value, el("grm-fy").value));
  if (el("grm-save-btn")) el("grm-save-btn").addEventListener("click", grmSaveNow);

  const grmTabOut = el("grg-tab-output");
  if (grmTabOut) {
    grmTabOut.addEventListener("change", (ev) => {
      const inp = ev.target.closest(".grm-out-inp");
      if (!inp) return;
      const kind = inp.dataset.kind;
      const idx = parseInt(inp.dataset.idx, 10);
      const field = inp.dataset.field;
      const list = kind === "book" ? _grmActive.book_rows : _grmActive.portal_rows;
      if (!list[idx]) list[idx] = { month: GRM_MONTHS[idx] };
      const val = parseFloat(inp.value || "0") || 0;
      list[idx][field] = val;
      // Auto-calculate GST (CGST+SGST or IGST) when Taxable is entered
      if (field === "b3_taxable" || field === "b1_taxable") {
        const rate = parseFloat(el("grm-gst-rate")?.value || "18");
        const mode = el("grm-gst-mode")?.value || "intra";
        const pfx = field === "b3_taxable" ? "b3_" : "b1_";
        if (rate > 0) {
          if (mode === "inter") {
            list[idx][`${pfx}cgst`] = 0;
            list[idx][`${pfx}sgst`] = 0;
            list[idx][`${pfx}igst`] = Number((val * (rate / 100)).toFixed(2));
          } else {
            const half = Number((val * (rate / 200)).toFixed(2));
            list[idx][`${pfx}cgst`] = half;
            list[idx][`${pfx}sgst`] = half;
            list[idx][`${pfx}igst`] = 0;
          }
        }
      }
      grmRenderOutputMatrix(kind, kind === "book" ? "grm-book-tbody" : "grm-portal-tbody", kind === "book" ? "grm-book-tfoot" : "grm-portal-tfoot");
      grmScheduleSave();
    });
    grmTabOut.addEventListener("click", (ev) => {
      const clr = ev.target.closest(".grm-out-clr");
      if (!clr) return;
      const kind = clr.dataset.kind;
      const idx = parseInt(clr.dataset.idx, 10);
      const list = kind === "book" ? _grmActive.book_rows : _grmActive.portal_rows;
      list[idx] = { month: GRM_MONTHS[idx] };
      grmRenderOutputMatrix(kind, kind === "book" ? "grm-book-tbody" : "grm-portal-tbody", kind === "book" ? "grm-book-tfoot" : "grm-portal-tfoot");
      grmScheduleSave();
    });
  }
  const grmTabIn = el("grg-tab-input");
  if (grmTabIn) {
    grmTabIn.addEventListener("change", (ev) => {
      const inp = ev.target.closest(".grm-in-inp");
      if (!inp) return;
      const idx = parseInt(inp.dataset.idx, 10);
      const field = inp.dataset.field;
      if (!_grmActive.input_rows[idx]) _grmActive.input_rows[idx] = { month: GRM_MONTHS[idx] };
      _grmActive.input_rows[idx][field] = parseFloat(inp.value || "0") || 0;
      grmRenderInputMatrix();
      grmScheduleSave();
    });
    grmTabIn.addEventListener("click", (ev) => {
      const clr = ev.target.closest(".grm-in-clr");
      if (!clr) return;
      const idx = parseInt(clr.dataset.idx, 10);
      _grmActive.input_rows[idx] = { month: GRM_MONTHS[idx] };
      grmRenderInputMatrix();
      grmScheduleSave();
    });
  }
  if (el("grm-inv-add-btn")) {
    el("grm-inv-add-btn").addEventListener("click", () => {
      _grmActive.itc_invoices = _grmActive.itc_invoices || [];
      _grmActive.itc_invoices.push({ month: "April", inv_date: "", inv_no: "", supplier_name: "", gstin: "", taxable: 0, cgst: 0, sgst: 0, igst: 0, remarks: "" });
      grmRenderItcInvoices();
      grmScheduleSave();
    });
  }
  const grmInvPane = el("grg-tab-itc-invoices");
  if (grmInvPane) {
    grmInvPane.addEventListener("change", (ev) => {
      const inp = ev.target.closest(".grm-inv-inp");
      if (!inp) return;
      const idx = parseInt(inp.dataset.idx, 10);
      const field = inp.dataset.field;
      if (!_grmActive.itc_invoices[idx]) return;
      const parsedVal = ["taxable", "cgst", "sgst", "igst"].includes(field) ? (parseFloat(inp.value || "0") || 0) : inp.value;
      _grmActive.itc_invoices[idx][field] = parsedVal;
      if (field === "taxable") {
        const rate = parseFloat(el("grm-gst-rate")?.value || "18");
        const mode = el("grm-gst-mode")?.value || "intra";
        if (rate > 0) {
          if (mode === "inter") {
            _grmActive.itc_invoices[idx].cgst = 0;
            _grmActive.itc_invoices[idx].sgst = 0;
            _grmActive.itc_invoices[idx].igst = Number((parsedVal * (rate / 100)).toFixed(2));
          } else {
            const half = Number((parsedVal * (rate / 200)).toFixed(2));
            _grmActive.itc_invoices[idx].cgst = half;
            _grmActive.itc_invoices[idx].sgst = half;
            _grmActive.itc_invoices[idx].igst = 0;
          }
        }
      }
      grmRenderItcInvoices();
      grmScheduleSave();
    });
    grmInvPane.addEventListener("click", (ev) => {
      const del = ev.target.closest(".grm-inv-del");
      if (!del) return;
      const idx = parseInt(del.dataset.idx, 10);
      _grmActive.itc_invoices.splice(idx, 1);
      grmRenderItcInvoices();
      grmScheduleSave();
    });
  }

  // ---------------------------------------------------------------------------
  // GST Reco - Group Companies (TallyPrime vs GSTR-1 vs GSTR-3B Statutory Audit)
  // ---------------------------------------------------------------------------
  let _grgStore = { records: [], companies: [] };
  let _grgMeta = { tally: { filename: "", source_mode: "Manual" }, gstr1: { filename: "", source_mode: "Manual" }, gstr3b: { filename: "", source_mode: "Manual" } };
  const grgVal = (id) => parseFloat(el(id)?.value || "0") || 0;
  const grgSet = (id, v) => { if (el(id)) el(id).value = v === null || v === undefined || v === "" ? "" : v; };

  const setGrgBanner = (msg, kind = "info") => {
    const b = el("grg-status-banner");
    if (!b) return;
    if (!msg) { b.classList.add("hidden"); return; }
    b.classList.remove("hidden");
    const pal = kind === "ok"
      ? ["#ecfdf5", "#065f46", "#a7f3d0"]
      : kind === "err"
      ? ["#fef2f2", "#991b1b", "#fecaca"]
      : ["#eff6ff", "#1e3a8a", "#bfdbfe"];
    b.style.background = pal[0];
    b.style.color = pal[1];
    b.style.border = `1px solid ${pal[2]}`;
    b.textContent = msg;
  };

  const fillGrgSection = (docType, d) => {
    if (!d) return;
    if (docType === "tally") {
      ["igst", "cgst", "sgst", "cess"].forEach((h) => {
        grgSet(`grg-t-out-${h}`, d[`output_${h}`] || 0);
        grgSet(`grg-t-in-${h}`, d[`input_${h}`] || 0);
        grgSet(`grg-t-cl-${h}`, d[`closing_${h}`] || 0);
      });
      grgSet("grg-t-x-cgst", d.igst_cross_cgst_booked || 0);
      grgSet("grg-t-x-sgst", d.igst_cross_sgst_booked || 0);
      grgSet("grg-t-int-exp", d.interest_in_indirect_exp || 0);
      grgSet("grg-t-int-gst", d.interest_in_gst_ledger || 0);
      _grgMeta.tally = { filename: d.filename || "", source_mode: d.source_mode || "Manual" };
      if (el("grg-meta-tally")) el("grg-meta-tally").textContent = d.filename ? `${d.filename} (${d.source_mode || "Loaded"})` : "Excel / CSV / PDF / Image / JSON";
    } else if (docType === "gstr1") {
      ["igst", "cgst", "sgst", "cess"].forEach((h) => grgSet(`grg-g1-${h}`, d[h] || 0));
      grgSet("grg-g1-taxable", d.taxable_value || 0);
      grgSet("grg-g1-cn", d.credit_notes_tax || 0);
      _grgMeta.gstr1 = { filename: d.filename || "", source_mode: d.source_mode || "Manual" };
      if (el("grg-meta-gstr1")) el("grg-meta-gstr1").textContent = d.filename ? `${d.filename} (${d.source_mode || "Loaded"})` : "Portal JSON / Excel / PDF / Image";
    } else if (docType === "gstr3b") {
      ["igst", "cgst", "sgst", "cess"].forEach((h) => {
        grgSet(`grg-g3-liab-${h}`, d[`liab_${h}`] || 0);
        grgSet(`grg-g3-itc-${h}`, d[`itc_${h}`] || 0);
        grgSet(`grg-g3-cash-${h}`, d[`cash_${h}`] || 0);
        grgSet(`grg-g3-cr-${h}`, d[`portal_ecredit_${h}`] || 0);
      });
      grgSet("grg-g3-x-cgst", d.igst_used_for_cgst || 0);
      grgSet("grg-g3-x-sgst", d.igst_used_for_sgst || 0);
      grgSet("grg-g3-int", d.interest_fee || 0);
      grgSet("grg-g3-late", d.late_fee || 0);
      _grgMeta.gstr3b = { filename: d.filename || "", source_mode: d.source_mode || "Manual" };
      if (el("grg-meta-gstr3b")) el("grg-meta-gstr3b").textContent = d.filename ? `${d.filename} (${d.source_mode || "Loaded"})` : "Table 3.1 / Table 4 / Table 6.1";
    }
  };

  const collectGrgPayload = () => ({
    reco_id: (el("grg-reco-id")?.value || "").trim(),
    company_name: (el("grg-company")?.value || "").trim(),
    gstin: (el("grg-gstin")?.value || "").trim().toUpperCase(),
    period: (el("grg-period")?.value || "").trim(),
    tally: {
      output_igst: grgVal("grg-t-out-igst"), output_cgst: grgVal("grg-t-out-cgst"), output_sgst: grgVal("grg-t-out-sgst"), output_cess: grgVal("grg-t-out-cess"),
      input_igst: grgVal("grg-t-in-igst"), input_cgst: grgVal("grg-t-in-cgst"), input_sgst: grgVal("grg-t-in-sgst"), input_cess: grgVal("grg-t-in-cess"),
      closing_igst: grgVal("grg-t-cl-igst"), closing_cgst: grgVal("grg-t-cl-cgst"), closing_sgst: grgVal("grg-t-cl-sgst"), closing_cess: grgVal("grg-t-cl-cess"),
      igst_cross_cgst_booked: grgVal("grg-t-x-cgst"), igst_cross_sgst_booked: grgVal("grg-t-x-sgst"),
      interest_in_indirect_exp: grgVal("grg-t-int-exp"), interest_in_gst_ledger: grgVal("grg-t-int-gst"),
      ..._grgMeta.tally,
    },
    gstr1: {
      igst: grgVal("grg-g1-igst"), cgst: grgVal("grg-g1-cgst"), sgst: grgVal("grg-g1-sgst"), cess: grgVal("grg-g1-cess"),
      taxable_value: grgVal("grg-g1-taxable"), credit_notes_tax: grgVal("grg-g1-cn"),
      ..._grgMeta.gstr1,
    },
    gstr3b: {
      liab_igst: grgVal("grg-g3-liab-igst"), liab_cgst: grgVal("grg-g3-liab-cgst"), liab_sgst: grgVal("grg-g3-liab-sgst"), liab_cess: grgVal("grg-g3-liab-cess"),
      itc_igst: grgVal("grg-g3-itc-igst"), itc_cgst: grgVal("grg-g3-itc-cgst"), itc_sgst: grgVal("grg-g3-itc-sgst"), itc_cess: grgVal("grg-g3-itc-cess"),
      cash_igst: grgVal("grg-g3-cash-igst"), cash_cgst: grgVal("grg-g3-cash-cgst"), cash_sgst: grgVal("grg-g3-cash-sgst"), cash_cess: grgVal("grg-g3-cash-cess"),
      portal_ecredit_igst: grgVal("grg-g3-cr-igst"), portal_ecredit_cgst: grgVal("grg-g3-cr-cgst"), portal_ecredit_sgst: grgVal("grg-g3-cr-sgst"), portal_ecredit_cess: grgVal("grg-g3-cr-cess"),
      igst_used_for_cgst: grgVal("grg-g3-x-cgst"), igst_used_for_sgst: grgVal("grg-g3-x-sgst"),
      interest_fee: grgVal("grg-g3-int"), late_fee: grgVal("grg-g3-late"),
      ..._grgMeta.gstr3b,
    },
  });

  const renderGrgReport = (rec) => {
    const panel = el("grg-report-panel");
    const dl = el("grg-download-btn");
    if (!panel || !rec || !rec.audit_report) return;
    panel.classList.remove("hidden");
    const a = rec.audit_report;
    if (dl && rec.reco_id) {
      dl.href = `/api/gst-reco-group/${encodeURIComponent(rec.reco_id)}/download`;
      dl.classList.remove("hidden");
    }
    const vb = el("grg-verdict-banner");
    if (vb) {
      vb.style.background = a.is_ok ? "#dcfce7" : "#fee2e2";
      vb.style.color = a.is_ok ? "#166534" : "#991b1b";
      vb.style.border = `1.5px solid ${a.is_ok ? "#22c55e" : "#ef4444"}`;
      vb.innerHTML = `<span>AUDITOR VERDICT: ${escapeHtml(a.verdict)}</span><span style="font-size:12px;">${escapeHtml(rec.company_name)} (${escapeHtml(rec.period)}) — ${a.total_issues} issue(s)</span>`;
    }
    const cg = el("grg-checks-grid");
    if (cg) {
      cg.innerHTML = (a.checks || []).map((c) => {
        const ok = c.status === "PASS";
        return `<div style="background:${ok ? "#ecfdf5" : "#fff1f2"};border:1px solid ${ok ? "#a7f3d0" : "#fecdd3"};border-radius:8px;padding:8px 10px;">
          <div style="font-size:10px;font-weight:700;color:#475569;">CHECK ${c.no}</div>
          <div style="font-size:11.5px;font-weight:700;color:#0f172a;margin:2px 0;">${escapeHtml(c.name)}</div>
          <span class="badge ${ok ? "badge-matched" : "badge-missing-sx"}" style="font-size:10px;">${c.status}${c.issues ? ` (${c.issues})` : ""}</span>
        </div>`;
      }).join("");
    }
    const mt = el("grg-master-tbody");
    if (mt) {
      mt.innerHTML = (a.master_table || []).map((r) => {
        const vBad = Math.abs(Number(r.unexplained_variance || 0)) > 1;
        return `<tr>
          <td class="center"><strong>${escapeHtml(r.head)}</strong></td>
          <td class="right">${fmtAmount(r.gstr1_tax)}</td>
          <td class="right">${fmtAmount(r.gstr3b_liability)}</td>
          <td class="right">${fmtAmount(r.tally_output)}</td>
          <td class="right">${fmtAmount(r.gstr3b_itc)}</td>
          <td class="right">${fmtAmount(r.tally_input)}</td>
          <td class="right">${fmtAmount(r.cash_paid)}</td>
          <td class="right">${fmtAmount(r.tally_closing)}</td>
          <td class="right" style="${vBad ? "color:#b91c1c;font-weight:800;background:#fef2f2;" : "color:#047857;font-weight:700;"}">${fmtAmount(r.unexplained_variance)}</td>
        </tr>`;
      }).join("");
    }
    const mf = el("grg-master-tfoot");
    if (mf && a.totals) {
      const t = a.totals;
      mf.innerHTML = `<tr style="background:#eef2ff;font-weight:800;border-top:2px solid #94a3b8;">
        <td class="center">TOTAL</td>
        <td class="right">₹${fmtAmount(t.gstr1_tax)}</td>
        <td class="right">₹${fmtAmount(t.gstr3b_liability)}</td>
        <td class="right">₹${fmtAmount(t.tally_output)}</td>
        <td class="right">₹${fmtAmount(t.gstr3b_itc)}</td>
        <td class="right">₹${fmtAmount(t.tally_input)}</td>
        <td class="right">₹${fmtAmount(t.cash_paid)}</td>
        <td class="right">₹${fmtAmount(t.tally_closing)}</td>
        <td class="right" style="color:${Math.abs(t.unexplained_variance) > 1 ? "#b91c1c" : "#047857"};">₹${fmtAmount(t.unexplained_variance)}</td>
      </tr>`;
    }
    const mb = el("grg-mistakes-box");
    if (mb) {
      const list = a.mistakes_and_fixes || [];
      mb.innerHTML = list.length
        ? list.map((m) => {
            const jvRows = (m.jv_entries || []).map((e) => `
              <tr>
                <td class="center" style="width:44px;font-weight:800;color:${e.side === "Dr" ? "#1d4ed8" : "#047857"};">${escapeHtml(e.side)}</td>
                <td>${escapeHtml(e.ledger)}</td>
                <td class="right" style="font-weight:700;">₹${fmtAmount(e.amount)}</td>
              </tr>`).join("");
            return `<div style="border:1px solid #fecaca;background:#fff;border-radius:9px;padding:10px 12px;">
              <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                <strong style="color:#991b1b;font-size:12.5px;">Check ${m.check_no} — ${escapeHtml(m.head)}: ${escapeHtml(m.issue)}</strong>
                <span class="badge badge-missing-sx">Var: ₹${fmtAmount(m.variance)}</span>
              </div>
              <div style="font-size:11.5px;color:#334155;margin:4px 0 6px;">${escapeHtml(m.root_cause)}</div>
              ${jvRows ? `<table style="width:100%;font-size:11.5px;border-collapse:collapse;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;">
                <thead><tr style="background:#e2e8f0;"><th class="center">Dr/Cr</th><th style="text-align:left;padding:3px 6px;">Exact TallyPrime Ledger</th><th class="right" style="padding:3px 6px;">Amount (₹)</th></tr></thead>
                <tbody>${jvRows}</tbody>
              </table>` : ""}
              <div style="font-size:10.5px;color:#64748b;font-style:italic;margin-top:4px;">Narration: ${escapeHtml(m.narration || "")}</div>
            </div>`;
          }).join("")
        : `<div style="padding:14px;background:#ecfdf5;border:1px solid #a7f3d0;border-radius:9px;color:#065f46;font-weight:700;text-align:center;">No mistakes detected. Books are properly reconciled and OK for Audit!</div>`;
    }
  };

  const renderGrgTracker = () => {
    const dl = el("grg-company-list");
    if (dl) dl.innerHTML = (_grgStore.companies || []).map((c) => `<option value="${escapeHtml(c)}"></option>`).join("");
    const sel = el("grg-saved-select");
    const recs = _grgStore.records || [];
    if (sel) {
      sel.innerHTML = `<option value="">-- Select saved (${recs.length}) --</option>` + recs.map((r) => `<option value="${escapeHtml(r.reco_id)}">${escapeHtml(r.company_name)} (${escapeHtml(r.period)})</option>`).join("");
    }
    if (el("grg-tracker-meta")) el("grg-tracker-meta").textContent = `${recs.length} record(s)`;
    const tb = el("grg-tracker-tbody");
    if (!tb) return;
    tb.innerHTML = recs.length
      ? recs.map((r, idx) => {
          const a = r.audit_report || {};
          const uv = a.totals ? Number(a.totals.unexplained_variance || 0) : 0;
          return `<tr>
            <td class="center">${idx + 1}</td>
            <td><strong>${escapeHtml(r.company_name)}</strong></td>
            <td>${escapeHtml(r.gstin || "—")}</td>
            <td class="center">${escapeHtml(r.period)}</td>
            <td class="center"><span class="badge ${a.is_ok ? "badge-matched" : "badge-missing-sx"}">${a.is_ok ? "OK for Audit" : "Rectify"}</span></td>
            <td class="center">${a.total_issues || 0}</td>
            <td class="right" style="font-weight:700;color:${Math.abs(uv) > 1 ? "#b91c1c" : "#047857"};">${fmtAmount(uv)}</td>
            <td class="center" style="white-space:nowrap;">
              <button type="button" class="btn btn-primary btn-sm grg-open-btn" data-id="${escapeHtml(r.reco_id)}" style="padding:3px 8px;font-size:11px;">Open</button>
              <a href="/api/gst-reco-group/${encodeURIComponent(r.reco_id)}/download" target="_blank" class="btn btn-success btn-sm" style="text-decoration:none;padding:3px 8px;font-size:11px;margin-left:3px;">Excel</a>
              <button type="button" class="btn btn-danger btn-sm grg-del-btn" data-id="${escapeHtml(r.reco_id)}" style="padding:3px 8px;font-size:11px;margin-left:3px;">Del</button>
            </td>
          </tr>`;
        }).join("")
      : `<tr><td colspan="8" class="center">No group GST reconciliations saved yet.</td></tr>`;
  };

  const loadGrgRecordIntoForm = (rec) => {
    if (!rec) return;
    grgSet("grg-reco-id", rec.reco_id || "");
    grgSet("grg-company", rec.company_name || "");
    grgSet("grg-gstin", rec.gstin || "");
    grgSet("grg-period", rec.period || "");
    fillGrgSection("tally", rec.tally);
    fillGrgSection("gstr1", rec.gstr1);
    fillGrgSection("gstr3b", rec.gstr3b);
    renderGrgReport(rec);
  };

  const loadGrgList = async () => {
    try {
      const res = await fetch("/api/gst-reco-group");
      if (res.ok) {
        _grgStore = await res.json();
        renderGrgTracker();
      }
    } catch (_) {}
  };
  loadGrgList();

  [
    ["tally", "grg-btn-upload-tally", "grg-file-tally"],
    ["gstr1", "grg-btn-upload-gstr1", "grg-file-gstr1"],
    ["gstr3b", "grg-btn-upload-gstr3b", "grg-file-gstr3b"],
  ].forEach(([dtype, btnId, inpId]) => {
    if (!el(btnId) || !el(inpId)) return;
    el(btnId).addEventListener("click", () => { el(inpId).value = ""; el(inpId).click(); });
    el(inpId).addEventListener("change", async (ev) => {
      const f = ev.target.files?.[0];
      if (!f) return;
      el(btnId).disabled = true;
      el(btnId).textContent = "Parsing...";
      setGrgBanner(`Uploading & extracting "${f.name}" (${dtype.toUpperCase()})...`, "info");
      try {
        const fd = new FormData();
        fd.append("doc_type", dtype);
        fd.append("file", f);
        const res = await fetch("/api/gst-reco-group/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Upload failed.");
        fillGrgSection(dtype, data.data);
        setGrgBanner(`Loaded "${f.name}" into ${dtype.toUpperCase()} via ${data.mode}. Verify figures and click "Run 4 Audit Checks & Save".`, "ok");
      } catch (err) {
        setGrgBanner(`Upload error (${dtype.toUpperCase()}): ${err.message}`, "err");
      } finally {
        el(btnId).disabled = false;
        el(btnId).textContent = "Upload File";
      }
    });
  });

  if (el("grg-new-btn")) {
    el("grg-new-btn").addEventListener("click", () => {
      grgSet("grg-reco-id", "");
      grgSet("grg-company", "");
      grgSet("grg-gstin", "");
      grgSet("grg-period", "");
      document.querySelectorAll("#view-gst-reco-group .grg-num").forEach((i) => { i.value = ""; });
      _grgMeta = { tally: { filename: "", source_mode: "Manual" }, gstr1: { filename: "", source_mode: "Manual" }, gstr3b: { filename: "", source_mode: "Manual" } };
      if (el("grg-meta-tally")) el("grg-meta-tally").textContent = "Excel / CSV / PDF / Image / JSON";
      if (el("grg-meta-gstr1")) el("grg-meta-gstr1").textContent = "Portal JSON / Excel / PDF / Image";
      if (el("grg-meta-gstr3b")) el("grg-meta-gstr3b").textContent = "Table 3.1 / Table 4 / Table 6.1";
      el("grg-report-panel")?.classList.add("hidden");
      el("grg-download-btn")?.classList.add("hidden");
      setGrgBanner("");
    });
  }

  if (el("grg-run-btn")) {
    el("grg-run-btn").addEventListener("click", async () => {
      const payload = collectGrgPayload();
      if (!payload.company_name || !payload.period) {
        setGrgBanner("Please enter Company Name and Period / FY before running audit checks.", "err");
        return;
      }
      const btn = el("grg-run-btn");
      btn.disabled = true;
      btn.textContent = "Auditing...";
      try {
        const res = await fetch("/api/gst-reco-group/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Audit save failed.");
        _grgStore = { records: data.records || [], companies: data.companies || [] };
        grgSet("grg-reco-id", data.record?.reco_id || "");
        renderGrgTracker();
        renderGrgReport(data.record);
        setGrgBanner(`Audit complete & saved for ${payload.company_name} (${payload.period}) — ${data.record?.audit_report?.verdict || ""}`, data.record?.audit_report?.is_ok ? "ok" : "err");
      } catch (err) {
        setGrgBanner(`Error: ${err.message}`, "err");
      } finally {
        btn.disabled = false;
        btn.textContent = "Run 4 Audit Checks & Save";
      }
    });
  }

  if (el("grg-saved-select")) {
    el("grg-saved-select").addEventListener("change", (ev) => {
      const rec = (_grgStore.records || []).find((x) => x.reco_id === ev.target.value);
      if (rec) loadGrgRecordIntoForm(rec);
    });
  }
  if (el("grg-tracker-tbody")) {
    el("grg-tracker-tbody").addEventListener("click", async (ev) => {
      const openBtn = ev.target.closest(".grg-open-btn");
      const delBtn = ev.target.closest(".grg-del-btn");
      if (openBtn) {
        const rec = (_grgStore.records || []).find((x) => x.reco_id === openBtn.dataset.id);
        if (rec) {
          loadGrgRecordIntoForm(rec);
          window.scrollTo({ top: 0, behavior: "smooth" });
        }
      } else if (delBtn) {
        if (!confirm("Delete this GST reconciliation record?")) return;
        const res = await fetch(`/api/gst-reco-group/${encodeURIComponent(delBtn.dataset.id)}`, { method: "DELETE" });
        if (res.ok) {
          _grgStore = await res.json();
          renderGrgTracker();
        }
      }
    });
  }

  // ---------------------------------------------------------------------------
  // GST Portal Login ID & Password Vault (local only)
  // ---------------------------------------------------------------------------
  let _glData = { logins: [], states: [] };
  let _glShowPw = false;

  const copyText = (txt, label) => {
    if (!txt) return;
    navigator.clipboard?.writeText(txt).catch(() => {});
    if (typeof showAutoSaveToast === "function") showAutoSaveToast(`${label} copied ✓`);
  };

  const renderGstLogins = () => {
    const tb = el("gl-tbody");
    if (!tb) return;
    const coSel = el("gl-company-filter");
    if (coSel) {
      const prevCo = coSel.value || "all";
      const coList = _glData.companies || [];
      coSel.innerHTML = `<option value="all">All Companies (${coList.length})</option>` +
        coList.map((c) => `<option value="${escapeHtml(c)}" ${c === prevCo ? "selected" : ""}>${escapeHtml(c)}</option>`).join("");
    }
    const stSel = el("gl-state-filter");
    if (stSel) {
      const prev = stSel.value || "all";
      stSel.innerHTML = `<option value="all">All States (${(_glData.states || []).length})</option>` +
        (_glData.states || []).map((s) => `<option value="${escapeHtml(s)}" ${s === prev ? "selected" : ""}>${escapeHtml(s)}</option>`).join("");
    }
    const q = (el("gl-search")?.value || "").trim().toLowerCase();
    const cf = el("gl-company-filter")?.value || "all";
    const sf = el("gl-state-filter")?.value || "all";
    const rows = (_glData.logins || []).filter((r) => {
      if (cf !== "all" && (r.company_name || "") !== cf) return false;
      if (sf !== "all" && (r.state || "") !== sf) return false;
      if (q) {
        const blob = `${r.company_name} ${r.state} ${r.gstin} ${r.gst_username} ${r.remarks}`.toLowerCase();
        if (!blob.includes(q)) return false;
      }
      return true;
    });
    if (el("gl-meta")) el("gl-meta").textContent = `${rows.length} of ${(_glData.logins || []).length} login(s)`;
    tb.innerHTML = rows.length
      ? rows.map((r, idx) => `
        <tr>
          <td class="center">${idx + 1}</td>
          <td><strong>${escapeHtml(r.company_name)}</strong></td>
          <td>${escapeHtml(r.state || "—")}</td>
          <td style="font-family:ui-monospace,Consolas,monospace;font-size:11.5px;"><a href="javascript:void(0)" class="gl-copy" data-val="${escapeHtml(r.gstin)}" data-lbl="GSTIN" style="color:#1d4ed8;text-decoration:none;font-weight:700;">${escapeHtml(r.gstin || "—")}</a></td>
          <td><a href="javascript:void(0)" class="gl-copy" data-val="${escapeHtml(r.gst_username)}" data-lbl="Login ID" style="color:#0f172a;text-decoration:none;font-weight:600;border-bottom:1px dashed #94a3b8;">${escapeHtml(r.gst_username || "—")}</a></td>
          <td style="font-family:ui-monospace,Consolas,monospace;">
            <span style="margin-right:5px;">${_glShowPw ? escapeHtml(r.gst_password || "—") : (r.gst_password ? "••••••••" : "—")}</span>
            ${r.gst_password ? `<button type="button" class="btn btn-secondary btn-sm gl-copy" data-val="${escapeHtml(r.gst_password)}" data-lbl="Password" style="padding:1px 6px;font-size:10px;">Copy</button>` : ""}
          </td>
          <td class="center">${r.remarks ? `<span class="badge badge-matched">${escapeHtml(r.remarks)}</span>` : "—"}</td>
          <td class="center" style="white-space:nowrap;">
            <button type="button" class="btn btn-sm gl-use-btn" data-id="${escapeHtml(r.login_id)}" style="padding:2px 7px;font-size:10.5px;background:#0f766e;color:#fff;border:none;font-weight:700;margin-right:3px;">Use in Reco</button>
            <button type="button" class="btn btn-secondary btn-sm gl-edit-btn" data-id="${escapeHtml(r.login_id)}" style="padding:2px 6px;font-size:10.5px;margin-right:3px;">Edit</button>
            <button type="button" class="btn btn-danger btn-sm gl-del-btn" data-id="${escapeHtml(r.login_id)}" style="padding:2px 6px;font-size:10.5px;">Del</button>
          </td>
        </tr>`).join("")
      : `<tr><td colspan="8" class="center">No GST logins found. Click <strong>+ Add / Update Login</strong> to add one.</td></tr>`;
  };

  const loadGstLogins = async () => {
    try {
      const res = await fetch("/api/gst-logins");
      if (res.ok) {
        _glData = await res.json();
        renderGstLogins();
      }
    } catch (_) {}
  };
  loadGstLogins();

  if (el("gl-upload-btn") && el("gl-upload-input")) {
    el("gl-upload-btn").addEventListener("click", () => { el("gl-upload-input").value = ""; el("gl-upload-input").click(); });
    el("gl-upload-input").addEventListener("change", async (ev) => {
      const f = ev.target.files?.[0];
      if (!f) return;
      const btn = el("gl-upload-btn");
      const st = el("gl-upload-status");
      btn.disabled = true;
      btn.textContent = "Uploading...";
      try {
        const fd = new FormData();
        fd.append("file", f);
        const res = await fetch("/api/gst-logins/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Upload failed.");
        _glData = data;
        renderGstLogins();
        const sm = data.import_summary || {};
        if (st) {
          st.classList.remove("hidden");
          st.style.background = "#ecfdf5"; st.style.color = "#065f46"; st.style.border = "1px solid #a7f3d0";
          st.textContent = `Imported ${sm.total || 0} login(s) from "${sm.filename}" (${sm.added || 0} added, ${sm.updated || 0} updated).`;
        }
      } catch (err) {
        if (st) {
          st.classList.remove("hidden");
          st.style.background = "#fef2f2"; st.style.color = "#991b1b"; st.style.border = "1px solid #fecaca";
          st.textContent = `Upload failed: ${err.message}`;
        }
      } finally {
        btn.disabled = false;
        btn.textContent = "Upload Excel";
      }
    });
  }

  if (el("gl-toggle-pw-btn")) {
    el("gl-toggle-pw-btn").addEventListener("click", () => {
      _glShowPw = !_glShowPw;
      el("gl-toggle-pw-btn").textContent = _glShowPw ? "Hide Passwords" : "Show Passwords";
      renderGstLogins();
    });
  }
  if (el("gl-save-all-btn")) {
    el("gl-save-all-btn").addEventListener("click", async () => {
      const btn = el("gl-save-all-btn");
      const st = el("gl-upload-status");
      btn.disabled = true;
      btn.textContent = "Saving...";
      try {
        const res = await fetch("/api/gst-logins");
        if (!res.ok) throw new Error("Failed to sync saved logins.");
        _glData = await res.json();
        renderGstLogins();
        if (st) {
          st.classList.remove("hidden");
          st.style.background = "#ecfdf5"; st.style.color = "#065f46"; st.style.border = "1px solid #a7f3d0";
          st.textContent = `All ${_glData.count || 0} GST login(s) saved & synced locally ✓`;
          setTimeout(() => st.classList.add("hidden"), 2500);
        }
        if (typeof showAutoSaveToast === "function") showAutoSaveToast("All GST Logins saved ✓");
      } catch (err) {
        if (st) {
          st.classList.remove("hidden");
          st.style.background = "#fef2f2"; st.style.color = "#991b1b"; st.style.border = "1px solid #fecaca";
          st.textContent = `Save error: ${err.message}`;
        }
      } finally {
        btn.disabled = false;
        btn.textContent = "Save";
      }
    });
  }

  if (el("gl-search")) el("gl-search").addEventListener("input", renderGstLogins);
  if (el("gl-company-filter")) el("gl-company-filter").addEventListener("change", renderGstLogins);
  if (el("gl-state-filter")) el("gl-state-filter").addEventListener("change", renderGstLogins);

  const openGlModal = async (rec = null) => {
    grgSet("gl-edit-id", rec?.login_id || "");
    grgSet("gl-company", rec?.company_name || "");
    grgSet("gl-state", rec?.state || "");
    grgSet("gl-gstin", rec?.gstin || "");
    grgSet("gl-username", rec?.gst_username || "");
    grgSet("gl-password", rec?.gst_password || "");
    grgSet("gl-remarks", rec?.remarks || "");
    if (el("gl-modal-title")) el("gl-modal-title").textContent = rec ? `Edit Login — ${rec.company_name}` : "Add New GST Portal Login";
    el("gl-modal")?.classList.remove("hidden");
    // Auto-populate Company Name autocomplete from FDs + saved GST logins + GST Reco
    let fdCos = (_fdData && Array.isArray(_fdData.companies)) ? _fdData.companies : [];
    if (!fdCos.length) {
      try {
        const r = await fetch("/api/fds");
        if (r.ok) { const fd = await r.json(); fdCos = fd.companies || []; }
      } catch (_) {}
    }
    const merged = _mergeUniqueCompanies(fdCos, _glData.companies || [], _grgStore.companies || []);
    const dl = el("gl-company-list");
    if (dl) dl.innerHTML = merged.map((c) => `<option value="${escapeHtml(c)}"></option>`).join("");
  };
  if (el("gl-add-btn")) el("gl-add-btn").addEventListener("click", () => openGlModal(null));
  ["gl-modal-close", "gl-modal-cancel"].forEach((id) => {
    if (el(id)) el(id).addEventListener("click", () => el("gl-modal")?.classList.add("hidden"));
  });
  if (el("gl-modal-save")) {
    el("gl-modal-save").addEventListener("click", async () => {
      const payload = {
        login_id: el("gl-edit-id")?.value || "",
        company_name: (el("gl-company")?.value || "").trim(),
        state: (el("gl-state")?.value || "").trim().toUpperCase(),
        gstin: (el("gl-gstin")?.value || "").trim().toUpperCase(),
        gst_username: (el("gl-username")?.value || "").trim(),
        gst_password: el("gl-password")?.value || "",
        remarks: (el("gl-remarks")?.value || "").trim(),
      };
      const res = await fetch("/api/gst-logins", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      const data = await res.json();
      if (!res.ok) { alert(data.detail || "Failed to save login"); return; }
      _glData = data;
      el("gl-modal")?.classList.add("hidden");
      renderGstLogins();
      if (typeof showAutoSaveToast === "function") showAutoSaveToast("GST login saved ✓");
    });
  }
  if (el("gl-tbody")) {
    el("gl-tbody").addEventListener("click", async (ev) => {
      const cp = ev.target.closest(".gl-copy");
      if (cp) { copyText(cp.dataset.val, cp.dataset.lbl || "Value"); return; }
      const editBtn = ev.target.closest(".gl-edit-btn");
      if (editBtn) {
        const rec = (_glData.logins || []).find((x) => x.login_id === editBtn.dataset.id);
        if (rec) openGlModal(rec);
        return;
      }
      const delBtn = ev.target.closest(".gl-del-btn");
      if (delBtn) {
        if (!confirm("Delete this GST portal login?")) return;
        const res = await fetch(`/api/gst-logins/${encodeURIComponent(delBtn.dataset.id)}`, { method: "DELETE" });
        if (res.ok) { _glData = await res.json(); renderGstLogins(); }
        return;
      }
      const useBtn = ev.target.closest(".gl-use-btn");
      if (useBtn) {
        const rec = (_glData.logins || []).find((x) => x.login_id === useBtn.dataset.id);
        if (!rec) return;
        grgSet("grg-company", rec.company_name || "");
        grgSet("grg-gstin", rec.gstin || "");
        const outTab = document.querySelector('.grg-subtab[data-tab="output"]');
        if (outTab) outTab.click();
        loadGrm(rec.company_name, el("grm-fy")?.value || "2026-27");
        if (typeof showAutoSaveToast === "function") showAutoSaveToast(`Loaded ${rec.company_name} into GST Reco`);
      }
    });
  }

  // ---------------------------------------------------------------------------
  // TDS of Group Companies (Master Data, AI Upload & Excel Export)
  // ---------------------------------------------------------------------------
  let _tdsData = { records: [], companies: [], months: [], sections: [] };
  const _tdsColFilters = {};
  const _populateTdsColFilters = () => {
    const recs = _tdsData.records || [];
    document.querySelectorAll("#tds-col-filter-row select.tds-col-flt").forEach((sel) => {
      const f = sel.dataset.field;
      const cur = _tdsColFilters[f] || "";
      const uniq = Array.from(new Set(recs.map((r) => String(r[f] ?? "").trim()).filter(Boolean))).sort((a, b) => a.localeCompare(b));
      sel.innerHTML = `<option value="">All</option>` + uniq.map((v) => `<option value="${escapeHtml(v)}" ${v === cur ? "selected" : ""}>${escapeHtml(v)}</option>`).join("");
      sel.value = cur;
    });
  };
  const tdsBanner = (msg, kind = "ok") => {
    const b = el("tds-status-banner");
    if (!b) return;
    if (!msg) { b.classList.add("hidden"); return; }
    b.classList.remove("hidden");
    const pal = kind === "err" ? ["#fef2f2", "#991b1b", "#fecaca"] : ["#ecfdf5", "#065f46", "#a7f3d0"];
    b.style.background = pal[0]; b.style.color = pal[1]; b.style.border = `1px solid ${pal[2]}`;
    b.textContent = msg;
  };

  const renderTdsGroup = () => {
    const tb = el("tds-tbody");
    const tf = el("tds-tfoot");
    if (!tb) return;
    const coSel = el("tds-co-filter");
    const moSel = el("tds-mo-filter");
    const secSel = el("tds-sec-filter");
    const dl = el("tds-company-list");
    if (coSel) {
      const prev = coSel.value || "all";
      const cos = _tdsData.companies || [];
      coSel.innerHTML = `<option value="all">All Companies (${cos.length})</option>` + cos.map((c) => `<option value="${escapeHtml(c)}" ${c === prev ? "selected" : ""}>${escapeHtml(c)}</option>`).join("");
    }
    if (dl) dl.innerHTML = (_tdsData.companies || []).map((c) => `<option value="${escapeHtml(c)}"></option>`).join("");
    const dedDl = el("tds-deductee-list");
    if (dedDl) {
      const deds = [...new Set((_tdsData.records || []).map((r) => String(r.deductee_name || "").trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b));
      dedDl.innerHTML = deds.map((d) => `<option value="${escapeHtml(d)}"></option>`).join("");
    }
    if (moSel) {
      const prev = moSel.value || "all";
      moSel.innerHTML = `<option value="all">All Months</option>` + (_tdsData.months || []).map((m) => `<option value="${escapeHtml(m)}" ${m === prev ? "selected" : ""}>${escapeHtml(m)}</option>`).join("");
    }
    if (secSel) {
      const prev = secSel.value || "all";
      secSel.innerHTML = `<option value="all">All Sections</option>` + (_tdsData.sections || []).map((s) => `<option value="${escapeHtml(s)}" ${s === prev ? "selected" : ""}>${escapeHtml(s)}</option>`).join("");
    }

    const cf = el("tds-co-filter")?.value || "all";
    const mf = el("tds-mo-filter")?.value || "all";
    const sf = el("tds-sec-filter")?.value || "all";
    const q = (el("tds-search")?.value || "").trim().toLowerCase();

    if (el("tds-download-btn")) {
      el("tds-download-btn").href = `/api/tds-group/download?company=${encodeURIComponent(cf)}&month=${encodeURIComponent(mf)}&section=${encodeURIComponent(sf)}`;
    }
    if (el("tds-download-fmt-btn")) {
      el("tds-download-fmt-btn").href = `/api/tds-group/download-format?company=${encodeURIComponent(cf)}&month=${encodeURIComponent(mf)}&section=${encodeURIComponent(sf)}`;
    }

    _populateTdsColFilters();

    const rows = (_tdsData.records || []).filter((x) => {
      if (cf !== "all" && (x.company_name || "") !== cf) return false;
      if (mf !== "all" && (x.month || "") !== mf) return false;
      if (sf !== "all" && (x.section_code || "") !== sf) return false;
      for (const [k, fv] of Object.entries(_tdsColFilters)) {
        if (!fv) continue;
        if (k === "amount_credited" || k === "tds_amount") {
          const clean = String(fv).replace(/,/g, "").trim();
          if (!String(x[k] ?? "").includes(clean) && !fmtAmount(x[k]).replace(/,/g, "").includes(clean)) return false;
        } else {
          if (String(x[k] ?? "").trim() !== fv) return false;
        }
      }
      if (q) {
        const blob = `${x.company_name} ${x.deductee_name} ${x.pan} ${x.nature} ${x.payment_code} ${x.section_code} ${x.month} ${x.date_credited}`.toLowerCase();
        if (!blob.includes(q)) return false;
      }
      return true;
    });

    const sumAmt = rows.reduce((a, x) => a + (Number(x.amount_credited) || 0), 0);
    const sumTds = rows.reduce((a, x) => a + (Number(x.tds_amount) || 0), 0);
    const panMissing = rows.filter((x) => ["", "NA", "N/A", "NONE", "-"].includes(String(x.pan || "").trim().toUpperCase())).length;
    const uniqueCos = new Set(rows.map((x) => x.company_name)).size;
    if (el("tds-kpi-count")) el("tds-kpi-count").textContent = String(rows.length);
    if (el("tds-kpi-cos")) el("tds-kpi-cos").textContent = `${uniqueCos} company(s)`;
    if (el("tds-kpi-amt")) el("tds-kpi-amt").textContent = `₹${fmtAmount(sumAmt)}`;
    if (el("tds-kpi-tds")) el("tds-kpi-tds").textContent = `₹${fmtAmount(sumTds)}`;
    if (el("tds-kpi-eff")) el("tds-kpi-eff").textContent = `Eff. Rate: ${sumAmt > 0 ? ((sumTds / sumAmt) * 100).toFixed(2) : "0.00"}%`;
    if (el("tds-kpi-pan")) el("tds-kpi-pan").textContent = String(panMissing);

    tb.innerHTML = rows.length
      ? rows.map((x, idx) => {
          const isNaPan = ["", "NA", "N/A", "NONE", "-"].includes(String(x.pan || "").trim().toUpperCase());
          return `<tr>
            <td class="center" style="padding:5px 2px;">${idx + 1}</td>
            <td style="font-size:10.5px;padding:5px 4px;line-height:1.25;overflow-wrap:anywhere;"><strong>${escapeHtml(x.company_name)}</strong></td>
            <td style="font-size:10.5px;padding:5px 4px;line-height:1.25;overflow-wrap:anywhere;">${escapeHtml(x.deductee_name)}</td>
            <td class="center" style="font-family:ui-monospace,Consolas,monospace;font-size:10px;padding:5px 2px;${isNaPan ? "background:#fee2e2;color:#991b1b;font-weight:800;" : ""}">${escapeHtml(x.pan || "NA")}</td>
            <td class="right" style="font-variant-numeric:tabular-nums;white-space:nowrap;font-size:10.5px;padding:5px 4px;">${fmtAmount(x.amount_credited)}</td>
            <td class="center" style="white-space:nowrap;font-size:9.8px;padding:5px 2px;">${escapeHtml(x.date_credited || "—")}</td>
            <td class="center" style="font-size:10px;padding:5px 2px;">${escapeHtml(x.month || "—")}</td>
            <td class="center" style="font-size:10px;padding:5px 2px;">${escapeHtml(x.payment_code || "—")}</td>
            <td style="font-size:10px;padding:5px 3px;line-height:1.2;overflow-wrap:anywhere;">${escapeHtml(x.nature || "—")}</td>
            <td class="center" style="font-weight:700;color:#1e3a8a;font-size:10px;padding:5px 2px;">${escapeHtml(x.tds_rate || "—")}</td>
            <td class="right" style="font-variant-numeric:tabular-nums;white-space:nowrap;font-weight:700;color:#047857;font-size:10.5px;padding:5px 4px;">${fmtAmount(x.tds_amount)}</td>
            <td class="center" style="padding:5px 2px;"><span class="badge badge-mismatch" style="font-size:9.5px;padding:2px 4px;white-space:nowrap;">${escapeHtml(x.section_code || "—")}</span></td>
            <td class="center" style="white-space:nowrap;padding:5px 2px;">
              <button type="button" class="btn btn-secondary btn-sm tds-edit-btn" data-id="${escapeHtml(x.tds_id)}" style="padding:2px 5px;font-size:9.5px;">Edit</button>
              <button type="button" class="btn btn-danger btn-sm tds-del-btn" data-id="${escapeHtml(x.tds_id)}" style="padding:2px 5px;font-size:9.5px;margin-left:2px;">Del</button>
            </td>
          </tr>`;
        }).join("")
      : `<tr><td colspan="13" class="center" style="padding:18px;color:#64748b;">No TDS entries match the current filter.</td></tr>`;

    if (tf) {
      tf.innerHTML = rows.length
        ? `<tr style="background:#f1f5f9;font-weight:800;border-top:2px solid #cbd5e1;position:sticky;bottom:0;font-size:11.5px;">
            <td colspan="4" class="right" style="padding:7px 8px;">TOTAL (${rows.length})</td>
            <td class="right" style="padding:7px 6px;white-space:nowrap;">₹${fmtAmount(sumAmt)}</td>
            <td colspan="5"></td>
            <td class="right" style="padding:7px 6px;color:#047857;white-space:nowrap;">₹${fmtAmount(sumTds)}</td>
            <td colspan="2"></td>
          </tr>`
        : "";
    }
  };

  const loadTdsGroup = async () => {
    try {
      const res = await fetch("/api/tds-group");
      if (res.ok) {
        _tdsData = await res.json();
        renderTdsGroup();
      }
    } catch (_) {}
  };
  loadTdsGroup();

  ["tds-co-filter", "tds-mo-filter", "tds-sec-filter"].forEach((id) => {
    if (el(id)) el(id).addEventListener("change", renderTdsGroup);
  });
  if (el("tds-search")) el("tds-search").addEventListener("input", renderTdsGroup);
  if (el("tds-col-filter-row")) {
    el("tds-col-filter-row").addEventListener("change", (ev) => {
      const ctrl = ev.target.closest(".tds-col-flt");
      if (!ctrl) return;
      _tdsColFilters[ctrl.dataset.field] = ctrl.value.trim();
      renderTdsGroup();
    });
    el("tds-col-filter-row").addEventListener("input", (ev) => {
      const ctrl = ev.target.closest("input.tds-col-flt");
      if (!ctrl) return;
      _tdsColFilters[ctrl.dataset.field] = ctrl.value.trim();
      renderTdsGroup();
    });
  }
  if (el("tds-clear-filters-btn")) {
    el("tds-clear-filters-btn").addEventListener("click", () => {
      Object.keys(_tdsColFilters).forEach((k) => delete _tdsColFilters[k]);
      document.querySelectorAll("#tds-col-filter-row .tds-col-flt").forEach((c) => { c.value = ""; });
      if (el("tds-search")) el("tds-search").value = "";
      if (el("tds-co-filter")) el("tds-co-filter").value = "all";
      if (el("tds-mo-filter")) el("tds-mo-filter").value = "all";
      if (el("tds-sec-filter")) el("tds-sec-filter").value = "all";
      renderTdsGroup();
    });
  }
  if (el("tds-clear-data-btn")) {
    el("tds-clear-data-btn").addEventListener("click", async () => {
      const total = (_tdsData.records || []).length;
      if (!total) {
        setTdsBanner("No TDS records to remove.", "error");
        return;
      }
      const cf = el("tds-co-filter")?.value || "all";
      const mf = el("tds-mo-filter")?.value || "all";
      const sf = el("tds-sec-filter")?.value || "all";
      const q = (el("tds-search")?.value || "").trim().toLowerCase();
      const hasFilter = cf !== "all" || mf !== "all" || sf !== "all" || Boolean(q) || Object.values(_tdsColFilters).some(Boolean);
      const visibleIds = Array.from(document.querySelectorAll("#tds-tbody .tds-del-btn")).map((b) => b.dataset.id).filter(Boolean);
      let payload = null;
      if (hasFilter && visibleIds.length > 0 && visibleIds.length < total) {
        const okFiltered = confirm(`Filters are active.\n\nClick OK to remove the ${visibleIds.length} visible filtered TDS record(s).\nClick Cancel to keep them.`);
        if (!okFiltered) return;
        payload = { ids: visibleIds, clear_all: false };
      } else {
        const okAll = confirm(`Are you sure you want to permanently remove ALL ${total} TDS records from Master Data?`);
        if (!okAll) return;
        payload = { ids: [], clear_all: true };
      }
      const res = await fetch("/api/tds-group/clear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        const data = await res.json();
        _tdsData = data;
        renderTdsGroup();
        setTdsBanner(`Removed ${data.removed ?? 0} TDS record(s).`, "ok");
      } else {
        setTdsBanner("Failed to remove TDS data.", "error");
      }
    });
  }

  const openTdsModal = (rec = null) => {
    grgSet("tds-edit-id", rec?.tds_id || "");
    grgSet("tds-f-company", rec?.company_name || "");
    grgSet("tds-f-deductee", rec?.deductee_name || "");
    grgSet("tds-f-pan", rec?.pan || "");
    grgSet("tds-f-amt", rec?.amount_credited ?? "");
    grgSet("tds-f-date", rec?.date_credited || "");
    grgSet("tds-f-month", rec?.month || "");
    grgSet("tds-f-code", rec?.payment_code || "");
    grgSet("tds-f-nature", rec?.nature || "");
    grgSet("tds-f-rate", rec?.tds_rate || "");
    grgSet("tds-f-tds", rec?.tds_amount ?? "");
    grgSet("tds-f-sec", rec?.section_code || "");
    if (el("tds-modal-title")) el("tds-modal-title").textContent = rec ? `Edit TDS Entry — ${rec.deductee_name}` : "Add TDS Deduction Entry";
    if (el("tds-ai-hint")) el("tds-ai-hint").textContent = "";
    el("tds-modal")?.classList.remove("hidden");
  };
  const autoCalcTdsField = () => {
    const amt = parseFloat(el("tds-f-amt")?.value || "0") || 0;
    const rateRaw = (el("tds-f-rate")?.value || "").trim().toLowerCase().replace("%", "");
    const pct = parseFloat(rateRaw);
    if (amt > 0 && !isNaN(pct) && pct > 0 && rateRaw !== "slab") {
      if (el("tds-f-tds")) el("tds-f-tds").value = Math.round(amt * (pct / 100));
    }
  };
  if (el("tds-f-amt")) el("tds-f-amt").addEventListener("input", autoCalcTdsField);
  if (el("tds-f-rate")) el("tds-f-rate").addEventListener("input", autoCalcTdsField);
  const setTdsAiHint = (msg, tone = "#1e3a8a") => {
    const h = el("tds-ai-hint");
    if (!h) return;
    h.style.color = tone;
    h.textContent = msg || "";
  };
  let _tdsAiBusy = false;
  const fetchTdsAiSuggest = async (force = false) => {
    const ded = (el("tds-f-deductee")?.value || "").trim();
    const pan = (el("tds-f-pan")?.value || "").trim().toUpperCase();
    const nat = (el("tds-f-nature")?.value || "").trim();
    const code = (el("tds-f-code")?.value || "").trim();
    const sec = (el("tds-f-sec")?.value || "").trim();
    if (!ded && !nat && !code) return;
    if (_tdsAiBusy) return;
    _tdsAiBusy = true;
    const btn = el("tds-ai-suggest-btn");
    if (btn) btn.textContent = "⏳ Fetching...";
    setTdsAiHint("Checking history & AI for Payment Code, Section, Nature & TDS Rate...", "#475569");
    try {
      const res = await fetch("/api/tds-group/ai-suggest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ deductee_name: ded, pan, nature: nat, payment_code: force ? "" : code, section_code: force ? "" : sec, use_ai: true }),
      });
      if (!res.ok) throw new Error("Suggest failed");
      const data = await res.json();
      const isEdit = Boolean((el("tds-edit-id")?.value || "").trim());
      const apply = (id, val) => {
        const inp = el(id);
        if (!inp || !val) return;
        if (force || !isEdit || !inp.value.trim()) inp.value = val;
      };
      if (data.pan && (!el("tds-f-pan")?.value.trim() || el("tds-f-pan")?.value.trim().toUpperCase() === "NA")) {
        apply("tds-f-pan", data.pan);
      }
      apply("tds-f-code", data.payment_code);
      apply("tds-f-sec", data.section_code);
      apply("tds-f-nature", data.nature);
      apply("tds-f-rate", data.tds_rate);
      autoCalcTdsField();
      const tag = data.source === "ai" ? "✨ AI (Gemini)" : data.source === "history" ? "📚 Matched History" : "⚡ Auto Rule";
      setTdsAiHint(`${tag}: ${data.reason || "Fields updated."}`, data.source === "ai" ? "#4338ca" : "#047857");
    } catch (_) {
      setTdsAiHint("Could not fetch AI suggestion right now.", "#b91c1c");
    } finally {
      _tdsAiBusy = false;
      if (btn) btn.textContent = "✨ AI Auto-Fetch Code, Section & Rate";
    }
  };
  const autoFillTdsByDeductee = () => {
    const name = (el("tds-f-deductee")?.value || "").trim().toLowerCase();
    if (!name) return;
    const match = (_tdsData.records || []).find((r) => String(r.deductee_name || "").trim().toLowerCase() === name);
    if (match) {
      const isEdit = Boolean((el("tds-edit-id")?.value || "").trim());
      const setIf = (id, val) => {
        const inp = el(id);
        if (!inp || !val) return;
        if (!isEdit || !inp.value.trim()) inp.value = val;
      };
      setIf("tds-f-pan", match.pan);
      setIf("tds-f-code", match.payment_code);
      setIf("tds-f-sec", match.section_code);
      setIf("tds-f-nature", match.nature);
      setIf("tds-f-rate", match.tds_rate);
      autoCalcTdsField();
      setTdsAiHint(`📚 Matched existing record for "${match.deductee_name}".`, "#047857");
      return;
    }
    const isEdit = Boolean((el("tds-edit-id")?.value || "").trim());
    if (!isEdit || !(el("tds-f-code")?.value || "").trim()) {
      fetchTdsAiSuggest(false);
    }
  };
  if (el("tds-f-deductee")) {
    el("tds-f-deductee").addEventListener("change", autoFillTdsByDeductee);
    el("tds-f-deductee").addEventListener("blur", autoFillTdsByDeductee);
  }
  if (el("tds-f-pan")) {
    el("tds-f-pan").addEventListener("change", () => {
      if ((el("tds-f-deductee")?.value || "").trim() || (el("tds-f-code")?.value || "").trim()) fetchTdsAiSuggest(false);
    });
  }
  if (el("tds-f-code")) {
    el("tds-f-code").addEventListener("change", () => {
      if ((el("tds-f-code")?.value || "").trim()) fetchTdsAiSuggest(false);
    });
  }
  if (el("tds-f-nature")) {
    el("tds-f-nature").addEventListener("change", () => {
      if ((el("tds-f-nature")?.value || "").trim()) fetchTdsAiSuggest(false);
    });
  }
  if (el("tds-ai-suggest-btn")) {
    el("tds-ai-suggest-btn").addEventListener("click", () => fetchTdsAiSuggest(true));
  }
  if (el("tds-add-btn")) el("tds-add-btn").addEventListener("click", () => openTdsModal(null));
  ["tds-modal-close", "tds-modal-cancel"].forEach((id) => {
    if (el(id)) el(id).addEventListener("click", () => el("tds-modal")?.classList.add("hidden"));
  });
  if (el("tds-modal-save")) {
    el("tds-modal-save").addEventListener("click", async () => {
      const id = (el("tds-edit-id")?.value || "").trim();
      const payload = {
        company_name: (el("tds-f-company")?.value || "").trim(),
        deductee_name: (el("tds-f-deductee")?.value || "").trim(),
        pan: (el("tds-f-pan")?.value || "NA").trim().toUpperCase(),
        amount_credited: parseFloat(el("tds-f-amt")?.value || "0") || 0,
        date_credited: (el("tds-f-date")?.value || "").trim(),
        month: (el("tds-f-month")?.value || "").trim(),
        payment_code: (el("tds-f-code")?.value || "").trim(),
        nature: (el("tds-f-nature")?.value || "").trim(),
        tds_rate: (el("tds-f-rate")?.value || "").trim(),
        tds_amount: parseFloat(el("tds-f-tds")?.value || "0") || 0,
        section_code: (el("tds-f-sec")?.value || "").trim(),
      };
      const res = await fetch(id ? `/api/tds-group/${encodeURIComponent(id)}` : "/api/tds-group", {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) { alert(data.detail || "Failed to save TDS entry"); return; }
      _tdsData = data;
      el("tds-modal")?.classList.add("hidden");
      renderTdsGroup();
      tdsBanner(id ? "TDS entry updated ✓" : "TDS entry added ✓", "ok");
    });
  }
  if (el("tds-tbody")) {
    el("tds-tbody").addEventListener("click", async (ev) => {
      const eb = ev.target.closest(".tds-edit-btn");
      const db = ev.target.closest(".tds-del-btn");
      if (eb) {
        const rec = (_tdsData.records || []).find((x) => x.tds_id === eb.dataset.id);
        if (rec) openTdsModal(rec);
      } else if (db) {
        if (!confirm("Delete this TDS entry?")) return;
        const res = await fetch(`/api/tds-group/${encodeURIComponent(db.dataset.id)}`, { method: "DELETE" });
        if (res.ok) { _tdsData = await res.json(); renderTdsGroup(); tdsBanner("TDS entry deleted ✓", "ok"); }
      }
    });
  }
  if (el("tds-upload-btn") && el("tds-upload-input")) {
    el("tds-upload-btn").addEventListener("click", () => { el("tds-upload-input").value = ""; el("tds-upload-input").click(); });
    el("tds-upload-input").addEventListener("change", async (ev) => {
      const f = ev.target.files?.[0];
      if (!f) return;
      const btn = el("tds-upload-btn");
      btn.disabled = true; btn.textContent = "Reading...";
      try {
        const fd = new FormData();
        fd.append("file", f);
        const res = await fetch("/api/tds-group/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Upload failed");
        _tdsData = data;
        renderTdsGroup();
        const sm = data.import_summary || {};
        tdsBanner(`Imported ${sm.added || 0} new TDS entries from "${sm.filename}" (${sm.skipped_dupes || 0} duplicates skipped) ✓`, "ok");
      } catch (err) {
        tdsBanner(`Upload failed: ${err.message}`, "err");
      } finally {
        btn.disabled = false; btn.textContent = "Upload / AI Fill";
      }
    });
  }

  if (el("btn-refresh-data")) {
    el("btn-refresh-data").addEventListener("click", async () => {
      const btn = el("btn-refresh-data");
      btn.disabled = true;
      btn.textContent = "Refreshing...";
      hideError();
      try {
        const res = await fetch(`/api/session?_=${Date.now()}`);
        if (!res.ok) throw new Error("Failed to refresh uploaded data.");
        const data = await res.json();
        if (data.has_session && data.rows) {
          displayResults(data);
          if (data.source_meta && data.source_meta.safexpress && el("sx-convert-bar")) {
            el("sx-convert-bar").classList.remove("hidden");
          }
          if (data.source_meta && data.source_meta.assetmax && el("am-convert-bar")) {
            el("am-convert-bar").classList.remove("hidden");
          }
        } else if (data.audit) {
          renderAudit(data.audit);
        }
        await Promise.all([fetchSavedReports(), loadVendorStatements()]);
        btn.textContent = "Refreshed!";
        setTimeout(() => { btn.textContent = "Refresh Data"; }, 1200);
      } catch (err) {
        showError(err.message);
        btn.textContent = "Refresh Data";
      } finally {
        btn.disabled = false;
      }
    });
  }
})();
