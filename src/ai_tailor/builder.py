"""
src/ai_tailor/builder.py
------------------------
Turns a ResumePlan into resume HTML by filling the base resume's marked slots:

  <!-- ID: SKILLS_LANG -->, <!-- ID: SKILLS_SWE -->, <!-- ID: SKILLS_AI_ML -->   skills lines
  <!-- ID: SKILLS_CERT -->                                                  certifications
  <!-- ID: PROJECTS_START -->                                               project blocks

Slots are replaced, never appended to. Every word placed comes verbatim from
config/skills.yaml or config/projects.yaml, and a final audit re-checks that.
"""

from __future__ import annotations

import html
import re

from src.ai_tailor.inventory import Inventory, ROW_IDS
from src.ai_tailor.selector import LAYOUTS, ResumePlan

PROJECTS_MARKER = "<!-- ID: PROJECTS_START -->"


class BuildError(ValueError):
    """Raised when the base resume is missing a slot or the output fails the audit."""


def _slot_pattern(slot_id: str) -> re.Pattern:
    # <div><!-- ID: SKILLS_LANG --> Python, C++</div>
    return re.compile(rf"(<!--\s*ID:\s*{slot_id}\s*-->)[^<]*(</div>)", re.IGNORECASE)


def _fill_slot(content: str, slot_id: str, text: str) -> str:
    pattern = _slot_pattern(slot_id)
    if not pattern.search(content):
        raise BuildError(f"Base resume is missing the <!-- ID: {slot_id} --> slot")
    return pattern.sub(lambda m: f"{m.group(1)} {text}{m.group(2)}", content, count=1)


def projects_html(plan: ResumePlan, inv: Inventory) -> str:
    blocks = []
    for choice in plan.projects:
        p = inv.projects[choice.id]
        items = "\n".join(f"  <li>{b}</li>" for b in p.bullets[choice.bullets])
        blocks.append(f"{p.header}\n<ul>\n{items}\n</ul>")
    return "\n".join(blocks)


def build_resume(base_content: str, plan: ResumePlan, inv: Inventory) -> str:
    content = base_content
    for rid in ROW_IDS:
        content = _fill_slot(content, rid, html.escape(", ".join(c.name for c in plan.skills[rid]), quote=False))
    content = _fill_slot(content, "SKILLS_CERT", inv.certifications[plan.track])

    if PROJECTS_MARKER not in content:
        raise BuildError(f"Base resume is missing {PROJECTS_MARKER}")
    pattern = re.compile(rf"({re.escape(PROJECTS_MARKER)}).*?(?=\n<h2|\Z)", re.DOTALL)
    block = projects_html(plan, inv)
    content = pattern.sub(lambda m: f"{m.group(1)}\n{block}\n", content, count=1)

    audit(content, plan, inv)
    return content


def audit(content: str, plan: ResumePlan, inv: Inventory) -> None:
    """Re-read the built HTML and confirm nothing outside the inventory got in."""
    problems: list[str] = []
    for rid in ROW_IDS:
        m = _slot_pattern(rid).search(content)
        text = html.unescape(re.sub(r"<!--.*?-->", "", m.group(0))).replace("</div>", "").strip()
        names = [s.strip() for s in text.split(",") if s.strip()]
        for name in names:
            if name not in inv.skills:
                problems.append(f"{rid}: '{name}' is not in the skills inventory")
            elif inv.skills[name].row != rid:
                problems.append(f"{rid}: '{name}' belongs on {inv.skills[name].row}")
        if len(", ".join(names)) > inv.rows[rid].max_chars:
            problems.append(f"{rid}: line is longer than {inv.rows[rid].max_chars} characters")
        if len(names) != len(set(names)):
            problems.append(f"{rid}: duplicate skills")

    section = content.split(PROJECTS_MARKER, 1)[1]
    section = re.split(r"\n<h2", section, maxsplit=1)[0]
    allowed = {b for p in inv.projects.values() for b in p.bullets[4]}
    for li in re.findall(r"<li>(.*?)</li>", section, re.DOTALL):
        if li.strip() not in allowed:
            problems.append(f"project bullet not in projects.yaml: {li.strip()[:80]}")
    expected = sum(LAYOUTS[len(plan.projects)])
    if len(re.findall(r"<li>", section)) != expected:
        problems.append(f"projects section must have exactly {expected} bullets")

    if problems:
        raise BuildError("Built resume failed the audit:\n  - " + "\n  - ".join(problems))


def format_report(plan: ResumePlan, inv: Inventory, company: str = "", title: str = "") -> str:
    """Plain-text explanation of every choice, saved next to the PDF."""
    lines: list[str] = []
    if company or title:
        lines.append(f"{company} | {title}".strip(" |"))
        lines.append("")
    lines.append(f"Track: {plan.track} ({plan.track_reason})")
    lines.append(f"Certifications: {inv.certifications[plan.track]}")
    lines.append("")
    lines.append("Projects:")
    for c in plan.projects:
        matched = f"  matched: {', '.join(c.matched)}" if c.matched else ""
        lines.append(f"  {c.id:<14} {c.bullets} bullets  score {c.score:>6.2f}  {c.reason}{matched}")
    others = sorted(((s, pid) for pid, s in plan.project_scores.items()
                     if pid not in {c.id for c in plan.projects}), reverse=True)
    if others:
        lines.append("  not used: " + ", ".join(f"{pid} ({s:.2f})" for s, pid in others))
    lines.append("")
    lines.append("Skills:")
    for rid, row in inv.rows.items():
        text = ", ".join(c.name for c in plan.skills[rid])
        lines.append(f"  {row.label} ({len(text)}/{row.max_chars} chars): {text}")
        tagged = [f"{c.name} [{c.reason}]" for c in plan.skills[rid] if c.reason != "default"]
        if tagged:
            lines.append(f"    why: {', '.join(tagged)}")
    if plan.dropped_skills:
        lines.append("  left out: " + ", ".join(f"{n} ({why})" for n, why in plan.dropped_skills))
    lines.append("")
    if plan.match.skills or plan.match.topics:
        lines.append("JD matches (score, from line):")
        hits = sorted([*plan.match.skills.values(), *plan.match.topics.values()], key=lambda h: (-h.score, h.name))
        for h in hits:
            label = h.name if h.kind == "skill" else f"#{h.name}"
            lines.append(f"  {label:<18} {h.score:>4.2f}  \"{h.evidence_line}\"")
    else:
        lines.append("JD matches: none")
    if plan.notes:
        lines.append("")
        lines.append("Notes:")
        lines.extend(f"  - {n}" for n in plan.notes)
    return "\n".join(lines) + "\n"
