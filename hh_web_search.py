"""Search normal HH web pages when the public API rejects the runner."""
import re
from urllib.parse import urlencode
from playwright.sync_api import sync_playwright
from browser_apply import _storage_state, _looks_like_challenge
from entry_level import is_entry_level

JUNIOR = re.compile(r"(?<![a-z])(?:junior|джуниор|джун|младший|младшая)(?![a-zа-я])", re.I)
EXCLUDED = re.compile(r"full[ -]?stack|фул[ -]?ст[еэ]к|middle|senior|lead|junior\s*\+|junior\s+plus", re.I)


def title_matches_category(title, category):
    if not is_entry_level(title) or EXCLUDED.search(title):
        return False
    if category != "qa" and re.search(r"\bqa\b|tester|тестиров|quality assurance|автотест", title, re.I):
        return False
    terms = {
        "frontend": r"front[ -]?end|фронт[ -]?енд|фронт[ -]?энд|react|javascript|typescript|веб-разработчик",
        "layout": r"верст|вёрст|html|css",
        "qa": r"\bqa\b|tester|тестиров|quality assurance",
    }
    return bool(re.search(terms.get(category, r"(?!)"), title, re.I))


def search_hh_web(category, query, remote_only=True, area=None):
    """Search HH web results with the same explicit geographic/work-mode boundary as API search."""
    state = _storage_state()
    if not state:
        raise RuntimeError("HH browser search needs a saved session")
    params = {
        "text": query, "order_by": "publication_time",
        "items_on_page": "50",
    }
    if remote_only:
        params.update({"area": "113", "schedule": "remote"})
    elif area:
        params["area"] = str(area)
    url = "https://hh.ru/search/vacancy?" + urlencode(params)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(storage_state=state, locale="ru-RU")
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            if _looks_like_challenge(page):
                raise RuntimeError("HH security challenge requires human action")
            if "/account/login" in page.url:
                raise RuntimeError("HH login required")
            try:
                page.locator('[data-qa="serp-item__title"], [data-qa="vacancy-serp__vacancy-title"]').first.wait_for(timeout=10000)
            except Exception:
                body = page.locator("body").inner_text(timeout=5000).lower()
                if "ничего не найдено" in body or "по вашему запросу" in body:
                    return []
                raise RuntimeError("HH search cards not found")
            cards = page.evaluate("""() => Array.from(document.querySelectorAll('[data-qa="serp-item__title"], [data-qa="vacancy-serp__vacancy-title"]')).map(a => {
                const card = a.closest('[class*="vacancy-card--"]') || a.closest('[data-qa="vacancy-serp__vacancy"]') || a.closest('.vacancy-serp-item');
                const details = card ? card.innerText : a.innerText;
                return {title:a.innerText.trim(), url:a.href, description:details.slice(0,4000),
                        remote: /можно удал[её]нно/i.test(details),
                        location: details};
            })""")
            results = []
            for card in cards:
                title = card.get("title", "")
                if not title_matches_category(title, category):
                    continue
                # Remote searches are constrained to Russia. Hybrid results are
                # accepted only when the card itself identifies Yekaterinburg.
                if remote_only and not card.get("remote"):
                    continue
                if not remote_only and not re.search(r"екатеринбург", card.get("location", ""), re.I):
                    continue
                experience = re.search(r"\b[1-9]\s*[–—-]\s*[1-9]\s*(?:лет|год[а]?)|(?:от|from)\s*\d+\s*(?:лет|год[а]?|years?)", card.get("description", ""), re.I)
                results.append({
                    **card, "source": "hh", "category": category,
                    "experience": experience.group(0) if experience else "",
                    "collection_method": "hh_web",
                    "work_mode": "REMOTE" if remote_only else "HYBRID",
                })
            return results
        finally:
            browser.close()




def enrich_hh_vacancy(lead):
    """Read an HH vacancy through the same authenticated browser session as search.

    An HTTP status alone is not proof that a vacancy is closed: HH may return
    an access-denied or login page to non-browser clients. Only explicit
    vacancy-closure text marks a lead unavailable.
    """
    from urllib.parse import urlsplit

    url = str(lead.get("url") or "")
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.hostname not in ("hh.ru", "www.hh.ru")
            or parts.username or parts.password or parts.port not in (None, 443)
            or not re.fullmatch(r"/vacancy/\\d+/?", parts.path)):
        return {**lead, "enrichment_error": "unverified_source_url"}

    state = _storage_state()
    if not isinstance(state, dict) or not state.get("cookies"):
        return {**lead, "enrichment_error": "hh_auth_required"}

    from playwright.sync_api import sync_playwright
    browser = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(storage_state=state, locale="ru-RU")
            page = context.new_page()
            response = page.goto(url, wait_until="domcontentloaded", timeout=45000)

            final = urlsplit(page.url)
            if final.hostname not in ("hh.ru", "www.hh.ru"):
                return {**lead, "enrichment_error": "hh_untrusted_redirect"}
            if _looks_like_challenge(page):
                return {**lead, "enrichment_error": "hh_security_challenge"}
            if "/account/login" in page.url:
                return {**lead, "enrichment_error": "hh_auth_required"}

            body = page.locator("body").inner_text(timeout=10000) or ""
            if re.search(
                r"вакансия (?:закрыта|в архиве|не найдена|не существует)|"
                r"вакансия больше не актуальна|vacancy (?:is )?(?:closed|archived|not found)",
                body, re.I,
            ):
                return {**lead, "unavailable": True, "enrichment_error": "vacancy_closed"}

            status = response.status if response is not None else None
            if status in (401, 403):
                return {**lead, "enrichment_error": "hh_auth_required"}
            if status == 404:
                return {**lead, "enrichment_error": "hh_page_http_404"}
            if status is not None and status >= 500:
                return {**lead, "enrichment_error": "hh_source_http_" + str(status)}

            description = ""
            for selector in (
                '[data-qa="vacancy-description"]',
                '[data-qa="vacancy-description__text"]',
                '.vacancy-description',
            ):
                node = page.locator(selector).first
                try:
                    if node.count() and node.is_visible(timeout=1000):
                        description = node.inner_text(timeout=5000).strip()
                        if description:
                            break
                except Exception:
                    continue

            if not description:
                return {**lead, "enrichment_error": "hh_description_not_found"}
            return {
                **lead,
                "description": re.sub(r"\\s+", " ", description)[:20000],
                "enriched": True,
                "enrichment_method": "hh_authenticated_browser",
            }
    except Exception as exc:
        # Keep cookies, page content, and potentially sensitive URLs out of logs.
        return {**lead, "enrichment_error": "hh_browser_" + type(exc).__name__.lower()}
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
