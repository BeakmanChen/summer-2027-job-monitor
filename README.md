# Summer 2027 Internship Monitor

Automated GitHub Actions tracker for Summer 2027 Materials Science & Engineering (MSE) and CleanTech internships across rare earth, critical mineral, and battery recycling employers.

**Last checked:** `2026-12-29 05:09 UTC` · **Companies monitored:** `7` · **Matched postings:** `1` · **Endpoint errors:** `1`

## Target Company Status

| Company | Source | Status | Last Checked (UTC) | Matches |
| --- | --- | --- | --- | ---: |
| Redwood Materials | Greenhouse API | 🟢 OK | 2026-12-29 05:09 UTC | 1 |
| MP Materials | Career Page / ADP | 🟢 OK | 2026-12-29 05:09 UTC | 0 |
| Ascend Elements | Career Page | 🔴 Error (HTTP 503, #2) | 2026-12-29 05:09 UTC | 0 |
| Cyclic Materials | Career Page | 🟢 OK | 2026-12-29 05:09 UTC | 0 |
| Enevate | Career Page | 🟢 OK | 2026-12-29 05:09 UTC | 0 |
| Momentum Technologies | Career Page | 🟢 OK | 2026-12-29 05:09 UTC | 0 |
| Maglut Heavy Industries | Talent Page | 🟢 OK | 2026-12-29 05:09 UTC | 0 |

## Matched Internship Openings

| Company | Role | Location | Matched Keywords | First Seen |
| --- | --- | --- | --- | --- |
| Redwood Materials | [Power Systems Intern](https://boards.greenhouse.io/redwoodmaterials/jobs/6285969004?gh_jid=6285969004) | San Francisco, California, United States | intern | 2026-12-29 |

## How It Works

- Uses structured public ATS JSON APIs (Greenhouse) where available and polite HTML keyword/page-hash checks elsewhere.
- Filters postings using MSE/CleanTech keywords (`intern`, `summer`, `2027`, `materials`, `metallurgy`, `hydrometallurgy`, `electrochemistry`, `battery`, `rare earth`, `process`, `chemical`, `recycling`, `magnet`).
- Persists state in `seen_jobs.json`, refreshes this `README.md` dashboard on every run, and opens a GitHub Issue automatically whenever new postings appear (using GitHub's built-in `GITHUB_TOKEN`, no external credentials required).
- Tolerates transient HTTP errors (such as `503 Service Unavailable`) per company without crashing the workflow, and tracks consecutive failure counts so broken endpoints are easy to spot.

## Setup Notes

- Repository: https://github.com/BeakmanChen/summer-2027-job-monitor
- Run manually anytime: **Actions → Internship Monitor → Run workflow**.
- To add more companies, uncomment or add entries inside `COMPANIES` in `monitor.py`.
- Dependencies (`requirements.txt`): `requests`, `beautifulsoup4`.
