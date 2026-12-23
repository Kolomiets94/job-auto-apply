"""Restricted Browser Use 0.x adapter for manual-review-only application filling.

This intentionally pins the pre-1.0 action-based engine. Browser Use 1.x executes
model-authored Python in a persistent REPL, which is not an acceptable boundary
for a fill-only application flow.
"""
import asyncio
import os
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit


STATIC_RESOURCE_TYPES = {"script", "stylesheet", "image", "font"}
FILLABLE_INPUT_TYPES = {"text", "email", "tel", "url", "search"}
VALUE_KEYS = {"name", "email", "phone", "cover_letter", "github", "location"}


@dataclass
class BrowserUseRequestPolicy:
    """Allow only the first same-origin page load and its static GET resources."""

    initial_url: str
    initial_document_seen: bool = False
    page_loaded: bool = False

    @property
    def host(self) -> str:
        return (urlsplit(self.initial_url).hostname or "").lower()

    def mark_dom_content_loaded(self, *_args) -> None:
        self.page_loaded = True

    def allows(
        self,
        method: str,
        resource_type: str,
        url: str,
        redirected_from_url: str | None = None,
    ) -> bool:
        if method.upper() != "GET" or self.page_loaded:
            return False
        parsed = urlsplit(url)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() != self.host:
            return False
        if resource_type == "document":
            target = urlsplit(self.initial_url)
            same_initial_document = (
                parsed.scheme == target.scheme
                and (parsed.hostname or "").lower() == (target.hostname or "").lower()
                and parsed.port == target.port
                and parsed.path == target.path
                and parsed.query == target.query
            )
            if same_initial_document and not self.initial_document_seen:
                self.initial_document_seen = True
                return True
            if redirected_from_url:
                previous = urlsplit(redirected_from_url)
                return (
                    previous.scheme == "https"
                    and (previous.hostname or "").lower() == self.host
                )
            return False
        return resource_type in STATIC_RESOURCE_TYPES


def is_fillable_field(tag_name: str, attributes: dict[str, str]) -> bool:
    """Only permit ordinary text inputs and textareas; never buttons or controls."""
    tag = (tag_name or "").lower()
    attrs = {str(k).lower(): str(v).lower() for k, v in (attributes or {}).items()}
    if "disabled" in attrs or "readonly" in attrs:
        return False
    if tag == "textarea":
        return True
    if tag != "input":
        return False
    return attrs.get("type", "text") in FILLABLE_INPUT_TYPES


def _candidate_values(proposal: str) -> dict[str, str]:
    # Explicit profile settings take precedence; otherwise read labelled
    # contact fields from the already-configured resume. Never infer a name
    # from a GitHub account or guess a phone number.
    from candidate_profile import load_candidate_profile

    profile = load_candidate_profile()
    values = {
        "name": profile.get("name", ""),
        "email": profile.get("email", ""),
        "phone": profile.get("phone", ""),
        "cover_letter": str(proposal or "").strip(),
        "github": "https://github.com/Kolomiets94",
        "location": os.getenv("REMOTE_JOB_LOCATION", "").strip(),
    }
    return {key: value for key, value in values.items() if value}


def apply_external_with_browser_use(lead: dict, proposal: str) -> dict[str, str]:
    """Fill verified fields with Browser Use; never click or submit an application."""
    if os.getenv("BROWSER_USE_FILL_ENABLED", "0").strip() != "1":
        return {"status": "SHORTLISTED", "reason": "browser_use_fill_disabled"}

    url = str(lead.get("apply_url") or lead.get("url") or "").strip()
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return {"status": "NEEDS_CONFIRMATION", "reason": "invalid_external_application_url"}

    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    if not token or not account_id:
        return {"status": "NEEDS_HUMAN", "reason": "cloudflare_workers_ai_credentials_missing"}

    values = _candidate_values(proposal)
    if not {"name", "email", "phone", "cover_letter"}.issubset(values):
        return {"status": "NEEDS_HUMAN", "reason": "verified_candidate_fields_missing"}

    try:
        from browser_use import Agent
        from browser_use.browser.browser import Browser, BrowserConfig
        from browser_use.browser.context import BrowserContext, BrowserContextConfig
        from browser_use.controller.service import Controller
        from langchain_openai import ChatOpenAI
        from pydantic import BaseModel

        class FillCandidateFieldParams(BaseModel):
            index: int
            value_key: Literal["name", "email", "phone", "cover_letter", "github", "location"]

        async def run_agent() -> tuple[list[str], bool]:
            host = parsed.hostname.lower()
            policy = BrowserUseRequestPolicy(url)
            browser = Browser(config=BrowserConfig(headless=True, disable_security=False))
            browser_context = None
            try:
                browser_context = await browser.new_context(
                    config=BrowserContextConfig(
                        allowed_domains=[host],
                        disable_security=False,
                        locale="ru-RU",
                    )
                )
                page = await browser_context.get_current_page()

                async def guard_request(route):
                    request = route.request
                    redirected_from = request.redirected_from.url if request.redirected_from else None
                    if policy.allows(
                        request.method,
                        request.resource_type,
                        request.url,
                        redirected_from,
                    ):
                        await route.continue_()
                    else:
                        await route.abort()

                # Context-level routing also covers popups and any additional pages.
                await browser_context.session.context.route("**/*", guard_request)
                page.on("domcontentloaded", policy.mark_dom_content_loaded)

                async def close_websocket(websocket):
                    await websocket.close(code=1008, reason="WebSockets disabled during fill-only review")

                if hasattr(browser_context.session.context, "route_web_socket"):
                    await browser_context.session.context.route_web_socket("**/*", close_websocket)

                await browser_context.session.context.add_init_script(
                    """(() => {
                      const blockSubmit = (event) => {
                        event.preventDefault();
                        event.stopImmediatePropagation();
                      };
                      document.addEventListener('submit', blockSubmit, true);
                      HTMLFormElement.prototype.submit = function () {
                        throw new Error('Application submission is disabled');
                      };
                      HTMLFormElement.prototype.requestSubmit = function () {
                        throw new Error('Application submission is disabled');
                      };
                      try {
                        Object.defineProperty(navigator, 'serviceWorker', {
                          configurable: false,
                          get: () => undefined
                        });
                      } catch (_) {}
                    })();"""
                )

                controller = Controller(
                    exclude_actions=[
                        "click_element_by_index",
                        "input_text",
                        "send_keys",
                        "open_tab",
                        "switch_tab",
                        "close_tab",
                        "go_back",
                        "search_google",
                        "scroll_down",
                        "scroll_up",
                        "select_dropdown_option",
                        "get_dropdown_options",
                        "save_pdf",
                    ]
                )
                safe_actions = {"done", "go_to_url", "wait", "scroll_to_text"}
                for action_name in list(controller.registry.registry.actions):
                    if action_name not in safe_actions:
                        del controller.registry.registry.actions[action_name]

                filled_keys: list[str] = []

                @controller.registry.action(
                    description=(
                        "Fill one visible ordinary text input or textarea using a local candidate value. "
                        "Choose only a value_key whose meaning matches the field label. "
                        "Never enter literal candidate data; never interact with buttons, selects, files, "
                        "checkboxes, radios, or submit controls."
                    ),
                    param_model=FillCandidateFieldParams,
                )
                async def fill_candidate_field(
                    params: FillCandidateFieldParams,
                    browser: BrowserContext,
                ) -> str:
                    if params.value_key not in VALUE_KEYS or params.value_key not in values:
                        return "Skipped: candidate value is not configured."
                    selector_map = await browser.get_selector_map()
                    node = selector_map.get(params.index)
                    if node is None or not node.is_visible:
                        return "Skipped: field is not visible."
                    if not is_fillable_field(node.tag_name, node.attributes):
                        return "Skipped: field type is not permitted."
                    if len(filled_keys) >= 12:
                        return "Skipped: fill limit reached."
                    await browser._input_text_element_node(node, values[params.value_key])
                    filled_keys.append(params.value_key)
                    return "Filled the requested candidate field locally."

                model = os.getenv("CLOUDFLARE_AI_MODEL", "@cf/zai-org/glm-4.7-flash").strip()
                llm = ChatOpenAI(
                    model=model,
                    base_url=(
                        "https://api.cloudflare.com/client/v4/accounts/"
                        + account_id
                        + "/ai/v1"
                    ),
                    api_key=token,
                    temperature=0,
                    max_retries=0,
                    timeout=20,
                )
                task = (
                    "Inspect this single job application form and fill only clearly identified fields. "
                    "Use fill_candidate_field with a value_key chosen from name, email, phone, cover_letter, "
                    "github, location. Candidate values are supplied locally by the tool and must never be "
                    "asked for or repeated. Do not click anything, submit, send, upload files, select dropdowns, "
                    "or navigate away. Skip uncertain fields. Finish with a concise list of filled value keys."
                )
                agent = Agent(
                    task=task,
                    llm=llm,
                    browser_context=browser_context,
                    controller=controller,
                    use_vision=False,
                    max_actions_per_step=1,
                    max_failures=1,
                    enable_memory=False,
                    include_attributes=[
                        "title", "type", "name", "role", "aria-label",
                        "placeholder", "alt", "aria-expanded",
                    ],
                    initial_actions=[{"go_to_url": {"url": url}}],
                )
                result = await asyncio.wait_for(agent.run(max_steps=8), timeout=90)
                return list(dict.fromkeys(filled_keys)), bool(result.is_done())
            finally:
                if browser_context is not None:
                    await browser_context.close()
                await browser.close()

        filled_keys, completed = asyncio.run(run_agent())
        return {
            "status": "NEEDS_CONFIRMATION",
            "reason": "browser_use_fields_filled_manual_review_required" if filled_keys else "browser_use_no_fields_filled",
            "filled_fields": ",".join(filled_keys),
            "agent_completed": str(completed).lower(),
            "apply_url": url,
        }
    except Exception:
        return {"status": "FAILED", "reason": "browser_use_fill_runtime_failed", "apply_url": url}
