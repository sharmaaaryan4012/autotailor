import re
from pathlib import Path

import pytest

from src.ai_tailor.builder import build_resume, format_report
from src.ai_tailor.inventory import load_inventory
from src.ai_tailor.jd_matcher import JDMatcher
from src.ai_tailor.patch_applier import apply_patch
from src.ai_tailor.selector import SelectionError, plan_resume
from src.manual import parse_input_text

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "data" / "base_resumes" / "template_master.md"


@pytest.fixture(scope="module")
def inv():
    return load_inventory()


@pytest.fixture(scope="module")
def matcher(inv):
    return JDMatcher(inv)


# ── inventory ────────────────────────────────────────────────────────────────

def test_inventory_loads_and_every_project_is_tagged(inv):
    assert len(inv.projects) >= 9
    for p in inv.projects.values():
        assert p.skills, f"{p.id} has no skill tags"
        assert p.topics, f"{p.id} has no topic tags"


def test_resolve_aliases_and_project_names(inv):
    assert inv.resolve_skill("sklearn").name == "scikit-learn"
    assert inv.resolve_skill("postgres").name == "PostgreSQL"
    assert inv.resolve_skill("golang").name == "Go"
    assert inv.resolve_skill("Kubernetes") is None
    assert inv.resolve_project("India Unpacked").id == "INDIAUNPACKED"
    assert inv.resolve_project("qroute").id == "QROUTE"


# ── matcher ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,absent", [
    ("We use Google Cloud and go fast", "Go"),
    ("Our R&D team", "R"),
    ("Strong JavaScript skills", "Java"),
    ("Respond swiftly to incidents", "Swift"),
    ("react to customer feedback", "React"),
])
def test_matcher_avoids_false_positives(matcher, text, absent):
    assert absent not in matcher.match(text).skills


@pytest.mark.parametrize("text,present", [
    ("Experience with C++ and Go.", "C++"),
    ("Experience with C++ and Go.", "Go"),
    ("Python or R.", "R"),
    ("Build UIs in React and Next.js", "Next.js"),
    ("JavaScript/TypeScript", "TypeScript"),
    ("Use sklearn daily", "scikit-learn"),
    ("PyTorch-based training", "PyTorch"),
])
def test_matcher_finds_real_mentions(matcher, text, present):
    assert present in matcher.match(text).skills


def test_matcher_weights_sections(matcher):
    jd = "\n".join([
        "About Us",
        "We love Terraform.",
        "Minimum Qualifications",
        "- Python and SQL",
        "Preferred Qualifications",
        "- Docker",
        "Benefits",
        "- Swift onboarding",
    ])
    m = matcher.match(jd)
    assert "Terraform" not in m.skills          # about-us text is ignored
    assert "Swift" not in m.skills              # benefits text is ignored
    assert m.skills["Python"].weight == 2.0
    assert m.skills["Docker"].weight == 1.0


def test_skill_mention_is_not_mistaken_for_heading(matcher):
    m = matcher.match("Strong skills in SQL")
    assert "SQL" in m.skills


# ── selection ────────────────────────────────────────────────────────────────

def test_no_jd_gives_the_default_resume(inv):
    from src.ai_tailor.selector import recency_key
    plan = plan_resume(inv, "")
    for rid, row in inv.rows.items():
        assert [c.name for c in plan.skills[rid]] == list(row.default)
    expected = sorted(inv.projects, key=lambda pid: recency_key(inv, pid))[:3]
    assert [c.id for c in plan.projects] == expected
    assert all(inv.projects[c.id].is_live for c in plan.projects)


def test_near_tie_prefers_live_then_newer(inv):
    from src.ai_tailor.selector import _rank
    scores = {pid: (0.0, []) for pid in inv.projects}
    scores["PACKETLENS"] = (10.0, [])     # GitHub link
    scores["QROUTE"] = (9.5, [])          # live site, within 10%
    scores["NETRESCUE"] = (5.0, [])
    ranked = _rank(inv, scores)
    assert ranked[:3] == ["QROUTE", "PACKETLENS", "NETRESCUE"]
    scores["QROUTE"] = (8.0, [])          # clear gap: score wins
    assert _rank(inv, scores)[:2] == ["PACKETLENS", "QROUTE"]


def test_order_recent_keeps_picks_and_bullets(inv):
    rel = plan_resume(inv, "", project_pins=["QROUTE", "NETRESCUE", "DEX"])
    rec = plan_resume(inv, "", project_pins=["QROUTE", "NETRESCUE", "DEX"], order="recent")
    assert {(c.id, c.bullets) for c in rel.projects} == {(c.id, c.bullets) for c in rec.projects}
    assert [c.id for c in rec.projects] == ["DEX", "QROUTE", "NETRESCUE"]
    with pytest.raises(SelectionError, match="Order"):
        plan_resume(inv, "", order="alphabetical")


def test_selection_is_deterministic(inv):
    jd = "Requirements: Python, PyTorch, distributed systems, AWS, Docker, LLM agents"
    a = plan_resume(inv, jd)
    b = plan_resume(inv, jd)
    assert [c.id for c in a.projects] == [c.id for c in b.projects]
    assert {k: [c.name for c in v] for k, v in a.skills.items()} == \
           {k: [c.name for c in v] for k, v in b.skills.items()}


def test_jd_steers_project_choice(inv):
    quantum = plan_resume(inv, "Requirements:\n- Qiskit, quantum circuits, compilers, NumPy")
    assert quantum.projects[0].id == "QROUTE"
    network = plan_resume(inv, "Requirements:\n- Linux networking, TCP/IP, packet analysis, Open vSwitch")
    assert {c.id for c in network.projects[:2]} == {"NETRESCUE", "PACKETLENS"}
    ios = plan_resume(inv, "Requirements:\n- Swift, SwiftUI, iOS")
    assert ios.projects[0].id == "DEX"


def test_pinned_projects_and_layouts(inv):
    two = plan_resume(inv, "", project_pins=["dex", "Blendr"])
    assert [(c.id, c.bullets) for c in two.projects] == [("DEX", 4), ("BLENDR", 4)]
    one = plan_resume(inv, "Requirements: Qiskit", project_pins=["PacketLens"])
    assert one.projects[0].id == "PACKETLENS"
    assert len(one.projects) in (2, 3)
    forced = plan_resume(inv, "", project_pins=["dex"], project_count=2)
    assert [c.bullets for c in forced.projects] == [4, 4]


def test_unknown_or_too_many_pins_fail(inv):
    with pytest.raises(SelectionError, match="Unknown project"):
        plan_resume(inv, "", project_pins=["NotAProject"])
    with pytest.raises(SelectionError, match="At most 3"):
        plan_resume(inv, "", project_pins=["DEX", "QROUTE", "BLENDR", "TOUDM"])
    with pytest.raises(SelectionError, match="not in config/skills.yaml"):
        plan_resume(inv, "", skill_pins=["Kubernetes"])


def test_pinned_skills_go_first_on_their_row(inv):
    plan = plan_resume(inv, "", skill_pins=["Swift", "Qiskit"])
    assert plan.skills["SKILLS_LANG"][0].name == "Swift"
    assert plan.skills["SKILLS_AI_ML"][0].name == "Qiskit"


def test_skill_rows_never_exceed_budget(inv):
    everything = ", ".join(inv.skills)
    plan = plan_resume(inv, f"Requirements: {everything}")
    for rid, row in inv.rows.items():
        assert len(", ".join(c.name for c in plan.skills[rid])) <= row.max_chars


def test_jd_skills_outside_inventory_never_appear(inv):
    plan = plan_resume(inv, "Requirements: Kubernetes, Spark, Rust, Scala, Snowflake")
    names = {c.name for row in plan.skills.values() for c in row}
    assert names <= set(inv.skills)
    assert not names & {"Kubernetes", "Spark", "Rust", "Scala", "Snowflake"}


def test_track_selection(inv):
    assert plan_resume(inv, "", title="Data Scientist").track == "DATA_SCIENCE"
    assert plan_resume(inv, "", title="ML Engineer").track == "AI_ENGINEERING"
    assert plan_resume(inv, "", track="ds").track == "DATA_SCIENCE"


# ── builder ──────────────────────────────────────────────────────────────────

def test_build_fills_slots_and_passes_audit(inv):
    base = TEMPLATE.read_text(encoding="utf-8")
    plan = plan_resume(inv, "Requirements: Swift, SwiftUI, Pydantic", title="iOS Engineer")
    html = build_resume(base, plan, inv)
    assert "SwiftUI" in html
    projects = html.split("<!-- ID: PROJECTS_START -->", 1)[1]
    assert projects.count("<li>") == 9
    assert inv.projects["DEX"].header in projects
    report = format_report(plan, inv, "Acme", "iOS Engineer")
    assert "DEX" in report and "pinned" not in report.split("Projects:")[1].split("Skills:")[0]


def test_patch_applier_drops_unknown_llm_keywords(tmp_path):
    base = tmp_path / "base.md"
    base.write_text(TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
    html = apply_patch(str(base), ["Kubernetes", "pytorch", "Swift"], ["QROUTE", "BOGUS"], "AI_ENGINEERING")
    skills = re.search(r"<h2>Skills</h2>(.*?)<h2>", html, re.S).group(1)
    assert "Kubernetes" not in skills
    assert "Swift" in skills
    assert "qroute.saaryan.com" in html


# ── manual input parsing ─────────────────────────────────────────────────────

def test_parse_manual_headers():
    text = "\n".join([
        "Company: Acme",
        "Role: ML Engineer",
        "Projects: QROUTE, India Unpacked",
        "Skills: Swift; Go",
        "Project Count: 2",
        "Track: ai",
        "---",
        "We need PyTorch.",
    ])
    d = parse_input_text(text)
    assert d["company"] == "Acme" and d["title"] == "ML Engineer"
    assert d["projects"] == ["QROUTE", "India Unpacked"]
    assert d["skills"] == ["Swift", "Go"]
    assert d["project_count"] == 2
    assert d["jd_text"] == "We need PyTorch."


def test_parse_raw_jd_reads_inline_company():
    d = parse_input_text("Some intro\n**Company:** SpotHero\nWe need Python.")
    assert d["company"] == "SpotHero"
    assert "We need Python." in d["jd_text"]


def test_keywords_header_still_works():
    d = parse_input_text("Keywords: PyTorch, CUDA\n---\nJD")
    assert d["skills"] == ["PyTorch", "CUDA"]


# ── bullet selection, experience order, gaps, excludes ───────────────────────

def test_no_jd_keeps_hand_picked_bullets(inv):
    plan = plan_resume(inv, "")
    for c in plan.projects:
        p = inv.projects[c.id]
        assert [p.bullets[4][i] for i in c.bullet_indices] == list(p.bullets[c.bullets])


def test_jd_picks_relevant_bullets_and_keeps_the_lead(inv):
    plan = plan_resume(inv, "Requirements:\n- PostgreSQL, Stripe payments, state machines",
                       project_pins=["TOUDM", "DEX", "QROUTE"])
    toudm = plan.projects[0]
    assert toudm.bullet_indices[0] == 0           # summary bullet always first
    assert 3 in toudm.bullet_indices              # the Postgres/Stripe bullet is chosen


def test_experience_is_reordered_not_changed(inv):
    base = TEMPLATE.read_text(encoding="utf-8")
    plan = plan_resume(inv, "Requirements:\n- LangGraph agents and LLM orchestration")
    html = build_resume(base, plan, inv)
    onix = re.search(r"Onix Networking.*?</ul>", html, re.S).group(0)
    ids = re.findall(r"ID: (ONIX_\d+)", onix)
    assert ids[0] == "ONIX_01" and ids[1] == "ONIX_03"
    assert sorted(ids) == ["ONIX_01", "ONIX_02", "ONIX_03", "ONIX_04"]


def test_gap_report_lists_unclaimed_tools(inv):
    plan = plan_resume(inv, "Requirements:\n- Kubernetes, Spark and Python")
    assert {"Kubernetes", "Spark"} <= set(plan.match.gaps)
    assert "Python" not in plan.match.gaps
    report = format_report(plan, inv)
    assert "Kubernetes" in report.split("Gaps")[1]


def test_excludes(inv):
    plan = plan_resume(inv, "Requirements: Qiskit, quantum", exclude_projects=["QROUTE"],
                       exclude_skills=["Python", "Docker"])
    assert "QROUTE" not in [c.id for c in plan.projects]
    names = {c.name for row in plan.skills.values() for c in row}
    assert not names & {"Python", "Docker"}
    with pytest.raises(SelectionError, match="pinned and excluded"):
        plan_resume(inv, "", project_pins=["DEX"], exclude_projects=["dex"])


def test_parse_exclude_headers():
    d = parse_input_text("Exclude Projects: PacketLens\nExclude Skills: R, Java\n---\nJD")
    assert d["exclude_projects"] == ["PacketLens"]
    assert d["exclude_skills"] == ["R", "Java"]


def test_inventory_rejects_bad_bullet_tags(tmp_path):
    from src.ai_tailor.inventory import InventoryError
    text = (ROOT / "config" / "projects.yaml").read_text(encoding="utf-8")
    bad = text.replace("- [Swift, FastAPI, mobile, llm]", "- [Kubernetes, mobile]", 1)
    path = tmp_path / "projects.yaml"
    path.write_text(bad, encoding="utf-8")
    with pytest.raises(InventoryError, match="Kubernetes"):
        load_inventory(projects_path=path)


# ── rendered PDF (needs Playwright's Chromium) ───────────────────────────────

def test_render_and_ats_read_back(inv, tmp_path):
    pytest.importorskip("playwright")
    from src.manual import run_ats_check
    from src.renderer.pdf_generator import render_to_pdf

    plan = plan_resume(inv, "Requirements: Swift, SwiftUI, Qiskit")
    html = build_resume(TEMPLATE.read_text(encoding="utf-8"), plan, inv)
    pdf = tmp_path / "r.pdf"
    if not render_to_pdf(html, str(pdf)):
        pytest.skip("Chromium not available")
    assert run_ats_check(pdf, html, plan, inv) == []

    from src.renderer.ats_check import check_pdf
    problems = check_pdf(pdf, ["Kubernetes"], ["https://example.com"])
    assert len(problems) == 2


def test_every_project_bullet_renders_on_one_line(inv):
    """The 12-line project budget assumes every header and bullet is exactly one line."""
    sync_api = pytest.importorskip("playwright.sync_api")
    css = (ROOT / "templates" / "resume_template.html").read_text(encoding="utf-8").split("<style>")[1].split("</style>")[0]
    body = "".join(
        f'<div class="p" data-id="{p.id}">{p.header}<ul>' + "".join(f"<li>{b}</li>" for b in p.bullets[4]) + "</ul></div>"
        for p in inv.projects.values()
    )
    try:
        with sync_api.sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.set_viewport_size({"width": 717, "height": 1100})
            page.emulate_media(media="print")
            page.set_content(f"<html><head><style>{css}</style></head><body>{body}</body></html>")
            rows = page.evaluate("""() => [...document.querySelectorAll('.p')].map(d => [d.dataset.id,
                d.querySelector('.row').getBoundingClientRect().height,
                [...d.querySelectorAll('li')].map(l => l.getBoundingClientRect().height)])""")
            browser.close()
    except Exception as exc:  # Chromium missing
        pytest.skip(f"Chromium not available: {exc}")
    line = rows[0][1]
    wrapped = [f"{pid} bullet {i + 1}" for pid, _, heights in rows for i, h in enumerate(heights) if h > line * 1.5]
    assert not wrapped, f"These bullets wrap to two lines; shorten them: {wrapped}"


def test_all_three_project_combos_fit_one_page(inv, tmp_path):
    pytest.importorskip("playwright")
    from itertools import combinations
    from src.renderer.pdf_generator import render_to_pdf

    base = TEMPLATE.read_text(encoding="utf-8")
    ids = list(inv.projects)
    # Every project in every slot at least once, without rendering all 504 orderings.
    trios = [tuple(ids[(i + k) % len(ids)] for k in range(3)) for i in range(len(ids))]
    for trio in trios:
        plan = plan_resume(inv, "", project_pins=list(trio))
        assert render_to_pdf(build_resume(base, plan, inv), str(tmp_path / "r.pdf")), f"{trio} overflowed"
