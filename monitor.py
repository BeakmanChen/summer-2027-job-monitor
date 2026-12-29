#!/usr/bin/env python3
""" Summer 2027 MSE / CleanTech Internship Monitor (GitHub Actions Edition)."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import random
import smtplib
import sys
import time
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

USER_AGENT = "InternshipMonitor/1.0 (personal academic job alert script; polite rate limit)"
REQUEST_TIMEOUT_SEC = 15
BASE_DELAY_SEC = 2.0
ERROR_ALERT_THRESHOLD = 3
DEFAULT_STATE_FILE = "seen_jobs.json"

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
        "url": "https://boards-api.greenhouse.io/v1/boards/redwoodmaterials/jobs",
        "fallback_page": "https://job-boards.greenhouse.io/redwoodmaterials",
    },
    {
        "name": "MP Materials",
        "focus": "Critical minerals / rare earths & magnets",
        "type": "html_fallback",
        "url": "https://mpmaterials.com/careers/",
        "manual_url": (
            "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html"
            "?cid=2025028d-7acd-4c20-b3da-c49a0d760dac&ccId=19000101_000001&lang=en_US&locale=en_US"
        ),
    },
    {
        "name": "Ascend Elements",
        "focus": "Battery materials & recycling",
        "type": "html_fallback",
        "url": "https://ascendelements.com/careers/",
    },
    {
        "name": "Cyclic Materials",
        "focus": "Rare earth magnet recycling",
        "type": "html_fallback",
        "url": "https://cyclicmaterials.earth/work-with-us",
    },
    {
        "name": "Enevate",
        "focus": "Battery technology (Irvine, CA)",
        "type": "html_fallback",
        "url": "https://www.enevate.com/careers/",
    },
    {
        "name": "Momentum Technologies",
        "focus": "Critical minerals / MSX recycling",
        "type": "html_fallback",
        "url": "https://momentum.technology/",
    },
    {
        "name": "Maglut Heavy Industries",
        "focus": "Critical minerals / magnets (Long Beach, CA)",
        "type": "html_fallback",
        "url": "https://www.maglut.com/talent",
    },
    # 可选扩展占位符（去掉 # 即可启用）
    # {
    #     "name": "Vulcan Elements",
    #     "focus": "Rare earth permanent magnets",
    #     "type": "greenhouse_api",
    #     "url": "https://boards-api.greenhouse.io/v1/boards/vulcanelements/jobs",
    #     "fallback_page": "https://job-boards.greenhouse.io/vulcanelements",
    # },
    # {
    #     "name": "Lithium Americas",
    #     "focus": "Lithium extraction / process engineering",
    #     "type": "html_fallback",
    #     "url": "https://lithiumamericas.wd108.myworkdayjobs.com/External_Careers_SG",
    # },
    # {
    #     "name": "Bloom Energy",
    #     "focus": "Fuel cells / clean energy",
    #     "type": "html_fallback",
    #     "url": "https://bloomenergy.wd1.myworkdayjobs.com/BloomEnergyCareers",
    # },
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("internship_monitor")


def default_state() -> dict[str, Any]:
    return {"seen_jobs": {}, "page_hashes": {}, "error_counts": {}, "last_run_utc": None}


def load_state(path: Path) -> dict[str, Any]:
    if path.exists():
        try:
            return {**default_state(), **json.loads(path.read_text(encoding="utf-8"))}
        except Exception as exc:
            logger.warning("Failed to parse %s (%s); starting fresh.", path, exc)
    return default_state()


def save_state(state: dict[str, Any], path: Path, dry_run: bool) -> None:
    if dry_run:
        logger.info("[DRY RUN] Skipping write to %s", path)
        return
    state["last_run_utc"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    logger.info("Saved state to %s", path)


def matches_keywords(text: str) -> list[str]:
    lowered = text.lower()
    if not any(hint in lowered for hint in INTERN_HINTS):
        return []
    return [kw for kw in KEYWORDS if kw in lowered]


def polite_sleep() -> None:
    time.sleep(BASE_DELAY_SEC + random.uniform(0.2, 1.0))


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
                    "matched_keywords": matched,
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
                    "matched_keywords": matched,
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
                "matched_keywords": ["page_changed"],
            }
        )

    return findings, page_changed


def send_alert(subject: str, body: str, dry_run: bool) -> None:
    if dry_run:
        logger.info("[DRY RUN] Alert preview:\nSubject: %s\n\n%s", subject, body)
        return

    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_APP_PASSWORD", "").strip()
    to_email = os.getenv("ALERT_TO_EMAIL", smtp_user).strip()
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "465").strip() or "465")

    if not (smtp_user and smtp_pass and to_email):
        logger.info("SMTP secrets not configured — printing alert to logs:\nSubject: %s\n\n%s", subject, body)
        return

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_user
    msg["To"] = to_email
    msg.set_content(body)

    if smtp_port == 465:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
    logger.info("Sent email alert to %s", to_email)


def format_items(items: list[dict[str, Any]]) -> str:
    lines = [f"Detected {len(items)} new Summer 2027 lead(s):", ""]
    for idx, item in enumerate(items, start=1):
        lines.extend(
            [
                f"{idx}. [{item['company']}] {item['title']}",
                f"   Location: {item['location']}",
                f"   Keywords: {', '.join(item['matched_keywords'])}",
                f"   Link:     {item['url']}",
                "",
            ]
        )
    return "\n".join(lines)


def format_errors(errors: list[dict[str, str]]) -> str:
    lines = ["Repeated fetch errors detected (check URLs manually):", ""]
    for err in errors:
        lines.extend(
            [
                f"- {err['company']} (consecutive failures: {err['count']})",
                f"  URL:   {err['url']}",
                f"  Error: {err['error']}",
                "",
            ]
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Summer 2027 Internship Monitor")
    parser.add_argument("--dry-run", action="store_true", help="Preview output without saving state or emailing")
    parser.add_argument("--state-file", default=DEFAULT_STATE_FILE, help="Path to seen_jobs.json")
    args = parser.parse_args()

    state_path = Path(args.state_file)
    state = load_state(state_path)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})

    new_items: list[dict[str, Any]] = []
    error_alerts: list[dict[str, str]] = []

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
            added = 0
            for item in candidates:
                if item["id"] not in state["seen_jobs"]:
                    new_items.append(item)
                    state["seen_jobs"][item["id"]] = {
                        "company": name,
                        "title": item["title"],
                        "first_seen_utc": datetime.now(timezone.utc).isoformat(),
                    }
                    added += 1
            logger.info("  -> %d matched, %d new", len(candidates), added)
        except Exception as exc:
            count = int(state["error_counts"].get(name, 0)) + 1
            state["error_counts"][name] = count
            logger.error("  -> Failed for %s (consecutive #%d): %s", name, count, exc)
            if count >= ERROR_ALERT_THRESHOLD:
                error_alerts.append({"company": name, "count": str(count), "url": company["url"], "error": str(exc)})

    if new_items:
        send_alert(f"[Internship Monitor] {len(new_items)} new lead(s)", format_items(new_items), args.dry_run)
    else:
        logger.info("No new matching internships or page updates found.")

    if error_alerts:
        send_alert(f"[Internship Monitor ALERT] {len(error_alerts)} failing endpoint(s)", format_errors(error_alerts), args.dry_run)

    save_state(state, state_path, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
