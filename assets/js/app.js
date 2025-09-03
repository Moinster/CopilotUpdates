// app.js - simple static client that renders weekly Copilot updates as cards
// Data is loaded from /data/updates.json and filtered by the active week

const state = {
  // activeDate anchors the week being shown (any day in that week)
  activeDate: new Date(),
  updates: [],
  loading: false,
  lastUpdated: null,
  keywords: [],
  keywordsUpdatedAt: null,
  keywordsFileUri: null,
  days: 7,
  blog: null,
  uiCopilotOnly: true,
  serverIncludeAll: false,
  viewPastDays: false,
};

function toLocalISODate(d) {
  const tzOffset = d.getTimezoneOffset();
  const local = new Date(d.getTime() - tzOffset * 60 * 1000);
  return local.toISOString().slice(0, 10); // yyyy-mm-dd
}

function startOfWeek(d) {
  // Use Monday as start of week; adjust as needed
  const date = new Date(d);
  const day = (date.getDay() + 6) % 7; // convert Sun(0)..Sat(6) => Mon(0)..Sun(6)
  date.setHours(0,0,0,0);
  date.setDate(date.getDate() - day);
  return date;
}

function endOfWeek(d) {
  const start = startOfWeek(d);
  const end = new Date(start);
  end.setDate(start.getDate() + 6);
  end.setHours(23,59,59,999);
  return end;
}

function formatRange(start, end) {
  const optsA = { month: 'short', day: 'numeric' };
  const optsB = { month: 'short', day: 'numeric', year: 'numeric' };
  const sameYear = start.getFullYear() === end.getFullYear();
  const startFmt = start.toLocaleDateString(undefined, sameYear ? optsA : optsB);
  const endFmt = end.toLocaleDateString(undefined, optsB);
  return `${startFmt} – ${endFmt}`;
}

async function loadData() {
  const res = await fetch('data/updates.json', { cache: 'no-store' });
  if (!res.ok) throw new Error('Failed to load updates.json');
  const data = await res.json();
  state.updates = Array.isArray(data) ? data : data?.items || [];
  // try to load blog link (best-effort)
  try {
    const b = await fetch('data/blog.json', { cache: 'no-store' });
    if (b.ok) {
      const blog = await b.json();
      state.blog = blog;
      const a = document.getElementById('blog-link');
      if (a && blog?.url) {
        a.href = blog.url; a.textContent = blog.label || 'Copilot Blog'; a.style.display = '';
      }
    }
  } catch {}
}

async function loadStatus() {
  try {
    const res = await fetch('/api/status', { cache: 'no-store' });
    if (res.ok) {
      const st = await res.json();
      state.lastUpdated = st.updatedAt || null;
      const el = document.getElementById('last-updated');
      if (el) {
        el.textContent = state.lastUpdated ? `Updated: ${new Date(state.lastUpdated).toLocaleString()}` : '';
      }
    }
  } catch {}
}

async function loadKeywords() {
  try {
    const res = await fetch('/api/keywords', { cache: 'no-store' });
    if (!res.ok) throw new Error('Failed to load keywords');
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || 'Failed to load keywords');
    state.keywords = data.keywords || [];
    state.keywordsUpdatedAt = data.updatedAt || null;
    renderKeywordsEditor();
  } catch (e) {
    console.warn('Keywords load error:', e);
    state.keywords = [];
    state.keywordsUpdatedAt = null;
    renderKeywordsEditor();
  }
}

function renderKeywordsEditor() {
  const textarea = document.getElementById('keywords-editor');
  const status = document.getElementById('keywords-status');
  if (!textarea) return;
  textarea.value = (state.keywords || []).join('\n');
  if (status) {
    status.textContent = state.keywordsUpdatedAt ? `Last updated: ${new Date(state.keywordsUpdatedAt).toLocaleString()}` : '';
  }
}

function filterUpdatesForWeek(updates, anchorDate) {
  let start, end;
  if (state.viewPastDays) {
    end = new Date(); end.setHours(23,59,59,999);
    start = new Date(end); start.setDate(end.getDate() - (state.days - 1)); start.setHours(0,0,0,0);
  } else {
    start = startOfWeek(anchorDate);
    end = endOfWeek(anchorDate);
  }
  const startStr = toLocalISODate(start);
  const endStr = toLocalISODate(end);

  // Include items whose date is within [start, end]
  let inRange = updates.filter(u => {
    if (!u.date) return false;
    const d = new Date(u.date);
    return d >= start && d <= end;
  });

  // Optional client-side Copilot filter
  let excluded = [];
  if (state.uiCopilotOnly && Array.isArray(state.keywords) && state.keywords.length > 0) {
    const pattern = new RegExp(state.keywords.map(k => `\\b${k.replace(/[.*+?^${}()|[\\]\\\\]/g, "\\$&")}\\b`).join("|"), "i");
    const kept = [];
    for (const u of inRange) {
      // Treat Graph-provided services/tags that include 'copilot' as explicit Copilot signals
      const hasCopilotService = Array.isArray(u.services) && u.services.some(s => typeof s === 'string' && s.toLowerCase().includes('copilot'));
      const hasCopilotTag = Array.isArray(u.tags) && u.tags.some(t => typeof t === 'string' && t.toLowerCase().includes('copilot'));
      const hit = pattern.test(`${u.title || ''}\n${u.description || ''}`) || hasCopilotService || hasCopilotTag;
      if (hit) kept.push(u); else excluded.push(u);
    }
    inRange = kept;
  }

  const items = inRange.sort((a,b) => new Date(b.date) - new Date(a.date));
  const excludedSorted = excluded.sort((a,b) => new Date(b.date) - new Date(a.date));
  return { start, end, startStr, endStr, items, excluded: excludedSorted };
}

function render() {
  const { start, end, items, excluded } = filterUpdatesForWeek(state.updates, state.activeDate);

  // Title and range
  const title = document.getElementById('page-title');
  const rangeEl = document.getElementById('week-range');
  const label = state.viewPastDays ? `Past ${state.days} days` : `Week of ${formatRange(start, end)}`;
  title.textContent = `Copilot Updates: ${label}`;
  rangeEl.textContent = state.viewPastDays ? label : formatRange(start, end);

  // Controls state: disable Next when showing current week
  const now = new Date();
  const showingCurrentWeek = endOfWeek(state.activeDate).toDateString() === endOfWeek(now).toDateString();
  const prevBtn = document.getElementById('prev-week');
  const nextBtn = document.getElementById('next-week');
  if (prevBtn && nextBtn) {
    nextBtn.disabled = showingCurrentWeek;
    // Prev is always enabled; you can go back in time freely
    prevBtn.disabled = false;
  }

  // Cards
  const root = document.getElementById('cards');
  const tmpl = document.getElementById('card-template');
  root.innerHTML = '';

  if (items.length === 0) {
    const empty = document.createElement('p');
    empty.className = 'empty-state';
    empty.textContent = 'No updates found for this week.';
    root.appendChild(empty);
    return;
  }

  for (const u of items) {
    const node = tmpl.content.cloneNode(true);
    node.querySelector('.card-title').textContent = u.title || 'Untitled update';
    node.querySelector('.card-desc').textContent = u.description || '';
    const link = node.querySelector('.card-link');
    link.href = u.url || '#';
    link.ariaLabel = `Open details for ${u.title ?? 'update'}`;
    root.appendChild(node);
  }

  // Debug panel
  renderDebugPanel(excluded);
}

function renderDebugPanel(excluded) {
  const panel = document.getElementById('debug-panel');
  if (!panel) return;
  const toggle = document.getElementById('toggle-debug');
  const groupsRoot = document.getElementById('debug-groups');
  const note = document.getElementById('debug-note');
  if (!toggle || !groupsRoot || !note) return;
  const on = toggle.checked;
  panel.style.display = on ? '' : 'none';
  if (!on) return;
  groupsRoot.innerHTML = '';
  // Group by source and sample a few
  const groups = {};
  for (const it of excluded) {
    const src = it.source || 'unknown';
    (groups[src] ||= []).push(it);
  }
  note.textContent = `Showing up to 5 excluded items per source`;
  if (excluded.length === 0) {
    note.textContent = 'No excluded items in this range.';
  }
  const maxPer = 5;
  const srcOrder = Object.keys(groups).sort();
  for (const src of srcOrder) {
    const div = document.createElement('div');
    div.className = 'debug-group';
    const h3 = document.createElement('h3');
    h3.textContent = `${src} (${groups[src].length})`;
    div.appendChild(h3);
    for (const it of groups[src].slice(0, maxPer)) {
      const p = document.createElement('p');
      p.className = 'debug-item';
      const a = document.createElement('a');
      a.href = it.url || '#';
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.textContent = it.title || '(untitled)';
      p.appendChild(a);
      div.appendChild(p);
    }
    groupsRoot.appendChild(div);
  }

  // No MC peek wiring here; handled globally in hookControls
}

function hookControls() {
  document.getElementById('prev-week').addEventListener('click', () => {
    state.activeDate.setDate(state.activeDate.getDate() - 7);
    render();
  });
  document.getElementById('next-week').addEventListener('click', () => {
    state.activeDate.setDate(state.activeDate.getDate() + 7);
    render();
  });
  const refreshBtn = document.getElementById('refresh');
  if (refreshBtn) {
    refreshBtn.addEventListener('click', refresh);
  }
  const daysInput = document.getElementById('days-lookback');
  if (daysInput) {
    const saved = Number(localStorage.getItem('days-lookback')) || 7;
    state.days = Math.min(180, Math.max(1, saved));
    daysInput.value = String(state.days);
    daysInput.addEventListener('change', () => {
      const v = Number(daysInput.value) || 7;
      state.days = Math.min(180, Math.max(1, v));
      localStorage.setItem('days-lookback', String(state.days));
    });
  }
  const uiCopilotOnly = document.getElementById('ui-copilot-only');
  if (uiCopilotOnly) {
    const saved = localStorage.getItem('ui-copilot-only');
    state.uiCopilotOnly = saved == null ? true : saved === 'true';
    uiCopilotOnly.checked = state.uiCopilotOnly;
    uiCopilotOnly.addEventListener('change', () => {
      state.uiCopilotOnly = uiCopilotOnly.checked;
      localStorage.setItem('ui-copilot-only', String(state.uiCopilotOnly));
      render();
    });
  }
  const serverIncludeAll = document.getElementById('server-include-all');
  if (serverIncludeAll) {
    const saved = localStorage.getItem('server-include-all');
    state.serverIncludeAll = saved === 'true';
    serverIncludeAll.checked = state.serverIncludeAll;
    serverIncludeAll.addEventListener('change', () => {
      state.serverIncludeAll = serverIncludeAll.checked;
      localStorage.setItem('server-include-all', String(state.serverIncludeAll));
    });
  }
  const viewMode = document.getElementById('view-mode');
  if (viewMode) {
    const saved = localStorage.getItem('view-past-days');
    state.viewPastDays = saved === 'true';
    viewMode.checked = state.viewPastDays;
    viewMode.addEventListener('change', () => {
      state.viewPastDays = viewMode.checked;
      localStorage.setItem('view-past-days', String(state.viewPastDays));
      render();
    });
  }
  const toggleDebug = document.getElementById('toggle-debug');
  if (toggleDebug) {
    const saved = localStorage.getItem('debug-on');
    toggleDebug.checked = saved === 'true';
    toggleDebug.addEventListener('change', () => {
      localStorage.setItem('debug-on', String(toggleDebug.checked));
      render();
    });
  }
  const reloadKw = document.getElementById('reload-keywords');
  if (reloadKw) {
    reloadKw.addEventListener('click', async () => {
      reloadKw.disabled = true; reloadKw.textContent = 'Loading…';
      await loadKeywords();
      reloadKw.textContent = 'Reload'; reloadKw.disabled = false;
    });
  }
  const saveKw = document.getElementById('save-keywords');
  if (saveKw) {
    saveKw.addEventListener('click', async () => {
      const textarea = document.getElementById('keywords-editor');
      const status = document.getElementById('keywords-status');
      if (!textarea) return;
      const lines = textarea.value.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
      saveKw.disabled = true; saveKw.textContent = 'Saving…';
      try {
        const resp = await fetch('/api/keywords', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ keywords: lines })
        });
        const data = await resp.json();
        if (data.ok) {
          state.keywords = data.keywords;
          await loadKeywords();
          if (status) status.textContent = 'Saved!';
        } else {
          if (status) status.textContent = 'Save failed: ' + (data.error || 'Unknown error');
        }
      } catch (e) {
        if (status) status.textContent = 'Save failed: ' + (e.message || e);
      } finally {
        saveKw.textContent = 'Save'; saveKw.disabled = false;
        setTimeout(() => { if (status && status.textContent === 'Saved!') status.textContent = ''; }, 1200);
      }
    });
  }
  const refreshWithKw = document.getElementById('refresh-with-keywords');
  if (refreshWithKw) {
    refreshWithKw.addEventListener('click', refresh);
  }
  // More menu logic (dropdown)
  const menuBtn = document.getElementById('more-menu-button');
  const menu = document.getElementById('more-menu');
  if (menuBtn && menu) {
    const closeMenu = () => { menu.hidden = true; menuBtn.setAttribute('aria-expanded', 'false'); };
    const openMenu = () => { menu.hidden = false; menuBtn.setAttribute('aria-expanded', 'true'); };
    menuBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (menu.hidden) openMenu(); else closeMenu();
    });
    document.addEventListener('click', (e) => {
      if (!menu.hidden && !menu.contains(e.target) && e.target !== menuBtn) closeMenu();
    });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMenu(); });
  }
  // MC peek wiring (always available)
  const peekBtn = document.getElementById('mc-peek');
  if (peekBtn) {
    peekBtn.addEventListener('click', async () => {
      peekBtn.disabled = true; const orig = peekBtn.textContent; peekBtn.textContent = 'Peeking…';
      try {
        const days = state.days ?? 7;
        const res = await fetch(`/api/graph/peek?top=30&days=${encodeURIComponent(days)}`);
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || 'Peek failed');
        let panel = document.getElementById('mc-peek-results');
        if (!panel) {
          panel = document.createElement('section');
          panel.id = 'mc-peek-results';
          panel.className = 'panel';
          const cardsParent = document.querySelector('#cards');
          const main = document.querySelector('main.container');
          (main || document.body).insertBefore(panel, cardsParent);
        }
        panel.innerHTML = '';
        const header = document.createElement('div');
        header.className = 'panel-header';
        const h2 = document.createElement('h2');
        h2.textContent = `Message Center (peek): ${data.count} recent`;
        header.appendChild(h2);
        const close = document.createElement('button');
        close.textContent = 'Hide';
        close.onclick = () => { panel.remove(); };
        header.appendChild(close);
        panel.appendChild(header);
        const list = document.createElement('div');
        list.className = 'debug-groups';
        for (const it of data.items.slice(0, 20)) {
          const p = document.createElement('p');
          p.className = 'debug-item';
          const a = document.createElement('a');
          a.href = it.id ? `https://admin.microsoft.com/AdminPortal/home#/MessageCenter/:/messages/${it.id}` : '#';
          a.target = '_blank'; a.rel = 'noopener noreferrer';
          a.textContent = it.title || '(untitled)';
          p.appendChild(a);
          const meta = document.createElement('span');
          meta.textContent = ` — services: ${(it.services||[]).join(', ')}; tags: ${(it.tags||[]).join(', ')}`;
          p.appendChild(meta);
          list.appendChild(p);
        }
        panel.appendChild(list);
      } catch (e) {
        alert(e.message || String(e));
      } finally {
        peekBtn.textContent = orig; peekBtn.disabled = false;
      }
    });
  }
}

(async function init() {
  try {
    hookControls();
    await loadData();
    await loadStatus();
  await loadKeywords();
  render();
  } catch (err) {
    console.error(err);
    document.getElementById('cards').innerHTML = '<p>Failed to load updates. Check console.</p>';
  }
})();

async function refresh() {
  if (state.loading) return;
  state.loading = true;
  const btn = document.getElementById('refresh');
  const orig = btn?.textContent;
  if (btn) { btn.textContent = 'Updating…'; btn.disabled = true; }
  try {
    const params = new URLSearchParams({ days: String(state.days), graph: 'true' });
    if (state.serverIncludeAll) {
      params.set('includeNoncopilot', 'true');
    }
    const resp = await fetch(`/api/updates?${params.toString()}`, { method: 'POST' });
    if (!resp.ok) throw new Error('Update failed');
    await loadData();
    await loadStatus();
    render();
  } catch (e) {
    console.error(e);
    alert('Failed to refresh updates. See console for details.');
  } finally {
    if (btn) { btn.textContent = orig || 'Update'; btn.disabled = false; }
    state.loading = false;
  }
}
