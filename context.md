# Agent Context: AutoTailor

Read this whole file before running, debugging or changing anything in this repo. It is written for coding agents (Antigravity, Claude Code, Cursor, Copilot) helping the owner run and fix AutoTailor.

## What AutoTailor does
Two jobs, sharing one resume engine:
1. **Watcher (automated):** twice a day it pulls new-grad listings from job feeds, filters them, tailors a one-page resume for each good one and posts the PDF to Discord. Entry: `./run.sh` -> `src/main.py`.
2. **Manual tailoring:** the owner pastes a job description into `manual_input.txt` and gets a tailored PDF plus a report. Entry: `./manual.sh` -> `src/manual.py`.

Both job selection and resume content are decided **deterministically, without an LLM**. Gemini is optional: `--gemini` adds an extra relevance check in the watcher, and manual runs use it only to guess a blank Company/Role for the file name.

## How to run it

| Task | Command |
| :--- | :--- |
| Help menus | `./run.sh help`, `./manual.sh help` |
| Is the schedule loaded? What did the last run do? | `./run.sh status`, full shortlist: `./run.sh report` |
| Watch the log | `./run.sh logs` |
| Test the watcher without side effects | `./run.sh live --dry-run` (no Gemini, PDFs, Discord or state save) |
| Real watcher run, visible in the terminal | `./run.sh live` |
| One feed only | `./run.sh live --source simplify` |
| Tailor for one JD | put headers + JD in `manual_input.txt`, then `./manual.sh` |
| See picks without making a PDF | `./manual.sh --dry-run` |
| Valid project IDs and skills | `./manual.sh list` |
| Validate config after any edit (YAML agreement, slots, one-line bullets, page fit) | `./manual.sh check` |
| A folder of JDs | `./manual.sh --batch jobs/ --no-discord` |
| Tests | `.venv/bin/python -m pytest -q` (engine tests use the sample config in `tests/fixtures/`; `tests/test_config.py` checks the real config) |

Always use `.venv/bin/python` (the scripts do this automatically).

## Schedule
- launchd agent `~/Library/LaunchAgents/com.aaryan.autotailor.plist`, label `com.aaryan.autotailor`.
- Runs `/Users/aaryan/recruiting/run.sh` (a symlink to this repo) every day at **10:00 and 22:00**.
- `run.sh` passes `--limit 75 --max-delivered 7 --max-per-day 14`: at most **7 resumes per run, 14 per calendar day** (counted in `data/watch_state.json` -> `deliveries`, so extra manual `./run.sh` runs can't exceed it).
- Reload after editing the plist:
  `launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.aaryan.autotailor.plist; launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.aaryan.autotailor.plist`
- Logs: `data/cron.log` (each run), `data/pipeline.log`, launchd's own output in `/tmp/autotailor_launchd.{log,err}`.

## Watcher flow (`src/main.py`)
1. **Scrape** (`src/scraper/adapters.py`): feeds enabled in `config/job_search.yaml` (Simplify, SpeedyApply, Zapply, SmartRecruiters, Raydar) plus `company_boards`: the public Greenhouse / Lever / Ashby APIs for every company in `config/companies.yaml` (`src/scraper/ats_boards.py`, ~100 boards, ~15 s), plus `university_boards`: the Northwestern (PeopleSoft) and UIUC (Cornerstone) staff boards (`src/scraper/university_boards.py`, 30-day window). Interleaved and de-duplicated.
2. **Cheap gates**: excluded companies, already seen, non-US, feed flags, ineligible titles (senior, intern, PhD, research, non-tech).
3. **Score** the most promising `--max-scored` (default 40, best title first): fetch the JD (API text, Greenhouse detail API, or Playwright), apply `src/filtering/eligibility.py` hard rejects (clearance, citizenship, no sponsorship, 3+ years, PhD-only), then `src/filtering/fit.py` gives a 0-100 rule-based fit: coverage of the JD's named tools (35%), matched-skill depth (20%), best project match (20%), title and entry-level signals (25%), +5 if the JD says new grad, -10 for "2+ years".
4. **Deliver** the top scorers at or above the cutoff (`--min-fit`, `MIN_FIT_SCORE`, default 60), within the per-run and per-day budget: resume built by the deterministic engine, rendered, ATS-checked, posted to Discord with fit breakdown, matched skills, gaps and projects used. A report lands next to each PDF.
5. Below-cutoff listings are marked seen (LOW_SCORE). Good listings that only missed the budget stay unseen and compete again next run. A listing is marked seen only after Discord accepts it.
6. `data/last_run_report.txt`: per-source counts, rejection reasons, and the ranked shortlist with scores. `./run.sh report` prints it.

## Resume engine (`src/ai_tailor/`, deterministic)
- `inventory.py`: loads and cross-validates `config/skills.yaml` (the only skills that may appear, each with `evidence`), `config/projects.yaml` (fixed bullets + `skills`/`topics`/`bullet_tags`) and `config/experience.yaml` (tags for experience bullets, plus `optional_roles` such as Deloitte that go on only when the job calls for them).
- `jd_matcher.py`: finds inventory skills/topics in the JD with word-boundary regex, weighted by JD section (requirements 2.0, responsibilities 1.5, other/preferred 1.0, About Us/benefits ignored). Also lists unclaimed tools (`not_claimed`) as gaps.
- `selector.py`: projects = pins, then IDF-weighted tag overlap, then `priority`; 3 projects by default (4+3+2 bullets = 12 lines, which fills the page) or 2 if asked (4+4). Shown best match first; near-ties (within 10%, or all-zero when the JD matches nothing) go to live sites, then the newest end date (`Present` counts newest), then `priority`. Manual `Order: recent` keeps the picks and bullet counts but shows newest first. Within a project the first bullet always shows and other slots go to the best-matching bullets. Skills per line = pins, always-on, JD matches, defaults, within `max_chars`. Optional roles go on when the title matches `title_keywords` or the JD's trigger topics (audit, finance, business_automation) score >= `min_score`; their lines come out of the 12-line project budget (Deloitte: 2 projects at 3+3). Pins or `Project Count: 3` win over an auto-picked role.
- `builder.py`: fills the `<!-- ID: SKILLS_* -->`, `SKILLS_CERT` and `PROJECTS_START` slots of the base resume, puts chosen optional roles at the top of Experience, reorders experience bullets within each role (never removes or rewords), then `audit()` re-checks everything came from the config files.
- `src/renderer/pdf_generator.py`: Playwright prints A4; rejects >1 page and any line that runs past the right margin. `src/renderer/ats_check.py` reads the PDF back to confirm skills, project names and links survived.

Base resume: `data/base_resumes/base_master.md` (personal, gitignored), falling back to `template_master.md`. Profile: `config/candidate_profile.yaml` (gitignored).

## Strict rules (DO NOT VIOLATE)
1. **No invented resume content.** An LLM must never write, rephrase or choose bullet text or skills. Skills come only from `config/skills.yaml`; bullets only from `config/projects.yaml` and the base resume. Keep `builder.audit()` passing.
2. **Facts come from the write-ups.** Project facts and numbers must be backed by the dossiers in `~/Desktop/Projects/project-docs`. Do not add a skill to `skills.yaml` without real `evidence`, and do not change a bullet's numbers without a source there.
3. **Raw HTML/CSS rendering.** Do not convert templates to Markdown.
4. **One page.** Never relax the 1-page or right-margin checks to make a resume "fit"; shorten or swap content instead.
5. **Bullet length.** Project bullets are about 106-115 characters so each fits on one line. `bullets_2` must be a subset of `bullets_3`, and `bullets_3` of `bullets_4`.
6. **Git.** Commits are authored as `Aaryan Sharma <87175338+sharmaaaryan4012@users.noreply.github.com>`, with plain messages and no AI attribution. Ask the owner before pushing.
7. **Never commit secrets or personal files:** `.env`, `config/candidate_profile.yaml`, `data/base_resumes/base_*.md`, `manual_input.txt`, `data/output/`, `data/watch_state.json`.

## Troubleshooting

| Symptom | Likely cause | Fix |
| :--- | :--- | :--- |
| `./run.sh status` says NOT LOADED | launchd agent unloaded (reboot, edit) | Run the bootstrap command under Schedule |
| Runs send fewer than 7 | Not enough new listings scored at or above the cutoff | `./run.sh report` shows the shortlist and why others were rejected. Options: add companies to `config/companies.yaml`, raise `max_age_days`, or lower `--min-fit`. Don't delete `watch_state.json` (it would re-post old jobs) |
| `Company boards that failed to load: ...` | A company changed ATS or board ID | Check its careers page and fix or remove the entry in `config/companies.yaml` |
| Daily budget is 0 | 14 already sent today | Expected; it resets at local midnight |
| Roles rejected for sponsorship/clearance you don't care about | Eligibility switches | `eligibility:` block in `config/job_search.yaml` |
| `Executable doesn't exist` / Playwright errors | Chromium missing in the venv | `.venv/bin/python -m playwright install chromium` |
| `GEMINI_API_KEY is not set` or 429/quota errors | `.env` missing key, or free-tier limit hit | Check `.env`; quota resets daily. Manual runs work with `--no-llm` |
| `Resume inventory is inconsistent: ...` | A typo or bad tag in `skills.yaml` / `projects.yaml` / `experience.yaml` | The message names the exact entry; fix it and run `pytest` |
| `'X' is not in config/skills.yaml` | A pinned skill isn't in the inventory | Only add it to `skills.yaml` if the owner really has it, with evidence |
| `PDF rendering failed or went over 1 page` / `Lines run past the right margin` | Content too long (usually a new bullet or skill) | Shorten the bullet in `projects.yaml` or lower that line's `max_chars`; do not loosen the check |
| `ATS read-back: PROBLEMS` in a report | Text or a link didn't survive the PDF | Check the named item in the PDF; usually an unusual character in a bullet |
| `Built resume failed the audit` | Base resume slot missing or edited | Make sure `base_master.md` still has all `<!-- ID: ... -->` slots |
| Discord didn't get anything | `DISCORD_WEBHOOK_URL` missing/invalid | Check `.env`; the PDF is still in `data/output/` |
| A run seems stuck | A JD page didn't load | Sockets time out after 45 s; check `data/cron.log` for the last listing |

When debugging, start with `./run.sh status`, then `./run.sh live --dry-run`, then read `data/cron.log`. Run `pytest` after any change to config or code.

## Key files
- `run.sh`, `manual.sh`: entry points with `help` menus.
- `config/job_search.yaml`: feeds, max age, title/eligibility patterns, excluded companies.
- `config/companies.yaml`: companies read directly from Greenhouse / Lever / Ashby.
- `src/filtering/fit.py`: the fit score. `src/scraper/ats_boards.py`: the company-board fetchers.
- `config/skills.yaml`, `config/projects.yaml`, `config/experience.yaml`: resume content and tags.
- `docs/automation.md`: launchd setup. `docs/decisions.md`: architecture decisions (ADR-005 covers the resume engine).
