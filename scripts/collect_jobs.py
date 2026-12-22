"""Daily free public job-feed collector for My Job Dashboard."""
import json, re, urllib.parse, urllib.request
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
FEEDS = json.loads((ROOT / "feeds.json").read_text(encoding="utf-8"))
PROFILE = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
OUTPUT = SITE / "data" / "jobs.json"

ROLE_RE = re.compile(r"\b(software|developer|development|engineer|engineering|backend|back-end|front.?end|full.?stack|java|application|platform|cloud|devops|data scientist|machine learning|ai engineer|generative ai|technical lead|solutions architect)\b", re.I)

def get_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "PersonalJobDashboard/1.0 (public job feed collector)",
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
            num = float(value)
            if num > 10**12: num /= 1000
            return datetime.fromtimestamp(num, tz=timezone.utc).isoformat()
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        return ""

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
        if match: return re.sub(r"\s+", " ", match.group(1))
    return "Not specified"

PRIMARY = PROFILE.get("primarySkills", [])
SECONDARY = PROFILE.get("secondarySkills", [])
def match_skills(title, description, tags=None):
    text = f"{title or ''} {description or ''} {' '.join(tags or [])}".lower()
    found = []
    for skill in PRIMARY + SECONDARY:
        if re.search(r"(?<![a-z0-9])" + re.escape(skill.lower()) + r"(?![a-z0-9])", text):
            found.append(skill)
    return found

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
    skills = match_skills(title, desc, tags)
    if not source_url or not ROLE_RE.search(f"{title or ''} {desc}") or not skills: return None
    location = clean_html(location or "Not specified")
    target_url = apply_url or source_url
    key = f"{company or 'unknown'}-{title or 'role'}-{target_url}"
    return {
        "id": re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")[:180],
        "company": clean_html(company) or "Unknown company",
        "title": clean_html(title) or "Untitled role",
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
        data = get_json("https://jobicy.com/api/jobs?count=100&industry=engineering,data-science")
        for item in data.get("jobs", []):
            expiry = item.get("expiryDate") or ""
            if expiry_is_past(expiry): continue
            location = item.get("jobGeo") or "Remote / see location eligibility"
            job = make_job(item.get("companyName"), item.get("jobTitle"), location, item.get("url"),
                item.get("jobDescription") or item.get("jobExcerpt"), item.get("pubDate"), "Jobicy",
                tags=(item.get("jobIndustry") or []) + (item.get("jobType") or []),
                remote=True, expiry=expiry, source_job_id=item.get("id"))
            if job:
                job["seniority"] = item.get("jobLevel") or "Not specified"
                job["applyLinkLabel"] = "View on Jobicy"
                jobs.append(job)
    except Exception as exc: errors.append(f"Jobicy: {type(exc).__name__}: {exc}")

def refresh_jobicy_status(jobs, errors):
    """Keep missing-from-current-batch Jobicy jobs only when status API confirms active."""
    try:
        previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return
    old = [j for j in previous.get("jobs", []) if j.get("source") == "Jobicy" and j.get("sourceJobId")]
    new_ids = {j.get("sourceJobId") for j in jobs if j.get("source") == "Jobicy"}
    pending = [j for j in old if j.get("sourceJobId") not in new_ids]
    ids = [j["sourceJobId"] for j in pending]
    for start in range(0, len(ids), 100):
        chunk = ids[start:start + 100]
        try:
            query = urllib.parse.urlencode({"ids": ",".join(chunk)})
            data = get_json("https://jobicy.com/api/jobs/status?" + query)
            active_ids = {str(row.get("id")) for row in data.get("jobs", []) if row.get("status") == "active"}
            jobs.extend(j for j in pending if j.get("sourceJobId") in active_ids)
        except Exception as exc:
            errors.append(f"Jobicy status check: {type(exc).__name__}: {exc}")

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
            data = get_json("https://boards-api.greenhouse.io/v1/boards/" +
                urllib.parse.quote(board["board"]) + "/jobs?content=true")
            for item in data.get("jobs", []):
                location = (item.get("location") or {}).get("name", "")
                job = make_job(board["company"], item.get("title"), location, item.get("absolute_url"),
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
                job = make_job(board["company"], item.get("text"), loc, item.get("hostedUrl"),
                    desc, item.get("createdAt"), "Lever")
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
    collect_arbeitnow(jobs, errors)
    collect_jobicy(jobs, errors)
    collect_remoteok(jobs, errors)
    collect_greenhouse(jobs, errors)
    collect_lever(jobs, errors)
    collect_ashby(jobs, errors)
    refresh_jobicy_status(jobs, errors)
    unique = {}
    for job in jobs:
        unique[(job["company"].casefold(), job["title"].casefold(), job["applyUrl"].casefold())] = job
    jobs = list(unique.values())
    jobs.sort(key=lambda j: j.get("postedAt") or "", reverse=True)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "jobCount": len(jobs),
        "configuredEmployerBoards": sum(len(FEEDS.get(k, [])) for k in ("greenhouse", "lever", "ashby")),
        "errors": errors,
        "sources": ["Arbeitnow", "Jobicy", "Remote OK", "Configured Greenhouse boards", "Configured Lever boards", "Configured Ashby boards"]
    }
    OUTPUT.write_text(json.dumps({"generatedAt": datetime.now(timezone.utc).isoformat(),
        "jobs": jobs, "sourceSummary": summary}, indent=2), encoding="utf-8")
    print(f"Saved {len(jobs)} relevant jobs from public feeds")
    for error in errors: print("WARNING: " + error)

if __name__ == "__main__":
    main()
