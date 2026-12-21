"""Rank leads by expected profitability and resume fit."""
import re
from typing import Any, Dict
from entry_level import is_entry_level, is_placement
from salary_policy import salary_decision

SKILLS = {
    "react": 1.0, "typescript": 1.0, "javascript": .8, "js": .45, "html": .7,
    "css": .7, "scss": .7, "figma": .5, "redux": .7, "redux toolkit": .8,
    "rest api": .6, "vite": .55, "webpack": .55, "git": .4,
    "frontend": .65, "front-end": .65, "верстка": .7, "вёрстка": .7,
    "верстка сайта": .85, "вёрстка сайта": .85, "верстальщик": .85,
    "лендинг": .55, "landing": .55, "адаптив": .5, "сайт": .25,
}
BLOCK = (
    "middle", "mid-level", "mid level", "senior", "lead ", "team lead", "tech lead", "head of", "manager", "director",
    "react native", "flutter", "angular", "vue.js", "vuejs", "vue 3", "vue 2", "nuxt",
    "node.js required",
    "ai engineer", "ai agent engineer", "machine learning engineer", "ml engineer", "security engineer", "security analyst", "cybersecurity",
    "coreldraw", "полиграф", "типограф", "для печати", "визитк",
    "логотип", "illustrator", "интерьер", "3d-модел",
)
RUSSIA_SOURCES = {"hh", "habr_career", "trudvsem", "geekjob", "getmatch", "zarplata", "remote_job_ru", "superjob", "fl_ru", "habr_freelance", "freelancehunt"}
INTERNATIONAL_SOURCES = {"remoteok", "jobicy", "remotive", "weworkremotely", "arbeitnow", "jooble", "peopleperhour", "prolinker", "prolinker_firecrawl", "upwork_frontend", "freelancer_com"}
FREELANCE_SOURCES = {"fl_ru", "habr_freelance", "freelancehunt", "peopleperhour", "prolinker", "prolinker_firecrawl", "upwork_frontend", "weblancer", "freelancer_com"}
TARGET_TITLE_TERMS = (
    "frontend", "front-end", "front end", "фронтенд", "фронтэнд", "фронт-енд", "react", "typescript", "javascript",
    "верстальщик", "верстка", "вёрстка", "html", "css", "веб-разработчик",
)
NON_TARGET_TITLE_TERMS = (
    "architect", "assessor", "annotator", "trainer", "evaluator",
    "data scientist", "data engineer", "product manager", "project manager",
)

# Frameworks and specialties outside the candidate's demonstrated frontend stack.
# Check the project title rather than incidental words in its description.
FREELANCE_TITLE_EXCLUDE = (
    "angular", "mean stack", "knowledge of mean", "ms access", "microsoft access",
    "ui ux designer", "ui/ux designer", "ux designer", "mongodb", "wordpress", "woocommerce",
    "arcgis", "jquery", "drupal", "shopify", "webflow",
    "vue", "nuxt", "svelte", "php", "laravel", "django",
    "magento", "prestashop", "java engineer", "java developer",
    "c# developer", "c# engineer", "blazor", "asp.net",
    "mobile platform", "mobile app", "android", "ios app",
    "full-time", "full time", "webshop", "e-commerce platform",
    "tilda", "тильда", "тильде", "макетов книг", "верстка книг", "вёрстка книг",
    "выдачи заданий на почту",
)

FREELANCE_TOO_COMPLEX = (
    "architect", "архитектор", "devops", "kubernetes", "terraform", "microservices",
    "микросервис", "highload", "high-load", "machine learning", "data engineer",
    "blockchain", "web3", "smart contract", "1c", "bitrix", "битрикс",
    "django", "laravel", "spring boot", ".net", "golang", "rust",
)


def _text(lead: Dict[str, Any]) -> str:
    return " ".join(
        str(lead.get(k) or "")
        for k in ("title", "description", "requirements", "category", "location", "region")
    ).lower()


def _money(lead: Dict[str, Any]) -> float:
    s = lead.get("budget") or lead.get("salary") or ""
    if isinstance(s, dict):
        vals = [x for x in (s.get("from"), s.get("to"), s.get("amount")) if isinstance(x, (int, float))]
        return float(max(vals)) if vals else 0.0
    nums = [
        float(x.replace(" ", "").replace(",", "."))
        for x in re.findall(r"\d[\d ]*(?:[.,]\d+)?", str(s))
    ]
    return max(nums, default=0.0)


def _explicit_salary_rejected(lead: Dict[str, Any]) -> bool:
    return salary_decision(lead) == "rejected"


def _location_rejected(lead: Dict[str, Any], text: str) -> bool:
    source = str(lead.get("source") or "").lower()
    # Explicit residence/right-to-work restrictions apply regardless of source.
    # A Russian job board can still carry a vacancy limited to US/UK/EU residents.
    all_location_text = f"{lead.get('location') or ''} {text}".lower()
    restricted_foreign = re.search(
        r"\b(?:must reside in|must be located in|must live in|must be based in|"
        r"residents? of|right to work in)\b.{0,45}\b(?:the\s+)?(?:us|u\.s\.|united states|"
        r"uk|united kingdom|eu|europe|canada|australia|new zealand|singapore)\b|"
        r"\b(?:us only|u\.s\. only|uk only|eu only|europe only|canada only|"
        r"australia only|new zealand only)\b",
        all_location_text,
    )
    if restricted_foreign:
        return True
    if source in INTERNATIONAL_SOURCES and source not in FREELANCE_SOURCES:
        location = str(lead.get("location") or "").lower().strip()
        eligibility_text = f"{location} {text}".lower()

        excluded_russia = re.search(
            r"\b(?:not|no|excluding|except|outside)\b.{0,45}\brussia\b|"
            r"\brussia\b.{0,45}\b(?:excluded|not available|not eligible|not supported)\b|"
            r"не\s+(?:нанимаем|принимаем|рассматриваем).{0,45}росси[яию]|"
            r"росси[яию].{0,45}не\s+(?:доступна|подходит|принимается)",
            eligibility_text,
        )
        if excluded_russia:
            return True

        if any(term in eligibility_text for term in (
            "work authorization", "work authorisation",
            "visa sponsorship is not available", "no visa sponsorship",
        )):
            return True

        # A candidate-residence restriction is incompatible only when it
        # names a country/region other than Russia.
        restricted_foreign = re.search(
            r"\b(?:must reside in|must be located in|must live in|must be based in|"
            r"residents? of|right to work in)\b.{0,45}\b(?:the\s+)?(?:us|u\.s\.|united states|"
            r"uk|united kingdom|eu|europe|canada|australia|new zealand|singapore)\b|"
            r"\b(?:us only|u\.s\. only|uk only|eu only|europe only|canada only|"
            r"australia only|new zealand only)\b",
            eligibility_text,
        )
        if restricted_foreign:
            return True

        # A country-specific foreign location remains a hard restriction,
        # even if a separate sentence mentions Russia. Broad regions such as
        # Europe/EMEA can be accepted when Russia eligibility is explicit.
        broad_location = any(term in location for term in (
            "worldwide", "anywhere", "global", "remote", "all locations",
            "europe", "emea", "asia", "north america", "latin america", "americas",
        ))
        if location and not broad_location and not re.search(
            r"\brussia\b|росси[яию]", location
        ):
            return True

        # Residence in Russia is itself a valid geographic match, including
        # listings whose location field is broader (for example, Europe).
        explicit_russia = re.search(
            r"\b(?:open to|accept(?:ing)?|hire(?:s|d|ing)?|work from|residing in|"
            r"must reside in|must be located in|must live in|residents? of|"
            r"candidates? in|applicants? in|eligible in|available in|remote in)\b[^\n.!?;]{0,45}\brussia\b|"
            r"\brussia\b[^\n.!?;]{0,45}\b(?:eligible|allowed|accepted|available|remote|candidates|applicants|hire)\b|"
            r"(?:можно|доступн[аоы]?|принимаем|нанимаем|кандидат[ыа]?|работать|удал[её]нно|проживать)[^\n.!?;]{0,45}росси[яию]|"
            r"росси[яию][^\n.!?;]{0,45}(?:можно|доступн[аоы]?|принимаем|нанимаем|кандидат[ыа]?|работать|удал[её]нно|проживать)",
            eligibility_text,
        )
        if explicit_russia or re.search(r"\brussia\b|росси[яию]", location):
            return False

        # Worldwide/remote labels do not establish hiring eligibility by themselves.
        return True

    return False


def _role_category(lead: Dict[str, Any]) -> str:
    """Route jobs to the user's preferred role/resume order."""
    title = str(lead.get("title") or "").lower()
    # Frontend wins when HTML/CSS also appears in the title.
    if any(x in title for x in ("frontend", "front-end", "front end", "фронтенд", "фронтэнд", "фронт-енд", "react", "typescript", "javascript", "веб-разработчик")):
        return "frontend"
    if any(x in title for x in ("верстальщик", "верстка", "вёрстка", "html", "css")):
        return "layout"
    return str(lead.get("category") or "other").lower()


ROLE_PRIORITY = {"frontend": 0, "layout": 1}

# These sources only publish remote jobs or apply an explicit remote-only filter.
REMOTE_ONLY_SOURCES = {
    "remoteok", "jobicy", "remotive", "weworkremotely", "arbeitnow",
    "habr_career", "trudvsem", "getmatch", "zarplata", "remote_job_ru",
}


def _field_text(value: Any) -> str:
    """Flatten common HH/API work-format values without losing their IDs."""
    if isinstance(value, dict):
        return " ".join(str(value.get(key) or "") for key in ("id", "name", "title", "value"))
    if isinstance(value, (list, tuple, set)):
        return " ".join(_field_text(item) for item in value)
    return str(value or "")


def _is_yekaterinburg(lead: Dict[str, Any]) -> bool:
    place = " ".join(
        str(lead.get(key) or "")
        for key in ("location", "region", "city", "area", "address")
    ).casefold()
    return any(name in place for name in ("екатеринбург", "yekaterinburg", "ekaterinburg"))


def _work_mode(lead: Dict[str, Any]) -> str:
    """Classify the advertised work format conservatively.

    Explicit API work_mode wins. When only descriptive text is available,
    hybrid/office wording takes precedence over incidental mentions of remote.
    """
    remote_pattern = r"\bremote\b|удал[её]н|дистанцион"
    hybrid_pattern = r"\bhybrid\b|гибрид"
    office_pattern = (
        r"\bon[\s-]?site\b|\bin[\s-]?office\b|\boffice[\s-]?(?:only|based)\b|"
        r"работа\s+в\s+офисе|только\s+(?:в\s+)?офисе|офисн(?:ый|ая|ое)\s+формат|"
        r"на\s+месте\s+работодателя"
    )

    explicit_mode = _field_text(lead.get("work_mode")).casefold()
    if explicit_mode:
        if re.search(hybrid_pattern, explicit_mode):
            return "hybrid"
        if re.search(office_pattern, explicit_mode) or re.search(
            r"\b(?:on[_ -]?site|onsite|office)\b", explicit_mode
        ):
            return "office"
        if re.search(remote_pattern, explicit_mode):
            return "remote"

    structured = " ".join(
        _field_text(lead.get(key))
        for key in ("work_format", "work_formats", "workplace_type", "workplace")
        if lead.get(key) not in (None, "", [], {})
    ).casefold()
    if structured:
        if re.search(hybrid_pattern, structured):
            return "hybrid"
        if re.search(office_pattern, structured) or re.search(
            r"\b(?:on[_ -]?site|onsite|office)\b", structured
        ):
            return "office"
        if re.search(remote_pattern, structured):
            return "remote"

    title_text = str(lead.get("title") or "").casefold()
    if re.search(r"\boffice\b|офис", title_text):
        return "office"

    text = " ".join(
        str(lead.get(key) or "")
        for key in ("title", "description", "requirements", "schedule", "employment_format")
    ).casefold()
    if re.search(hybrid_pattern, text):
        return "hybrid"
    if re.search(office_pattern, text):
        return "office"
    if re.search(remote_pattern, text):
        return "remote"

    source = str(lead.get("source") or "").lower()
    # Only sources whose collection query/filter guarantees remote-only results
    # may infer remote when the listing omits a structured work-mode field.
    # HH is deliberately excluded: an absent HH work format is unknown.
    if source in FREELANCE_SOURCES or source in REMOTE_ONLY_SOURCES:
        return "remote"
    return "unknown"


def _work_format_rejection(lead: Dict[str, Any]) -> str | None:
    """Enforce the documented work-mode policy for employment vacancies.

    Remote roles are accepted only when remote is explicit or guaranteed by a
    remote-only source. Hybrid is limited to Yekaterinburg; office and unknown
    formats fail closed. Freelance projects use a separate eligibility policy.
    """
    source = str(lead.get("source") or "").lower()
    if source in FREELANCE_SOURCES:
        return None

    mode = _work_mode(lead)
    if mode == "remote":
        return None
    if mode == "hybrid":
        return None if _is_yekaterinburg(lead) else "hybrid is allowed only in Yekaterinburg"
    if mode == "office":
        return None if _is_yekaterinburg(lead) else "office work is excluded; fully remote only"
    return "remote work format is not confirmed"



def _manual_review_metadata(lead: Dict[str, Any], reason: str) -> Dict[str, Any]:
    """Mark borderline role/level mismatches for review without making them eligible."""
    title = str(lead.get("title") or "").lower()
    details = " ".join(str(lead.get(k) or "") for k in ("description", "requirements", "experience")).lower()
    target_in_title = any(term in title for term in TARGET_TITLE_TERMS)
    target_in_details = any(term in details for term in TARGET_TITLE_TERMS)
    borderline = (
        (reason == "job title outside target roles" and target_in_details)
        or (reason == "not Junior or 0-3 years" and target_in_title)
        or (reason == "layout entry level not confirmed" and _role_category(lead) == "layout")
    )
    if not borderline:
        return {}
    return {
        "manual_review_required": True,
        "manual_review_reason": reason,
        "eligible": False,
    }

def rank_lead(lead: Dict[str, Any]) -> Dict[str, Any]:
    text = _text(lead)
    title = str(lead.get("title") or "").lower()
    employer = " ".join(str(lead.get(key) or "") for key in ("company", "employer", "company_name")).casefold()
    excluded_employers = ("aston", "preax", "edmagit")
    if any(re.search(rf"(?<![a-zа-я0-9]){re.escape(name)}(?![a-zа-я0-9])", employer) for name in excluded_employers):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "excluded employer"}
    if re.search(r"\bqa\b|tester|тестиров|quality assurance|автотест", title, re.I):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "non-target QA role"}
    # Full Stack is never auto-approved. Frontend-focused listings go to a human;
    # other Full Stack roles remain outside the target profile.
    full_stack_title = re.search(r"\bfull[ -]?stack\b", title, re.I)
    frontend_focus = any(term in (title + " " + text) for term in (
        "frontend", "front-end", "front end", "react", "typescript",
        "javascript", "фронтенд", "фронтэнд",
    ))
    if full_stack_title:
        if frontend_focus:
            return {
                **lead, "profit_score": 0, "eligible": False,
                "manual_review_required": True,
                "manual_review_reason": "Full Stack role requires frontend-focus verification",
                "rank_reason": "Full Stack requires manual review",
            }
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "non-target Full Stack role"}

    # Exclude non-Junior roles by title, not incidental descriptions.
    if any(x in title for x in BLOCK) or re.search(r"(?<![a-z])vue(?![a-z])", title):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "excluded job title"}

    # Classify the advertised role before evaluating incidental technology mentions.
    # SQL in a Data/Data Platform/Analytics/Architecture vacancy must not turn an
    # unrelated role into a frontend manual-review candidate.
    source = str(lead.get("source") or "").lower()
    if source not in FREELANCE_SOURCES and re.search(
        r"\\b(?:data scientist|data engineer|data analyst|dwh analyst|dwh engineer|"
        r"data platform|platform engineer|system analyst|systems analyst|"
        r"customer solution architect|solution architect|software architect|"
        r"backend developer|back-end developer|back end developer|golang developer|go developer)\\b|"
        r"(?:дата[- ]?сайентист|дата[- ]?инженер|аналитик\\s+dwh|инженер\\s+dwh|"
        r"инженер[- ]разработчик\\s+дата[- ]платформы|системный аналитик|"
        r"архитектор\\s+(?:решений|программного обеспечения))",
        title,
        re.I,
    ):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "non-target specialty"}

    # Unknown work format is not evidence of incompatibility: hold it for review.
    if _work_mode(lead) == "unknown" and str(lead.get("source") or "").lower() not in FREELANCE_SOURCES:
        return {
            **lead, "profit_score": 0, "eligible": False,
            "manual_review_required": True,
            "manual_review_reason": "work format is unknown",
            "rank_reason": "work format requires manual review",
        }

    # Hybrid is allowed only in Yekaterinburg; office is allowed only there.
    # Remote must be explicit or guaranteed by a remote-only source.
    # Hybrid and office are allowed only in Yekaterinburg; unknown formats go to review.
    work_format_rejection = _work_format_rejection(lead)
    if work_format_rejection:
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": work_format_rejection}
    details = " ".join(str(lead.get(k) or "") for k in ("description", "requirements")).lower()
    # Exclude explicit mandatory relocation to another city even if office is not in title.
    relocation = any(x in details for x in (
        "обязателен переезд", "переезд обязателен", "необходим переезд",
        "готовность к переезду обязательна", "relocation required",
        "must relocate", "required to relocate"
    ))
    local = _is_yekaterinburg(lead)
    if relocation and not local:
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "mandatory nonlocal relocation"}
    # Keep mandatory unsupported frameworks excluded, while allowing optional mentions.
    requirements = " ".join(str(lead.get(k) or "") for k in ("description", "requirements")).lower()
    required_parts = re.split(r"[\n.!?;]", requirements)
    optional_markers = ("optional", "nice to have", "nice-to-have", "not required", "необязател", "будет плюсом", "как плюс")
    unsupported = ("vue", "angular", "react native", "flutter", "next.js", "nextjs")
    if any(any(term in part for term in unsupported) and not any(marker in part for marker in optional_markers)
           and any(marker in part for marker in ("required", "requirements", "must have", "mandatory", "обязательно", "требуется", "требования"))
           for part in required_parts):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "mandatory unsupported stack"}
    # SQL is not in the confirmed candidate stack. Only an explicitly mandatory
    # SQL requirement is a hard blocker; ambiguous mentions go to human review.
    sql_parts = re.split(r"[\n.!?;]", text)
    optional_sql = ("optional", "nice to have", "nice-to-have", "not required",
                    "not mandatory", "preferred", "would be a plus",
                    "не требуется", "необязател", "будет плюсом", "как плюс",
                    "желательно", "приветствуется")
    sql_mentions = [part for part in sql_parts
                    if re.search(r"\b(?:sql|mysql|postgresql)\b", part)]
    mandatory_sql = any(
        not any(marker in part for marker in optional_sql)
        and re.search(
            r"(?:\b(?:required|mandatory|must have|must know)\b|обязательн[аоы]?|требуется|необходим[оа]?).{0,45}\b(?:sql|mysql|postgresql)\b|"
            r"\b(?:sql|mysql|postgresql)\b.{0,45}(?:\b(?:required|mandatory|must have)\b|обязательн[аоы]?|требуется|необходим[оа]?)",
            part,
        )
        for part in sql_mentions
    )
    if mandatory_sql:
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "SQL outside confirmed stack"}
    ambiguous_sql = [
        part for part in sql_mentions
        if not any(marker in part for marker in optional_sql)
    ]
    if ambiguous_sql:
        return {
            **lead, "profit_score": 0, "eligible": False,
            "manual_review_required": True,
            "manual_review_reason": "SQL requirement is ambiguous",
            "rank_reason": "SQL requires manual review",
        }
    # Known stale listing: Thimble.cz remote-job vacancy from September 2023.
    # Do not send a real application to this archived-era posting.
    if "remote-job.ru/vacancy/show/729285/" in str(lead.get("url") or ""):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "known stale vacancy (2023)"}
    if _location_rejected(lead, text):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "explicit location/work-authorization restriction"}

    source = str(lead.get("source") or "").lower()
    title = str(lead.get("title") or "").lower()
    if source not in FREELANCE_SOURCES:
        if any(x in title for x in NON_TARGET_TITLE_TERMS):
            return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "non-target job title"}
        if not any(x in title for x in TARGET_TITLE_TERMS):
            return {**lead, **_manual_review_metadata(lead, "job title outside target roles"), "profit_score": 0, "eligible": False, "rank_reason": "job title outside target roles"}
        experience = re.sub(r"\s*([–—-])\s*", r"\1", str(lead.get("experience") or "").lower())
        category_for_experience = _role_category(lead)
        if re.search(r"(?:от|from|at least|minimum|min\.?|не менее)\s*[3-9]\s*(?:год|года|лет|years?)", experience):
            return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "experience from 3 years"}
        if re.search(r"\b\d+[-–—][4-9]\d*\s*(?:год|года|лет|years?)", experience):
            return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "experience range above 3 years"}
        if re.search(r"(?<![\d–—-])\b3\s*(?:год|года|лет|years?)", experience):
            return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "three years required"}
        if re.search(r"(?<![\d–—-])\b[4-9]\s*(?:год|года|лет|years?)", experience):
            return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "experience above 3 years"}
        # Generic layout titles must still show an entry-level signal.
        if category_for_experience == "layout" and not is_entry_level(title):
            entry_signal = any(term in (experience + " " + details) for term in (
                "начинающ", "без опыта", "не требуется опыт", "no experience",
                "entry level", "entry-level",
            ))
            if not entry_signal:
                return {**lead, **_manual_review_metadata(lead, "layout entry level not confirmed"), "profit_score": 0, "eligible": False, "rank_reason": "layout entry level not confirmed"}
        if category_for_experience != "layout":
            one_year = bool(re.search(r"(?:от|from|at least)\s*1\s*(?:год|года|year)|\b1\s*\+?\s*(?:год|года|year)", experience))
            zero_to_three = bool(re.search(r"\b[01]\s*[-–—]\s*3\s*(?:год|года|лет|years?)", experience))
            no_experience = bool(re.search(r"без опыта|не требуется опыт|no experience|entry.level|0\s*[-–—]\s*[12]\s*(?:год|года|лет|years?)", experience + " " + details))
            # The entry-level signal may appear in the description rather than
            # the title (common on Russian job boards). Check both, while keeping
            # explicit senior experience limits above as hard blockers.
            entry_level_signal = (
                is_entry_level(title + " " + details)
                or bool(re.search(r"\b(?:entry|entry-level|entry level)\b", experience))
            )
            if not entry_level_signal and not (one_year or zero_to_three or no_experience):
                return {**lead, **_manual_review_metadata(lead, "not Junior or 0-3 years"), "profit_score": 0, "eligible": False, "rank_reason": "not Junior or 0-3 years"}
            # A range ending at 3 years is acceptable; "from 3 years" is not.
            if re.search(r"(?<![\d–—-])\b[4-9]\s*(?:[-–—]\s*\d+\s*)?(?:год|года|лет|years?)", experience):
                return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "experience above 3 years"}

    if source in FREELANCE_SOURCES and not any(x in title for x in (
        "react", "typescript", "javascript", "frontend", "front-end", "front end",
        "фронтенд", "html", "css", "верст", "вёрст", "лендинг", "landing",
    )):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "freelance title outside demonstrated stack"}

    if source in FREELANCE_SOURCES and any(x in title for x in FREELANCE_TITLE_EXCLUDE):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "freelance title requires unsupported technology"}

    if source in FREELANCE_SOURCES and any(x in text for x in FREELANCE_TOO_COMPLEX):
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "freelance project too complex/out of scope"}

    salary_status = salary_decision(lead)
    if salary_status == "rejected":
        return {**lead, "profit_score": 0, "eligible": False, "rank_reason": "salary outside configured range"}
    salary_review_required = salary_status == "manual_review"

    matched = [k for k in SKILLS if k in text]
    fit = sum(SKILLS[k] for k in matched) / max(sum(SKILLS.values()), 1)
    budget = _money(lead)
    budget_score = (.25 if source in FREELANCE_SOURCES else
                    min(budget / 30000.0, 1.0) if budget else .25)
    quick = .15 if any(x in text for x in ("лендинг", "landing", "верст", "fix", "bug", "правк")) else 0
    competition = lead.get("proposals")
    comp_score = .15 if isinstance(competition, int) and competition < 10 else 0
    resume_match = lead.get("match_score")
    resume_score = (resume_match / 100.0) if isinstance(resume_match, (int, float)) else 0

    # Prefer Russian-market vacancies when otherwise comparable. Explicit Russian
    # sources, Russian-language listings, and listings located in Russia receive
    # a modest ranking bonus; this does not exclude international remote roles.
    location_text = " ".join(str(lead.get(k) or "") for k in ("location", "region", "city")).lower()
    is_russian_market = (
        source in RUSSIA_SOURCES
        or str(lead.get("language") or "").lower() in ("ru", "русский", "russian")
        or any(term in location_text for term in ("россия", "russia", "рф"))
    )
    score = round(min(100, (fit * .45 + budget_score * .25 + quick + comp_score + resume_score * .25) * 100))
    if is_russian_market:
        score = min(100, score + 15)
    placement = is_placement(title)
    if placement:
        score = min(100, score + 20)
    category = _role_category(lead)
    return {
        **lead,
        "opportunity_type": "paid_placement" if placement else "junior_vacancy",
        "category": category,
        "role_priority": ROLE_PRIORITY.get(category, 99),
        "profit_score": score,
        # One relevant skill is enough to enter the shortlist; safety filters above still apply.
        "eligible": bool(matched) and score >= 8,
        "matched_skills": matched,
        "salary_review_required": salary_review_required,
        "rank_reason": "salary requires manual review" if salary_review_required else "role priority + skill fit + budget + speed + competition + resume fit",
    }


def rank_leads(leads):
    ranked = [rank_lead(x) for x in leads]
    eligible = (x for x in ranked if x["eligible"])
    # Primary order requested by the user: Frontend -> layout.
    # Within the same role, keep the strongest fit/profit score first.
    return sorted(
        eligible,
        key=lambda x: (x.get("role_priority", 99), -x.get("ats_score", 0), -x.get("profit_score", 0)),
    )

