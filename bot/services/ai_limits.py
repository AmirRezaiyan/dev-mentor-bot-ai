"""Shared limits for untrusted source code sent to external AI providers."""

MAX_AI_SUBMISSION_CHARS = 12_000


def prepare_ai_submission_excerpt(code_text: str) -> str:
    """Bound prompt size and explicitly mark when part of a submission is omitted."""
    if not isinstance(code_text, str):
        code_text = str(code_text or "")
    excerpt = code_text[:MAX_AI_SUBMISSION_CHARS]
    if len(code_text) > MAX_AI_SUBMISSION_CHARS:
        excerpt += (
            "\n\n[TRUNCATED: only the first "
            f"{MAX_AI_SUBMISSION_CHARS} characters are included; the remaining code is omitted.]"
        )
    return excerpt
