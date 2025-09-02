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
  const start = startOfWeek(anchorDate);
  const end = endOfWeek(anchorDate);
  const startStr = toLocalISODate(start);
  const endStr = toLocalISODate(end);

  // Include items whose date is within [start, end]
  const inRange = updates.filter(u => {
    if (!u.date) return false;
    const d = new Date(u.date);
    return d >= start && d <= end;
  });

  return { start, end, startStr, endStr, items: inRange.sort((a,b) => new Date(b.date) - new Date(a.date)) };
}

function render() {
  const { start, end, items } = filterUpdatesForWeek(state.updates, state.activeDate);

  // Title and range
  const title = document.getElementById('page-title');
  const rangeEl = document.getElementById('week-range');
  title.textContent = `Copilot Updates: Week of ${formatRange(start, end)}`;
  rangeEl.textContent = formatRange(start, end);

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
