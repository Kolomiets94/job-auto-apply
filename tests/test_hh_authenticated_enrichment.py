from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import hh_web_search


class FakeLocator:
    def __init__(self, text=""):
        self.text = text
        self.first = self

    def inner_text(self, **kwargs):
        return self.text

    def count(self):
        return 0

    def is_visible(self, **kwargs):
        return False


class FakePage:
    def __init__(self, status, body):
        self.url = "https://hh.ru/vacancy/123"
        self.status = status
        self.body = body

    def goto(self, *args, **kwargs):
        return SimpleNamespace(status=self.status)

    def locator(self, selector):
        return FakeLocator(self.body if selector == "body" else "")


class FakeBrowser:
    def __init__(self, page):
        self.page = page

    def new_context(self, **kwargs):
        return SimpleNamespace(new_page=lambda: self.page)

    def close(self):
        pass


class FakePlaywright:
    def __init__(self, page):
        self.chromium = SimpleNamespace(launch=lambda **kwargs: FakeBrowser(page))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


LEAD = {"source": "hh", "title": "Junior React", "url": "https://hh.ru/vacancy/123"}


def run_with_fake_page(page):
    with ExitStack() as stack:
        stack.enter_context(patch.object(
            hh_web_search, "_storage_state",
            return_value={"cookies": [{"name": "x", "value": "y"}]},
        ))
        stack.enter_context(patch.object(
            hh_web_search, "_looks_like_challenge", return_value=False,
        ))
        stack.enter_context(patch.object(
            hh_web_search, "sync_playwright", return_value=FakePlaywright(page),
        ))
        return hh_web_search.enrich_hh_vacancy(LEAD)


def test_missing_session_is_reported_as_auth_required():
    with patch.object(hh_web_search, "_storage_state", return_value=None):
        result = hh_web_search.enrich_hh_vacancy(LEAD)
    assert result["enrichment_error"] == "hh_auth_required"
    assert not result.get("unavailable")


def test_http_404_without_closed_marker_is_not_classified_as_closed():
    result = run_with_fake_page(FakePage(404, "Страница не найдена"))
    assert result["enrichment_error"] == "hh_page_http_404"
    assert not result.get("unavailable")


def test_explicit_closed_marker_is_classified_as_unavailable():
    result = run_with_fake_page(FakePage(200, "Вакансия в архиве"))
    assert result["unavailable"] is True
    assert result["enrichment_error"] == "vacancy_closed"
