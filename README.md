# Personal Job Dashboard

A free, static job-search dashboard for a Java Full Stack Engineer with 5+ years' experience.

## Features
- Five cards per row on desktop, responsive on mobile.
- Employer-stated experience range, e.g. 5+ years or 3–6 years; otherwise "Not specified".
- Search, country and work-mode filters, saved jobs and best-match sorting.
- 26 employer career-page shortcuts.
- Daily public-feed refresh and GitHub Pages deployment using GitHub Actions.

## Free public job sources
- Youth4work public India jobs API (no API key or sign-in; links back to Youth4work; rate-limited to 60 requests/minute per IP).
- Arbeitnow public Job Board API.
- Jobicy public Jobs API.
- Remote OK public JSON feed.
- Optional public Greenhouse, Lever and Ashby endpoints after verifying each employer's official board identifier.

The feeds do not cover every company. Company career-page links remain available for employers without a verified public feed. This project does not use Naukri or LinkedIn login, cookies, CAPTCHA bypass or restricted APIs.

## Experience and vacancy status
The collector extracts numeric experience requirements from job descriptions and does not infer years from labels like "Senior". Expiry is treated as confirmed only when the source exposes expiry/closure data. A missing listing is not automatically described as expired.

## Windows 11 local run
Install Python 3.10+, then:
```powershell
python scripts/collect_jobs.py
python -m http.server 8000 --directory site
```
Open http://localhost:8000.

## Deploy
This repository must be public for GitHub Pages on GitHub Free. In Settings → Pages, choose GitHub Actions. The workflow runs daily at 01:17 UTC (06:47 IST), and can also be started manually under Actions.

## Privacy
The repository and website are public. Do not commit resumes, phone numbers, private email addresses, passwords, session cookies, tokens or certificate credential IDs.
