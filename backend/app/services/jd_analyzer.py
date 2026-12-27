import json
import re
from collections.abc import Iterable
from unicodedata import normalize

from ..schemas.job_descriptions import JDAnalysis
from .DocumentExtractor import TextBlock
from .prompts.jd_analysis import build_jd_prompt
from .structured_response import DEFAULT_MODEL, structured_response

_PASSAGE_BREAK = re.compile(r"(?<=[.!?;])\s+|\n[ \t]*\n|\n(?=[ \t]*[-•▪]\s)")
_HEADINGS = {
    "overview": r"tổng quan(?: vị trí)?|overview|about (?:us|the role)",
    "duties": r"trách nhiệm(?: công việc)?(?: chính)?|mô tả công việc|(?:key |job )?responsibilities|duties|what you.ll do",
    "required": r"yêu cầu(?: năng lực & kinh nghiệm| công việc| ứng viên)?|(?:minimum |basic |required )?(?:requirements|qualifications|skills)|must[- ]haves?",
    "preferred": r"điểm cộng(?: \(ưu tiên\))?|ưu tiên|preferred(?: qualifications| skills)?|nice[- ]to[- ]haves?|bonus skills",
    "other": r"quyền lợi(?: & cách thức ứng tuyển)?|benefits|how to apply|compensation",
}
_HEADING = re.compile(
    r"^[ \t]*(?:\d+[.)][ \t]*)?(?:"
    + "|".join(f"(?P<{name}>{pattern})" for name, pattern in _HEADINGS.items())
    + r")[ \t]*(?=[:\r\n]|$)", re.IGNORECASE | re.MULTILINE,
)


def analyze_jd(blocks: Iterable[TextBlock], *, model: str = DEFAULT_MODEL) -> JDAnalysis:
    """Extract qualifications through the OpenAI Responses API and validate citations."""
    sources = _build_sources(blocks)
    if not sources:
        raise ValueError("No extractable text")
    passages = _tag_passages(sources)
    sources = {p["source_id"]: sources[p["source_id"]] for p in passages}
    content = structured_response(**build_jd_prompt(passages), model=model)
    return _resolve_analysis(content, sources)


def _tag_passages(sources: dict[str, TextBlock]) -> list[dict[str, str]]:
    section = "unknown"
    passages = []
    for sid, block in sources.items():
        heading = _HEADING.match(block.text)
        if heading:
            section = heading.lastgroup
        passages.append({"source_id": sid, "section": section, "text": block.text})
    if not any(p["section"] == "required" for p in passages):
        return passages
    # With a dedicated requirements section, omit routine duty descriptions.
    # Preserve original IDs and any explicit qualifications embedded in duties.
    return [
        p for p in passages
        if p["section"] != "duties" or re.search(
            r"\b(must|required|preferred|qualifications?|years? of experience|"
            r"yêu cầu|bắt buộc|cần có|kinh nghiệm|ưu tiên|lợi thế)\b", p["text"], re.I
        )
    ]


def _build_sources(blocks: Iterable[TextBlock]) -> dict[str, TextBlock]:
    sources = {}
    for block in blocks:
        for passage in _PASSAGE_BREAK.split(block.text):
            # Split embedded headings only after assigning sentence boundaries.
            starts = [0, *(m.start() for m in _HEADING.finditer(passage) if m.start())]
            for start, end in zip(starts, starts[1:] + [len(passage)]):
                if text := passage[start:end].strip():
                    sources[f"S{len(sources) + 1}"] = TextBlock(
                        text=text, page_number=block.page_number
                    )
    return sources


def _resolve_analysis(content: str, sources: dict[str, TextBlock]) -> JDAnalysis:
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("Expected a JD analysis object")

    for field, value in data.items():
        items = value if isinstance(value, list) else [value]
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            source_id = item.pop("source_id", None)
            source = sources.get(source_id) if isinstance(source_id, str) else None
            if source is None:
                location = f"{field}[{index}]" if isinstance(value, list) else field
                raise ValueError(f"Unknown or missing source ID for {location}")
            item["source_quote"] = source.text
            item["page_number"] = source.page_number

    analysis = JDAnalysis.model_validate(data)
    if analysis.title is not None:
        evidence = analysis.title_evidence
        if evidence is None or _normalized(analysis.title) not in _normalized(evidence.source_quote):
            raise ValueError("The job title must appear in its cited passage")
    return analysis


def _normalized(text: str) -> str:
    return " ".join(normalize("NFC", text).split())
