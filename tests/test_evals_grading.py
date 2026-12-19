"""Checks on the eval grader itself, so a bad grade is never blamed on the model."""

import json
from pathlib import Path

import pytest

from app.analysis import JobAnalysis
from app.models import JobFit
from evals.grading import grade, mentions

CASES = json.loads(Path("evals/cases.json").read_text(encoding="utf-8"))


def make_analysis(fit: JobFit, matching: list[str]) -> JobAnalysis:
    return JobAnalysis(
        company=None, role="Developer", location=None,
        required_skills=[], nice_to_have_skills=[], years_of_experience=None,
        matching_skills=matching, missing_skills=[],
        fit=fit, fit_reason="test", summary="test",
    )


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_perfect_answer_gets_full_marks(case):
    """Oracle: the expected answer must pass every check, or the case itself is broken."""
    perfect = make_analysis(JobFit(case["expected_fit"]), case["must_match"])

    assert grade(case, perfect) == {
        "fit_correct": 1.0, "skills_clean": 1.0, "skills_found": 1.0, "costly_error": 0.0,
    }


def test_always_good_fit_scores_like_the_majority_class():
    """Null baseline: a constant answer scores exactly its share of the labels."""
    scores = [grade(c, make_analysis(JobFit.GOOD_FIT, []))["fit_correct"] for c in CASES]
    expected_share = sum(c["expected_fit"] == "good_fit" for c in CASES)

    assert sum(scores) == expected_share


def test_listing_a_forbidden_skill_is_caught():
    case = next(c for c in CASES if c["id"] == "trap-01")  # the PostgreSQL case
    answer = make_analysis(JobFit.PARTIAL_FIT, ["Python", "FastAPI", "PostgreSQL"])

    assert grade(case, answer)["skills_clean"] == 0.0


def test_saying_good_fit_for_a_mismatch_is_a_costly_error():
    case = next(c for c in CASES if c["expected_fit"] == "not_a_fit")

    assert grade(case, make_analysis(JobFit.GOOD_FIT, []))["costly_error"] == 1.0


@pytest.mark.parametrize(
    ("skills", "name", "found"),
    [
        (["JavaScript"], "Java", False),
        (["Java 17"], "Java", True),
        (["Excellent communication"], "Excel", False),
        (["GitHub Actions"], "Git", False),
        (["Git and GitHub"], "Git", True),
        (["React"], "React Native", False),
        (["MySQL"], "SQL", False),
        (["SQL (MySQL, SQLite)"], "SQL", True),
        (["postgresql"], "PostgreSQL", True),
    ],
)
def test_mentions_matches_whole_words_only(skills, name, found):
    assert mentions(skills, name) is found
