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
- Manually verified LinkedIn job listings and individual recruiter job posts, included with their direct LinkedIn URLs and removed after seven days unless re-verified.
- Optional public Greenhouse, Lever and Ashby endpoints after verifying each employer's official board identifier.

The free daily collectors do not currently ingest Naukri listings: no reliable public job-search feed was available for this setup, and automated access to Naukri may be challenged. Naukri remains available as a direct dashboard search shortcut. LinkedIn does not provide a general public API for searching all jobs/posts, and its terms restrict unauthorized automated collection; LinkedIn cards are therefore manually checked public pages/posts, not a continuous LinkedIn feed. They expire after seven days unless re-verified. Each card opens the originating platform URL rather than replacing it with an external application URL.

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
