"""Read-only HH session diagnostics; never submits applications."""
import requests
from browser_apply import _storage_state


def diagnose(storage_state=None):
    """Run read-only checks; callers may supply a trusted persisted session."""
    result = {"api": "not_checked", "session": "not_checked"}
    try:
        response = requests.get(
            "https://api.hh.ru/vacancies",
            params={"text": "Junior Frontend React", "per_page": 1},
            headers={"User-Agent": "JobFreelanceHunter/1.1"},
            timeout=20,
        )
        result["api_http_status"] = response.status_code
        result["api"] = "ok" if response.ok else "request_failed"
    except requests.RequestException as exc:
        result["api"] = type(exc).__name__

    state = storage_state if storage_state is not None else _storage_state()
    if not isinstance(state, dict) or not state.get("cookies"):
        result["session"] = "missing_or_invalid"
        return result

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
    })
    for cookie in state["cookies"]:
        if not isinstance(cookie, dict) or not cookie.get("name") or "value" not in cookie:
            continue
        domain = cookie.get("domain") or "hh.ru"
        session.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=domain,
            path=cookie.get("path") or "/",
            secure=bool(cookie.get("secure", False)),
        )
    try:
        response = session.get(
            "https://hh.ru/applicant/profile/me",
            allow_redirects=True,
            timeout=30,
        )
        result["session_http_status"] = response.status_code
        final_url = response.url.lower()
        body = response.text.lower()
        if any(token in body for token in (
            "подтвердите, что вы человек", "проверка безопасности",
            "security check", "captcha", "капча",
        )):
            result["session"] = "security_challenge"
        elif "/account/login" in final_url or "/login" in final_url:
            result["session"] = "login_required"
        elif response.ok and any(marker in body for marker in (
            'data-qa="mainmenu_myresumes"',
            'data-qa="mainmenu_applicantprofile"',
            "мои резюме",
        )):
            result["session"] = "authenticated"
        else:
            result["session"] = "unconfirmed"
    except requests.RequestException as exc:
        result["session"] = type(exc).__name__
    finally:
        session.close()
    return result


if __name__ == "__main__":
    print(diagnose())
