const state = {
  source: "quotes",
  view: "cards",
  search: "",
  activeChip: "",
  payload: null,
};

const els = {
  statusPill: document.getElementById("status-pill"),
  summaryGrid: document.getElementById("summary-grid"),
  chipsBar: document.getElementById("chips-bar"),
  contentArea: document.getElementById("content-area"),
  searchInput: document.getElementById("search-input"),
  robotsNote: document.getElementById("robots-note"),
  liveScrapeBtn: document.getElementById("live-scrape-btn"),
  exportJsonBtn: document.getElementById("export-json-btn"),
  exportTxtBtn: document.getElementById("export-txt-btn"),
  sourceBtns: Array.from(document.querySelectorAll(".seg-btn")),
  viewBtns: Array.from(document.querySelectorAll(".view-btn")),
};

function escapeHtml(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function setStatus(label, kind = "ok") {
  els.statusPill.textContent = label;
  els.statusPill.className = "status-pill" + (kind !== "ok" ? ` ${kind}` : "");
}

async function fetchDataset(source, mode = "cached") {
  const isLive = mode === "live";
  setStatus(isLive ? "Scraping live..." : "Loading snapshot...", "loading");
  els.liveScrapeBtn.disabled = true;

  try {
    const pagesParam = source === "quotes" && isLive ? "&pages=2" : "";
    const response = await fetch(`/api/scrape?source=${encodeURIComponent(source)}&mode=${mode}${pagesParam}`);
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || `HTTP ${response.status}`);
    }

    state.payload = data;
    state.activeChip = "";
    els.robotsNote.textContent = data.robots_note || "robots.txt verified.";
    setStatus(isLive ? `Live (${data.items.length} items)` : `Snapshot (${data.items.length} items)`);
    renderAll();
  } catch (err) {
    setStatus("Scrape failed", "error");
    els.contentArea.innerHTML = `<div class="empty-box">Could not load data: ${escapeHtml(err.message)}</div>`;
  } finally {
    els.liveScrapeBtn.disabled = false;
  }
}

function getFilteredItems() {
  if (!state.payload || !Array.isArray(state.payload.items)) return [];
  const q = state.search.trim().toLowerCase();
  const chip = state.activeChip.toLowerCase();

  return state.payload.items.filter((item) => {
    if (state.source === "quotes") {
      const matchesChip = !chip || (item.tags || []).some((t) => t.toLowerCase() === chip);
      if (!matchesChip) return false;
      if (!q) return true;
      const haystack = `${item.text} ${item.author} ${(item.tags || []).join(" ")}`.toLowerCase();
      return haystack.includes(q);
    }

    const matchesChip = !chip || (item.domain || "").toLowerCase() === chip;
    if (!matchesChip) return false;
    if (!q) return true;
    const haystack = `${item.title} ${item.domain} ${item.author}`.toLowerCase();
    return haystack.includes(q);
  });
}

function renderSummary() {
  if (!state.payload || !state.payload.summary) {
    els.summaryGrid.innerHTML = "";
    return;
  }

  const s = state.payload.summary;
  if (state.source === "quotes") {
    els.summaryGrid.innerHTML = `
      <div class="stat-card">
        <div class="stat-label">Total Quotes</div>
        <div class="stat-value">${s.total_quotes}</div>
        <div class="stat-sub">Across ${s.pages_fetched} page(s)</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Most Quoted Author</div>
        <div class="stat-value">${escapeHtml(s.most_quoted_author.name)}</div>
        <div class="stat-sub">${s.most_quoted_author.count} quotes collected</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Most Common Tag</div>
        <div class="stat-value">#${escapeHtml(s.most_common_tag.name)}</div>
        <div class="stat-sub">${s.most_common_tag.count} occurrences</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Unique Authors / Tags</div>
        <div class="stat-value">${s.unique_authors} / ${s.unique_tags}</div>
        <div class="stat-sub">Source: quotes.toscrape.com</div>
      </div>
    `;
    return;
  }

  const topStoryPts = s.top_story ? `${s.top_story.points} pts` : "n/a";
  const topStoryTitle = s.top_story ? s.top_story.title : "N/A";
  els.summaryGrid.innerHTML = `
    <div class="stat-card">
      <div class="stat-label">Tech Headlines</div>
      <div class="stat-value">${s.total_headlines}</div>
      <div class="stat-sub">From ${s.pages_fetched} page (Crawl-delay honored)</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Top Domain</div>
      <div class="stat-value">${escapeHtml(s.most_common_domain.name)}</div>
      <div class="stat-sub">${s.most_common_domain.count} stories</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Highest Scored Story</div>
      <div class="stat-value">${escapeHtml(topStoryPts)}</div>
      <div class="stat-sub">${escapeHtml(topStoryTitle)}</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Unique Domains</div>
      <div class="stat-value">${s.unique_domains}</div>
      <div class="stat-sub">Source: news.ycombinator.com</div>
    </div>
  `;
}

function renderChips() {
  if (!state.payload || !state.payload.summary) {
    els.chipsBar.innerHTML = "";
    return;
  }

  const s = state.payload.summary;
  const list = state.source === "quotes" ? (s.top_tags || []) : (s.top_domains || []);
  if (!list.length) {
    els.chipsBar.innerHTML = "";
    return;
  }

  const prefix = state.source === "quotes" ? "Top tags:" : "Top domains:";
  const buttons = list
    .map((entry) => {
      const isActive = state.activeChip.toLowerCase() === entry.name.toLowerCase();
      return `<button type="button" class="chip ${isActive ? "active" : ""}" data-chip="${escapeHtml(entry.name)}">${escapeHtml(entry.name)} (${entry.count})</button>`;
    })
    .join("");

  const clearBtn = state.activeChip
    ? `<button type="button" class="chip" data-chip="">Clear filter</button>`
    : "";

  els.chipsBar.innerHTML = `<span class="stat-sub">${prefix}</span>${buttons}${clearBtn}`;
  els.chipsBar.querySelectorAll(".chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = btn.dataset.chip || "";
      state.activeChip = state.activeChip === next ? "" : next;
      renderChips();
      renderContent();
    });
  });
}

function buildCleanText(items) {
  if (state.source === "quotes") {
    return items
      .map((q, i) => {
        const tags = (q.tags || []).join(", ") || "none";
        return `${i + 1}. ${q.text}\n   — ${q.author} | Tags: [${tags}]`;
      })
      .join("\n\n");
  }

  return items
    .map((h, i) => {
      const pts = h.points != null ? `${h.points} pts` : "n/a";
      const comments = h.comments_count != null ? `${h.comments_count} comments` : "0 comments";
      return `${i + 1}. ${h.title} (${h.domain})\n   ${pts} | by ${h.author} | ${h.age} | ${comments}\n   URL: ${h.url}`;
    })
    .join("\n\n");
}

function renderContent() {
  const items = getFilteredItems();
  if (!items.length) {
    els.contentArea.innerHTML = `<div class="empty-box">No items match your current filter.</div>`;
    return;
  }

  if (state.view === "json") {
    const formatted = JSON.stringify(items, null, 2);
    els.contentArea.innerHTML = `<pre class="code-panel">${escapeHtml(formatted)}</pre>`;
    return;
  }

  if (state.view === "text") {
    const cleanText = buildCleanText(items);
    els.contentArea.innerHTML = `<pre class="code-panel">${escapeHtml(cleanText)}</pre>`;
    return;
  }

  if (state.source === "quotes") {
    els.contentArea.innerHTML = `<div class="cards-grid">${items
      .map((q) => {
        const tagsHtml = (q.tags || [])
          .map((t) => `<span class="tag-pill">${escapeHtml(t)}</span>`)
          .join("");
        return `
          <article class="card">
            <p class="quote-text">${escapeHtml(q.text)}</p>
            <div>
              <div class="card-meta">
                <span class="author-name">— ${escapeHtml(q.author)}</span>
                <span>Page ${escapeHtml(q.page ?? 1)}</span>
              </div>
              <div class="tags-list" style="margin-top: 8px;">${tagsHtml}</div>
            </div>
          </article>
        `;
      })
      .join("")}</div>`;
    return;
  }

  els.contentArea.innerHTML = `<div class="cards-grid">${items
    .map((h) => {
      const pts = h.points != null ? `${h.points} pts` : "n/a";
      const comments = h.comments_count != null ? `${h.comments_count} comments` : "discuss";
      return `
        <article class="card">
          <div>
            <div class="headline-rank">#${escapeHtml(h.rank ?? "-")} · ${escapeHtml(h.domain)}</div>
            <h2 class="headline-title">
              <a href="${escapeHtml(h.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(h.title)}</a>
            </h2>
          </div>
          <div class="card-meta">
            <span>${escapeHtml(pts)} · by ${escapeHtml(h.author)} · ${escapeHtml(h.age)}</span>
            <a href="${escapeHtml(h.comments_url || h.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(comments)}</a>
          </div>
        </article>
      `;
    })
    .join("")}</div>`;
}

function renderAll() {
  renderSummary();
  renderChips();
  renderContent();
}

function triggerDownload(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

els.sourceBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    const nextSource = btn.dataset.source;
    if (nextSource === state.source) return;
    state.source = nextSource;
    els.sourceBtns.forEach((b) => {
      const active = b.dataset.source === nextSource;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", String(active));
    });
    fetchDataset(nextSource, "cached");
  });
});

els.viewBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    state.view = btn.dataset.view;
    els.viewBtns.forEach((b) => b.classList.toggle("active", b.dataset.view === state.view));
    renderContent();
  });
});

els.searchInput.addEventListener("input", (event) => {
  state.search = event.target.value;
  renderContent();
});

els.liveScrapeBtn.addEventListener("click", () => {
  fetchDataset(state.source, "live");
});

els.exportJsonBtn.addEventListener("click", () => {
  const items = getFilteredItems();
  const filename = `${state.source}.json`;
  triggerDownload(filename, JSON.stringify(items, null, 2), "application/json;charset=utf-8");
});

els.exportTxtBtn.addEventListener("click", () => {
  const items = getFilteredItems();
  const filename = `${state.source}.txt`;
  triggerDownload(filename, buildCleanText(items), "text/plain;charset=utf-8");
});

fetchDataset("quotes", "cached");
