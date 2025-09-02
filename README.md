## Copilot Updates

A simple web app that shows Microsoft Copilot updates as flash cards, with week navigation, adjustable day lookback, and an in-page Keywords editor to control which items are included. A tiny Python server powers the “Update” button to fetch data from Microsoft 365 Roadmap, RSS sources, and optionally your tenant’s Message Center via Microsoft Graph.

Highlights:
- Flash card UI filtered by the currently selected week (Mon–Sun)
- Adjustable “Days” lookback used when fetching new updates (defaults to 7, can be 1–180)
- Built‑in Keywords panel: edit phrases in the browser; saved to `data/keywords.json`
- Update button runs a local API that refreshes `data/updates.json`
- Optional Microsoft Graph integration to pull tenant‑specific Message Center posts
- Last updated timestamp and robust de-duplication

---

## Project structure

- `index.html` — main page and card template
- `assets/css/styles.css` — theme and layout
- `assets/js/app.js` — week view, refresh logic, keywords editor, days lookback
- `data/updates.json` — generated data consumed by the UI
- `data/keywords.json` — editable keyword/phrase list used for filtering
- `server.py` — tiny Flask server: serves static files and Update/Status/Keywords APIs
- `scripts/fetch_updates.py` — fetches Roadmap/RSS and optional Graph Message Center
- `scripts/feeds.json` — list of feeds to pull
- `scripts/update.ps1` — convenience script (Windows/PowerShell) to set up and run fetcher
- `requirements.txt` — Python dependencies
- `.env.example` — example environment variables for Graph

---

## Data formats

`data/updates.json` is an array of items:
```json
[
  {
    "date": "2025-08-27",
    "title": "Short title",
    "description": "Concise description of the update",
    "url": "https://link-to-message-center-or-roadmap"
  }
]
```

`data/keywords.json` is a JSON array of strings:
```json
[
  "copilot",
  "microsoft 365 copilot",
  "copilot studio"
]
```

Notes:
- Dates are compared in your local timezone in the browser.
- The UI filters cards by the currently selected week; the Update API uses the chosen Days lookback when fetching.

---

## Run locally

Prerequisites: Python 3.10+.

Recommended (enables Update/Keywords APIs):
```powershell
# from the project root
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r .\requirements.txt
python .\server.py
# Open http://localhost:5500/
```

Static-only preview (no Update/Keywords APIs):
```powershell
python -m http.server 5500 --directory .
# Open http://localhost:5500/
```

---

## Using the app

- Week navigation: ◀ ▶ switches the week shown; cards always reflect that week.
- Days: choose how many days the Update API looks back when fetching new items (persists in your browser).
- Update: calls `/api/updates?days=…&graph=true` and then reloads `updates.json`.
- Keywords panel: edit phrases (one per line), click Save, then Update to refresh with the new filter.
- Last updated: shows the file timestamp from the server.

---

## Fetching data

Use the PowerShell wrapper (default Days is 30 in this script) or run the Python fetcher directly.

PowerShell (Windows):
```powershell
pwsh -File .\scripts\update.ps1 -Days 30 -Graph
```

Python (direct):
```powershell
python .\scripts\fetch_updates.py --days 7 --feeds .\scripts\feeds.json --out .\data\updates.json --graph
```

Configuration:
- Feeds: edit `scripts/feeds.json`.
- Keywords: edit in the UI (stored in `data/keywords.json`), or edit the file directly.
- Include non‑Copilot items: the fetcher supports `--include-noncopilot` (CLI only).

Optional Microsoft Graph Message Center:
1. Create an app registration with application permission `ServiceMessage.Read.All` and grant admin consent.
2. Create `.env` at project root using `.env.example` as a template:
   - `GRAPH_TENANT_ID=...`
   - `GRAPH_CLIENT_ID=...`
   - `GRAPH_CLIENT_SECRET=...`
3. Run with `--graph` (or `-Graph` in the PowerShell script).

---

## API (dev server)

- `POST /api/updates?days=7&graph=true` → runs the fetcher and writes `data/updates.json`.
- `GET  /api/status` → `{ ok, updatedAt, count }` based on `updates.json`.
- `GET  /api/keywords` → `{ ok, keywords: string[], updatedAt }`.
- `PUT  /api/keywords` → body `{ keywords: string[] }` to replace keywords.

---

## Deploy

Static hosting (recommended):
1. Run the fetcher locally or via CI to generate `data/updates.json`.
2. Deploy the static files (`index.html`, `assets/`, `data/updates.json`).

Live Update in production (optional):
- Host `server.py` where Python can run (e.g., Azure App Service/Container Apps). Expose the endpoints above.
- Or schedule a CI job (GitHub Actions) to run the fetcher daily and commit a refreshed `data/updates.json`.

Example GitHub Actions workflow (optional, daily refresh):
```yaml
name: Refresh updates
on:
  schedule:
    - cron: '0 6 * * *'  # 06:00 UTC daily
  workflow_dispatch: {}
jobs:
  refresh:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - run: python -m pip install -r requirements.txt
      - run: python scripts/fetch_updates.py --days 7 --feeds scripts/feeds.json --out data/updates.json
        env:
          GRAPH_TENANT_ID: ${{ secrets.GRAPH_TENANT_ID }}
          GRAPH_CLIENT_ID: ${{ secrets.GRAPH_CLIENT_ID }}
          GRAPH_CLIENT_SECRET: ${{ secrets.GRAPH_CLIENT_SECRET }}
      - name: Commit changes
        run: |
          git config user.name "github-actions"
          git config user.email "github-actions@users.noreply.github.com"
          git add data/updates.json
          git commit -m "chore: refresh updates.json" || echo "No changes"
          git push
```

---

## Upload to GitHub

1) Create a new repository on GitHub (without any files), and copy its HTTPS URL, e.g.: `https://github.com/<you>/<repo>.git`.

2) Initialize and push from your project folder:
```powershell
# from the project root
git init
git add .
git commit -m "feat: initial import of Copilot Updates app"
git branch -M main
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```

3) (Optional) Add a `.gitignore` to avoid committing local env/secrets:
```
.venv/
__pycache__/
*.pyc
.env
```

4) (Optional) Enable GitHub Pages for static hosting:
- Settings → Pages → Build and deployment → Source: Deploy from a branch → Branch: `main` (root).
- Visit the Pages URL once it finishes building.

Security note: never commit your `.env`. Use `.env.example` for documentation and store real secrets in GitHub Secrets if you use Actions.
