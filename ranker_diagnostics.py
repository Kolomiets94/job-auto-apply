"""Explain ranker rejections without changing eligibility decisions."""

HARD_CONSTRAINT_REASONS = {
    "excluded employer",
    "hybrid is allowed only in Yekaterinburg",
    "office work is excluded; fully remote only",
    "remote work format is not confirmed",
    "mandatory nonlocal relocation",
    "known stale vacancy (2023)",
    "explicit location/work-authorization restriction",
    "salary outside configured range",
}

PROFILE_FIT_REASONS = {
    "non-target QA role",
    "excluded job title",
    "mandatory unsupported stack",
    "SQL outside confirmed stack",
    "non-target job title",
    "job title outside target roles",
    "experience from 3 years",
    "experience range above 3 years",
    "three years required",
    "experience above 3 years",
    "layout entry level not confirmed",
    "not Junior or 0-3 years",
    "freelance title outside demonstrated stack",
    "freelance title requires unsupported technology",
    "freelance project too complex/out of scope",
}


def classify_rank_reason(reason):
    """Return a stable diagnostic group and rule key for a first-fired reason."""
    value = str(reason or "unknown")
    if value in HARD_CONSTRAINT_REASONS:
        return "hard_constraint", value
    if value in PROFILE_FIT_REASONS:
        return "profile_fit", value
    return "needs_review", value
