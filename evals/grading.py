"""Grade one job ad analysis against the expected answer of an eval case.

Every check is programmatic (no LLM judge): the verdict is a label from a
closed set, and the skill checks look for whole words in matching_skills.
"""

import re

from app.analysis import JobAnalysis
from app.models import JobFit


def mentions(skills: list[str], name: str) -> bool:
    """True if `name` appears as a whole word in any of the skills.

    Whole words matter: "Java" must not match "JavaScript",
    "Excel" must not match "Excellent", "Git" must not match "GitHub".
    """
    pattern = re.compile(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])")
    return any(pattern.search(skill.lower()) for skill in skills)


def grade(case: dict, analysis: JobAnalysis) -> dict[str, float]:
    """Return one score per metric, each 0 or 1.

    - fit_correct: the verdict is the expected one (the headline metric)
    - skills_clean: no forbidden skill (one the profile lacks) is listed as matching
    - skills_found: every skill the profile does have is listed as matching
    - costly_error: said good_fit when the answer was not_a_fit (lower is better)
    """
    expected = JobFit(case["expected_fit"])
    matching = analysis.matching_skills
    return {
        "fit_correct": float(analysis.fit == expected),
        "skills_clean": float(not any(mentions(matching, s) for s in case["must_not_match"])),
        "skills_found": float(all(mentions(matching, s) for s in case["must_match"])),
        "costly_error": float(expected == JobFit.NOT_A_FIT and analysis.fit == JobFit.GOOD_FIT),
    }
