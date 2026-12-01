(() => {
  "use strict";

  const state = {
    catalog: { categories: [], tools: [], formats: {} },
    history: [],
    activeNav: "all", // "all" | category id | "guide" | "history"
    searchQuery: "",
    activeTool: null,
    files: [],
    outputDir: null,
    optionValues: {},
    activeJobId: null,
    pollTimer: null,
    guideCategory: "All",
  };

  const els = {
    sidebarNav: document.getElementById("sidebarNav"),
    searchInput: document.getElementById("searchInput"),
    themeToggle: document.getElementById("themeToggle"),
    versionPill: document.getElementById("versionPill"),

    catalogView: document.getElementById("catalogView"),
    catalogTitle: document.getElementById("catalogTitle"),
    catalogTagline: document.getElementById("catalogTagline"),
    toolCountBadge: document.getElementById("toolCountBadge"),
    toolGrid: document.getElementById("toolGrid"),

    toolView: document.getElementById("toolView"),
    backBtn: document.getElementById("backBtn"),
    toolCategoryBadge: document.getElementById("toolCategoryBadge"),
    toolTitle: document.getElementById("toolTitle"),
    toolShortDesc: document.getElementById("toolShortDesc"),
    toolLongDesc: document.getElementById("toolLongDesc"),
    toolWhenToUse: document.getElementById("toolWhenToUse"),
    toolAcceptsRow: document.getElementById("toolAcceptsRow"),

    dropZoneBlock: document.getElementById("dropZoneBlock"),
    dropZone: document.getElementById("dropZone"),
    dropSubText: document.getElementById("dropSubText"),
    browseFilesBtn: document.getElementById("browseFilesBtn"),
    browseFolderBtn: document.getElementById("browseFolderBtn"),
    clearFilesBtn: document.getElementById("clearFilesBtn"),
    fileQueue: document.getElementById("fileQueue"),

    textInputBlock: document.getElementById("textInputBlock"),
    textInputBox: document.getElementById("textInputBox"),

    outputDirLabel: document.getElementById("outputDirLabel"),
    chooseOutDirBtn: document.getElementById("chooseOutDirBtn"),
    resetOutDirBtn: document.getElementById("resetOutDirBtn"),
    runBtn: document.getElementById("runBtn"),
    cancelBtn: document.getElementById("cancelBtn"),
    progressWrap: document.getElementById("progressWrap"),
    progressBar: document.getElementById("progressBar"),
    progressText: document.getElementById("progressText"),

    resultsCard: document.getElementById("resultsCard"),
    resultsStats: document.getElementById("resultsStats"),
    resultsError: document.getElementById("resultsError"),
    resultsSummaryWrap: document.getElementById("resultsSummaryWrap"),
    resultsSummary: document.getElementById("resultsSummary"),
    copySummaryBtn: document.getElementById("copySummaryBtn"),
    resultsList: document.getElementById("resultsList"),

    optionsContainer: document.getElementById("optionsContainer"),
    formatExplainCard: document.getElementById("formatExplainCard"),
    formatExplainTitle: document.getElementById("formatExplainTitle"),
    formatExplainSummary: document.getElementById("formatExplainSummary"),
    formatExplainBest: document.getElementById("formatExplainBest"),
    formatExplainTradeoffs: document.getElementById("formatExplainTradeoffs"),

    guideView: document.getElementById("guideView"),
    guideFilterBar: document.getElementById("guideFilterBar"),
    guideGrid: document.getElementById("guideGrid"),

    historyView: document.getElementById("historyView"),
    historyList: document.getElementById("historyList"),
    clearHistoryBtn: document.getElementById("clearHistoryBtn"),

    formatModal: document.getElementById("formatModal"),
    formatModalBackdrop: document.getElementById("formatModalBackdrop"),
    modalCloseBtn: document.getElementById("modalCloseBtn"),
    modalFormatTitle: document.getElementById("modalFormatTitle"),
    modalFormatCat: document.getElementById("modalFormatCat"),
    modalFormatSummary: document.getElementById("modalFormatSummary"),
    modalFormatBest: document.getElementById("modalFormatBest"),
    modalFormatTradeoffs: document.getElementById("modalFormatTradeoffs"),
  };

  function getApi() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function categoryMap() {
    const map = {};
    for (const c of state.catalog.categories) map[c.id] = c;
    return map;
  }

  function showFormatModal(ext) {
    const key = String(ext || "").toLowerCase().replace(/^\./, "");
    const info = state.catalog.formats[key];
    if (!info) return;
    els.modalFormatTitle.textContent = info.name;
    els.modalFormatCat.textContent = info.category;
    els.modalFormatSummary.textContent = info.summary;
    els.modalFormatBest.textContent = info.best_for;
    els.modalFormatTradeoffs.textContent = info.tradeoffs;
    els.formatModal.classList.remove("hidden");
  }

  function closeFormatModal() {
    els.formatModal.classList.add("hidden");
  }

  function switchMainView(viewName) {
    els.catalogView.classList.toggle("hidden", viewName !== "catalog");
    els.toolView.classList.toggle("hidden", viewName !== "tool");
    els.guideView.classList.toggle("hidden", viewName !== "guide");
    els.historyView.classList.toggle("hidden", viewName !== "history");
  }

  function renderSidebar() {
    const tools = state.catalog.tools;
    const counts = {};
    for (const t of tools) counts[t.category] = (counts[t.category] || 0) + 1;

    els.sidebarNav.innerHTML = "";

    const addNav = (id, label, count, color) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "nav-item" + (state.activeNav === id && !state.activeTool ? " active" : "");
      const left = document.createElement("span");
      left.className = "nav-left";
      if (color) {
        const dot = document.createElement("span");
        dot.className = "nav-dot";
        dot.style.background = color;
        left.appendChild(dot);
      }
      const txt = document.createElement("span");
      txt.textContent = label;
      left.appendChild(txt);
      btn.appendChild(left);

      if (count !== null && count !== undefined) {
        const badge = document.createElement("span");
        badge.className = "nav-count";
        badge.textContent = String(count);
        btn.appendChild(badge);
      }
      btn.addEventListener("click", () => {
        state.activeTool = null;
        state.activeNav = id;
        renderSidebar();
        if (id === "guide") {
          switchMainView("guide");
          renderGuide();
        } else if (id === "history") {
          switchMainView("history");
          refreshHistory();
        } else {
          switchMainView("catalog");
          renderCatalog();
        }
      });
      els.sidebarNav.appendChild(btn);
    };

    addNav("all", "All Tools", tools.length, "#6366f1");
    for (const c of state.catalog.categories) {
      addNav(c.id, c.name, counts[c.id] || 0, c.accent);
    }

    const div = document.createElement("div");
    div.className = "nav-divider";
    els.sidebarNav.appendChild(div);

    addNav("guide", 'Format Guide ("What is this?")', Object.keys(state.catalog.formats).length, "#0ea5e9");
    addNav("history", "Recent History", state.history.length || null, "#10b981");
  }

  function filterTools() {
    const q = state.searchQuery.trim().toLowerCase();
    return state.catalog.tools.filter((t) => {
      if (state.activeNav !== "all" && state.activeNav !== "guide" && state.activeNav !== "history") {
        if (t.category !== state.activeNav) return false;
      }
      if (!q) return true;
      const hay = [
        t.name,
        t.short_desc,
        t.long_desc,
        t.when_to_use,
        ...(t.accepts || []),
        ...((t.options || []).flatMap((o) => [o.label, o.help, ...(o.choices || []).map((c) => c.label + " " + c.value)])),
      ]
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });
  }

  function renderCatalog() {
    const cats = categoryMap();
    if (state.activeNav === "all") {
      els.catalogTitle.textContent = "All Converter Tools";
      els.catalogTagline.textContent = "Every conversion runs privately on your computer — zero ads, zero uploads, zero file size caps.";
    } else if (cats[state.activeNav]) {
      els.catalogTitle.textContent = cats[state.activeNav].name;
      els.catalogTagline.textContent = cats[state.activeNav].tagline;
    }

    const list = filterTools();
    els.toolCountBadge.textContent = `${list.length} tool${list.length === 1 ? "" : "s"}`;
    els.toolGrid.innerHTML = "";

    if (!list.length) {
      els.toolGrid.innerHTML = '<div class="card">No tools matched your search. Try words like <strong>pdf</strong>, <strong>heic</strong>, <strong>shrink</strong>, or <strong>mp3</strong>.</div>';
      return;
    }

    for (const tool of list) {
      const cat = cats[tool.category] || { name: tool.category, accent: "#6366f1" };
      const card = document.createElement("button");
      card.type = "button";
      card.className = "tool-card";

      const top = document.createElement("div");
      top.className = "tool-card-top";
      const catTag = document.createElement("span");
      catTag.className = "tool-card-cat";
      catTag.style.color = cat.accent;
      catTag.textContent = cat.name;
      top.appendChild(catTag);

      const title = document.createElement("div");
      title.className = "tool-card-title";
      title.textContent = tool.name;

      const desc = document.createElement("div");
      desc.className = "tool-card-desc";
      desc.textContent = tool.short_desc;

      const chips = document.createElement("div");
      chips.className = "ext-chips";
      const accepts = tool.accepts || [];
      const shown = accepts.slice(0, 6);
      for (const ext of shown) {
        const sp = document.createElement("span");
        sp.className = "ext-chip";
        sp.textContent = ext === "*" ? "ANY FILE" : ext;
        chips.appendChild(sp);
      }
      if (accepts.length > 6) {
        const more = document.createElement("span");
        more.className = "ext-chip";
        more.textContent = `+${accepts.length - 6}`;
        chips.appendChild(more);
      }

      card.append(top, title, desc, chips);
      card.addEventListener("click", () => openTool(tool.id));
      els.toolGrid.appendChild(card);
    }
  }

  function openTool(toolId) {
    const tool = state.catalog.tools.find((t) => t.id === toolId);
    if (!tool) return;
    state.activeTool = tool;
    state.files = [];
    state.optionValues = {};
    for (const opt of tool.options || []) {
      state.optionValues[opt.key] = opt.default;
    }

    const cat = categoryMap()[tool.category];
    els.toolCategoryBadge.textContent = cat ? cat.name : tool.category;
    els.toolTitle.textContent = tool.name;
    els.toolShortDesc.textContent = tool.short_desc;
    els.toolLongDesc.textContent = tool.long_desc;
    els.toolWhenToUse.textContent = tool.when_to_use;

    els.toolAcceptsRow.innerHTML = "";
    const accepts = tool.accepts || [];
    if (accepts.length) {
      const lbl = document.createElement("span");
      lbl.textContent = "Accepted inputs (click any format to learn what it is): ";
      els.toolAcceptsRow.appendChild(lbl);
      for (const ext of accepts) {
        if (ext === "*") {
          const sp = document.createElement("span");
          sp.className = "ext-chip";
          sp.textContent = "Any file";
          els.toolAcceptsRow.appendChild(sp);
        } else if (state.catalog.formats[ext]) {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "ext-chip";
          b.textContent = ext;
          b.title = `Click to read what .${ext} is`;
          b.addEventListener("click", () => showFormatModal(ext));
          els.toolAcceptsRow.appendChild(b);
        } else {
          const sp = document.createElement("span");
          sp.className = "ext-chip";
          sp.textContent = ext;
          els.toolAcceptsRow.appendChild(sp);
        }
      }
    }

    const needsFiles = accepts.length > 0;
    els.dropZoneBlock.classList.toggle("hidden", !needsFiles);
    els.browseFolderBtn.classList.toggle("hidden", !tool.allows_folders);
    els.dropSubText.textContent = tool.multi_file
      ? "Drag one or more files from Windows Explorer — no size cap."
      : "Drag a file from Windows Explorer — no size cap.";

    els.textInputBlock.classList.toggle("hidden", !tool.text_input_mode);
    els.textInputBox.value = "";
    els.textInputBox.placeholder = tool.text_placeholder || "";

    els.resultsCard.classList.add("hidden");
    els.progressWrap.classList.add("hidden");
    els.cancelBtn.classList.add("hidden");
    els.runBtn.disabled = false;

    renderFileQueue();
    renderOptions();
    updateFormatExplanation();
    renderSidebar();
    switchMainView("tool");
  }

  function renderFileQueue() {
    els.fileQueue.innerHTML = "";
    els.clearFilesBtn.classList.toggle("hidden", state.files.length === 0);

    state.files.forEach((f, idx) => {
      const row = document.createElement("div");
      row.className = "queue-item";

      const info = document.createElement("div");
      info.className = "queue-info";
      const name = document.createElement("div");
      name.className = "queue-name";
      name.textContent = f.name;

      const meta = document.createElement("div");
      meta.className = "queue-meta";
      const extBtn = document.createElement("button");
      extBtn.type = "button";
      extBtn.className = "ext-chip";
      extBtn.textContent = f.ext || "file";
      if (state.catalog.formats[f.ext]) {
        extBtn.title = "What is this format?";
        extBtn.addEventListener("click", () => showFormatModal(f.ext));
      }
      const sizeSpan = document.createElement("span");
      sizeSpan.textContent = f.size_human + (f.meta ? ` · ${f.meta}` : "");
      meta.append(extBtn, sizeSpan);
      info.append(name, meta);

      const actions = document.createElement("div");
      actions.className = "queue-actions";
      if (state.files.length > 1) {
        const up = document.createElement("button");
        up.type = "button";
        up.className = "btn btn-ghost btn-sm";
        up.textContent = "↑";
        up.disabled = idx === 0;
        up.addEventListener("click", () => {
          [state.files[idx - 1], state.files[idx]] = [state.files[idx], state.files[idx - 1]];
          renderFileQueue();
        });
        const dn = document.createElement("button");
        dn.type = "button";
        dn.className = "btn btn-ghost btn-sm";
        dn.textContent = "↓";
        dn.disabled = idx === state.files.length - 1;
        dn.addEventListener("click", () => {
          [state.files[idx + 1], state.files[idx]] = [state.files[idx], state.files[idx + 1]];
          renderFileQueue();
        });
        actions.append(up, dn);
      }

      const rm = document.createElement("button");
      rm.type = "button";
      rm.className = "btn btn-ghost btn-sm";
      rm.textContent = "✕";
      rm.addEventListener("click", () => {
        state.files.splice(idx, 1);
        renderFileQueue();
      });
      actions.appendChild(rm);

      row.append(info, actions);
      els.fileQueue.appendChild(row);
    });
  }

  function renderOptions() {
    const tool = state.activeTool;
    const opts = tool ? tool.options || [] : [];
    els.optionsContainer.innerHTML = "";
    if (!opts.length) {
      els.optionsContainer.innerHTML = '<div class="option-help">No extra settings needed — just add your files and click Convert Now!</div>';
      return;
    }

    for (const opt of opts) {
      const wrap = document.createElement("div");
      wrap.className = "option-item";

      if (opt.type === "checkbox") {
        const lbl = document.createElement("label");
        lbl.className = "checkbox-row";
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = Boolean(state.optionValues[opt.key]);
        cb.addEventListener("change", () => {
          state.optionValues[opt.key] = cb.checked;
        });
        const span = document.createElement("span");
        span.textContent = opt.label;
        lbl.append(cb, span);
        wrap.appendChild(lbl);
      } else {
        const lbl = document.createElement("label");
        lbl.textContent = opt.label;
        wrap.appendChild(lbl);

        if (opt.type === "select") {
          const sel = document.createElement("select");
          for (const ch of opt.choices || []) {
            const op = document.createElement("option");
            op.value = ch.value;
            op.textContent = ch.label;
            if (String(state.optionValues[opt.key]) === String(ch.value)) op.selected = true;
            sel.appendChild(op);
          }
          sel.addEventListener("change", () => {
            state.optionValues[opt.key] = sel.value;
            updateFormatExplanation();
          });
          wrap.appendChild(sel);
        } else if (opt.type === "number") {
          const inp = document.createElement("input");
          inp.type = "number";
          inp.value = state.optionValues[opt.key] ?? "";
          if (opt.min !== undefined) inp.min = opt.min;
          if (opt.max !== undefined) inp.max = opt.max;
          inp.addEventListener("input", () => {
            state.optionValues[opt.key] = inp.value === "" ? "" : Number(inp.value);
          });
          wrap.appendChild(inp);
        } else {
          const inp = document.createElement("input");
          inp.type = opt.type === "password" ? "password" : "text";
          inp.value = state.optionValues[opt.key] ?? "";
          inp.addEventListener("input", () => {
            state.optionValues[opt.key] = inp.value;
          });
          wrap.appendChild(inp);
        }
      }

      if (opt.help) {
        const help = document.createElement("div");
        help.className = "option-help";
        help.textContent = opt.help;
        wrap.appendChild(help);
      }
      els.optionsContainer.appendChild(wrap);
    }
  }

  function updateFormatExplanation() {
    const fmtKey = String(state.optionValues.format || state.optionValues.output_format || "").toLowerCase();
    const info = state.catalog.formats[fmtKey];
    if (!info) {
      els.formatExplainCard.classList.add("hidden");
      return;
    }
    els.formatExplainTitle.textContent = info.name;
    els.formatExplainSummary.textContent = info.summary;
    els.formatExplainBest.textContent = info.best_for;
    els.formatExplainTradeoffs.textContent = info.tradeoffs;
    els.formatExplainCard.classList.remove("hidden");
  }

  function addInspectedFiles(items) {
    if (!state.activeTool || !items || !items.length) return;
    if (!state.activeTool.multi_file) {
      state.files = [items[0]];
    } else {
      const existing = new Set(state.files.map((f) => f.path));
      for (const item of items) {
        if (!existing.has(item.path)) {
          state.files.push(item);
          existing.add(item.path);
        }
      }
    }
    renderFileQueue();
  }

  window.__omniDropFiles = async (paths) => {
    const api = getApi();
    if (!api || !state.activeTool || !paths || !paths.length) return;
    const inspected = await api.inspect_paths(paths);
    addInspectedFiles(inspected.filter((x) => x.exists));
  };

  async function startConversion() {
    const api = getApi();
    if (!api || !state.activeTool) return;

    els.resultsCard.classList.add("hidden");
    els.resultsError.classList.add("hidden");
    els.resultsSummaryWrap.classList.add("hidden");
    els.resultsList.innerHTML = "";
    els.resultsStats.textContent = "";

    els.runBtn.disabled = true;
    els.cancelBtn.classList.remove("hidden");
    els.progressWrap.classList.remove("hidden");
    els.progressBar.style.width = "3%";
    els.progressText.textContent = "Starting...";

    try {
      const job = await api.start_job(
        state.activeTool.id,
        state.files.map((f) => f.path),
        state.optionValues,
        state.outputDir,
        els.textInputBox.value || ""
      );
      state.activeJobId = job.id;
      pollJob();
    } catch (err) {
      els.runBtn.disabled = false;
      els.cancelBtn.classList.add("hidden");
      els.progressWrap.classList.add("hidden");
      els.resultsCard.classList.remove("hidden");
      els.resultsError.classList.remove("hidden");
      els.resultsError.textContent = String(err);
    }
  }

  function pollJob() {
    clearTimeout(state.pollTimer);
    const api = getApi();
    if (!api || !state.activeJobId) return;

    state.pollTimer = setTimeout(async () => {
      try {
        const job = await api.get_job(state.activeJobId);
        if (!job) return;
        els.progressBar.style.width = `${job.progress}%`;
        els.progressText.textContent = `${Math.round(job.progress)}% — ${job.message}`;

        if (job.status === "queued" || job.status === "running") {
          pollJob();
          return;
        }

        els.runBtn.disabled = false;
        els.cancelBtn.classList.add("hidden");
        renderJobResults(job);
        refreshHistory();
      } catch (err) {
        els.runBtn.disabled = false;
        els.cancelBtn.classList.add("hidden");
      }
    }, 180);
  }

  function renderJobResults(job) {
    const api = getApi();
    els.resultsCard.classList.remove("hidden");
    els.resultsList.innerHTML = "";

    if (job.status === "error" || job.status === "cancelled") {
      els.resultsError.classList.remove("hidden");
      els.resultsError.textContent = job.error || job.message;
    } else {
      els.resultsError.classList.add("hidden");
      if (job.input_total_bytes > 0 && job.output_total_bytes > 0) {
        const saved = job.saved_pct;
        const pctLabel = saved > 0 ? ` (${saved}% smaller!)` : "";
        els.resultsStats.textContent = `${job.input_total_human} → ${job.output_total_human}${pctLabel}`;
      } else if (job.outputs.length) {
        els.resultsStats.textContent = `${job.outputs.length} file(s) ready`;
      }
    }

    if (job.summary_text) {
      els.resultsSummaryWrap.classList.remove("hidden");
      els.resultsSummary.textContent = job.summary_text;
    } else {
      els.resultsSummaryWrap.classList.add("hidden");
    }

    for (const out of job.outputs || []) {
      const item = document.createElement("div");
      item.className = "result-item";

      const left = document.createElement("div");
      left.className = "queue-info";
      const nm = document.createElement("div");
      nm.className = "queue-name";
      nm.textContent = out.name;
      const meta = document.createElement("div");
      meta.className = "queue-meta";
      meta.textContent = out.size > 0 ? `${out.size_human}${out.note ? " · " + out.note : ""}` : out.note || out.path;
      left.append(nm, meta);

      const right = document.createElement("div");
      right.className = "result-actions";
      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "btn btn-primary btn-sm";
      openBtn.textContent = "Open";
      openBtn.addEventListener("click", () => api && api.open_path(out.path));

      const showBtn = document.createElement("button");
      showBtn.type = "button";
      showBtn.className = "btn btn-secondary btn-sm";
      showBtn.textContent = "Show in Folder";
      showBtn.addEventListener("click", () => api && api.reveal_in_folder(out.path));

      right.append(openBtn, showBtn);
      item.append(left, right);
      els.resultsList.appendChild(item);
    }
  }

  function renderGuide() {
    const entries = Object.entries(state.catalog.formats);
    const cats = ["All", ...new Set(entries.map(([, v]) => v.category))];

    els.guideFilterBar.innerHTML = "";
    for (const cat of cats) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "filter-pill" + (state.guideCategory === cat ? " active" : "");
      btn.textContent = cat;
      btn.addEventListener("click", () => {
        state.guideCategory = cat;
        renderGuide();
      });
      els.guideFilterBar.appendChild(btn);
    }

    const q = state.searchQuery.trim().toLowerCase();
    els.guideGrid.innerHTML = "";
    for (const [ext, info] of entries) {
      if (state.guideCategory !== "All" && info.category !== state.guideCategory) continue;
      if (q && !(ext + " " + info.name + " " + info.summary + " " + info.best_for).toLowerCase().includes(q)) continue;

      const card = document.createElement("div");
      card.className = "guide-card";
      card.innerHTML = `
        <div class="guide-card-head">
          <span class="guide-ext">.${ext}</span>
          <span class="pill">${info.category}</span>
        </div>
        <h4>${info.name}</h4>
        <p>${info.summary}</p>
        <p><strong>Best for:</strong> ${info.best_for}</p>
        <p><strong>Tradeoffs:</strong> ${info.tradeoffs}</p>
      `;
      els.guideGrid.appendChild(card);
    }
  }

  async function refreshHistory() {
    const api = getApi();
    if (!api) return;
    state.history = await api.get_history();
    if (state.activeNav === "history" && !state.activeTool) {
      renderHistory();
    }
  }

  function renderHistory() {
    const api = getApi();
    els.historyList.innerHTML = "";
    if (!state.history.length) {
      els.historyList.innerHTML = '<div class="card">No conversions yet. Pick any tool to get started!</div>';
      return;
    }
    for (const h of state.history) {
      const card = document.createElement("div");
      card.className = "history-item";
      const top = document.createElement("div");
      top.className = "history-top";
      const hTitle = document.createElement("span");
      hTitle.className = "history-title";
      hTitle.textContent = h.tool_name;
      const hTime = document.createElement("span");
      hTime.className = "history-time";
      hTime.textContent = h.timestamp;
      top.append(hTitle, hTime);
      card.appendChild(top);

      const outs = h.outputs || [];
      for (const o of outs.slice(0, 3)) {
        const row = document.createElement("div");
        row.className = "result-item";
        row.style.marginTop = "6px";
        const qInfo = document.createElement("div");
        qInfo.className = "queue-info";
        const qName = document.createElement("div");
        qName.className = "queue-name";
        qName.textContent = o.name;
        const qMeta = document.createElement("div");
        qMeta.className = "queue-meta";
        qMeta.textContent = o.size_human;
        qInfo.append(qName, qMeta);
        row.appendChild(qInfo);
        const btns = document.createElement("div");
        btns.className = "result-actions";
        const b1 = document.createElement("button");
        b1.type = "button";
        b1.className = "btn btn-secondary btn-sm";
        b1.textContent = "Show in Folder";
        b1.addEventListener("click", () => api && api.reveal_in_folder(o.path));
        btns.appendChild(b1);
        row.appendChild(btns);
        card.appendChild(row);
      }
      els.historyList.appendChild(card);
    }
  }

  // Event bindings
  els.searchInput.addEventListener("input", () => {
    state.searchQuery = els.searchInput.value;
    if (state.activeTool) {
      state.activeTool = null;
      switchMainView("catalog");
      renderSidebar();
    }
    if (state.activeNav === "guide") renderGuide();
    else renderCatalog();
  });

  els.themeToggle.addEventListener("click", () => {
    const html = document.documentElement;
    const next = html.getAttribute("data-theme") === "dark" ? "light" : "dark";
    html.setAttribute("data-theme", next);
    els.themeToggle.textContent = next === "dark" ? "☀ Light Mode" : "🌙 Dark Mode";
  });

  els.backBtn.addEventListener("click", () => {
    state.activeTool = null;
    switchMainView("catalog");
    renderSidebar();
    renderCatalog();
  });

  els.browseFilesBtn.addEventListener("click", async () => {
    const api = getApi();
    if (!api || !state.activeTool) return;
    const items = await api.browse_files(state.activeTool.id);
    addInspectedFiles(items);
  });

  els.browseFolderBtn.addEventListener("click", async () => {
    const api = getApi();
    if (!api) return;
    const items = await api.browse_folder();
    addInspectedFiles(items);
  });

  els.clearFilesBtn.addEventListener("click", () => {
    state.files = [];
    renderFileQueue();
  });

  els.chooseOutDirBtn.addEventListener("click", async () => {
    const api = getApi();
    if (!api) return;
    const dir = await api.choose_output_dir();
    if (dir) {
      state.outputDir = dir;
      els.outputDirLabel.textContent = dir;
      els.resetOutDirBtn.classList.remove("hidden");
    }
  });

  els.resetOutDirBtn.addEventListener("click", () => {
    state.outputDir = null;
    els.outputDirLabel.textContent = "Same folder as source file (auto-renamed safely)";
    els.resetOutDirBtn.classList.add("hidden");
  });

  els.runBtn.addEventListener("click", startConversion);

  els.cancelBtn.addEventListener("click", async () => {
    const api = getApi();
    if (api && state.activeJobId) await api.cancel_job(state.activeJobId);
  });

  els.copySummaryBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(els.resultsSummary.textContent || "");
      els.copySummaryBtn.textContent = "Copied!";
      setTimeout(() => (els.copySummaryBtn.textContent = "Copy"), 1500);
    } catch {
      /* ignore */
    }
  });

  els.clearHistoryBtn.addEventListener("click", async () => {
    const api = getApi();
    if (!api) return;
    state.history = await api.clear_history();
    renderHistory();
  });

  els.dropZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    els.dropZone.classList.add("drag-over");
  });
  els.dropZone.addEventListener("dragleave", () => els.dropZone.classList.remove("drag-over"));
  els.dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    els.dropZone.classList.remove("drag-over");
  });

  els.modalCloseBtn.addEventListener("click", closeFormatModal);
  els.formatModalBackdrop.addEventListener("click", closeFormatModal);

  async function init() {
    const api = getApi();
    if (!api) return;
    const boot = await api.get_bootstrap();
    state.catalog = { categories: boot.categories, tools: boot.tools, formats: boot.formats };
    state.history = boot.history || [];
    if (boot.app && boot.app.version) els.versionPill.textContent = `v${boot.app.version}`;
    renderSidebar();
    renderCatalog();
  }

  window.addEventListener("pywebviewready", init);
  if (getApi()) init();
})();
