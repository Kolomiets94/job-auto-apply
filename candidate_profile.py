"""Load only explicitly labelled candidate contact details from configured profile data."""
import os
import re
from pathlib import Path

from resume_parser import extract_resume_text, ResumeParseError


_LABELS = {
    "name": r"(?:фио|фамилия\s+имя|имя|full\s+name|candidate\s+name|name)",
    "email": r"(?:e-?mail|электронная\s+почта|почта)",
    "phone": r"(?:телефон|мобильный|номер\s+телефона|phone|mobile)",
}


def _resume_text() -> str:
    inline = os.getenv("RESUME_TEXT", "").strip()
    if inline:
        return inline

    resume_value = os.getenv("RESUME", "").strip()
    if resume_value:
        if "\n" not in resume_value and "\r" not in resume_value and len(resume_value) <= 240:
            candidate = Path(resume_value).expanduser()
            if candidate.is_file():
                return extract_resume_text(str(candidate))
        return resume_value

    path = os.getenv("RESUME_FILE", "resume/profile.txt").strip()
    try:
        return extract_resume_text(path)
    except FileNotFoundError:
        return ""
    except (OSError, ResumeParseError):
        return ""


def _labelled_value(text: str, label_pattern: str) -> str:
    pattern = re.compile(
        rf"^\s*{label_pattern}\s*[:：—-]\s*(.*?)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )
    match = pattern.search(text)
    return match.group(1).strip() if match else ""


def load_candidate_profile() -> dict[str, str]:
    """Resolve contact data from explicit Render settings or labelled resume lines."""
    text = _resume_text()

    name = os.getenv("REMOTE_JOB_NAME", "").strip() or _labelled_value(text, _LABELS["name"])
    email = (
        os.getenv("REMOTE_JOB_EMAIL", "").strip()
        or os.getenv("SMTP_USER", "").strip()
        or _labelled_value(text, _LABELS["email"])
    )
    phone = os.getenv("REMOTE_JOB_PHONE", "").strip() or _labelled_value(text, _LABELS["phone"])

    # Reject malformed contact values rather than filling a form with guesses.
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        email = ""
    digits = re.sub(r"\D", "", phone)
    if not 7 <= len(digits) <= 15:
        phone = ""

    return {key: value for key, value in {
        "name": name,
        "email": email,
        "phone": phone,
    }.items() if value}
