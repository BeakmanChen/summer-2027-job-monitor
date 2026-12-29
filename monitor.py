#!/usr/bin/env python3
"""Summer 2027 MSE / CleanTech Internship Monitor (GitHub Actions Edition).

Upgrades included:
- Live auto-updating README.md dashboard (company status + matched openings)
- Automatic GitHub Issue creation for newly discovered postings via built-in GITHUB_TOKEN
- Backward-compatible seen_jobs.json persistence (no duplicate spam on upgrade)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

USER_AGENT = "InternshipMonitor/1.0 (personal academic job alert script; polite rate limit)"
REQUEST_TIMEOUT_SEC = 15
BASE_DELAY_SEC = 2.0
ERROR_ALERT_THRESHOLD = 3
DEFAULT_STATE_FILE = "seen_jobs.json"
DEFAULT_README_FILE = "README.md"
REPO_URL_FALLBACK = "https://github.com/BeakmanChen/summer-2027-job-monitor"

KEYWORDS = [
    "intern",
    "summer",
    "2027",
    "materials",
    "metallurgy",
    "hydrometallurgy",
    "electrochemistry",
    "battery",
    "rare earth",
    "process",
    "chemical",
    "recycling",
    "magnet",
]

INTERN_HINTS = ["intern", "internship", "co-op", "coop", "student", "summer 2027"]

COMPANIES: list[dict[str, Any]] = [
    {
        "name": "Redwood Materials",
        "focus": "Battery materials & recycling",
        "type": "greenhouse_api",
        "source_label": "Greenhouse API",
        "url": "https://boards-api.greenhouse.io/v1/boards/redwoodmaterials/jobs",
        "fallback_page": "https://job-boards.greenhouse.io/redwoodmaterials",
    },
        {
        "name": "Rio Tinto",
        "focus": "Global mining & critical metals (US: copper, lithium, borates)",
        "type": "html_fallback",
        "source_label": "Career Page / Global",
        "url": "https://www.riotinto.com/en/careers",
        "manual_url": "https://jobs.riotinto.com/",
    },
    {
        "name": "South32",
        "focus": "Hermosa Project AZ — critical minerals & metallurgy/operations interns",
        "type": "html_fallback",
        "source_label": "Hermosa Careers (AZ)",
        "url": "https://www.south32hermosa.com/en_us/careers",
    },
    {
        "name": "Freeport-McMoRan",
        "focus": "Copper, molybdenum & metallurgy / process engineering (US)",
        "type": "html_fallback",
        "source_label": "Career Page (jobs.fcx.com)",
        "url": "https://jobs.fcx.com/",
    },
    {
        "name": "Rivian",
        "focus": "EV / battery & materials engineering (Summer 2027 / intern)",
        "type": "html_fallback",
        "source_label": "Career Page / iCIMS",
        "url": "https://careers.rivian.com/",
    },
    {
        "name": "Lucid Motors",
        "focus": "EV / battery & materials (12-week Summer 2027 Internship Program)",
        "type": "html_fallback",
        "source_label": "Early Talent Page",
        "url": "https://lucidmotors.com/careers/early-talent",
    },
    
    {
        "name": "MP Materials",
        "focus": "Critical minerals / rare earths & magnets",
        "type": "html_fallback",
        "source_label": "Career Page / ADP",
        "url": "https://mpmaterials.com/careers/",
        "manual_url": (
            "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html"
            "?cid=2025028d-7acd-4c20-b3da-c49a0d760dac&ccId=19000101_000001&lang=en_US&locale=en_US"
        ),
    },
    {
        "name": "Cyclic Materials",
        "focus": "Rare earth magnet recycling",
        "type": "html_fallback",
        "source_label": "Career Page",
        "url": "https://cyclicmaterials.earth/work-with-us",
    },
    {
        "name": "Enevate",
        "focus": "Battery technology (Irvine, CA)",
        "type": "html_fallback",
        "source_label": "Career Page",
        "url": "https://www.enevate.com/careers/",
    },
    {
        "name": "Momentum Technologies",
        "focus": "Critical minerals / MSX recycling",
        "type": "html_fallback",
        "source_label": "Career Page",
        "url": "https://momentum.technology/",
    },
    {
        "name": "Maglut Heavy Industries",
        "focus": "Critical minerals / magnets (Long Beach, CA)",
        "type": "html_fallback",
        "source_label": "Talent Page",
        "url": "https://www.maglut.com/talent",
    },
    # 可选扩展占位符（去掉 # 即可启用）
    # {
    #     "name": "Vulcan Elements",
    #     "focus": "Rare earth permanent magnets",
    #     "type": "greenhouse_api",
    #     "source_label": "Greenhouse API",
    #     "url": "https://boards-api.greenhouse.io/v1/boards/vulcanelements/jobs",
    #     "fallback_page": "https://job-boards.greenhouse.io/vulcanelements",
    # },
    # {
    #     "name": "Lithium Americas",
    #     "focus": "Lithium extraction / process engineering",
    #     "type": "html_fallback",
    #     "source_label": "Workday",
    #     "url": "https://lithiumamericas.wd108.myworkdayjobs.com/External_Careers_SG",
    # },
    # {
    #     "name": "Bloom Energy",
    #     "focus": "Fuel cells / clean energy",
    #     "type": "html_fallback",
    #     "source_label": "Workday",
    #     "url": "https://bloomenergy.wd1.myworkdayjobs.com/BloomEnergyCareers",
    # },
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("internship_monitor")


def default_state() -> dict[str, Any]:
    return {
        "seen_jobs": {},
        "page_hashes": {},
        "error_counts": {},
        "company_status": {},
        "last_run_utc": None,
    }


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return default_state()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return default_state()
        merged = {**default_state(), **raw}
        if not isinstance(merged.get("seen_jobs"), dict):
            merged["seen_jobs"] = {}
        if not isinstance(merged.get("page_hashes"), dict):
            merged["page_hashes"] = {}
        if not isinstance(merged.get("error_counts"), dict):
            merged["error_counts"] = {}
        if not isinstance(merged.get("company_status"), dict):
            merged["company_status"] = {}
        return merged
    except Exception as exc:
        logger.warning("Failed to parse %s (%s); starting fresh.", path, exc)
        return default_state()


def save_state(state: dict[str, Any], path: Path, dry_run: bool) -> None:
    if dry_run:
        logger.info("[DRY RUN] Skipping write to %s", path)
        return
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    logger.info("Saved state to %s", path)


def normalize_existing_entry(job_id: str, entry: Any) -> dict[str, Any]:
    """Safely normalize legacy seen_jobs.json entries (dict, string, or bool)."""
    if isinstance(entry, dict):
        return {
            "id": job_id,
            "company": str(entry.get("company") or "Unknown"),
            "title": str(entry.get("title") or job_id),
            "location": str(entry.get("location") or "—"),
            "url": str(entry.get("url") or ""),
            "keywords": entry.get("keywords") or entry.get("matched_keywords") or [],
            "first_seen": str(entry.get("first_seen") or entry.get("first_seen_utc") or "—"),
        }
    return {
        "id": job_id,
        "company": "Unknown",
        "title": str(entry) if isinstance(entry, str) else job_id,
        "location": "—",
        "url": "",
        "keywords": [],
        "first_seen": "—",
    }


def matches_keywords(text: str) -> list[str]:
    lowered = text.lower()
    if not any(hint in lowered for hint in INTERN_HINTS):
        return []
    return [kw for kw in KEYWORDS if kw in lowered]


def polite_sleep() -> None:
    time.sleep(BASE_DELAY_SEC + random.uniform(0.2, 1.0))


def short_error(exc: Exception) -> str:
    msg = str(exc).strip()
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return f"HTTP {exc.response.status_code}"
    return msg[:60] if msg else exc.__class__.__name__


def fetch_greenhouse(session: requests.Session, company: dict[str, Any]) -> list[dict[str, Any]]:
    resp = session.get(company["url"], timeout=REQUEST_TIMEOUT_SEC)
    resp.raise_for_status()
    findings: list[dict[str, Any]] = []
    for job in resp.json().get("jobs", []):
        title = str(job.get("title", "")).strip()
        location = str((job.get("location") or {}).get("name", "")).strip()
        url = str(job.get("absolute_url", company.get("fallback_page", ""))).strip()
        matched = matches_keywords(f"{title} {location}")
        if matched:
            findings.append(
                {
                    "id": f"greenhouse:{company['name']}:{job.get('id')}",
                    "company": company["name"],
                    "title": title,
                    "location": location or "Unspecified",
                    "url": url,
                    "keywords": matched,
                }
            )
    return findings


def fetch_html_fallback(
    session: requests.Session,
    company: dict[str, Any],
    state: dict[str, Any],
) -> tuple[list[dict[str, Any]], bool]:
    resp = session.get(company["url"], timeout=REQUEST_TIMEOUT_SEC)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    visible_text = " ".join(soup.get_text(" ", strip=True).split())
    text_hash = hashlib.sha256(visible_text.encode("utf-8")).hexdigest()[:16]

    prev_hash = state["page_hashes"].get(company["name"])
    page_changed = prev_hash is not None and prev_hash != text_hash
    state["page_hashes"][company["name"]] = text_hash

    findings: list[dict[str, Any]] = []
    for anchor in soup.find_all("a", href=True):
        link_text = " ".join(anchor.get_text(" ", strip=True).split())
        if len(link_text) < 4:
            continue
        matched = matches_keywords(link_text)
        if matched:
            href = anchor["href"]
            if href.startswith("/"):
                href = f"{company['url'].rstrip('/')}{href}"
            digest = hashlib.sha256((link_text + href).encode("utf-8")).hexdigest()[:12]
            findings.append(
                {
                    "id": f"html:{company['name']}:{digest}",
                    "company": company["name"],
                    "title": link_text[:120],
                    "location": "See link",
                    "url": href,
                    "keywords": matched,
                }
            )

    if page_changed:
        findings.append(
            {
                "id": f"pagechange:{company['name']}:{text_hash}",
                "company": company["name"],
                "title": "[Page Updated] Career page content changed — review manually",
                "location": "Webpage diff",
                "url": company.get("manual_url") or company["url"],
                "keywords": ["page_changed"],
            }
        )

    return findings, page_changed


def create_github_issue(title: str, body: str, dry_run: bool) -> None:
    if dry_run:
        logger.info("[DRY RUN] Would open GitHub Issue:\nTitle: %s\n\n%s", title, body)
        return

    token = os.getenv("GITHUB_TOKEN", "").strip()
    repo = os.getenv("GITHUB_REPOSITORY", "").strip()
    if not token or not repo:
        logger.info("GITHUB_TOKEN or GITHUB_REPOSITORY not set; skipping Issue creation.")
        return

    api_url = f"https://api.github.com/repos/{repo}/issues"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    resp = requests.post(
        api_url,
        headers=headers,
        json={"title": title, "body": body},
        timeout=REQUEST_TIMEOUT_SEC,
    )
    if resp.status_code in (200, 201):
        issue_url = resp.json().get("html_url", "")
        logger.info("Opened GitHub Issue: %s", issue_url)
    else:
        logger.error("Failed to create GitHub Issue (HTTP %s): %s", resp.status_code, resp.text[:300])


def escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def build_readme(state: dict[str, Any], run_ts: str) -> str:
    status_map = state.get("company_status", {})
    error_count = sum(1 for c in COMPANIES if status_map.get(c["name"], {}).get("state") == "error")

    jobs_list = [
        normalize_existing_entry(job_id, entry)
        for job_id, entry in state.get("seen_jobs", {}).items()
    ]
    # Show real postings first, page-change notices below, newest first
    jobs_list.sort(key=lambda x: (x["id"].startswith("pagechange:"), x["first_seen"]), reverse=False)
    jobs_list.sort(key=lambda x: x["first_seen"], reverse=True)

    lines = [
        "# Summer 2027 Internship Monitor",
        "",
        "Automated GitHub Actions tracker for Summer 2027 Materials Science & Engineering (MSE) and CleanTech internships across rare earth, critical mineral, and battery recycling employers.",
        "",
        (
            f"**Last checked:** `{run_ts}` · "
            f"**Companies monitored:** `{len(COMPANIES)}` · "
            f"**Matched postings:** `{len(jobs_list)}` · "
            f"**Endpoint errors:** `{error_count}`"
        ),
        "",
        "## Target Company Status",
        "",
        "| Company | Source | Status | Last Checked (UTC) | Matches |",
        "| --- | --- | --- | --- | ---: |",
    ]

    for company in COMPANIES:
        name = company["name"]
        info = status_map.get(name, {})
        st = info.get("state", "pending")
        if st == "ok":
            status_cell = "🟢 OK"
        elif st == "error":
            err_label = info.get("error", "Error")
            consec = info.get("consecutive_errors", 1)
            status_cell = f"🔴 Error ({err_label}, #{consec})"
        else:
            status_cell = "⚪ Pending"
        last_checked = info.get("last_checked", "—")
        matches = info.get("matches", 0)
        lines.append(
            f"| {escape_cell(name)} | {escape_cell(company.get('source_label', company['type']))} | "
            f"{escape_cell(status_cell)} | {escape_cell(last_checked)} | {matches} |"
        )

    lines.extend(
        [
            "",
            "## Matched Internship Openings",
            "",
            "| Company | Role | Location | Matched Keywords | First Seen |",
            "| --- | --- | --- | --- | --- |",
        ]
    )

    if jobs_list:
        for job in jobs_list:
            role_display = escape_cell(job["title"])
            if job["url"]:
                role_display = f"[{role_display}]({job['url']})"
            kws = ", ".join(job["keywords"]) if isinstance(job["keywords"], list) else str(job["keywords"])
            first_seen_short = job["first_seen"][:10] if len(job["first_seen"]) >= 10 else job["first_seen"]
            lines.append(
                f"| {escape_cell(job['company'])} | {role_display} | {escape_cell(job['location'])} | "
                f"{escape_cell(kws or '—')} | {escape_cell(first_seen_short)} |"
            )
    else:
        lines.append("| — | No matched postings yet | — | — | — |")

    lines.extend(
        [
            "",
            "## How It Works",
            "",
            "- Uses structured public ATS JSON APIs (Greenhouse) where available and polite HTML keyword/page-hash checks elsewhere.",
            "- Filters postings using MSE/CleanTech keywords (`intern`, `summer`, `2027`, `materials`, `metallurgy`, `hydrometallurgy`, `electrochemistry`, `battery`, `rare earth`, `process`, `chemical`, `recycling`, `magnet`).",
            "- Persists state in `seen_jobs.json`, refreshes this `README.md` dashboard on every run, and opens a GitHub Issue automatically whenever new postings appear (using GitHub's built-in `GITHUB_TOKEN`, no external credentials required).",
            "- Tolerates transient HTTP errors (such as `503 Service Unavailable`) per company without crashing the workflow, and tracks consecutive failure counts so broken endpoints are easy to spot.",
            "",
            "## Setup Notes",
            "",
            "- Repository: " + REPO_URL_FALLBACK,
            "- Run manually anytime: **Actions → Internship Monitor → Run workflow**.",
            "- To add more companies, uncomment or add entries inside `COMPANIES` in `monitor.py`.",
            "- Dependencies (`requirements.txt`): `requests`, `beautifulsoup4`.",
            "",
        ]
    )
    return "\n".join(lines)


def format_issue_body(new_items: list[dict[str, Any]], run_ts: str) -> str:
    lines = [
        f"Detected **{len(new_items)}** new Summer 2027 lead(s) during the `{run_ts}` run:",
        "",
    ]
    for item in new_items:
        kws = ", ".join(item["keywords"]) if item["keywords"] else "—"
        lines.extend(
            [
                f"- **[{item['company']}] {item['title']}**",
                f"  - Location: {item['location']}",
                f"  - Matched keywords: `{kws}`",
                f"  - Link: {item['url']}",
                "",
            ]
        )
    lines.append("Please verify role details and deadlines directly on the company page.")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Summer 2027 Internship Monitor")
    parser.add_argument("--dry-run", action="store_true", help="Preview without saving files or opening Issues")
    parser.add_argument("--state-file", default=DEFAULT_STATE_FILE, help="Path to seen_jobs.json")
    parser.add_argument("--readme-file", default=DEFAULT_README_FILE, help="Path to README.md dashboard")
    args = parser.parse_args()

    now_dt = datetime.now(timezone.utc)
    run_ts = now_dt.strftime("%Y-%m-%d %H:%M UTC")
    today_iso = now_dt.strftime("%Y-%m-%d")

    state_path = Path(args.state_file)
    readme_path = Path(args.readme_file)
    state = load_state(state_path)
    state["last_run_utc"] = now_dt.isoformat()

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})

    new_items: list[dict[str, Any]] = []
    failing_alerts: list[str] = []

    for i, company in enumerate(COMPANIES):
        if i > 0:
            polite_sleep()
        name = company["name"]
        logger.info("Checking %s (%s)...", name, company["type"])
        try:
            if company["type"] == "greenhouse_api":
                candidates = fetch_greenhouse(session, company)
            else:
                candidates, changed = fetch_html_fallback(session, company, state)
                if changed:
                    logger.info("  -> Content change detected on %s", name)

            state["error_counts"][name] = 0
            state["company_status"][name] = {
                "state": "ok",
                "last_checked": run_ts,
                "matches": len(candidates),
                "consecutive_errors": 0,
            }

            added = 0
            for item in candidates:
                job_id = item["id"]
                if job_id not in state["seen_jobs"]:
                    new_items.append(item)
                    state["seen_jobs"][job_id] = {
                        "company": name,
                        "title": item["title"],
                        "location": item["location"],
                        "url": item["url"],
                        "keywords": item["keywords"],
                        "first_seen": today_iso,
                    }
                    added += 1
                else:
                    # Enrich legacy seen_jobs.json entries without creating duplicate Issues
                    existing = normalize_existing_entry(job_id, state["seen_jobs"][job_id])
                    state["seen_jobs"][job_id] = {
                        "company": item["company"],
                        "title": item["title"],
                        "location": item["location"],
                        "url": item["url"],
                        "keywords": item["keywords"],
                        "first_seen": existing["first_seen"] if existing["first_seen"] != "—" else today_iso,
                    }

            logger.info("  -> %d matched, %d new", len(candidates), added)

        except Exception as exc:
            count = int(state["error_counts"].get(name, 0)) + 1
            err_text = short_error(exc)
            state["error_counts"][name] = count
            state["company_status"][name] = {
                "state": "error",
                "error": err_text,
                "last_checked": run_ts,
                "matches": 0,
                "consecutive_errors": count,
            }
            logger.error("  -> Failed for %s (consecutive #%d): %s", name, count, exc)
            if count >= ERROR_ALERT_THRESHOLD:
                failing_alerts.append(f"- **{name}** ({err_text}, consecutive #{count}): {company['url']}")

    if new_items:
        issue_title = f"[New Internship] {len(new_items)} new Summer 2027 lead(s) — {today_iso}"
        create_github_issue(issue_title, format_issue_body(new_items, run_ts), args.dry_run)
    else:
        logger.info("No new matching internships found.")

    if failing_alerts:
        alert_body = (
            f"The following target endpoint(s) failed at least {ERROR_ALERT_THRESHOLD} consecutive times "
            f"as of `{run_ts}`:\n\n" + "\n".join(failing_alerts)
        )
        create_github_issue(f"[Monitor Alert] Endpoint failure(s) — {today_iso}", alert_body, args.dry_run)

    readme_content = build_readme(state, run_ts)
    if args.dry_run:
        logger.info("[DRY RUN] README.md preview generated (%d chars).", len(readme_content))
    else:
        readme_path.write_text(readme_content, encoding="utf-8")
        logger.info("Updated live dashboard in %s", readme_path)

    save_state(state, state_path, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())


if __name__ == "__main__":
    sys.exit(main())
