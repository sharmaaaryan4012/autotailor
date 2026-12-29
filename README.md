# AutoTailor

A zero-touch, deterministic job watcher and resume tailoring pipeline for AI Engineering and Data Science roles.

[Quickstart](#quickstart) · [AI Agent Context](#using-with-ai-coding-agents) · [Repository Structure](#repository-structure) · [System Architecture](#system-architecture) · [Customization Guide](#customization-guide) · [Background Automation](#background-automation)

---

## Overview

Job seeking in technical sectors—specifically AI Engineering, MLOps, and Data Science—demands rapid responses to newly published postings and precise keyword alignment for Applicant Tracking Systems (ATS). However, existing automated application and tailoring tools overwhelmingly depend on generative end-to-end Large Language Model (LLM) rewrites.

This conventional approach suffers from two fundamental engineering flaws:
1. **Hallucination and Experience Drift**: When prompted to adjust resume bullet points, LLMs frequently invent frameworks, exaggerate metrics, fabricate project scopes, or warp candidate experience, creating substantial liabilities during technical interviews.
2. **Layout and ATS Incompatibility**: Converting markdown or LLM output into PDFs breaks strict single-page constraints, damages Flexbox/grid layouts, and generates unparseable artifact tags that fail automated resume screeners.

**AutoTailor** eliminates both failure modes through architectural separation of concerns. Resume content is built deterministically from two curated files: a skills inventory (`config/skills.yaml`, every skill backed by a project or job) and a project bank (`config/projects.yaml`, fixed bullets). A rule-based matcher scores the job description against them, picks projects and skills, and the result is rendered from raw HTML/CSS in headless Playwright Chromium. Job selection is rule-based too: listings come from public job feeds and the Greenhouse / Lever / Ashby boards of the companies in `config/companies.yaml`, pass regex eligibility gates, and are ranked by a transparent fit score built from the same skills inventory. No LLM is needed anywhere in the default path.

---

## Using with AI Coding Agents

If you are customizing, building, or refactoring this pipeline using AI coding assistants (Cursor, Windsurf, Claude Code, GitHub Copilot, Gemini CLI, or Antigravity), point your agent to [`context.md`](context.md):

> **Prompt for your AI Agent:**  
> *"Please read `context.md` before making any changes. Adhere strictly to the three architectural invariants: zero LLM bullet rewriting, raw HTML/CSS flexbox for PDF rendering, and strict 1-page PDF enforcement."*

[`context.md`](context.md) provides AI tools with immediate architectural guardrails, component maps, and safe customization steps so they don't break the deterministic engine.

---

## Key Results and Differentiators

- **0% Hallucination Rate**: Only skills listed in `config/skills.yaml` can appear, and bullets come verbatim from `config/projects.yaml`. A post-build audit re-checks both.
- **100% Structural Fidelity**: Playwright renders raw HTML/CSS directly to PDF. Right-aligned dates, dual-column headers, and flexbox grids remain intact without markdown parsing artifacts.
- **Strict 1-Page PDF Invariant**: `pypdf` validates the rendered page count. Any overflow (>1 page) is instantly purged and logged.
- **Automated Work-Authorization Gating**: Pre-inference regex checks drop security-clearance or US-citizen-only roles before spending API tokens.
- **Deterministic Selection**: JD mentions are weighted by section (requirements over nice-to-haves, About Us ignored); projects are ranked by IDF-weighted overlap with their skill and topic tags. Same input, same resume, with a report explaining every pick.
- **Zero Cloud Costs**: Runs entirely on macOS `launchd` / `cron` with Google AI Studio free tier and Discord webhooks.

---

## Repository Structure

```
autotailor/
├── context.md                          # AI Developer Context & strict design constraints
├── run.sh                              # Background runner script for cron/launchd
├── manual.sh                           # Shortcut for on-demand JD tailoring
├── requirements.txt                    # Python dependencies
│
├── config/
│   ├── candidate_profile.example.yaml  # Tracked template for your personal details
│   ├── candidate_profile.yaml          # Local, gitignored personal candidate profile
│   ├── skills.yaml                     # Skills inventory: the only skills that can appear
│   ├── projects.yaml                   # Project bank: fixed bullets + skill/topic/bullet tags
│   ├── experience.yaml                 # Tags for experience bullets (reordering only) + optional roles
│   ├── job_search.yaml                 # Multi-feed job board sources & queries
│   └── companies.yaml                  # Companies read from Greenhouse / Lever / Ashby
│
├── templates/
│   └── resume_template.html            # Master ATS-friendly HTML/CSS layout (Flexbox)
│
├── data/
│   ├── base_resumes/
│   │   ├── template_ai_engineer.md     # Open-source starter AI Engineering resume
│   │   ├── template_data_science.md    # Open-source starter Data Science resume
│   │   ├── base_ai_engineer.md         # (Optional) Your personal AI resume (.gitignore'd)
│   │   └── base_data_science.md        # (Optional) Your personal DS resume (.gitignore'd)
│   ├── watch_state.json                # SHA-256 deduplication database (.gitignore'd)
│   └── output/                         # Generated 1-page PDFs (.gitignore'd)
│
├── src/
│   ├── main.py                         # 5-stage automated scraping & delivery loop
│   ├── manual.py                       # CLI for single-job tailoring & testing
│   ├── ai_tailor/
│   │   ├── inventory.py                # Loads + validates skills.yaml and projects.yaml
│   │   ├── jd_matcher.py               # Rule-based JD matcher (section-weighted, word-boundary)
│   │   ├── selector.py                 # Picks projects, skills and track; honours pins
│   │   ├── builder.py                  # Fills resume slots, audits output, writes the report
│   │   ├── patch_applier.py            # Entry point for the automated pipeline (uses the above)
│   │   └── gemini_client.py            # Role classifier for the job-search pipeline
│   ├── filtering/
│   │   └── eligibility.py              # Regex work-auth, clearance & title filtering
│   ├── renderer/
│   │   └── pdf_generator.py            # Jinja2 template renderer & Playwright PDF printer
│   ├── scraper/
│   │   ├── adapters.py                 # Multi-source scrapers (Simplify, SpeedyApply, Zapply, SmartRecruiters)
│   │   └── state_manager.py            # Persistent SHA-256 fingerprint ledger
│   └── delivery/
│       └── discord_webhook.py          # Discord rich embed & PDF dispatch
│
└── docs/
    ├── architecture.md                 # In-depth architectural breakdown
    ├── automation.md                   # Complete macOS launchd / cron scheduling guide
    └── decisions.md                    # Architectural Decision Records (ADRs)
```

---

## System Architecture

```mermaid
flowchart TB
    subgraph IngestionPlane["1. Ingestion & Pre-Filtering Plane"]
        Simplify["Simplify Feed (New Grad Stream)"]
        Speedy["SpeedyApply Feed (AI/ML Stream)"]
        Zapply["Zapply Feed (Data Science Stream)"]
        SmartRec["SmartRecruiters API (Direct ATS Queries)"]
        Boards["Greenhouse / Lever / Ashby Boards (config/companies.yaml)"]
        
        Dedup["SHA-256 Deduplication Ledger (watch_state.json)"]
        Gate["Regex Work-Auth Gate (Clearance / Citizenship / Sponsorship)"]
        PlaywrightDOM["Playwright DOM Extractor (Headless Chromium JD Resolution)"]

        Simplify --> Dedup
        Speedy --> Dedup
        Zapply --> Dedup
        SmartRec --> Dedup
        Boards --> Dedup
        Dedup --> Gate
        Gate -->|"Eligible (PASS / REVIEW)"| PlaywrightDOM
    end

    subgraph InferencePlane["2. Rule-Based Scoring & Deterministic Resume Engine"]
        Fit["Fit Score (coverage, depth, project match, title)"]
        Rank{"Rank: top 7 per run, 14 per day"}
        Inventory["Skills Inventory + Project Bank (skills.yaml, projects.yaml)"]
        Patcher["Resume Engine (select projects, bullets, skills; audit)"]

        PlaywrightDOM --> Fit
        Fit --> Rank
        Rank --> Patcher
        Inventory --> Patcher
    end

    subgraph DeliveryPlane["3. Document Rendering & Delivery Plane"]
        Profile["Candidate Profile (config/candidate_profile.yaml)"]
        HTMLTemplate["ATS HTML/CSS Master Template (templates/resume_template.html)"]
        PDFPrint["Playwright PDF Engine (A4 Flexbox Print)"]
        Verifier{"pypdf Single-Page Check"}
        Discord["Discord Webhook Alert (Rich Embed + PDF)"]
        LocalExport["Local Filesystem Sync (Optional Cloud Export)"]
        Discard["Purge & Log Overflow (>1 Page)"]
        
        Patcher --> PDFPrint
        Profile --> PDFPrint
        HTMLTemplate --> PDFPrint
        PDFPrint --> Verifier
        Verifier -->|"Page Count == 1"| Discord
        Verifier -->|"Page Count == 1"| LocalExport
        Verifier -->|"Page Count > 1"| Discard
    end
```

---

## Quickstart

### 1. Clone and Install Dependencies

```bash
git clone https://github.com/sharmaaaryan4012/autotailor.git
cd autotailor

# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install Python requirements
pip install -r requirements.txt

# Install headless Chromium for PDF rendering
playwright install chromium
```

### 2. Configure Environment Variables

```bash
cp .env.example .env
```

Open `.env` and set:
- `GEMINI_API_KEY`: Get a free API key at [Google AI Studio](https://aistudio.google.com/app/apikey).
- `DISCORD_WEBHOOK_URL`: In Discord, navigate to **Channel Settings > Integrations > Webhooks > New Webhook**.
- *(Optional)* `RESUME_EXPORT_DIR`: Local path to copy generated PDFs into (e.g., Google Drive or Dropbox directory).

### 3. Configure Candidate Profile

AutoTailor decouples personal info from resume markup so private details are never committed to version control:

```bash
cp config/candidate_profile.example.yaml config/candidate_profile.yaml
```

Edit `config/candidate_profile.yaml` with your actual name, phone, email, universities, degrees, and project titles. 

> [!NOTE]
> `config/candidate_profile.yaml` is pre-configured in `.gitignore`. Your personal data will never be committed or leaked to public repositories.

### 4. Run a Smoke Test (Zero API Quota Spent)

Verify scraping feeds, deduplication, and regex filtering without making LLM calls or rendering PDFs:

```bash
python3 -m src.main --dry-run --limit 3
```

The console will show feeds being parsed, already-seen entries skipped, and eligible listings logged.

---

## Customization Guide

### 1. Customizing Resume Content
Copy `data/base_resumes/template_master.md` to `data/base_resumes/base_master.md` (gitignored) and fill in your education and experience. Keep these slots intact; the builder replaces their contents:
- `<!-- ID: SKILLS_LANG -->`, `<!-- ID: SKILLS_SWE -->`, `<!-- ID: SKILLS_AI_ML -->`: the three skills lines
- `<!-- ID: SKILLS_CERT -->`: certifications (chosen by track)
- `<!-- ID: PROJECTS_START -->`: everything below it is replaced by the selected projects

Projects live in `config/projects.yaml`. Each has a `header`, `bullets_4`, `bullets_3` and `bullets_2` (each a subset of the larger set), plus `skills:` and `topics:` tags used for matching. `priority:` at the top sets the tie-break and default order.

### 2. The Skills Inventory
`config/skills.yaml` is the only source of skills. Each entry has its line (`row`), JD `aliases`, and `evidence` (project or job IDs). To add a skill, add it there with honest evidence; nothing else needs to change. `rows:` sets each line's always-on skills, default fill and character budget. `topics:` are JD phrases (e.g. "distributed systems") that only steer project choice and are never printed.

Loading validates everything: unknown evidence, unknown tags, duplicate aliases, bad bullet subsets and rows that list the wrong skills all stop the run with a clear message.

### 3. Tuning Job Sources and Search Queries
Job feeds and filters are centrally managed in [`config/job_search.yaml`](config/job_search.yaml):
- **Enable or Disable Feeds**: Toggle `simplify`, `speedyapply_ai`, `zapply_ds`, or `smartrecruiters`.
- **Query Lists**: Add custom keywords for direct SmartRecruiters API queries.
- **Max Age**: Filter out listings older than `N` days (default: 14 days).

### 4. Customizing Visa and Citizenship Filters
Regex filters in [`src/filtering/eligibility.py`](src/filtering/eligibility.py) hard-reject listings containing:
- Security clearance terms (`top secret`, `polygraph`, `ts/sci`).
- Explicit non-sponsorship statements (`no sponsorship now or in the future`).
- Citizen-only mandates (`must be a u.s. citizen`).
- Excluded companies (e.g., companies where you have already reached application limits).

---

## Usage Modes

### Mode A: Automated Multi-Source Pipeline
Runs the complete 5-stage loop across all enabled feeds. The easiest way is `run.sh` (`./run.sh help` for the menu):

```bash
./run.sh status            # schedule + last run summary
./run.sh live --dry-run    # see what a run would pick up, no side effects
./run.sh live              # real run, printed to the terminal and data/cron.log
```

Or call the module directly:

```bash
# Process up to 25 eligible listings
python3 -m src.main --limit 25

# Dry run: Test scraping and eligibility logic without LLM/PDF overhead
python3 -m src.main --dry-run --limit 10
```

### Mode B: On-Demand Manual Tailoring
Tailor a resume for any specific job description in seconds:

#### Option 1: Using `manual_input.txt`
1. Copy `manual_input.example.txt` to `manual_input.txt` (or run `./manual.sh` once to create it).
2. Optionally fill in headers, then paste the job description below `---`:
   ```text
   Company: Acme
   Role: ML Engineer
   Projects: QROUTE, Howdy        # 1 to 3 to force; the rest are picked from the JD
   Skills: Swift, Go            # put first on their lines; must exist in skills.yaml
   Exclude Projects: PacketLens # keep off this resume
   Exclude Skills: R
   Add Experience: Deloitte     # force an optional role on (Exclude Experience: keeps it off)
   Project Count: 2             # 3 = 4+3+2 bullets (default), 2 = 4+4 (3+3 next to an optional role)
   Order: recent                # relevance (best match first, default) or recent (newest first)
   Track: ai                    # ai or ds, only changes certifications; blank = automatic
   ---
   <job description>
   ```
3. Run:
   ```bash
   ./manual.sh             # build the PDF (+ .report.txt explaining every pick)
   ./manual.sh --dry-run   # show the picks without rendering
   ./manual.sh --list      # valid project IDs and skills
   ./manual.sh --batch jobs/ --no-discord   # one PDF + report per .txt file in jobs/
   ```

What the engine does for each JD:
- **Projects**: pins first, then the best tag overlap with the JD (rare skills count more than common ones). Shown best match first; near-ties (within 10%) go to live sites, then newer projects. `Order: recent` shows newest first instead.
- **Bullets**: each project's first bullet always shows; the other slots go to the bullets whose `bullet_tags` best match the JD. With no JD you get the hand-picked `bullets_2`/`bullets_3`.
- **Experience**: never trimmed or reworded. Within each role the first bullet stays first and JD-relevant ones move up (tags in `config/experience.yaml`).
- **Optional roles** (`optional_roles` in `config/experience.yaml`, e.g. the Deloitte audit internship): off by default. One goes on, at the top of Experience, when the job title has one of its `title_keywords` or its JD `topics` score at least `min_score` (2.0 = one requirement-level mention). Its lines come out of the projects section, so the resume drops to 2 projects at 3+3 bullets; pinning 3 projects leaves it off. The report says why it is on or off.
- **Skills**: pins, always-on skills, JD matches, then defaults, within each line's character budget.
- **Report** (`<pdf>.report.txt`): every pick and why, a **gap list** of tools the JD asks for that you don't claim (from `not_claimed` in `skills.yaml`), and an **ATS read-back** that extracts the PDF's text and links to confirm every skill, project name and link survived.

A pin that can't be honoured (unknown project, skill not in the inventory, pinned skills too long for their line) stops the run with an error instead of guessing.

#### Option 2: Direct CLI
```bash
python3 -m src.manual -c "Acme" -t "AI Engineer" --jd-file jd.txt --projects toudm,skyripple --skills "PyTorch, AWS"
python3 -m src.manual -c "Acme" -t "iOS Engineer" --projects dex --no-discord -o output.pdf
```

Manual runs make no LLM calls, except to fill in a blank Company/Role for the file name (`--no-llm` turns that off).

---

## Background Automation

To run AutoTailor autonomously on macOS (e.g., twice daily or every few hours):

1. AutoTailor includes a pre-configured shell runner: [`run.sh`](run.sh).
2. Schedule it via macOS `launchd` or `cron`.
3. Detailed setup instructions, sample launchd `.plist` definitions, and logging setups are documented in [`docs/automation.md`](docs/automation.md).

Monitor background execution:
```bash
tail -f data/cron.log
tail -f data/pipeline.log
```

---

## Architectural Invariants

| Invariant | Implementation | Rationale |
| :--- | :--- | :--- |
| **0% LLM Bullet Hallucination** | Skills come only from `config/skills.yaml` and bullets only from `config/projects.yaml`; `builder.audit()` re-checks the built HTML. LLM suggestions are filtered through the inventory. | LLMs hallucinate frameworks and exaggerate project scopes. Technical interviewers quickly identify fabricated bullet points. |
| **Raw HTML/CSS Rendering** | Headless Playwright Chromium prints HTML with CSS Flexbox directly to A4. | Markdown parsers break two-column alignment (e.g., title on left, date on right) and tabular layout. |
| **Strict 1-Page Enforcement** | `pypdf` inspects page count; deletes any file with `page_count > 1`. Playwright also rejects any line that runs past the right margin. | Multi-page resumes for entry-level / new-grad candidates get rejected by recruiters. |
| **Air-Gapped Personal Data** | Jinja2 templates separate `candidate_profile.yaml` and `base_*.md` into `.gitignore`. | Your name, phone, email, and GPA are never leaked to public repositories. |

---

## Troubleshooting and FAQ

<details>
<summary><strong>Playwright Error: Executable doesn't exist</strong></summary>

Run the following command in your virtual environment to download the Chromium binary:
```bash
playwright install chromium
```
</details>

<details>
<summary><strong>My PDF was deleted due to overflow (>1 page)</strong></summary>

AutoTailor strictly rejects multi-page resumes:
1. Check `data/base_resumes/base_*.md` and reduce bullet point lengths.
2. In `templates/resume_template.html`, you can slightly reduce `margin` (e.g., from `0.4in` to `0.35in`) or `font-size` (from `10.5pt` to `10pt`).
</details>

<details>
<summary><strong>How do I add custom job boards?</strong></summary>

Add a new adapter class in `src/scraper/adapters.py` inheriting standard `JobListing` dataclasses and register it in `fetch_all_sources()`.
</details>

<details>
<summary><strong>Is my personal information protected when I push to GitHub?</strong></summary>

Yes. `.gitignore` explicitly excludes:
- `config/candidate_profile.yaml` (your personal details)
- `data/base_resumes/base_*.md` (your personal resume bullets)
- `.env` (your API keys and Discord webhooks)
- `data/watch_state.json` (your seen jobs history)
- `data/output/` and all `*.pdf` files
</details>

---

## License

MIT License. Contributions and PRs welcome!
