from pydantic import BaseModel, Field


class JobAnalysisRequest(BaseModel):
    """What the client sends: the raw text of a job ad."""

    job_ad: str = Field(min_length=50, max_length=20_000)


class JobAnalysis(BaseModel):
    """Structured result the LLM must return for a job ad.

    Field descriptions are included in the JSON Schema sent to the model,
    so they work as instructions for each field.
    """

    company: str | None = Field(
        description="Hiring company name, or null if the ad does not say."
    )
    role: str = Field(description="Job title as written in the ad.")
    location: str | None = Field(
        description="City/country and work mode (remote, hybrid, on-site), or null."
    )
    required_skills: list[str] = Field(
        description="Mandatory requirements: skills, tools, degrees, languages."
    )
    nice_to_have_skills: list[str] = Field(
        description="Requirements the ad marks as a plus, preferred or valued."
    )
    years_of_experience: int | None = Field(
        description="Minimum years of experience required, or null if not stated."
    )
    matching_skills: list[str] = Field(
        description="Requirements (mandatory or valued) that the candidate profile meets."
    )
    missing_skills: list[str] = Field(
        description="Mandatory requirements that the candidate profile does not meet."
    )
    summary: str = Field(
        description="Two or three sentences on how well the candidate fits this job."
    )
