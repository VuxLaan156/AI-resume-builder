from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator,
)

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ResumeSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PersonalInformation(ResumeSchema):
    full_name: NonBlank
    email: NonBlank | None = None
    phone: NonBlank | None = None
    location: NonBlank | None = None
    links: list[NonBlank] = Field(default_factory=list)


class ResumeExperience(ResumeSchema):
    job_title: NonBlank
    company_name: NonBlank
    start_date: date
    end_date: date | None = None
    bullets: list[NonBlank] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class ResumeProject(ResumeSchema):
    project_name: NonBlank
    bullets: list[NonBlank] = Field(default_factory=list)


class ResumeEducation(ResumeSchema):
    institution: NonBlank
    degree: NonBlank
    graduation_date: date | None = None


class ResumeCertification(ResumeSchema):
    name: NonBlank
    issuing_body: NonBlank
    issue_date: date | None = None


class ResumeAchievement(ResumeSchema):
    title: NonBlank
    description: NonBlank | None = None
    achievement_date: date | None = None


class ResumeContent(ResumeSchema):
    personal_information: PersonalInformation
    summary: NonBlank | None = None
    skills: list[NonBlank] = Field(default_factory=list)
    experience: list[ResumeExperience] = Field(default_factory=list)
    projects: list[ResumeProject] = Field(default_factory=list)
    education: list[ResumeEducation] = Field(default_factory=list)
    certifications: list[ResumeCertification] = Field(default_factory=list)
    achievements: list[ResumeAchievement] = Field(default_factory=list)


class ResumeGenerateRequest(ResumeSchema):
    job_id: UUID
    template_id: UUID


class ResumeUpdate(ResumeSchema):
    template_id: UUID | None = None
    generated_content: ResumeContent | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Provide template_id or generated_content")
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ResumeRead(ResumeSchema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID | None
    template_id: UUID
    generated_content: ResumeContent | None
    generated_at: AwareDatetime | None
    generation_status: Literal["pending", "processing", "completed", "failed"]
    generation_error: str | None
    created_at: AwareDatetime

    @model_validator(mode="after")
    def validate_completion(self) -> Self:
        if self.generation_status == "completed":
            if self.generated_content is None or self.generated_at is None:
                raise ValueError("Completed resumes require content and generated_at")
        return self


class ResumeTemplateRead(ResumeSchema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    template_name: NonBlank
    template_data: dict
