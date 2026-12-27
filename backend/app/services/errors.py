"""Domain errors for resume collection and generation."""


class MissingResumeData(ValueError):
    """The caller needs to supply more information before drafting."""


class ResumeGenerationError(RuntimeError):
    """The provider failed or returned an unusable draft."""


class ResumeGenerationTimeout(ResumeGenerationError):
    """The drafting request exceeded the provider timeout."""
