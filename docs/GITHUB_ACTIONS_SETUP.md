# $0 Cloud Hosting Setup — GitHub Actions + GitHub Pages

This project is configured to run automatically on GitHub Actions every day at **6:30 PM EST** (`23:30 UTC`) and **on demand**, publish [dashboard/index.html](../dashboard/index.html) to **GitHub Pages**, and preserve your cumulative metric data with **zero personal info** and **zero git history bloat**.

## How Data Preservation Works (No Repo Bloat)
- **Tracked in Git (tiny plain-text):** `data/source/browser_readings_seed.csv` (~50 KB) preserves all browser-only metrics (`wsj-diary`, `stockcharts`, `mcoscillator`) cumulatively. Committed only when new readings arrive, using `github-actions[bot]`.
- **Ignored from Git history:** `data/market_monitor.db`, `logs/`, `data/backups/`, `*.pkl`, and generated `dashboard/index.html` / `dashboard/static_data.json` are excluded by `.gitignore`.
- **Single rolling Release snapshot:** Each run overwrites `data/market_monitor.db` in one GitHub Release tag (`latest-data`) so you always have one clean, up-to-date DB snapshot without binary commit bloat.

## One-Time Setup (5 Minutes)

1. **Create a GitHub repository**
   - **Privacy note:** On a Free GitHub account, **GitHub Pages** requires a **Public** repository. If you want your repo and dashboard completely private (recommended if you want to keep your `Thinking` notes and `TQQQ` log private), keep the GitHub repo **Private** and connect **Cloudflare Pages** ($0 free tier) to deploy the `dashboard` output — or skip GitHub Pages and download `dashboard/index.html` from the workflow artifacts/Release.
   - Only non-sensitive project files are tracked: `logs/`, `data/backups/`, `config/config.yaml`, and `data/market_monitor.db` are excluded by `.gitignore`.

2. **Initialize & push your code**
   ```powershell
   git init
   git branch -M main
   git add .
   git commit -m "Initial Holy Grail Market Monitor"
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```

3. **Enable GitHub Pages (GitHub Actions source)**
   - In GitHub: **Settings → Pages → Build and deployment → Source → GitHub Actions**.

4. **Run On Demand anytime**
   - In GitHub: **Actions → Daily Market Monitor Sync & Publish → Run workflow**.
   - Once complete, your live URL appears under **Actions** (`deploy-pages`) and **Settings → Pages**.

## Updating Dashboard Code Later
Whenever you edit `scripts/build_html.py`, `app.py`, or `src/`:
```powershell
git pull --rebase
git add .
git commit -m "Update dashboard"
git push
```
Then click **Run workflow** (you can tick `skip_scrape` for a fast 1-minute UI/price rebuild) or wait for the 6:30 PM run.
