"""AI-assisted Playwright form filling with outbound requests blocked after navigation.

The model sees field metadata only. Candidate values stay local. This module
never clicks a submit control and blocks form/network submission requests.
"""
from __future__ import annotations

import os
from urllib.parse import urlsplit
from typing import Any

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

from ai_field_mapper import AIFieldMappingError, map_form_fields
from browser_runtime import BrowserRuntimeError, launch_browser


BUILTIN_HOSTS = {
    "jobs.lever.co", "boards.greenhouse.io", "job-boards.greenhouse.io",
    "apply.workable.com", "jobs.ashbyhq.com", "careers.smartrecruiters.com",
}
STATIC_RESOURCE_TYPES = {"script", "stylesheet", "image", "font"}


def _allowed_host(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    configured = {
        item.strip().lower()
        for item in os.getenv("EXTERNAL_APPLY_HOSTS", "").split(",")
        if item.strip()
    }
    return (
        parts.scheme == "https"
        and bool(host)
        and not parts.username
        and not parts.password
        and parts.port in (None, 443)
        and (host in BUILTIN_HOSTS or host in configured)
    )


def request_is_allowed(
    *,
    method: str,
    resource_type: str,
    request_url: str,
    origin: str,
    is_navigation: bool,
    is_initial_navigation: bool = False,
    allow_static_resources: bool = True,
) -> bool:
    """Pure policy: only the exact first document GET and same-origin static GETs pass."""
    if is_initial_navigation:
        return method.upper() == "GET" and request_url == origin
    parts, origin_parts = urlsplit(request_url), urlsplit(origin)
    same_origin = (
        parts.scheme == origin_parts.scheme
        and parts.netloc.lower() == origin_parts.netloc.lower()
    )
    return (
        allow_static_resources
        and not is_navigation
        and same_origin
        and method.upper() == "GET"
        and resource_type in STATIC_RESOURCE_TYPES
    )


def _field_metadata(field: Any) -> dict[str, Any]:
    data = field.evaluate(
        """el => ({
          label: Array.from(el.labels || []).map(x => x.innerText || "").join(" ").slice(0, 180),
          aria_label: (el.getAttribute("aria-label") || "").slice(0, 180),
          placeholder: (el.getAttribute("placeholder") || "").slice(0, 180),
          name: (el.getAttribute("name") || "").slice(0, 100),
          id: (el.getAttribute("id") || "").slice(0, 100),
          type: (el.getAttribute("type") || "text").toLowerCase(),
          autocomplete: (el.getAttribute("autocomplete") || "").slice(0, 80),
          required: el.required || el.getAttribute("aria-required") === "true"
        })"""
    )
    return data


def _install_network_guard(context: Any, page: Any, start_url: str) -> dict[str, bool]:
    origin = start_url
    initial_navigation_seen = {"value": False}
    network_state = {"static_resources_allowed": True}

    def guard(route: Any) -> None:
        request = route.request
        initial = (
            request.is_navigation_request()
            and request.frame == page.main_frame
            and not initial_navigation_seen["value"]
            and request.url == start_url
        )
        if initial:
            initial_navigation_seen["value"] = True
        if request_is_allowed(
            method=request.method,
            resource_type=request.resource_type,
            request_url=request.url,
            origin=origin,
            is_navigation=request.is_navigation_request(),
            is_initial_navigation=initial,
            allow_static_resources=network_state["static_resources_allowed"],
        ):
            route.continue_()
        else:
            route.abort()

    context.route("**/*", guard)
    context.route_web_socket("**/*", lambda websocket: websocket.close())
    context.add_init_script(
        """(() => {
          const block = event => { event.preventDefault(); event.stopImmediatePropagation(); };
          document.addEventListener("submit", block, true);
          HTMLFormElement.prototype.submit = function() {};
          HTMLFormElement.prototype.requestSubmit = function() {};
        })();"""
    )
    return network_state


def apply_external_with_ai_fill_only(lead: dict[str, Any], proposal: str) -> dict[str, str]:
    url = str(lead.get("apply_url") or lead.get("url") or "").strip()
    if not _allowed_host(url):
        return {"status": "NEEDS_CONFIRMATION", "reason": "external_host_not_allowlisted"}
    if os.getenv("AI_FORM_FILL_ENABLED") != "1":
        return {"status": "SHORTLISTED", "reason": "ai_form_fill_disabled"}

    name = os.getenv("REMOTE_JOB_NAME", "").strip()
    email = (os.getenv("REMOTE_JOB_EMAIL") or os.getenv("SMTP_USER") or "").strip()
    phone = os.getenv("REMOTE_JOB_PHONE", "").strip()
    values = {
        "name": name,
        "email": email,
        "phone": phone,
        "cover_letter": proposal,
        "github": os.getenv("REMOTE_JOB_GITHUB", "").strip(),
        "location": os.getenv("REMOTE_JOB_LOCATION", "").strip(),
    }

    browser = None
    try:
        with sync_playwright() as playwright:
            browser = launch_browser(playwright)
            context = browser.new_context(locale="ru-RU", service_workers="block")
            page = context.new_page()
            network_state = _install_network_guard(context, page, url)
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            network_state["static_resources_allowed"] = False
            if page.url != url:
                return {"status": "NEEDS_CONFIRMATION", "reason": "external_redirect_blocked"}

            body = (page.locator("body").inner_text(timeout=5000) or "").lower()
            if any(term in body for term in (
                "captcha", "turnstile", "verify you are human", "проверка безопасности"
            )):
                return {"status": "NEEDS_HUMAN", "reason": "external_security_challenge"}

            forms = page.locator("form")
            if forms.count() != 1:
                return {"status": "NEEDS_CONFIRMATION", "reason": "external_form_ambiguous"}
            form = forms.first

            unsupported = form.locator(
                'select[required], input[type="checkbox"][required], '
                'input[type="radio"][required], input[type="file"][required], '
                '[aria-required="true"]:not(input):not(textarea)'
            )
            if unsupported.count():
                return {"status": "NEEDS_CONFIRMATION", "reason": "external_required_control_unsupported"}

            fields = form.locator(
                'input:not([type="hidden"]):not([type="submit"]):not([type="button"]):'
                'not([type="reset"]):not([type="file"]):not([type="checkbox"]):'
                'not([type="radio"]), textarea'
            )
            metadata = []
            locators = []
            for index in range(fields.count()):
                field = fields.nth(index)
                if not field.is_visible() or not field.is_enabled():
                    continue
                details = _field_metadata(field)
                if details["type"] not in ("text", "email", "tel", "url", "search") and field.evaluate(
                    "el => el.tagName.toLowerCase() !== 'textarea'"
                ):
                    if details["required"]:
                        return {"status": "NEEDS_CONFIRMATION", "reason": "external_required_field_unsupported"}
                    continue
                metadata.append(details)
                locators.append(field)

            if not metadata:
                return {"status": "NEEDS_CONFIRMATION", "reason": "external_no_supported_fields"}

            mappings = map_form_fields(metadata)
            for index, details in enumerate(metadata):
                key = mappings.get(index)
                if details["required"] and (key is None or not values.get(key)):
                    return {"status": "NEEDS_CONFIRMATION", "reason": "external_required_field_unmapped"}
            for index, key in mappings.items():
                value = values.get(key, "")
                if value:
                    locators[index].fill(value)

            return {
                "status": "NEEDS_CONFIRMATION",
                "reason": "ai_fields_filled_manual_review_required",
                "filled_fields": str(sum(1 for key in mappings.values() if values.get(key))),
            }
    except AIFieldMappingError as exc:
        return {"status": "NEEDS_CONFIRMATION", "reason": str(exc)}
    except BrowserRuntimeError:
        return {"status": "FAILED", "reason": "external_browser_unavailable"}
    except PlaywrightTimeoutError:
        return {"status": "FAILED", "reason": "external_browser_timeout"}
    except Exception:
        return {"status": "FAILED", "reason": "ai_fill_only_execution_error"}
    finally:
        if browser is not None:
            browser.close()
