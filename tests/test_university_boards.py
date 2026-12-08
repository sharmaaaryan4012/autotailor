"""Offline tests for src/scraper/university_boards.py. Fixtures mirror the real markup and
JSON of the Northwestern (PeopleSoft) and UIUC (Cornerstone) boards; no network."""

import json
from datetime import datetime, timedelta

import pytest

from src.scraper import university_boards as ub


def _mdy(days_ago: int) -> str:
    d = datetime.now() - timedelta(days=days_ago)
    return f"{d.month}/{d.day}/{d.year}"


# ── titles ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("title", [
    "Research Data Analyst",
    "Research Data Analyst Associate",
    "Research Software Developer - NCSA",
    "Research Programmer",
    "Application Developer",
    "Software Engineer, Applied AI",
    "Data Engineer - Technology Services",
    "Machine Learning Engineer",
])
def test_university_titles_kept(title):
    assert ub.title_rejection(title) is None


@pytest.mark.parametrize("title", [
    "Senior Software Engineer, Applied AI",
    "Systems Engineer Sr.",
    "Statistical Analyst Senior",
    "Assistant Professor - School of Art and Design",
    "Postdoctoral Research Associate in Applied Economics",
    "Visiting Research Scientist",
    "Research Technologist 2",
    "Academic Advisor and Student Services Coordinator - Siebel School of Computing and Data Science",
    "Manager, Data Center Operations",
    "Associate Director, Prospect Management & Analytics",
    "Research Data Specialist, School of Social Work",
    "Data Science Student Intern",
    "Elevator Mechanic",
])
def test_university_titles_dropped(title):
    assert ub.title_rejection(title) is not None


# ── UIUC ─────────────────────────────────────────────────────────────────────

UIUC_PAGE = """<html><script>
if (!window.csod || !csod.context  || !csod.context.token)  csod.context={"corp":"illinois","user":-100,
"cultureID":1,"endpoints":{"cloud":"https://us.api.csod.com/","api":"/"},"token":"tok123"};
</script></html>"""


def _uiuc_search(rows, total=None):
    return {"status": "Success", "data": {"totalCount": total if total is not None else len(rows),
                                          "requisitions": rows}}


UIUC_ROWS = [
    {"requisitionId": 17976, "postingEffectiveDate": _mdy(3), "displayJobTitle": "Research Software Developer - NCSA",
     "locations": [{"city": "Urbana", "state": "IL", "country": "US"}], "externalDescription": " Duties snippet "},
    {"requisitionId": 18631, "postingEffectiveDate": _mdy(1), "displayJobTitle": "Elevator Mechanic",
     "locations": [{"city": "Urbana", "state": "IL", "country": "US"}], "externalDescription": "x"},
    {"requisitionId": 15000, "postingEffectiveDate": _mdy(60), "displayJobTitle": "Application Developer",
     "locations": [{"city": "Urbana", "state": "IL", "country": "US"}], "externalDescription": "old"},
]

UIUC_AD = {"status": 200, "data": [{"items": [{"fields": {
    "id": 17976, "title": "Research Software Developer - NCSA",
    "ad": "<h3>Job Summary</h3><p>Write software and tools for science.</p><ul><li>Python</li></ul>",
    "description": "<h4>Duties &amp; Responsibilities</h4><ul><li>Engineer and develop software</li></ul>",
}}]}]}


def test_parse_csod_context():
    assert ub.parse_csod_context(UIUC_PAGE) == ("tok123", "https://us.api.csod.com/")
    with pytest.raises(ValueError):
        ub.parse_csod_context("<html></html>")


def test_parse_uiuc_requisitions():
    rows = ub.parse_uiuc_requisitions(_uiuc_search(UIUC_ROWS))
    assert rows[0] == {"id": "17976", "title": "Research Software Developer - NCSA",
                       "location": "Urbana, IL, US", "posted": UIUC_ROWS[0]["postingEffectiveDate"],
                       "snippet": "Duties snippet"}
    assert len(rows) == 3


def test_parse_uiuc_ad_joins_ad_and_duties():
    text = ub.parse_uiuc_ad(UIUC_AD)
    assert "Job Summary" in text and "Write software" in text
    assert "Duties & Responsibilities" in text and "Engineer and develop software" in text


class _Resp:
    def __init__(self, text="", data=None, url=""):
        self.text = text if data is None else json.dumps(data)
        self._data = data
        self.url = url
        self.status_code = 200

    def json(self):
        return self._data

    def raise_for_status(self):
        pass


class _FakeUiucSession:
    def __init__(self):
        self.auth_seen = []

    def get(self, url, headers=None, timeout=None):
        if "careersite/1/home" in url:
            return _Resp(UIUC_PAGE, url=url)
        self.auth_seen.append((headers or {}).get("Authorization"))
        assert "JobRequisitions/17976" in url
        return _Resp(data=UIUC_AD, url=url)

    def post(self, url, json=None, headers=None, timeout=None):
        assert url == "https://us.api.csod.com/rec-job-search/external/jobs"
        assert headers["Authorization"] == "Bearer tok123"
        assert json["customFieldDropdowns"] == [{"id": 276, "options": [850]}]
        return _Resp(data=_uiuc_search(UIUC_ROWS if json["pageNumber"] == 1 else []), url=url)


def test_fetch_uiuc_filters_and_fetches_full_text():
    s = _FakeUiucSession()
    out = ub.fetch_uiuc(30, session=s)
    assert [r["title"] for r in out] == ["Research Software Developer - NCSA"]
    job = out[0]
    assert job["company"] == "University of Illinois Urbana-Champaign" and job["source"] == "uiuc"
    assert job["apply_url"] == "https://illinois.csod.com/ux/ats/careersite/1/home/requisition/17976?c=illinois"
    assert "Write software" in job["text"]
    assert s.auth_seen == ["Bearer tok123"]


# ── Northwestern ─────────────────────────────────────────────────────────────

def _nu_row(i, title, job_id, posted, loc="Chicago, Illinois", dept="Feinberg"):
    return (
        f"<li class='ps_grid-row psc_rowact' id='HRS_AGNT_RSLT_I$0_row_{i}'>"
        f"<span class='ps_box-value'   id='SCH_JOB_TITLE${i}' >{title}</span>\n</DIV>"
        f"<span class='ps_box-value'   id='HRS_APP_JBSCH_I_HRS_JOB_OPENING_ID${i}' >{job_id}</span>\n</DIV>"
        f"<span class='ps_box-value'   id='LOCATION${i}' >{loc}</span>\n</DIV>"
        f"<span class='ps_box-value'   id='HRS_APP_JBSCH_I_HRS_DEPT_DESCR${i}' >{dept}</span>\n</DIV>"
        f"<span class='ps_box-value'   id='SCH_OPENED${i}' >{posted}</span>\n</DIV></li>"
    )


NU_HIDDEN = ("<input type='hidden' name='ICSID' id='ICSID' value='abc+def=' />"
             "<input type='hidden' name='ICStateNum' id='ICStateNum' value='2' />"
             "<input type='hidden' name='ICAction' id='ICAction' value='None' />")

NU_RESULTS = NU_HIDDEN + _nu_row(0, "Research Data Analyst Associate", "54949", _mdy(2)) \
    + _nu_row(1, "Program Assistant 3", "54930", _mdy(3), loc="Evanston, Illinois") \
    + _nu_row(2, "Research Data Analyst, Hematology &amp; Oncology", "54894", _mdy(4)) \
    + _nu_row(3, "Research Programmer", "50000", _mdy(90))

NU_POSTING = (
    "<span class='ps_box-value'   id='HRS_SCH_WRK2_POSTING_TITLE' >Research Data Analyst Associate</span>"
    "<DIV    class='ps_box-longedit psc_disabled' id='win0divHRS_SCH_PSTDSC_DESCRLONG$0'>"
    "<span class='ps_box-value' id=HRS_SCH_PSTDSC_DESCRLONG$0 >\n"
    "<p><strong>Job Summary:</strong></p><p><span>Cleans data in <b>R</b> and REDCap.</span></p>"
    "<ul><li><span>Builds ETL jobs</span></li></ul></span>\n</DIV>"
    "<DIV    class='ps_box-longedit psc_disabled' id='win0divHRS_SCH_PSTDSC_DESCRLONG$1'>"
    "<span class='ps_box-value' id=HRS_SCH_PSTDSC_DESCRLONG$1 ><p>Minimum Qualifications: BS</p></span>\n</DIV>"
    "<DIV    class='ps_box-button' id='win0divHRS_SCH_WRK_HRS_APPLY_PB'>Apply</DIV>"
)


def test_parse_northwestern_results():
    rows = ub.parse_northwestern_results(NU_RESULTS)
    assert [r["id"] for r in rows] == ["54949", "54930", "54894", "50000"]
    assert rows[2]["title"] == "Research Data Analyst, Hematology & Oncology"
    assert rows[1]["location"] == "Evanston, Illinois"


def test_parse_northwestern_description_stops_at_page_chrome():
    text = ub.parse_northwestern_description(NU_POSTING)
    assert "Cleans data in R and REDCap." in text
    assert "Builds ETL jobs" in text
    assert "Minimum Qualifications: BS" in text
    assert "Apply" not in text


class _FakeNuSession:
    def __init__(self):
        self.actions = []
        self.cookie_checked = False

    def get(self, url, timeout=None):
        if "HRS_APP_JBPST_FL" in url:
            return _Resp(NU_POSTING, url=url)
        if not self.cookie_checked:          # first hit: cookie-check redirect
            self.cookie_checked = True
            return _Resp("cookies required",
                         url="https://careers.northwestern.edu/psc/hrnu_er/?cmd=login&errorPg=ckreq")
        return _Resp(NU_HIDDEN + "View All Jobs", url=url)

    def post(self, url, data=None, timeout=None):
        assert data["ICSID"] == "abc+def="
        self.actions.append(data["ICAction"])
        return _Resp(NU_RESULTS, url=url)


def test_fetch_northwestern_end_to_end():
    s = _FakeNuSession()
    out = ub.fetch_northwestern(30, session=s)
    assert s.actions == ["NAV_PB$0"]          # oldest row is past 30 days, so no "more" postback
    assert [r["title"] for r in out] == ["Research Data Analyst Associate",
                                         "Research Data Analyst, Hematology & Oncology"]
    job = out[0]
    assert job["company"] == "Northwestern University" and job["source"] == "northwestern"
    assert job["apply_url"].endswith("Page=HRS_APP_JBPST_FL&Action=U&FOCUS=Applicant&SiteId=1"
                                     "&JobOpeningId=54949&PostingSeq=1")
    assert "REDCap" in job["text"]


def test_one_board_failing_does_not_stop_the_other(monkeypatch):
    def boom(max_age):
        raise RuntimeError("site down")

    def ok(max_age):
        return [{"company": "U", "title": "Data Engineer", "age": 2.0, "location": "Urbana, IL",
                 "apply_url": "https://x/1", "details_url": "", "text": "jd", "source": "uiuc"}]

    monkeypatch.setitem(ub._FETCHERS, "northwestern", boom)
    monkeypatch.setitem(ub._FETCHERS, "uiuc", ok)
    rows = ub.fetch_university_boards(30)
    assert [r["source"] for r in rows] == ["uiuc"]


def test_jd_check_can_skip_the_generic_title_rule():
    from src.filtering.eligibility import explain_eligibility

    jd = "Research Data Analyst at Northwestern University\n\nCleans data in R. Bachelor's degree required."
    assert explain_eligibility(jd, title="Research Data Analyst")["label"] == "non_technical_role"
    assert explain_eligibility(jd, title="Research Data Analyst", skip_title_check=True)["status"] not in (
        "HARD_REJECT", "INELIGIBLE")
    citizen_jd = jd + " Must be a U.S. citizen."
    assert explain_eligibility(citizen_jd, title="Research Data Analyst",
                               skip_title_check=True)["status"] == "HARD_REJECT"
