# summer-2027-job-monitor

Automated Python tracker for Summer 2027 Materials Science & Engineering (MSE) and CleanTech internships across rare earth, critical mineral, and battery recycling companies.

## What It Does
- Checks structured public ATS endpoints (Greenhouse JSON API) and falls back politely to HTML keyword/content-change checks for career pages without a public API.
- Filters postings using MSE/CleanTech keywords (`intern`, `summer`, `2027`, `materials`, `metallurgy`, `hydrometallurgy`, `electrochemistry`, `battery`, `rare earth`, `process`, `chemical`, `recycling`, `magnet`).
- Deduplicates leads and tracks page changes in `seen_jobs.json`.
- Runs automatically on a daily schedule via GitHub Actions (free tier) with optional SMTP email alerts and consecutive-failure notifications.

## Current Monitored Companies
- Redwood Materials (Greenhouse API): https://job-boards.greenhouse.io/redwoodmaterials
- MP Materials (Career page / ADP): https://mpmaterials.com/careers/
- Ascend Elements (Career page): https://ascendelements.com/careers/
- Cyclic Materials (Career page): https://cyclicmaterials.earth/work-with-us
- Enevate (Career page): https://www.enevate.com/careers/
- Momentum Technologies (Career page): https://momentum.technology/
- Maglut Heavy Industries (Talent page): https://www.maglut.com/talent

(Includes commented placeholders for Vulcan Elements, Lithium Americas, and Bloom Energy.)

## Run & Configure
1. Go to the **Actions** tab -> **Internship Monitor** -> **Run workflow** for a manual test run.
2. Without email secrets, alerts print directly in the workflow logs.
3. Optional: add `SMTP_USER`, `SMTP_APP_PASSWORD`, and `ALERT_TO_EMAIL` under **Settings -> Secrets and variables -> Actions** to enable email alerts.

## Repo Files
- `monitor.py` — main polling, filtering, deduplication, and alerting script
- `requirements.txt` — minimal Python dependencies (`requests`, `beautifulsoup4`)
- `.github/workflows/monitor.yml` — daily scheduled GitHub Actions workflow
- `seen_jobs.json` — auto-committed state file (created on first run)
