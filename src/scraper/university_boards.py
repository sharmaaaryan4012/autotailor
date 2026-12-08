"""
src/scraper/university_boards.py
--------------------------------
Staff job boards of two universities, read without a browser. Returns the same plain
dicts as ats_boards.fetch_company_boards (company, title, age, location, apply_url,
details_url, text, source), with the full job description already in `text`.

uiuc         Cornerstone OnDemand career site (illinois.csod.com). The career site page
             embeds an anonymous bearer token in `csod.context`; with it the page's own
             search API (POST <cloud>rec-job-search/external/jobs), filtered to Staff
             positions, lists postings with a short snippet, and Services/API/ATS/CareerSite/1/JobRequisitions/<id>
             returns the full ad (summary, duties, qualifications).
northwestern Oracle PeopleSoft Candidate Gateway (careers.northwestern.edu). The first
             request redirects to a cookie-check page; the second, with the session
             cookie, returns the search page. Posting its form with ICAction=NAV_PB$0
             ("View All Jobs") gives the newest 50 openings, and each
             ICAction=HRS_AGNT_RSLT_I$hdown$0 postback adds 50 more. The posting page is
             Page=HRS_APP_JBPST_FL&JobOpeningId=<id>.
"""

from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timezone

import requests

from src.filtering.eligibility import check_title_ineligibility
from src.scraper.ats_boards import html_to_text, is_target_title

logger = logging.getLogger(__name__)

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
_TIMEOUT = 30

BOARD_SOURCES = ("northwestern", "uiuc")

# ── title filter ───────────────────────────────────────────────────────────────

# University tech titles that ats_boards.is_target_title does not cover. These are allowed
# even when they say "research" (e.g. "Research Data Analyst", "Research Programmer").
_UNIVERSITY_TECH_RE = re.compile(
    r"\b(?:programmer|applications?\s+developer|software\s+(?:developer|engineer)|web\s+developer|"
    r"data\s+(?:analyst|engineer|scientist)|analytics|research\s+software|research\s+computing|"
    r"machine\s+learning|artificial\s+intelligence|bioinformatic\w*|computational)\b",
    re.IGNORECASE,
)

# Academic, student and trainee postings, never a fit for a staff engineering search.
_ACADEMIC_RE = re.compile(
    r"\b(?:faculty|professor|lecturer|instructor|teaching|post[\s-]?doc\w*|post\s+doctoral|"
    r"fellow\w*|dean|interns?|internships?|students?|graduate\s+assistant|hourly|visiting|"
    r"adjunct|tenure)\b",
    re.IGNORECASE,
)

_UNIT_SUFFIX_RE = re.compile(r"\s+[-–—]\s+")


def title_rejection(title: str) -> str | None:
    """Why a university posting title is out of scope, or None if it should be kept."""
    # UIUC appends the unit after a dash ("Academic Advisor - Siebel School of Computing and
    # Data Science"); judge only the role so unit names do not match tech or student words.
    title = _UNIT_SUFFIX_RE.split(title.strip(), maxsplit=1)[0].strip()
    if not title:
        return "empty title"
    m = _ACADEMIC_RE.search(title)
    if m:
        return f"academic or student role ({m.group(0)!r})"
    bad = check_title_ineligibility(title)
    if bad:
        # The generic rules call every "<word> analyst" non-technical. Data / analytics
        # analysts are what these boards mostly offer at entry level, so keep those.
        exempt = (bad.get("label") == "non_technical_role"
                  and "analyst" in str(bad.get("matched_pattern", "")).lower()
                  and _UNIVERSITY_TECH_RE.search(title))
        if not exempt:
            return bad.get("reason") or bad.get("label") or "ineligible title"
    if not (is_target_title(title) or _UNIVERSITY_TECH_RE.search(title)):
        return "not a software / data / AI role"
    return None


def is_university_target_title(title: str) -> bool:
    return title_rejection(title) is None


# ── shared helpers ─────────────────────────────────────────────────────────────

def _age_from_mdy(value: str) -> float | None:
    """Days since a M/D/YYYY date (both boards use it)."""
    try:
        dt = datetime.strptime((value or "").strip(), "%m/%d/%Y").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = _UA
    return s


# ── UIUC (Cornerstone OnDemand) ────────────────────────────────────────────────

UIUC_COMPANY = "University of Illinois Urbana-Champaign"
_UIUC_SITE = "https://illinois.csod.com/ux/ats/careersite/1/home?c=illinois"
# "Type of Position" = Staff, the same filter as the career site link
# ...home?c=illinois&cfdd[0][id]=276&cfdd[0][options][0]=850 (849 is Faculty, 851 Temporary).
_UIUC_STAFF_FILTER = [{"id": 276, "options": [850]}]
_UIUC_APPLY = "https://illinois.csod.com/ux/ats/careersite/1/home/requisition/{id}?c=illinois"
_UIUC_DETAILS = ("https://illinois.csod.com/Services/API/ATS/CareerSite/1/JobRequisitions/{id}"
                 "?useMobileAd=false&cultureId=1")
_CSOD_CONTEXT_RE = re.compile(r"csod\.context\s*=\s*(\{.*?\});", re.S)


def parse_csod_context(page_html: str) -> tuple[str, str]:
    """(token, cloud API base) from the career site page's embedded csod.context."""
    import json

    m = _CSOD_CONTEXT_RE.search(page_html or "")
    if not m:
        raise ValueError("csod.context not found on the career site page")
    ctx = json.loads(m.group(1))
    token = ctx.get("token") or ""
    cloud = ((ctx.get("endpoints") or {}).get("cloud") or "").rstrip("/") + "/"
    if not token or cloud == "/":
        raise ValueError("csod.context has no token or cloud endpoint")
    return token, cloud


def parse_uiuc_requisitions(payload: dict) -> list[dict]:
    """Rows from one rec-job-search response: id, title, location, posted, snippet."""
    rows = []
    for r in ((payload or {}).get("data") or {}).get("requisitions") or []:
        locs = []
        for loc in r.get("locations") or []:
            parts = [loc.get("city"), loc.get("state"), loc.get("country")]
            locs.append(", ".join(p for p in parts if p))
        rows.append({
            "id": str(r.get("requisitionId") or ""),
            "title": (r.get("displayJobTitle") or "").strip(),
            "location": " / ".join(l for l in locs if l),
            "posted": r.get("postingEffectiveDate") or "",
            "snippet": (r.get("externalDescription") or "").strip(),
        })
    return [r for r in rows if r["id"] and r["title"]]


def parse_uiuc_ad(payload: dict) -> str:
    """Full job text from a JobRequisitions/<id> response: the ad plus the duties field."""
    texts = []
    for block in (payload or {}).get("data") or []:
        for item in block.get("items") or []:
            fields = item.get("fields") or {}
            ad = html_to_text(fields.get("ad") or "")
            duties = html_to_text(fields.get("description") or "")
            texts.append(ad)
            if duties and duties[:200] not in ad:
                texts.append(duties)
    return "\n\n".join(t for t in texts if t).strip()


def fetch_uiuc(max_age_days: float, session: requests.Session | None = None) -> list[dict]:
    s = session or _session()
    page = s.get(_UIUC_SITE, timeout=_TIMEOUT)
    page.raise_for_status()
    token, cloud = parse_csod_context(page.text)
    auth = {"Authorization": f"Bearer {token}"}

    rows: list[dict] = []
    page_no, total = 1, None
    while total is None or len(rows) < total:
        body = {"careerSiteId": 1, "careerSitePageId": 1, "pageNumber": page_no, "pageSize": 100,
                "cultureId": 1, "cultureName": "en-US", "searchText": "", "states": [],
                "countryCodes": [], "cities": [], "placeID": "", "radius": None,
                "postingsWithinDays": None, "customFieldCheckboxKeys": [],
                "customFieldDropdowns": _UIUC_STAFF_FILTER, "customFieldRadios": []}
        r = s.post(f"{cloud}rec-job-search/external/jobs", json=body, headers=auth, timeout=_TIMEOUT)
        r.raise_for_status()
        payload = r.json()
        batch = parse_uiuc_requisitions(payload)
        total = int(((payload.get("data") or {}).get("totalCount")) or 0)
        if not batch:
            break
        rows.extend(batch)
        page_no += 1
        if page_no > 20:
            break
    logger.info("UIUC: %d staff postings listed", len(rows))

    out = []
    for row in rows:
        age = _age_from_mdy(row["posted"])
        if age is not None and age > max_age_days:
            continue
        if not is_university_target_title(row["title"]):
            continue
        text = ""
        try:
            d = s.get(_UIUC_DETAILS.format(id=row["id"]), headers=auth, timeout=_TIMEOUT)
            d.raise_for_status()
            text = parse_uiuc_ad(d.json())
        except Exception as exc:
            logger.warning("UIUC detail fetch failed for %s: %s", row["id"], exc)
        out.append({
            "company": UIUC_COMPANY, "title": row["title"], "age": age if age is not None else 0.0,
            "location": row["location"] or "Urbana, IL, US",
            "apply_url": _UIUC_APPLY.format(id=row["id"]),
            "details_url": "", "text": text or row["snippet"], "source": "uiuc",
        })
    return out


# ── Northwestern (PeopleSoft Candidate Gateway) ────────────────────────────────

NORTHWESTERN_COMPANY = "Northwestern University"
_NU_COMPONENT = ("https://careers.northwestern.edu/psc/hrnu_er/EMPLOYEE/HRMS/c/"
                 "HRS_HRAM_FL.HRS_CG_SEARCH_FL.GBL")
_NU_SEARCH = _NU_COMPONENT + "?Page=HRS_APP_SCHJOB&Action=U&FOCUS=Applicant&SiteId=1&"
_NU_POSTING = (_NU_COMPONENT + "?Page=HRS_APP_JBPST_FL&Action=U&FOCUS=Applicant&SiteId=1"
               "&JobOpeningId={id}&PostingSeq=1")
_NU_VIEW_ALL = "NAV_PB$0"
_NU_MORE = "HRS_AGNT_RSLT_I$hdown$0"
_HIDDEN_RE = re.compile(r"<input type='hidden' name='([^']+)' id='[^']*' value='([^']*)'")


def _nu_get(s: requests.Session, url: str) -> requests.Response:
    """GET a Candidate Gateway page, repeating once past the cookie-check redirect."""
    r = s.get(url, timeout=_TIMEOUT)
    if "errorPg=ckreq" in r.url or "cmd=login" in r.url:
        r = s.get(url, timeout=_TIMEOUT)
    r.raise_for_status()
    if "errorPg=" in r.url:
        raise RuntimeError(f"Northwestern careers site returned an error page ({r.url})")
    return r


def _nu_form(page_html: str, action: str) -> dict[str, str]:
    fields = {k: html.unescape(v) for k, v in _HIDDEN_RE.findall(page_html)}
    if "ICSID" not in fields:
        raise RuntimeError("Northwestern search page has no ICSID form field")
    fields["ICAction"] = action
    return fields


def _span(page_html: str, field: str) -> dict[str, str]:
    """{row index: text} for PeopleSoft read-only grid fields like SCH_JOB_TITLE$3."""
    pat = re.compile(r"id='" + re.escape(field) + r"\$(\d+)'\s*>([^<]*)<")
    return {i: html.unescape(v).strip() for i, v in pat.findall(page_html)}


def parse_northwestern_results(page_html: str) -> list[dict]:
    """Rows of the search results grid: id, title, location, posted, department."""
    titles = _span(page_html, "SCH_JOB_TITLE")
    ids = _span(page_html, "HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID")
    locs = _span(page_html, "LOCATION")
    posted = _span(page_html, "SCH_OPENED")
    depts = _span(page_html, "HRS_APP_JBSCH_I_HRS_DEPT_DESCR")
    rows = []
    for i in sorted(titles, key=int):
        if not ids.get(i):
            continue
        rows.append({"id": ids[i], "title": titles[i], "location": locs.get(i, ""),
                     "posted": posted.get(i, ""), "department": depts.get(i, "")})
    return rows


_NU_DESC_START_RE = re.compile(r"id=['\"]?HRS_SCH_PSTDSC_DESCRLONG\$\d+['\"]?\s*>")
# Rich text inside a description never carries PeopleSoft's own ps_ classes, so the next
# element with one marks where the description block ends.
_NU_DESC_END_RE = re.compile(r"<(?:DIV|div)\s+class='ps_")


def parse_northwestern_description(page_html: str) -> str:
    parts = []
    for m in _NU_DESC_START_RE.finditer(page_html or ""):
        end = _NU_DESC_END_RE.search(page_html, m.end())
        parts.append(html_to_text(page_html[m.end(): end.start() if end else len(page_html)]))
    return "\n\n".join(p for p in parts if p).strip()


def fetch_northwestern(max_age_days: float, session: requests.Session | None = None,
                       max_pages: int = 15) -> list[dict]:
    s = session or _session()
    page = _nu_get(s, _NU_SEARCH).text
    r = s.post(_NU_COMPONENT, data=_nu_form(page, _NU_VIEW_ALL), timeout=60)
    r.raise_for_status()
    page = r.text
    rows = parse_northwestern_results(page)
    if not rows:
        raise RuntimeError("Northwestern 'View All Jobs' returned no result rows")

    # Results are newest first and each postback re-renders all rows loaded so far,
    # so keep loading until the oldest row is past max_age_days or nothing new arrives.
    for _ in range(max_pages):
        oldest = _age_from_mdy(rows[-1]["posted"])
        if oldest is not None and oldest > max_age_days:
            break
        r = s.post(_NU_COMPONENT, data=_nu_form(page, _NU_MORE), timeout=60)
        r.raise_for_status()
        more = parse_northwestern_results(r.text)
        if len(more) <= len(rows):
            break
        page, rows = r.text, more
    logger.info("Northwestern: %d postings listed", len(rows))

    out = []
    for row in rows:
        age = _age_from_mdy(row["posted"])
        if age is not None and age > max_age_days:
            continue
        if not is_university_target_title(row["title"]):
            continue
        url = _NU_POSTING.format(id=row["id"])
        text = ""
        try:
            text = parse_northwestern_description(_nu_get(s, url).text)
        except Exception as exc:
            logger.warning("Northwestern posting fetch failed for %s: %s", row["id"], exc)
        out.append({
            "company": NORTHWESTERN_COMPANY, "title": row["title"],
            "age": age if age is not None else 0.0, "location": row["location"],
            "apply_url": url, "details_url": "", "text": text, "source": "northwestern",
        })
    return out


# ── entry point ────────────────────────────────────────────────────────────────

_FETCHERS = {"northwestern": fetch_northwestern, "uiuc": fetch_uiuc}


def fetch_university_boards(max_age_days: int = 30, boards: list[str] | tuple[str, ...] | None = None) -> list[dict]:
    """Fetch the configured university boards. A board that fails is logged and skipped."""
    results: list[dict] = []
    for name in boards or BOARD_SOURCES:
        fetch = _FETCHERS.get(str(name).strip().lower())
        if fetch is None:
            logger.warning("Unknown university board %r (known: %s)", name, ", ".join(BOARD_SOURCES))
            continue
        try:
            rows = fetch(float(max_age_days))
        except Exception as exc:
            logger.warning("University board %s failed: %s: %s", name, type(exc).__name__, exc)
            continue
        logger.info("University board %s: %d fresh target roles", name, len(rows))
        results.extend(rows)
    results.sort(key=lambda r: r["age"])
    return results
