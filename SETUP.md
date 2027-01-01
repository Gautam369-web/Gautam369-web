# Setup & Deployment Guide — `Gautam369-web`

This folder combines **all 5 profile tools** from your zip archives into one unified **Onyx & Antique Gold** (with full **Ivory & Bronze** light-mode support) GitHub profile repository.

## 1. Analysis of the 5 Zip Tools & Bugs Fixed

| Zip Archive | Tool | Issues Found in Original Zip | Fix Applied Here |
| :--- | :--- | :--- | :--- |
| `dark-elegant-profile.zip` | Animated Hero SVG + Stats card | Placeholder `JD / Jane Doe / Istanbul`; `github-readme-stats.vercel.app` currently returns **503** | Rebuilt custom `GKK` hero (`assets/dark-elegant-hero.svg` + `light-elegant-hero.svg`), added gold divider SVG, and replaced the broken 503 stats card with a **self-hosted zero-PAT Python generator** (`.github/scripts/generate_stats.py`) + live `streak-stats.demolab.com`. |
| `snake-eat-graph-profile.zip` | `Platane/snk/svg-only@v3` | Passed `dist/snake.gif` to `svg-only` (invalid!) and collided with Pac-Man on the `output` branch | Removed invalid `.gif`, customized **Gold Snake** colors for light & dark, and merged with Pac-Man in `.github/workflows/arcade-graphs.yml` so both push together to `output`. |
| `pacman-graph-profile.zip` | `abozanona/pacman-contribution-graph@main` | Used non-existent inputs (`theme:`, `output:`) and wiped Snake on the `output` branch | Fixed to the action's real inputs (`github_user_name`, `github_token`, `games: "pacman"`, `player_style: "opportunistic"`, `hide_month_labels: "false"`). Generates both light and dark SVGs in the same `output` push. |
| `3d-contribution-tower-profile.zip` | `yoshi389111/github-profile-3d-contrib@latest` | Used invalid `with: settings-file-path:` (action reads `env: SETTING_JSON`), omitted `permissions: contents: write`, and omitted `git commit && git push` | Fixed to `env: SETTING_JSON`, added permissions and safe commit/push step, and added dual-theme `.github/profile-3d-settings.json` (`profile-dark-gold.svg` + `profile-light-gold.svg`). |
| `activity-pulse-profile.zip` | `lowlighter/metrics@latest` | Hardcoded `Europe/Istanbul` and `janedoe`; fails with red X if `METRICS_TOKEN` secret is missing | Switched to `Asia/Kolkata` and `${{ github.repository_owner }}`, added a graceful secret guard so CI stays green before `METRICS_TOKEN` is added, and included a clean starter `metrics.activity.svg` so there is never a broken image on Day 1. |

### Additional Fixes from Your Existing `Gautam369-web/README.md`
- Fixed broken badge markdown (`[https://img.shields.io/...]` rendered as raw URLs instead of `![...](...)`).
- Updated project list with your real verified projects (`Fix It Fast`, `ChatSphere-releases`, `The Village of Justice`, `Multi-Threaded App Simulator`, `SolveHub`, `Vehicle Rental Management System`, `LeetCode Java Journey`) and verified live links only (removed 404 Vercel links for Cybercrime Portal and SolveHub).
- Added your **Oracle Cloud Infrastructure Certified AI Foundations Associate** certification (`Dec 2026 – Dec 2028`).
- Kept private/local/unrelated/sensitive folders out of the public profile for recruiter safety.

---

## 2. Push This Profile to GitHub

From PowerShell (or clone your existing `Gautam369-web` repo and copy these files over it):

```powershell
git clone https://github.com/Gautam369-web/Gautam369-web.git E:\workingSpace\Gautam369-web-live
Copy-Item -Path "E:\workingSpace\Git-Profile\Gautam369-web\*" -Destination "E:\workingSpace\Gautam369-web-live" -Recurse -Force
cd E:\workingSpace\Gautam369-web-live
git add .
git commit -m "feat: unified onyx-gold profile with all 5 automated visuals"
git push origin main
```

---

## 3. Enable GitHub Actions Write Permissions (Required Once)

1. Open **GitHub → `Gautam369-web/Gautam369-web` → Settings → Actions → General**.
2. Under **Workflow permissions**, select **Read and write permissions** → **Save**.
3. Open the **Actions** tab and click **Run workflow** once on:
   - `Generate Arcade Contribution Graphs (Snake & Pac-Man)` *(creates the `output` branch with Snake + Pac-Man SVGs)*
   - `Generate 3D Contribution Towers` *(creates `profile-3d-contrib/profile-dark-gold.svg` & `profile-light-gold.svg`)*
   - `Update Self-Hosted GitHub Stats` *(refreshes `assets/github-stats.svg` & `github-stats-light.svg`)*

> Tip: For private repo contributions to appear in your Snake, Pac-Man, 3D Towers, and Stats graphs, enable **"Include private contributions on my profile"** in GitHub → Settings → Public profile.

---

## 4. Optional: Upgrade `metrics.activity.svg` to `lowlighter/metrics`

`metrics.activity.svg` and `metrics.activity-light.svg` are now **automatically refreshed twice daily** by `Update Daily Progress Pulse` (`.github/workflows/daily-progress.yml` + `.github/scripts/generate_daily_progress.py`) using the built-in `GITHUB_TOKEN` (zero extra secrets required).

If you ever want to switch `metrics.activity.svg` to `lowlighter/metrics` (with repo traffic + lines changed):

1. Create a classic Personal Access Token at **GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic)** with `repo` (or `public_repo`) and `read:user` scopes.
2. Open **`Gautam369-web/Gautam369-web` → Settings → Secrets and variables → Actions → New repository secret**.
3. Name: `METRICS_TOKEN`, Value: your PAT.
4. Go to **Actions → Activity Pulse Metrics → Run workflow** (`daily-progress.yml` automatically detects `METRICS_TOKEN` and stops overwriting `metrics.activity*.svg`).

---

## 5. Daily Progress Pulse (Zero-PAT Automation)

`.github/workflows/daily-progress.yml` runs twice daily (`04:30 UTC` / `10:00 IST` and `16:30 UTC` / `22:00 IST`) via `.github/scripts/generate_daily_progress.py` (Python 3.12 stdlib only) and refreshes:
- `assets/daily-progress.svg` & `assets/daily-progress-light.svg` — Today/7d/Streak/30d KPIs, 30-day gold velocity bar chart, 12-month contribution mix (public/private commits, PRs, repos), and year/consistency/cadence progress bars.
- `metrics.activity.svg` & `metrics.activity-light.svg` — Live public shipping log (releases, pushes, merged PRs; strictly excludes private repo names).
- `README.md` rolling 7-day ledger inside `<!-- DAILY-PROGRESS:START -->` … `<!-- DAILY-PROGRESS:END -->`.

