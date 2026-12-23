# JobFinder

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![React + TypeScript](https://img.shields.io/badge/react-typescript-3178c6)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**A self-hosted job search engine.** JobFinder collects open jobs straight from companies' own career sites,
keeps them in one de-duplicated database, and ranks every job against your CV with a language model that runs on
your own computer. Instead of scrolling job boards, you open one page that says which jobs fit you, and why.

![The "For you" page](docs/screenshots/home.png)

| Every job explains its score | The companies you follow |
| --- | --- |
| ![Job detail](docs/screenshots/job.png) | ![Companies](docs/screenshots/admin.png) |

## Why

Job boards are noisy. The same offer appears five times, recruiters post for "a client", and the seniority is
hidden in the fourth paragraph. JobFinder goes to the source: it follows hundreds of companies on the systems they
actually hire with (Greenhouse, Lever, Workday, Ashby and more), plus a few job boards. A local model reads each
posting **once** and writes down plain facts about it. Matching those facts to your profile is ordinary, testable
code, so every score can tell you what you have, what you're missing and what pulled it down. Nothing about you
or the jobs leaves your machine.

## Features

**Collecting jobs**
- 20 sources: Greenhouse, Lever, Ashby, Workday, Teamtailor, SmartRecruiters, Recruitee, Workable, Personio,
  BambooHR, Pinpoint, Traffit, Eightfold, company-specific feeds (Amazon, Atlassian, Allegro, Nordea), the Polish
  job boards JustJoin.it and SolidJobs, and any JSON job feed described in `company_feeds.json`, without new code.
- A built-in catalog of 108 tech companies, and auto-detection: give a company name or careers URL and JobFinder
  finds the job system behind it.
- Discovery of new employers through the Common Crawl index and the employers seen on job boards.
- Incremental sync: a content hash per job means unchanged jobs are skipped, changed ones re-read and closed ones
  retired. Companies are fetched in parallel; rate limits and bot checks are met with back-off and cool-downs.
- Duplicate detection: a job posted on the career site, on a job board and once per city shows up once.

**Understanding jobs**
- Free-text locations ("US, MA, Wilmington", "Remote - EU") turned into countries and a remote flag.
- Field of work (Software Engineering, Data & AI, IT & Infrastructure, …) from rules, in English and Polish.
- Employer type: recruitment agencies and consultancies are recognised, so you can keep to direct employers.
- Contract type (permanent or B2B), and salaries normalised to one monthly figure across hourly, daily, yearly and
  foreign-currency pay.
- Industry per employer (Banking, Healthcare, Aerospace, …).

**Matching you**
- Upload your CV (PDF or text). The model drafts your profile and the code checks it against the CV, dropping
  skills or employers that aren't in it. You review and edit everything.
- Each job gets a 0–100 score with the skills you have and miss, its level, work mode and where you can work from.
- Labels: **Strongly apply** (85+), **Apply** (70+), **Maybe** (50+).
- An optional second opinion: the model re-reads your best matches next to your CV and may adjust them.
- Your own adjustments and your saved, applied, interview and rejected marks are kept apart from the scores, so
  re-scoring never loses them.

**Using it**
- A fast website: a *For you* start page, a job list with filters and keyboard shortcuts, *My jobs* to track
  applications, your profile, and an admin area for sources and the AI.
- Everything also works from the command line, so it can run on a schedule.

## How it works

```text
 career sites & job boards
          │  connectors (one per job system)
          ▼
 ingestion: dedupe · content hash · close missing jobs ──► SQLite / PostgreSQL
                                                                 │
 local LLM (Ollama): reads each new or changed job once ──► job facts (stored)
                                                                 │
 your profile (from your CV) ──────────► matching rules (code) ──► score + reasons
                                                                 │
                               FastAPI JSON API ──► React website · CLI
```

Scoring is split in two on purpose:

1. **Job facts (the model, once per job).** The model reads a posting without knowing who is asking and fills a
   fixed schema: kind of work, specialty, level and years asked, must-have and nice-to-have skills, remote or not,
   where you must live, required languages and a one-line summary. Small local models are good at stating facts
   and poor at inventing calibrated numbers, so they are only asked for facts.
2. **Matching (code, instant).** The facts are compared with your profile: skills (with aliases, so PostgreSQL
   covers "SQL"), level, location, languages, salary and the roles you want or avoid. A job two levels above you
   loses 35 points, a location you can't work from caps the score at 20, and pay below your expectation costs 15.

The model's work grows only with new jobs, and editing your profile re-scores every job in seconds without it.

## Try the demo

No Ollama and no fetching needed. The demo uses a separate `demo.db` with a made-up candidate and 23 made-up jobs
at 12 fictional companies, scored by the real matching rules.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd web && npm install && npm run build && cd ..
python -m app.web --demo             # open http://localhost:8000
```

Fetching and AI actions are switched off in demo mode.

## Setup

Requirements: **Python 3.12**, **Node.js 20+** (only to build the website) and **[Ollama](https://ollama.com)** for
the AI. On a GPU with 8 GB of memory the default model reads a job in about 3–8 seconds.

```bash
git clone https://github.com/Someoneeelsse/JobFinder.git
cd JobFinder
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                 # optional: change settings
cd web && npm install && npm run build && cd ..
ollama pull qwen3:8b                 # the default model, about 5 GB
```

The default database is SQLite (`job_hunter.db`); set `DATABASE_URL` to use PostgreSQL.

## Getting started

1. **Add companies.** Start the website with `python -m app.web`, open *Admin → Add companies* and pick from the
   catalog or type any company's name or careers URL. From the terminal: `python -m app.cli seed-known`.
2. **Fetch jobs:** `python -m app.cli fetch`. The first run takes a while; later runs only read what changed.
3. **Create your profile.** On the *Profile* page, drop your CV, check what was extracted and fill in *What you
   want* (countries, fields of work, expected salary). Or: `python -m app.cli profile-import cv.pdf`.
4. **Score jobs:** `python -m app.cli score --limit 50` to try it, then without a limit. Each job needs this once.
5. **Browse.** *For you* shows your best new matches; *Jobs* has everything, with filters.

To keep it current, run `python -m app.cli daily` every morning (fetch, industries, score and review), for example
from cron or Windows Task Scheduler.

## Command line

Run `python -m app.cli <command>`; add `--help` to any command for its options.

| Command | What it does |
| --- | --- |
| `fetch` | Fetch new jobs from every active company and board; `--until-done` repeats while boards have more to read |
| `fetch-company --company-id N` | Fetch one company |
| `score` | Read new or changed jobs with the model and match them; `--limit N`, `--only direct` |
| `review` | Second opinion on your best matches, with your CV |
| `industries` | Sort employers that have no industry yet |
| `daily` | `fetch`, `industries`, `score` and `review` in one go |
| `profile-import FILE` | Build your profile from a CV (PDF, TXT or MD) |
| `seed-known`, `list-known` | Add or show the built-in company catalog |
| `detect NAME_OR_URL` | Find a company's job system; `--add` to follow it |
| `import-list FILE.md` | Find job systems for a markdown list of companies |
| `discover` | Find the own career sites of employers seen on job boards |
| `find-boards` | Find company job boards in the Common Crawl index |
| `test-feed NAME` | Try a feed from `company_feeds.json` without saving anything |
| `list-companies`, `pause`, `resume`, `remove` | Manage the companies you follow |
| `backup`, `restore` | Pack the database and state into one zip, or restore it on another computer |

## Configuration

Settings come from environment variables or a `.env` file; `.env.example` lists them all. The ones you're most
likely to change:

| Setting | Default | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./job_hunter.db` | Any SQLAlchemy database URL |
| `OLLAMA_MODEL` | `qwen3:8b` | Model that reads jobs and CVs |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama server |
| `OLLAMA_NUM_CTX` | `8192` | Context window; must fit a job description |
| `SCORE_MAX_PER_RUN` | `2000` | Most jobs read in one `score` run |
| `REVIEW_MODEL` | the same model | A different, larger model for the second opinion |
| `WORKDAY_COUNTRIES` | empty (all) | Countries requested from Workday sites, e.g. `PL,DE`; fewer means faster fetches |
| `BOARDS_DIRECT_ONLY` | `true` | Skip agency and consultancy offers on job boards |
| `FETCH_CONCURRENCY` | `8` | Companies fetched at the same time |
| `SALARY_RATES` | `EUR=4.25,USD=3.90,…` | Exchange rates to PLN for comparing salaries |

### Outside Poland

JobFinder was built for a job search in Poland, and two things show it:

- **Salaries are compared in PLN.** Your expected salary is entered as PLN per month, gross on a permanent
  contract, and other currencies are converted with `SALARY_RATES`. Elsewhere, enter your expectation converted to
  PLN, keep the rates current, and set `SALARY_B2B_FACTOR=1` if contractor rates shouldn't be discounted (the
  default 0.8 reflects the extra tax and social insurance a Polish B2B contractor pays). Jobs without a stated
  salary are never marked down, so this only affects jobs that state one.
- **Two sources are Polish job boards** (JustJoin.it and SolidJobs). They're only used if you add them from the
  catalog; every other source works for any country.

Everything else, including countries, languages, locations and fields of work, is set per user on the *Profile*
page.

## Project structure

```text
app/
  connectors/      one module per job system: fetch and normalise listings
  services/        ingestion, search, profile, facts, matching, review, discovery, coverage
  api/             FastAPI JSON API and background tasks for the website
  cli.py           command line
  web.py           starts the API and serves the built website
  models.py        SQLAlchemy models
  schemas.py       Pydantic schemas, including the facts the model fills in
  llm.py           Ollama client with schema-constrained output and retries
  locations.py     free-text locations to countries
  fields.py, employers.py, salary.py, contracts.py, industries.py, duplicates.py
  catalog.py       built-in company catalog
  demo.py          demo database
web/src/
  pages/           For you, Jobs, My jobs, Profile, Companies (admin)
  components/      job card, job detail, filters, admin panels
  ui.tsx           shared components; design tokens in index.css
tests/             pytest suite; no network or model needed
eval/              scripts that measure how well a model reads postings
```

## Development

```bash
python -m pytest            # 260 tests, no network or Ollama needed
python -m app.web           # API and website on http://localhost:8000
cd web && npm run dev       # website with live reload on http://localhost:5173
```

GitHub Actions runs the tests and builds the website on every push.

## Backups

`python -m app.cli backup` packs the database and the state folder into one zip in `backups/`, and
`python -m app.cli restore <zip>` puts it in place on another computer. `--upload` and `--download` keep the zip on a
release of your own GitHub repository; this works only for a private repository, because the backup holds your CV
and every job.

## Use it responsibly

JobFinder reads public job listings for one person's own search. It sends requests to a site one at a time, backs
off when asked to and follows robots.txt on job boards. Respect each site's terms, don't run it as a scraping
service and don't republish what it collects. It has no sign-in, so run it on your own machine.

## License

[MIT](LICENSE)
