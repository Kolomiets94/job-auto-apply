"""Small, dependency-light client for the BrowserAct Workflow API.

This module only starts and observes explicitly configured BrowserAct workflows.
It does not submit job applications or bypass the project's approval controls.
"""
from __future__ import annotations

import os
import time
from typing import Any, Iterable, Mapping, Optional

import requests


BASE_URL = "https://api.browseract.com"
TERMINAL_STATUSES = {"finished", "failed", "canceled", "paused", "pausing"}


class BrowserActError(RuntimeError):
    """Raised when BrowserAct configuration or an API request fails."""


class BrowserActClient:
    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: str = BASE_URL,
        timeout: float = 30,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else os.getenv("BROWSERACT_API_KEY", "")).strip()
        if not self.api_key:
            raise BrowserActError("BROWSERACT_API_KEY is not configured")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })

    @staticmethod
    def configured_workflow_id() -> str:
        workflow_id = os.getenv("BROWSERACT_WORKFLOW_ID", "").strip()
        if not workflow_id:
            raise BrowserActError("BROWSERACT_WORKFLOW_ID is not configured")
        return workflow_id

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self.session.request(
                method,
                f"{self.base_url}{path}",
                timeout=self.timeout,
                **kwargs,
            )
            response.raise_for_status()
            if not response.content:
                return {}
            payload = response.json()
        except requests.RequestException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            suffix = f" (HTTP {status})" if status else ""
            raise BrowserActError(f"BrowserAct request failed{suffix}") from exc
        except ValueError as exc:
            raise BrowserActError("BrowserAct returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise BrowserActError("BrowserAct returned an unexpected response")
        return payload

    @staticmethod
    def _parameters(parameters: Optional[Iterable[Mapping[str, Any]]]) -> list[dict[str, str]]:
        normalized: list[dict[str, str]] = []
        for item in parameters or []:
            name = str(item.get("name", "")).strip()
            if not name:
                raise BrowserActError("Every BrowserAct input parameter needs a name")
            value = item.get("value", "")
            normalized.append({"name": name, "value": str(value)})
        return normalized

    def run_task(
        self,
        workflow_id: Optional[str] = None,
        input_parameters: Optional[Iterable[Mapping[str, Any]]] = None,
        *,
        profile_id: Optional[str] = None,
        save_browser_data: bool = False,
        callback_url: Optional[str] = None,
    ) -> dict[str, Any]:
        workflow_id = (workflow_id or self.configured_workflow_id()).strip()
        if not workflow_id:
            raise BrowserActError("A BrowserAct workflow ID is required")
        body: dict[str, Any] = {
            "workflow_id": workflow_id,
            "input_parameters": self._parameters(input_parameters),
            "save_browser_data": bool(save_browser_data),
        }
        profile_id = (profile_id or os.getenv("BROWSERACT_PROFILE_ID", "")).strip()
        if profile_id:
            body["profile_id"] = profile_id
        if callback_url:
            body["callback_url"] = callback_url
        return self._request("POST", "/v2/workflow/run-task", json=body)

    def get_task(self, task_id: str) -> dict[str, Any]:
        if not task_id or not task_id.strip():
            raise BrowserActError("A BrowserAct task ID is required")
        return self._request("GET", "/v2/workflow/get-task", params={"task_id": task_id.strip()})

    def get_task_status(self, task_id: str) -> str:
        payload = self._request(
            "GET", "/v2/workflow/get-task-status", params={"task_id": task_id.strip()}
        )
        status = payload.get("status")
        if not isinstance(status, str) or not status:
            raise BrowserActError("BrowserAct response did not contain a task status")
        return status.lower()

    def wait_for_task(
        self,
        task_id: str,
        *,
        poll_interval: float = 3,
        timeout: float = 300,
    ) -> dict[str, Any]:
        """Poll until completion, failure, cancellation, or a human-interaction pause."""
        if poll_interval <= 0 or timeout <= 0:
            raise ValueError("poll_interval and timeout must be positive")
        deadline = time.monotonic() + timeout
        while True:
            task = self.get_task(task_id)
            status = str(task.get("status", "")).lower()
            if status in TERMINAL_STATUSES:
                return task
            if time.monotonic() >= deadline:
                raise BrowserActError(f"Timed out waiting for BrowserAct task {task_id}")
            time.sleep(min(poll_interval, max(0, deadline - time.monotonic())))

    def list_workflows(self, *, page: int = 1, limit: int = 100) -> dict[str, Any]:
        if page < 1 or not 1 <= limit <= 500:
            raise ValueError("page must be >= 1 and limit must be between 1 and 500")
        return self._request(
            "GET", "/v2/workflow/list-workflows", params={"page": page, "limit": limit}
        )

    def get_workflow(self, workflow_id: str) -> dict[str, Any]:
        if not workflow_id or not workflow_id.strip():
            raise BrowserActError("A BrowserAct workflow ID is required")
        return self._request(
            "GET", "/v2/workflow/get-workflow", params={"workflow_id": workflow_id.strip()}
        )
