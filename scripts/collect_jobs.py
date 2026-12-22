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
    r"software development engineer|sde(?:\s*(?:i|ii|iii|1|2|3))?|application developer|application engineer|"
    r"platform engineer|cloud engineer|devops engineer|site reliability engineer|"
    r"ai engineer|generative ai engineer|machine learning engineer|solutions architect|solution architect|"
    r"solutions engineer|solution engineer|technical architect|data engineer|data platform engineer|"
    r"technical consultant|technology consultant|application consultant|implementation consultant|"
    r"implementation engineer|integration consultant|integration engineer|cloud consultant|"
    r"qa automation engineer|test automation engineer|quality assurance engineer|qa engineer|sdet|"
    r"automation engineer|application support engineer|production support engineer|technical support engineer)\b", re.I
)
EXCLUDE_RE = re.compile(r"\b(intern|internship|graduate|entry.level|junior|trainee|fresher|sales|marketing|recruiter|"
                        r"account manager|customer success|product manager|business analyst|translator|translation|linguistic|annotation)\b", re.I)
PRIMARY = PROFILE.get("primarySkills", [])
SECONDARY = PROFILE.get("secondarySkills", [])
MAX_AGE_DAYS = 60
MAX_JOBS = 400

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


def experience_below_profile_floor(experience_text, title=""):
    text = f"{experience_text or ''} {title or ''}".lower()
    if re.search(r"\b(fresher|intern|internship|graduate|junior|entry.level|trainee)\b", text):
        return True
    numbers = re.findall(r"\d+(?:\.\d+)?", experience_text or "")
    if not numbers:
        return False
    try:
        values = [float(n) for n in numbers]
    except ValueError:
        return False
    # Exclude clearly early-career jobs below 3 years. Keep unspecified ranges
    # and stretch roles (e.g. 8-12 years) visible so the user can decide.
    if len(values) >= 2:
        return max(values) < 3
    if "+" not in (experience_text or "") and re.search(r"\b(year|yr)\b", experience_text or "", re.I):
        return values[0] < 3
    return False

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


def india_eligibility(location, description="", remote=False):
    """Classify work eligibility from India only when the posting supports that conclusion."""
    loc = clean_html(location or "").lower()
    desc = clean_html(description or "").lower()
    text = loc + " " + desc

    if country_from(location) == "India":
        return ("eligible", "India-based role", "The advertised work location is in India; foreign work authorization is not needed.")

    location_limited = bool(re.search(
        r"(us only|usa only|united states only|canada only|uk only|eu only|europe only|"
        r"remote[- ](?:within|in) (?:the )?(?:united states|us|usa|canada|uk|europe|brazil|poland|germany|france|spain)|"
        r"remote within (?:the )?(?:country|region)|"
        r"must be based in (?:the )?(?:united states|us|usa|canada|uk|europe)|"
        r"only open to candidates in|only open to applicants in|"
        r"only candidates (?:currently )?(?:located|based) in)",
        text, re.I
    ))
    negative_sponsorship = re.search(
        r"(no visa sponsorship|visa sponsorship (?:is )?not available|visa sponsorship unavailable|"
        r"cannot sponsor|does not sponsor|no sponsorship offered|without sponsorship|"
        r"must already have (?:valid )?work authorization|must be legally authorized to work)",
        text, re.I
    )
    positive_sponsorship = re.search(
        r"(visa sponsorship (?:is )?(?:available|provided)|visa sponsorship may be available|"
        r"will sponsor (?:a )?visa|we sponsor (?:work )?visas|work permit sponsorship (?:is )?(?:available|provided)|"
        r"sponsorship provided)",
        text, re.I
    )
    if positive_sponsorship and not negative_sponsorship:
        return ("visa_sponsorship", "Visa sponsorship stated", "The posting explicitly mentions visa or work-permit sponsorship; confirm eligibility with the employer.")
    if negative_sponsorship or location_limited:
        return ("restricted", "Location / work authorization restricted", "The posting restricts the location or requires existing work authorization; it does not confirm an India-based option.")

    explicit_india_remote = bool(
        re.search(r"\bindia\b", loc)
        and (remote or re.search(r"\b(remote|work from anywhere|distributed)\b", text))
    )
    worldwide_remote = bool(
        remote and (
            re.search(r"\b(anywhere|worldwide|world-wide|global remote)\b", loc)
            or re.search(r"\b(work remotely from anywhere in the world|remote from anywhere in the world|remote worldwide|worldwide remote|open to candidates in any country)\b", desc)
        )
    )
    if explicit_india_remote or worldwide_remote:
        return ("eligible", "Remote from India permitted", "The posting explicitly includes India or expressly permits worldwide remote work.")

    if remote:
        return ("unknown", "Remote — India eligibility unclear", "The role is remote, but the allowed work countries are not stated. Do not assume it can be performed from India.")
    return ("unknown", "International — work authorization unclear", "The posting does not confirm India eligibility or visa sponsorship.")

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
    if re.search(r"(\.net|c\+\+|c#|\bsap\b|\bservicenow\b|\bsalesforce\b|\bcobol\b|\bmainframe\b|\bembedded\b)", title_text, re.I) and not re.search(r"\b(java|spring|react|angular|python|aws|generative ai|machine learning)\b", title_text, re.I):
        return None
    exp_text = get_experience(desc + " " + title_text)
    if experience_below_profile_floor(exp_text, title_text):
        return None
    primary, secondary = matched_skills(title_text, desc, tags)
    title_primary, _ = matched_skills(title_text, "", tags)
    is_ai_title = bool(re.search(r"\b(ai|generative ai|machine learning)\b", title_text, re.I))
    # Require a clear skill connection; don't include roles with incidental keywords only.
    related_family = bool(re.search(
        r"\b(consultant|implementation|integration|solutions? engineer|cloud consultant|"
        r"qa|sdet|test automation|automation engineer|application support|production support|technical support)\b",
        title_text, re.I
    ))
    if (not title_primary and len(primary) < 2
            and not (is_ai_title and len(secondary) >= 2)
            and not (related_family and len(primary + secondary) >= 2)):
        return None
    if date_is_old(posted):
        return None
    location = clean_html(location or "Not specified")
    target_url = apply_url or source_url
    key = f"{company or 'unknown'}-{title_text or 'role'}-{target_url}"
    skills = primary + [s for s in secondary if s not in primary]
    eligibility_status, eligibility_label, eligibility_note = india_eligibility(location, desc, remote)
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
        "indiaEligibilityStatus": eligibility_status,
        "indiaEligibilityLabel": eligibility_label,
        "indiaEligibilityNote": eligibility_note,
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

def collect_youth4work(jobs, errors):
    """India-only public job API; no account or API key required."""
    if not FEEDS.get("youth4work", True):
        return
    queries = [
        "Java", "Spring Boot", "Full Stack", "Backend Developer",
        "Software Engineer", "AI Engineer", "React Developer",
        "Angular Developer", "Microservices"
    ]
    endpoint = "https://mcp.youth4work.com/api/v1/public/tools/search_jobs"
    seen = set()
    for keyword in queries:
        for page in (1, 2):
            try:
                body = json.dumps({"query": keyword, "type": "full-time", "page": page}).encode("utf-8")
                request = urllib.request.Request(endpoint, data=body, headers={
                    "User-Agent": "PersonalJobDashboard/1.0 (personal job search; Youth4work public API)",
                    "Content-Type": "application/json",
                    "Accept": "application/json"
                }, method="POST")
                with urllib.request.urlopen(request, timeout=25) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                rows = payload.get("results", [])
                for row in rows:
                    job_id = str(row.get("id", ""))
                    if not job_id or job_id in seen:
                        continue
                    seen.add(job_id)
                    title = clean_html(row.get("title", ""))
                    if not ROLE_RE.search(title) or EXCLUDE_RE.search(title):
                        continue
                    if re.search(r"(\.net|c\+\+|c#|\bsap\b|\bservicenow\b|\bsalesforce\b|\bcobol\b|\bmainframe\b|\bembedded\b)", title, re.I) and not re.search(r"\b(java|spring|react|angular|python|aws|generative ai|machine learning)\b", title, re.I):
                        continue
                    raw_skills = row.get("skills") or ""
                    tags = [x.strip() for x in raw_skills.split(",") if x.strip()] if isinstance(raw_skills, str) else raw_skills
                    primary, secondary = matched_skills(title, "", tags)
                    title_primary, _ = matched_skills(title, "", [])
                    is_ai_title = bool(re.search(r"\b(ai|generative ai|machine learning)\b", title, re.I))
                    if not title_primary and not primary and not (is_ai_title and len(secondary) >= 2):
                        continue
                    location = clean_html(row.get("city") or "India")
                    exp = clean_html(str(row.get("experienceYears") or ""))
                    if exp and not re.search(r"\b(year|yr|experience|fresher|month)\b", exp, re.I):
                        exp = exp.strip() + " years"
                    if not exp:
                        exp = get_experience(title + " " + clean_html(row.get("summary") or ""))
                    if experience_below_profile_floor(exp, title):
                        continue
                    if not exp:
                        exp = "Not specified"
                    job_url = safe_url(row.get("url"))
                    if not job_url:
                        continue
                    posted = parse_date(row.get("posted"))
                    job_type = str(row.get("type") or "").lower()
                    remote = job_type == "work-from-home" or "remote" in location.lower()
                    skills = primary + [s for s in secondary if s not in primary]
                    jobs.append({
                        "id": "youth4work-" + job_id,
                        "company": clean_html(row.get("company") or "Not specified"),
                        "title": title,
                        "location": location,
                        "country": "India",
                        "experience": exp,
                        "workMode": "Remote" if remote else "Not specified",
                        "skills": skills[:10] or tags[:8],
                        "description": clean_html(row.get("summary") or row.get("description") or ""),
                        "applyUrl": job_url,
                        "sourceUrl": job_url,
                        "applyLinkLabel": "View on Youth4work",
                        "postedAt": posted,
                        "expiryAt": "",
                        "source": "Youth4work",
                        "sourceJobId": job_id,
                        "status": "active"
                    })
                if not payload.get("hasMore", False):
                    break
            except Exception as exc:
                errors.append(f"Youth4work {keyword} page {page}: {type(exc).__name__}: {exc}")
                break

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



def collect_curated_jobs(jobs, errors):
    """Load manually verified or user-supplied direct source links; expire after seven days."""
    path = SITE / "data" / "curated_jobs.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload.get("jobs", [])
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        errors.append(f"Curated jobs file: {type(exc).__name__}: {exc}")
        return

    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    for item in rows:
        verified = parse_date(item.get("verifiedAt") or payload.get("verifiedAt"))
        try:
            verified_dt = datetime.fromisoformat(verified.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            continue
        if verified_dt < cutoff:
            continue

        source_url = safe_url(item.get("sourceUrl"))
        host = urllib.parse.urlparse(source_url).netloc.lower()
        if not source_url or not host or not item.get("title") or not item.get("company"):
            continue

        job = dict(item)
        job["experience"] = job.get("experience") or "Not specified"
        job["sourceUrl"] = source_url
        job["applyUrl"] = source_url
        job["postedAt"] = parse_date(item.get("postedAt"))
        job["verifiedAt"] = verified
        job["status"] = item.get("status", "active")
        if not job.get("indiaEligibilityStatus"):
            status, label, note = india_eligibility(
                job.get("location"), job.get("description", ""), job.get("workMode") == "Remote"
            )
            job["indiaEligibilityStatus"] = status
            job["indiaEligibilityLabel"] = label
            job["indiaEligibilityNote"] = note
        job.setdefault("indiaEligibilityLabel", "Eligibility not verified")
        job.setdefault("indiaEligibilityNote", "Check the source posting for work location and authorization rules.")
        job.setdefault("availabilityNote", "")
        if job.get("source") == "LinkedIn Post":
            job["applyLinkLabel"] = "View LinkedIn post"
        elif job.get("source") == "LinkedIn Jobs":
            job["applyLinkLabel"] = "View LinkedIn job"
        elif job.get("source") == "Naukri":
            job["applyLinkLabel"] = "Open Naukri vacancy"
        else:
            job["applyLinkLabel"] = "View on " + str(job.get("source") or host)
        jobs.append(job)

def main():
    jobs, errors = [], []
    collect_arbeitnow(jobs, errors); collect_jobicy(jobs, errors); collect_remoteok(jobs, errors); collect_youth4work(jobs, errors)
    collect_greenhouse(jobs, errors); collect_lever(jobs, errors); collect_ashby(jobs, errors)
    collect_curated_jobs(jobs, errors)
    refresh_jobicy_status(jobs, errors)
    # Cached listings are revalidated too, so removed/unrelated titles cannot return via status refresh.
    jobs = [job for job in jobs if ROLE_RE.search(job.get("title", "")) and not EXCLUDE_RE.search(job.get("title", ""))]
    # Re-evaluate every item, including old Jobicy listings retained after status verification.
    for job in jobs:
        eligibility_status, eligibility_label, eligibility_note = india_eligibility(
            job.get("location"), job.get("description", ""), str(job.get("workMode", "")).lower() == "remote"
        )
        job["indiaEligibilityStatus"] = eligibility_status
        job["indiaEligibilityLabel"] = eligibility_label
        job["indiaEligibilityNote"] = eligibility_note

        company = str(job.get("company", "")).casefold()
        title = str(job.get("title", "")).casefold()
        if company == "canonical" and title == "software engineer - secure container images":
            official = "https://job-boards.greenhouse.io/canonical/jobs/8130859"
            job.update({
                "source": "Canonical Careers", "sourceUrl": official, "applyUrl": official,
                "applyLinkLabel": "View Canonical opening", "experience": "0–7 years",
                "indiaEligibilityStatus": "eligible",
                "indiaEligibilityLabel": "APAC / globally remote — India eligible",
                "indiaEligibilityNote": "Canonical lists Home Based APAC and globally remote. The role requires internal international travel 2–4 times yearly and up to 15% travel; entry visas may be needed for company events.",
                "location": "Home Based APAC (global remote)", "country": "International", "workMode": "Remote",
                "matchCategory": "Adjacent platform / DevOps engineering",
                "availabilityNote": "Requires practical Python/Bash, CI/CD and container-image experience; role is adjacent to your main Java stack."
            })
        elif company == "canonical" and title == "distributed systems testing software engineer, python / go":
            official = "https://canonical.com/careers/2969042"
            job.update({
                "source": "Canonical Careers", "sourceUrl": official, "applyUrl": official,
                "applyLinkLabel": "View Canonical opening",
                "indiaEligibilityStatus": "restricted",
                "indiaEligibilityLabel": "Not open to India — Americas / EMEA only",
                "indiaEligibilityNote": "Canonical's official listing names Home Based Americas and Home Based EMEA; APAC is not included.",
                "location": "Home Based Americas / EMEA", "country": "International", "workMode": "Remote",
                "matchCategory": "QA automation / distributed systems testing"
            })
        elif company == "supabase" and title == "software engineer - auth":
            official = "https://jobs.ashbyhq.com/supabase/e569b7f7-fa8f-4139-86f6-4f52b456882d"
            job.update({
                "source": "Supabase Careers", "sourceUrl": official, "applyUrl": official,
                "applyLinkLabel": "View Supabase opening",
                "indiaEligibilityStatus": "eligible",
                "indiaEligibilityLabel": "Global remote — India can apply",
                "indiaEligibilityNote": "Supabase describes its hiring as global and remote. Confirm the employment/payroll arrangement for India directly. Go (4+ years) and authentication-system experience (2+ years) are stated requirements.",
                "location": "Remote — Global", "country": "International", "workMode": "Remote",
                "matchCategory": "Backend / identity platform (stretch — Go required)",
                "availabilityNote": "Stretch role: production Go and authentication-platform experience are required; these are not confirmed in your current profile."
            })
        elif company == "supabase" and title == "ai platform engineer":
            official = "https://jobs.ashbyhq.com/supabase/3b5d54ca-741b-45ac-bd3f-31605a0d3541"
            job.update({
                "source": "Supabase Careers", "sourceUrl": official, "applyUrl": official,
                "applyLinkLabel": "View Supabase opening",
                "indiaEligibilityStatus": "eligible",
                "indiaEligibilityLabel": "Global remote — India can apply",
                "indiaEligibilityNote": "Supabase describes its hiring as global and remote. Confirm the employment/payroll arrangement for India directly.",
                "location": "Remote — Global", "country": "International", "workMode": "Remote",
                "matchCategory": "Adjacent AI / platform engineering"
            })
    unique = {}
    for job in jobs:
        unique[(job["company"].casefold(), job["title"].casefold(), (job.get("sourceUrl") or job["applyUrl"]).casefold())] = job
    jobs = list(unique.values())
    jobs.sort(key=lambda job: job.get("postedAt") or "", reverse=True)
    jobs = jobs[:MAX_JOBS]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "jobCount": len(jobs),
        "configuredEmployerBoards": sum(len(FEEDS.get(key, [])) for key in ("greenhouse", "lever", "ashby")),
        "errors": errors,
        "maxAgeDays": MAX_AGE_DAYS,
        "sources": ["Youth4work (India)", "Arbeitnow (Europe/UK-focused)", "Jobicy (remote)", "Remote OK (remote)", "LinkedIn public listings/posts (manually verified; 7-day expiry)", "Manually verified company/ATS/Wellfound postings", "Naukri individual listing links supplied or checked individually", "Canonical Careers", "Supabase Careers", "Configured Greenhouse/Lever/Ashby boards"]
    }
    OUTPUT.write_text(json.dumps({"generatedAt": datetime.now(timezone.utc).isoformat(), "jobs": jobs, "sourceSummary": summary}, indent=2), encoding="utf-8")
    print(f"Saved {len(jobs)} relevant jobs from public feeds")
    for error in errors: print("WARNING: " + error)

if __name__ == "__main__":
    main()
