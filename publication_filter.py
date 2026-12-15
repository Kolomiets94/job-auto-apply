"""Fail-closed publication-date filter for job applications."""
import os
from collections import Counter
from datetime import datetime, date, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Asia/Yekaterinburg")


def publication_filter_reason(lead):
    """Return a privacy-safe reason explaining the publication-date decision."""
    cutoff = os.getenv("MIN_PUBLICATION_DATE", "").strip()
    if not cutoff:
        return "accepted"
    if cutoff.lower() == "today":
        threshold = datetime.now(LOCAL_TZ).date()
    else:
        try:
            threshold = date.fromisoformat(cutoff)
        except ValueError:
            raise ValueError("MIN_PUBLICATION_DATE must be YYYY-MM-DD or today")
    raw = lead.get("published") or lead.get("published_at") or lead.get("publication_date")
    if raw is None or str(raw).strip() == "":
        return "missing_date"
    if isinstance(raw, (int, float)) or (isinstance(raw, str) and raw.strip().isdigit()):
        try:
            number = float(raw)
            if number > 1e11:
                number /= 1000
            parsed_date = datetime.fromtimestamp(number, tz=timezone.utc).astimezone(LOCAL_TZ).date()
        except (ValueError, OverflowError, OSError):
            return "invalid_date"
    else:
        try:
            parsed = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(str(raw))
            except (ValueError, TypeError, IndexError, OverflowError):
                return "invalid_date"
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(LOCAL_TZ)
        parsed_date = parsed.date()
    return "accepted" if parsed_date >= threshold else "older_than_cutoff"


def build_publication_filter_diagnostics(leads):
    """Summarize date-filter outcomes without logging vacancy text or URLs."""
    counts = Counter(publication_filter_reason(lead) for lead in (leads or []))
    return {
        "total": sum(counts.values()),
        "accepted": counts["accepted"],
        "missing_date": counts["missing_date"],
        "invalid_date": counts["invalid_date"],
        "older_than_cutoff": counts["older_than_cutoff"],
        "cutoff": os.getenv("MIN_PUBLICATION_DATE", "").strip() or "disabled",
    }


def is_new_publication(lead):
    return publication_filter_reason(lead) == "accepted"
