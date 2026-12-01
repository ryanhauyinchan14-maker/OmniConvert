(() => {
  "use strict";

  const SHORT_CATEGORY_LABELS = {
    pdf: "PDF",
    image: "Images",
    video: "Video",
    audio: "Audio",
    document: "Docs",
    data: "Data",
    archive: "Archives",
    dev: "Utilities",
  };

  const state = {
    catalog: { categories: [], tools: [], formats: {} },
    history: [],
    pinned: [],
    theme: "dark",
    activeNav: "all", // "all" | "pinned" | category id | "guide" | "history"
    searchQuery: "",
    activeTool: null,
    files: [],
    outputDir: null,
    optionValues: {},
    activeJobId: null,
    pollTimer: null,
    guideCategory: "All",
    updateInfo: null,
    dismissedBuildId: null,
  };

  const els = {
    brandBtn: document.getElementById("brandBtn"),
    searchInput: document.getElementById("searchInput"),
    navUpdateBtn: document.getElementById("navUpdateBtn"),
    navGuideBtn: document.getElementById("navGuideBtn"),
    navHistoryBtn: document.getElementById("navHistoryBtn"),
    themeToggle: document.getElementById("themeToggle"),

    catalogView: document.getElementById("catalogView"),
    categoryTabs: document.getElementById("categoryTabs"),
    pinnedSection: document.getElementById("pinnedSection"),
    pinnedGrid: document.getElementById("pinnedGrid"),
    allToolsHeading: document.getElementById("allToolsHeading"),
    toolGrid: document.getElementById("toolGrid"),

    toolView: document.getElementById("toolView"),
    backBtn: document.getElementById("backBtn"),
    toolPinBtn: document.getElementById("toolPinBtn"),
    toolPinLabel: document.getElementById("toolPinLabel"),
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
    guideBackBtn: document.getElementById("guideBackBtn"),
    guideFilterBar: document.getElementById("guideFilterBar"),
    guideGrid: document.getElementById("guideGrid"),

    historyView: document.getElementById("historyView"),
    historyBackBtn: document.getElementById("historyBackBtn"),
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

    updateToast: document.getElementById("updateToast"),
    updateVersionBadge: document.getElementById("updateVersionBadge"),
    updateNotes: document.getElementById("updateNotes"),
    updateError: document.getElementById("updateError"),
    updateCloseBtn: document.getElementById("updateCloseBtn"),
    updateLaterBtn: document.getElementById("updateLaterBtn"),
    updateRestartBtn: document.getElementById("updateRestartBtn"),
  };

  function getApi() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function pinSvg(filled) {
    return filled
      ? '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>'
      : '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>';
  }

  function applyTheme(theme) {
    state.theme = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", state.theme);
    els.themeToggle.textContent = state.theme === "dark" ? "☀" : "🌙";
  }

  function isPinned(toolId) {
    return state.pinned.includes(toolId);
  }

  async function togglePin(toolId) {
    const api = getApi();
    if (!api) return;
    state.pinned = await api.toggle_pin(toolId);
    updateWorkspacePinButton();
    if (!state.activeTool && state.activeNav !== "guide" && state.activeNav !== "history") {
      renderCatalog();
    }
  }

  function updateWorkspacePinButton() {
    if (!state.activeTool) return;
    const pinned = isPinned(state.activeTool.id);
    els.toolPinBtn.classList.toggle("is-pinned", pinned);
    els.toolPinBtn.querySelector(".pin-icon-slot").innerHTML = pinSvg(pinned);
    els.toolPinLabel.textContent = pinned ? "Pinned" : "Pin";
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
    els.navGuideBtn.classList.toggle("active", viewName === "guide");
    els.navHistoryBtn.classList.toggle("active", viewName === "history");
  }

  function renderCategoryTabs() {
    els.categoryTabs.innerHTML = "";
    const tabs = [
      { id: "all", label: "All" },
      { id: "pinned", label: "Pinned" },
      ...state.catalog.categories.map((c) => ({
        id: c.id,
        label: SHORT_CATEGORY_LABELS[c.id] || c.name,
      })),
    ];

    for (const tab of tabs) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cat-tab" + (state.activeNav === tab.id ? " active" : "");
      btn.textContent = tab.label;
      btn.addEventListener("click", () => {
        state.activeTool = null;
        state.activeNav = tab.id;
        switchMainView("catalog");
        renderCategoryTabs();
        renderCatalog();
      });
      els.categoryTabs.appendChild(btn);
    }
  }

  function matchesSearch(tool, q) {
    if (!q) return true;
    const hay = [
      tool.name,
      tool.short_desc,
      tool.long_desc,
      tool.when_to_use,
      ...(tool.accepts || []),
      ...((tool.options || []).flatMap((o) => [o.label, o.help, ...(o.choices || []).map((c) => c.label + " " + c.value)])),
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(q);
  }

  function createToolCard(tool) {
    const pinned = isPinned(tool.id);
    const card = document.createElement("div");
    card.className = "tool-card";
    card.setAttribute("role", "button");
    card.tabIndex = 0;

    const top = document.createElement("div");
    top.className = "tool-card-top";

    const title = document.createElement("div");
    title.className = "tool-card-title";
    title.textContent = tool.name;

    const pinBtn = document.createElement("button");
    pinBtn.type = "button";
    pinBtn.className = "pin-btn" + (pinned ? " is-pinned" : "");
    pinBtn.title = pinned ? "Unpin tool" : "Pin tool";
    pinBtn.setAttribute("aria-label", pinned ? `Unpin ${tool.name}` : `Pin ${tool.name}`);
    pinBtn.innerHTML = pinSvg(pinned);
    pinBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      togglePin(tool.id);
    });

    top.append(title, pinBtn);

    const desc = document.createElement("div");
    desc.className = "tool-card-desc";
    desc.textContent = tool.short_desc;

    card.append(top, desc);
    card.addEventListener("click", () => openTool(tool.id));
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openTool(tool.id);
      }
    });
    return card;
  }

  function renderCatalog() {
    const q = state.searchQuery.trim().toLowerCase();
    const toolsById = {};
    for (const t of state.catalog.tools) toolsById[t.id] = t;

    els.pinnedGrid.innerHTML = "";
    els.toolGrid.innerHTML = "";

    // "Pinned" tab view
    if (state.activeNav === "pinned") {
      els.pinnedSection.classList.add("hidden");
      els.allToolsHeading.classList.add("hidden");
      const pinnedTools = state.pinned.map((id) => toolsById[id]).filter((t) => t && matchesSearch(t, q));
      if (!pinnedTools.length) {
        els.toolGrid.innerHTML = '<div class="card subtitle">No pinned tools yet — click the pin icon on any tool to keep your favorites here.</div>';
        return;
      }
      for (const tool of pinnedTools) els.toolGrid.appendChild(createToolCard(tool));
      return;
    }

    // "All" tab without active search: show Pinned section above remaining tools
    const showPinnedSplit = state.activeNav === "all" && !q && state.pinned.length > 0;
    if (showPinnedSplit) {
      const pinnedSet = new Set(state.pinned);
      const pinnedTools = state.pinned.map((id) => toolsById[id]).filter(Boolean);
      const restTools = state.catalog.tools.filter((t) => !pinnedSet.has(t.id));

      els.pinnedSection.classList.remove("hidden");
      for (const tool of pinnedTools) els.pinnedGrid.appendChild(createToolCard(tool));

      els.allToolsHeading.classList.remove("hidden");
      for (const tool of restTools) els.toolGrid.appendChild(createToolCard(tool));
      return;
    }

    els.pinnedSection.classList.add("hidden");
    els.allToolsHeading.classList.add("hidden");

    const filtered = state.catalog.tools.filter((t) => {
      if (state.activeNav !== "all" && t.category !== state.activeNav) return false;
      return matchesSearch(t, q);
    });

    if (!filtered.length) {
      els.toolGrid.innerHTML = '<div class="card subtitle">No matching tools. Try searching "pdf", "heic", "shrink", or "mp3".</div>';
      return;
    }

    for (const tool of filtered) els.toolGrid.appendChild(createToolCard(tool));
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

    els.toolTitle.textContent = tool.name;
    els.toolShortDesc.textContent = tool.short_desc;
    els.toolLongDesc.textContent = tool.long_desc;
    els.toolWhenToUse.textContent = tool.when_to_use;
    updateWorkspacePinButton();

    els.toolAcceptsRow.innerHTML = "";
    const accepts = tool.accepts || [];
    if (accepts.length) {
      const lbl = document.createElement("span");
      lbl.textContent = "Accepted inputs: ";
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
      ? "Drag one or more files from Windows Explorer — no size limit."
      : "Drag a file from Windows Explorer — no size limit.";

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
      els.optionsContainer.innerHTML = '<div class="option-help">No extra settings needed — add your files and click Convert Now.</div>';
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
      } catch {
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
        const pctLabel = saved > 0 ? ` (${saved}% smaller)` : "";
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
      btn.className = "cat-tab" + (state.guideCategory === cat ? " active" : "");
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

      const head = document.createElement("div");
      head.className = "guide-card-head";
      const extEl = document.createElement("span");
      extEl.className = "guide-ext";
      extEl.textContent = `.${ext}`;
      const catEl = document.createElement("span");
      catEl.className = "pill";
      catEl.textContent = info.category;
      head.append(extEl, catEl);

      const title = document.createElement("h4");
      title.textContent = info.name;

      const summary = document.createElement("p");
      summary.textContent = info.summary;

      const best = document.createElement("p");
      const bestLabel = document.createElement("strong");
      bestLabel.textContent = "Best for: ";
      best.append(bestLabel, document.createTextNode(info.best_for));

      const trade = document.createElement("p");
      const tradeLabel = document.createElement("strong");
      tradeLabel.textContent = "Tradeoffs: ";
      trade.append(tradeLabel, document.createTextNode(info.tradeoffs));

      card.append(head, title, summary, best, trade);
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
      els.historyList.innerHTML = '<div class="card subtitle">No conversions yet.</div>';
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

  function goHome() {
    state.activeTool = null;
    if (state.activeNav === "guide" || state.activeNav === "history") {
      state.activeNav = "all";
    }
    switchMainView("catalog");
    renderCategoryTabs();
    renderCatalog();
  }

  // Event bindings
  els.brandBtn.addEventListener("click", () => {
    state.activeTool = null;
    state.activeNav = "all";
    state.searchQuery = "";
    els.searchInput.value = "";
    switchMainView("catalog");
    renderCategoryTabs();
    renderCatalog();
  });

  els.navGuideBtn.addEventListener("click", () => {
    state.activeTool = null;
    state.activeNav = "guide";
    switchMainView("guide");
    renderGuide();
  });

  els.navHistoryBtn.addEventListener("click", () => {
    state.activeTool = null;
    state.activeNav = "history";
    switchMainView("history");
    refreshHistory();
  });

  els.searchInput.addEventListener("input", () => {
    state.searchQuery = els.searchInput.value;
    if (state.activeTool) {
      state.activeTool = null;
      switchMainView("catalog");
      renderCategoryTabs();
    }
    if (state.activeNav === "guide") renderGuide();
    else renderCatalog();
  });

  els.themeToggle.addEventListener("click", async () => {
    const next = state.theme === "dark" ? "light" : "dark";
    applyTheme(next);
    const api = getApi();
    if (api && api.set_theme) await api.set_theme(next);
  });

  els.backBtn.addEventListener("click", goHome);
  els.guideBackBtn.addEventListener("click", goHome);
  els.historyBackBtn.addEventListener("click", goHome);

  els.toolPinBtn.addEventListener("click", () => {
    if (state.activeTool) togglePin(state.activeTool.id);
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
    els.outputDirLabel.textContent = "Same folder as source file";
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

  function showUpdateToast(info) {
    if (!info || !info.available) return;
    els.updateVersionBadge.textContent = `v${info.version}`;
    els.updateNotes.textContent = info.notes || "A new version of OmniConvert is ready.";
    els.updateError.classList.add("hidden");
    els.updateRestartBtn.disabled = false;
    els.updateRestartBtn.textContent = "Restart to Update";
    els.updateToast.classList.remove("hidden");
  }

  function dismissUpdateToast() {
    if (state.updateInfo && state.updateInfo.build_id) {
      state.dismissedBuildId = state.updateInfo.build_id;
    }
    els.updateToast.classList.add("hidden");
  }

  async function pollForUpdates() {
    const api = getApi();
    if (!api || !api.check_update) return;
    try {
      const info = await api.check_update(false);
      if (info && info.available) {
        state.updateInfo = info;
        els.navUpdateBtn.classList.remove("hidden");
        if (info.build_id !== state.dismissedBuildId) {
          showUpdateToast(info);
        }
      } else {
        state.updateInfo = null;
        els.navUpdateBtn.classList.add("hidden");
        els.updateToast.classList.add("hidden");
      }
    } catch {
      /* ignore transient check failures */
    }
  }

  els.navUpdateBtn.addEventListener("click", () => {
    if (state.updateInfo) showUpdateToast(state.updateInfo);
  });
  els.updateCloseBtn.addEventListener("click", dismissUpdateToast);
  els.updateLaterBtn.addEventListener("click", dismissUpdateToast);
  els.updateRestartBtn.addEventListener("click", async () => {
    const api = getApi();
    if (!api || !api.apply_update) return;
    els.updateError.classList.add("hidden");
    els.updateRestartBtn.disabled = true;
    els.updateRestartBtn.textContent = "Restarting…";
    try {
      const res = await api.apply_update();
      if (!res || !res.ok) {
        els.updateRestartBtn.disabled = false;
        els.updateRestartBtn.textContent = "Restart to Update";
        els.updateError.textContent = (res && res.error) || "Could not apply update.";
        els.updateError.classList.remove("hidden");
      }
    } catch (err) {
      els.updateRestartBtn.disabled = false;
      els.updateRestartBtn.textContent = "Restart to Update";
      els.updateError.textContent = String(err);
      els.updateError.classList.remove("hidden");
    }
  });

  async function init() {
    const api = getApi();
    if (!api) return;
    const boot = await api.get_bootstrap();
    state.catalog = { categories: boot.categories, tools: boot.tools, formats: boot.formats };
    state.history = boot.history || [];
    state.pinned = boot.pinned || [];
    applyTheme(boot.theme || "dark");
    renderCategoryTabs();
    renderCatalog();

    setTimeout(pollForUpdates, 1500);
    setInterval(pollForUpdates, 15000);
  }

  window.addEventListener("pywebviewready", init);
  if (getApi()) init();
})();
