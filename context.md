# AI Developer Context: AutoTailor

This document provides architectural context and strict design constraints for AI coding agents (Cursor, Copilot, Gemini, etc.) interacting with this codebase. Read this before suggesting architectural changes or refactors.

## System Objective
AutoTailor is a headless, zero-touch job watcher and resume tailoring pipeline. It scrapes job boards, filters roles via regex, extracts missing technical keywords using an LLM, deterministically injects those keywords into a master resume, and renders a pixel-perfect ATS-friendly PDF.

## Core Architecture & Stack
- **Scraping:** Headless Chromium via `playwright`.
- **Filtering:** Pure Python regex and string matching (`src/filtering/eligibility.py`). Bans business/analyst roles, senior roles, and clearance-required roles.
- **Inference (job-search pipeline only):** `google-genai` SDK. Structured Pydantic output (`ResumePatch`) classifies the role and scores fit. Its keyword and project suggestions are treated as untrusted and filtered through the inventory.
- **Resume engine (Deterministic, no LLM):** `src/ai_tailor/`
  - `inventory.py` loads and cross-validates `config/skills.yaml` (the only allowed skills, each with evidence) and `config/projects.yaml` (fixed bullets + skill/topic tags).
  - `jd_matcher.py` finds inventory skills/topics in the JD with word-boundary regex, weighted by JD section.
  - `selector.py` picks projects (pins first, then IDF-weighted tag overlap, then `priority`), skills per line (pins, always, JD matches, defaults, within a character budget) and track.
  - `builder.py` replaces the `<!-- ID: SKILLS_* -->`, `SKILLS_CERT` and `PROJECTS_START` slots, then audits the result.
  - `patch_applier.apply_patch()` is the automated pipeline's entry point into the same engine.
- **Manual runs:** `src/manual.py` / `manual.sh`, with `Projects:` / `Skills:` pins, `Exclude Projects:` / `Exclude Skills:`, `--dry-run`, `--list`, `--batch DIR`, and a `.report.txt` next to every PDF (picks, gaps, ATS read-back via `src/renderer/ats_check.py`).
- **Bullet choice:** project bullets are picked per JD from `bullets_4` using `bullet_tags` (first bullet always kept); experience bullets in the base resume are only reordered, using `config/experience.yaml`.
- **Rendering:** Jinja2 interpolates `config/candidate_profile.yaml` into `templates/resume_template.html`. Playwright renders the HTML to PDF. `pypdf` enforces a strict 1-page limit.
- **Automation:** macOS `launchd` / `cron` scheduling with Discord webhook delivery.

## Strict Design Constraints (DO NOT VIOLATE)

### 1. Zero LLM Bullet Hallucination
**Rule:** The LLM is NEVER allowed to rewrite, rephrase, or generate project/experience bullet points, and NEVER decides what skills appear. 
**Rationale:** LLMs hallucinate experience to match job descriptions, destroying candidate integrity. Skills come only from `config/skills.yaml`; bullets only from `config/projects.yaml` and the base resume. Do not add code paths that put text on the resume from any other source, and keep `builder.audit()` passing.

### 2. Raw HTML/CSS for PDF Rendering
**Rule:** Do not attempt to revert the resume templates to pure Markdown.
**Rationale:** Standard Markdown parsers flatten columns and destroy the visual hierarchy required for a single-page ATS format (e.g., right-aligned dates opposite left-aligned companies). The templates MUST use raw HTML (`<div class="row">`, `<ul>`) and CSS Flexbox to guarantee layout retention when Playwright prints to PDF.

### 3. Strict 1-Page PDF Limit
**Rule:** The system must reject any PDF that exceeds 1 page.
**Rationale:** Resumes for new-grad and junior roles must strictly be one page. The pipeline will automatically discard any generated PDF where `pypdf` detects > 1 page.

## How to Customize (For the End User)
1. **Profile:** Duplicate `config/candidate_profile.example.yaml` to `config/candidate_profile.yaml` and fill in your details.
2. **Templates:** Duplicate `data/base_resumes/template_*.md` to `base_*.md` and update the bullets with your actual experience, preserving the `<!-- ID: SKILLS_* -->` tags.
3. **Sources:** Configure job board feeds and search parameters in `config/job_search.yaml`.
4. **Skills and projects:** Edit `config/skills.yaml` (with evidence) and `config/projects.yaml` (bullets + tags). Run `pytest` afterwards; the loader validates both files.