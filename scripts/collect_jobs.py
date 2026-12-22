"""Daily collector for free public job feeds; no paid APIs or account logins."""
import json, re, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
FEEDS = json.loads((ROOT / "feeds.json").read_text(encoding="utf-8"))
PROFILE = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
OUTPUT = SITE / "data" / "jobs.json"

# Titles must be recognizably software, backend, full-stack, cloud, DevOps or AI engineering.
ROLE_RE = re.compile(
    r"\b(java|spring|backend|back-end|full[\s-]?stack|software engineer|software developer|"
    r"software development engineer|sde(?:\s*(?:i|ii|iii|1|2|3))?|application developer|"
    r"platform engineer|cloud engineer|devops engineer|site reliability engineer|"
    r"ai engineer|generative ai engineer|machine learning engineer|solutions architect|"
    r"technical architect|data engineer)\b", re.I
)
EXCLUDE_RE = re.compile(r"\b(intern|internship|graduate|entry.level|junior|trainee|sales|marketing|recruiter|"
                        r"account manager|customer success|product manager|business analyst)\b", re.I)
PRIMARY = PROFILE.get("primarySkills", [])
SECONDARY = PROFILE.get("secondarySkills", [])
MAX_AGE_DAYS = 60
MAX_JOBS = 250

def get_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "PersonalJobDashboard/1.0 (personal job search; source attribution retained)",
        "Accept": "application/json"
    })
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))

def clean_html(value):
    value = re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", value or "", flags=re.I | re.S)
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", unescape(value)).strip()

def parse_date(value):
    if value in (None, ""): return ""
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            number = float(value)
            if number > 10**12: number /= 1000
            return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        return ""

def date_is_old(value):
    parsed = parse_date(value)
    if not parsed: return False
    try:
        return datetime.fromisoformat(parsed) < datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    except ValueError:
        return False

def expiry_is_past(value):
    if not value: return False
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc) < datetime.now(timezone.utc)
    except (ValueError, TypeError):
        return False

def get_experience(description):
    text = clean_html(description).lower()
    patterns = [
        r"\b(\d+\s*(?:-|–|to)\s*\d+\s*(?:years?|yrs?))\b",
        r"\b(\d+\s*\+\s*(?:years?|yrs?))\b",
        r"\b(?:minimum(?: of)?|at least)\s*(\d+\s*(?:years?|yrs?))\b",
        r"\b(\d+\s*(?:years?|yrs?)\s+of experience)\b",
        r"\b(\d+\s*\+?\s*years?\s+experience)\b",
        r"\b(\d+\s*(?:-|–|to)\s*\d+\s*yoe)\b"
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return re.sub(r"\s+", " ", match.group(1))
    return "Not specified"

def matched_skills(title, description, tags=None):
    text = f"{title or ''} {description or ''} {' '.join(tags or [])}".lower()
    primary = [s for s in PRIMARY if re.search(r"(?<![a-z0-9])" + re.escape(s.lower()) + r"(?![a-z0-9])", text)]
    secondary = [s for s in SECONDARY if re.search(r"(?<![a-z0-9])" + re.escape(s.lower()) + r"(?![a-z0-9])", text)]
    return primary, secondary

def country_from(location):
    loc = (location or "").lower()
    if re.search(r"\b(india|hyderabad|bengaluru|bangalore|pune|chennai|mumbai|gurgaon|gurugram|noida|visakhapatnam|kochi|delhi)\b", loc):
        return "India"
    return "International"

def work_mode(location, description="", remote=False):
    text = f"{location or ''} {description or ''}".lower()
    if remote or re.search(r"\b(remote|work from home|distributed|anywhere)\b", text): return "Remote"
    if "hybrid" in text: return "Hybrid"
    if location and location.lower() != "not specified": return "Onsite"
    return "Not specified"

def safe_url(value):
    parsed = urllib.parse.urlparse(str(value or ""))
    return str(value) if parsed.scheme in ("http", "https") and parsed.netloc else ""

def make_job(company, title, location, source_url, description, posted, source,
             apply_url=None, tags=None, remote=False, expiry=None, source_job_id=None):
    source_url, apply_url = safe_url(source_url), safe_url(apply_url)
    desc = clean_html(description)
    title_text = clean_html(title)
    if not source_url or not ROLE_RE.search(title_text) or EXCLUDE_RE.search(title_text):
        return None
    primary, secondary = matched_skills(title_text, desc, tags)
    title_primary, _ = matched_skills(title_text, "", tags)
    is_ai_title = bool(re.search(r"\b(ai|generative ai|machine learning)\b", title_text, re.I))
    # Require a clear skill connection; don't include roles with incidental keywords only.
    if not title_primary and len(primary) < 2 and not (is_ai_title and len(secondary) >= 2):
        return None
    if date_is_old(posted):
        return None
    location = clean_html(location or "Not specified")
    target_url = apply_url or source_url
    key = f"{company or 'unknown'}-{title_text or 'role'}-{target_url}"
    skills = primary + [s for s in secondary if s not in primary]
    return {
        "id": re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")[:180],
        "company": clean_html(company) or "Unknown company",
        "title": title_text or "Untitled role",
        "location": location,
        "country": country_from(location),
        "experience": get_experience(desc),
        "workMode": work_mode(location, desc, remote),
        "skills": skills[:10],
        "description": desc[:2400],
        "applyUrl": target_url,
        "sourceUrl": source_url,
        "applyLinkLabel": "View on " + source if not apply_url else "Apply on employer site",
        "postedAt": parse_date(posted),
        "expiryAt": expiry or "",
        "source": source,
        "sourceJobId": str(source_job_id) if source_job_id else "",
        "status": "active"
    }

def collect_arbeitnow(jobs, errors):
    if not FEEDS.get("arbeitnow", True): return
    try:
        url = "https://www.arbeitnow.com/api/job-board-api"
        for _ in range(3):
            data = get_json(url)
            for item in data.get("data", []):
                job = make_job(item.get("company_name"), item.get("title"), item.get("location"),
                    item.get("url"), item.get("description"), item.get("created_at"), "Arbeitnow",
                    tags=item.get("tags"), remote=item.get("remote", False))
                if job: jobs.append(job)
            url = (data.get("links") or {}).get("next")
            if not url: break
    except Exception as exc: errors.append(f"Arbeitnow: {type(exc).__name__}: {exc}")

def collect_jobicy(jobs, errors):
    if not FEEDS.get("jobicy", True): return
    try:
        # Query the general remote feed and APAC feed; both are public and unauthenticated.
        for base_url in (
            "https://jobicy.com/api/jobs?count=100&industry=engineering,data-science",
            "https://jobicy.com/api/jobs?count=100&geo=apac&industry=engineering,data-science"
        ):
            url = base_url
            for _ in range(2):
                data = get_json(url)
                for item in data.get("jobs", []):
                    expiry = item.get("expiryDate") or ""
                    if expiry_is_past(expiry): continue
                    location = item.get("jobGeo") or "Remote / see location eligibility"
                    job = make_job(item.get("companyName"), item.get("jobTitle"), location,
                        item.get("url"), item.get("jobDescription") or item.get("jobExcerpt"),
                        item.get("pubDate"), "Jobicy",
                        tags=(item.get("jobIndustry") or []) + (item.get("jobType") or []),
                        remote=True, expiry=expiry, source_job_id=item.get("id"))
                    if job:
                        job["seniority"] = item.get("jobLevel") or "Not specified"
                        job["applyLinkLabel"] = "View on Jobicy"
                        jobs.append(job)
                cursor = data.get("nextCursor")
                if not cursor: break
                separator = "&" if "?" in base_url else "?"
                url = base_url + separator + "cursor=" + urllib.parse.quote(str(cursor), safe="")
    except Exception as exc: errors.append(f"Jobicy: {type(exc).__name__}: {exc}")

def refresh_jobicy_status(jobs, errors):
    try:
        previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return
    old = [j for j in previous.get("jobs", []) if j.get("source") == "Jobicy" and j.get("sourceJobId")]
    new_ids = {j.get("sourceJobId") for j in jobs if j.get("source") == "Jobicy"}
    pending = [j for j in old if j.get("sourceJobId") not in new_ids]
    ids = [j["sourceJobId"] for j in pending]
    for start in range(0, len(ids), 100):
        try:
            query = urllib.parse.urlencode({"ids": ",".join(ids[start:start + 100])})
            data = get_json("https://jobicy.com/api/jobs/status?" + query)
            states = {str(row.get("id")): row.get("status") for row in data.get("jobs", [])}
            for job in pending:
                if states.get(job.get("sourceJobId")) == "active" and not date_is_old(job.get("postedAt")):
                    jobs.append(job)
                # Closed, unknown and unavailable records are not displayed as active.
        except Exception as exc: errors.append(f"Jobicy status check: {type(exc).__name__}: {exc}")

def collect_remoteok(jobs, errors):
    if not FEEDS.get("remoteok", True): return
    try:
        data = get_json("https://remoteok.com/api")
        items = data[1:] if isinstance(data, list) and data and "legal" in data[0] else data
        for item in items if isinstance(items, list) else []:
            title = item.get("position") or item.get("title")
            source = item.get("url") or ("https://remoteok.com/remote-jobs/" + str(item.get("id")) if item.get("id") else "")
            tags = item.get("tags") or []
            if isinstance(tags, str): tags = [tags]
            job = make_job(item.get("company"), title, item.get("location") or "Remote", source,
                item.get("description"), item.get("date"), "Remote OK",
                apply_url=item.get("apply_url") or item.get("applyUrl"), tags=tags, remote=True)
            if job: jobs.append(job)
    except Exception as exc: errors.append(f"Remote OK: {type(exc).__name__}: {exc}")

def collect_greenhouse(jobs, errors):
    for board in FEEDS.get("greenhouse", []):
        try:
            data = get_json("https://boards-api.greenhouse.io/v1/boards/" + urllib.parse.quote(board["board"]) + "/jobs?content=true")
            for item in data.get("jobs", []):
                loc = (item.get("location") or {}).get("name", "")
                job = make_job(board["company"], item.get("title"), loc, item.get("absolute_url"),
                    item.get("content"), item.get("updated_at"), "Greenhouse")
                if job: jobs.append(job)
        except Exception as exc: errors.append(f"Greenhouse {board.get('company')}: {type(exc).__name__}: {exc}")

def collect_lever(jobs, errors):
    for board in FEEDS.get("lever", []):
        try:
            data = get_json("https://api.lever.co/v0/postings/" + urllib.parse.quote(board["board"]) + "?mode=json")
            for item in data if isinstance(data, list) else []:
                desc = (item.get("descriptionPlain") or "") + " " + (item.get("additionalPlain") or "")
                loc = (item.get("categories") or {}).get("location", "")
                job = make_job(board["company"], item.get("text"), loc, item.get("hostedUrl"), desc, item.get("createdAt"), "Lever")
                if job: jobs.append(job)
        except Exception as exc: errors.append(f"Lever {board.get('company')}: {type(exc).__name__}: {exc}")

def collect_ashby(jobs, errors):
    for board in FEEDS.get("ashby", []):
        try:
            data = get_json("https://api.ashbyhq.com/posting-api/job-board/" + urllib.parse.quote(board["board"]))
            for item in data.get("jobs", []):
                desc = item.get("descriptionPlain") or item.get("descriptionHtml") or ""
                job = make_job(board["company"], item.get("title"), item.get("location"), item.get("jobUrl"),
                    desc, item.get("publishedAt"), "Ashby")
                if job: jobs.append(job)
        except Exception as exc: errors.append(f"Ashby {board.get('company')}: {type(exc).__name__}: {exc}")

def main():
    jobs, errors = [], []
    collect_arbeitnow(jobs, errors); collect_jobicy(jobs, errors); collect_remoteok(jobs, errors)
    collect_greenhouse(jobs, errors); collect_lever(jobs, errors); collect_ashby(jobs, errors)
    refresh_jobicy_status(jobs, errors)
    unique = {}
    for job in jobs:
        unique[(job["company"].casefold(), job["title"].casefold(), job["applyUrl"].casefold())] = job
    jobs = list(unique.values())
    jobs.sort(key=lambda job: job.get("postedAt") or "", reverse=True)
    jobs = jobs[:MAX_JOBS]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "jobCount": len(jobs),
        "configuredEmployerBoards": sum(len(FEEDS.get(key, [])) for key in ("greenhouse", "lever", "ashby")),
        "errors": errors,
        "maxAgeDays": MAX_AGE_DAYS,
        "sources": ["Arbeitnow (Europe/UK-focused)", "Jobicy (remote)", "Remote OK (remote)", "Configured Greenhouse/Lever/Ashby boards"]
    }
    OUTPUT.write_text(json.dumps({"generatedAt": datetime.now(timezone.utc).isoformat(), "jobs": jobs, "sourceSummary": summary}, indent=2), encoding="utf-8")
    print(f"Saved {len(jobs)} relevant jobs from public feeds")
    for error in errors: print("WARNING: " + error)

if __name__ == "__main__":
    main()
