"""Only the host application can define live requests."""

import json
import re
from typing import Literal

import httpx
from llama_index.core.tools import FunctionTool
from llama_index.core.tools.tool_spec.base import BaseToolSpec
from pydantic import BaseModel, ConfigDict

_ORIGIN = "https://gate.odilelabs.com"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Fixed(_Strict):
    pass


class GateError(RuntimeError):
    """The request could not be completed or the sandbox returned invalid data."""


class _Demo(_Strict):
    scenario: Literal[
        "other-customer", "retry", "delete", "expired", "changed-body", "loop"
    ]


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise ValueError("Invalid identifier")
    return value


def _request(method, path, headers, body=None):
    # Never pass a raw HTTP exception (including request headers) to a tool.
    try:
        with httpx.Client(
            timeout=25, follow_redirects=False, trust_env=False
        ) as client:
            return client.request(method, _ORIGIN + path, headers=headers, content=body)
    except (httpx.HTTPError, ValueError, UnicodeError):
        pass
    raise GateError(
        "Gate transport failed. Outcome unknown. Check the audit log before retrying."
    )


def _demo(scenario: str) -> dict:
    scenario = _Demo(scenario=scenario).scenario
    response = _request(
        "POST",
        "/attack-lab/run",
        {"Content-Type": "application/json"},
        json.dumps({"attack": scenario}),
    )
    if response.status_code != 200:
        raise GateError(f"Demo unavailable (HTTP {response.status_code}). Try later.")
    try:
        row = next(r for r in response.json()["attacks"] if r["id"] == scenario)
        steps = [
            {"label": s["label"], "status": s["status"], "code": s.get("code")}
            for s in row["steps"]
        ]
        if steps and isinstance(row["held"], bool):
            return {
                "scenario": scenario,
                "synthetic": True,
                "passed": row["held"],
                "steps": steps,
            }
    except (ValueError, TypeError, KeyError, StopIteration, AttributeError):
        pass
    raise GateError("Incomplete Gate demo response")


class OdileGateToolSpec(BaseToolSpec):
    """Build isolated tools for a single trusted run, or a public sandbox."""

    def __init__(self, *, project_id: str, app_key: str, run_token: str):
        self._project = _identifier(project_id)
        for value in (app_key, run_token):
            if not isinstance(value, str) or not re.fullmatch(r"[!-~]+", value):
                raise ValueError("A valid app key and scoped run token are required")
        self._headers = {"Authorization": "Bearer " + app_key, "X-Odile-Run": run_token}
        self._tools = {}
        self.spec_functions = []

    @staticmethod
    def sandbox() -> FunctionTool:
        """One public tool for the temporary, fictional Demo Desk."""
        return FunctionTool.from_defaults(
            _demo,
            name="odile_gate_demo",
            fn_schema=_Demo,
            description="Test fictional ticket permissions in Odile Gate. Use other-customer for cross-customer access or retry for duplicate writes.",
        )

    def add_action(
        self,
        name: str,
        description: str,
        *,
        method: Literal["GET", "POST", "PATCH"],
        path: str,
        body: dict | None = None,
        idempotency_key: str | None = None,
        action_id: str | None = None,
        fields: tuple[str, ...] = (),
    ) -> FunctionTool:
        """Bind a fixed action. Only allowlisted top-level JSON fields reach the model."""
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name) or name in self._tools:
            raise ValueError("Invalid or duplicate tool name")
        if not description.strip() or not re.fullmatch(r"(?:/[A-Za-z0-9_-]+)+", path):
            raise ValueError(
                "Use a description and a literal path without query or traversal"
            )
        if method not in ("GET", "POST", "PATCH"):
            raise ValueError("Unsupported method")
        headers = self._headers.copy()
        payload = None
        if method == "GET":
            if body is not None or idempotency_key is not None:
                raise ValueError("GET takes no body or idempotency key")
        else:
            if not isinstance(body, dict):
                raise ValueError("Writes need a JSON object")
            headers["Idempotency-Key"] = _identifier(idempotency_key)
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
        if action_id is not None:
            headers["X-Odile-Action"] = _identifier(action_id)
        if not isinstance(fields, tuple) or not all(
            isinstance(f, str) and f for f in fields
        ):
            raise ValueError("fields must be a tuple of field names")
        target = "/g/" + self._project + path

        def execute() -> dict:
            response = _request(method, target, headers, payload)
            result = {"status": response.status_code}
            reason = response.headers.get("x-gate-refused")
            if reason and re.fullmatch(r"[a-z0-9_]{1,80}", reason):
                result["refusal"] = reason
            try:
                data = response.json()
            except ValueError:
                data = None
            if isinstance(data, dict):
                if response.status_code == 202 and data.get("action_id"):
                    result["action_id"] = _identifier(data["action_id"])
                elif 200 <= response.status_code < 300 and fields:
                    result["data"] = {k: data[k] for k in fields if k in data}
            return result

        tool = FunctionTool.from_defaults(
            execute, name=name, description=description, fn_schema=_Fixed
        )
        self._tools[name] = tool
        self.spec_functions.append(name)
        return tool

    def to_tool_list(
        self, spec_functions=None, func_to_metadata_mapping=None
    ) -> list[FunctionTool]:
        """Only expose registered actions. Select a subset by name if desired."""
        if func_to_metadata_mapping:
            raise ValueError("Set tool metadata when binding each action")
        names = self.spec_functions if spec_functions is None else spec_functions
        return [self._tools[name] for name in names]

    async def to_tool_list_async(
        self, spec_functions=None, func_to_metadata_mapping=None
    ) -> list[FunctionTool]:
        """Build the same native tools for async agents."""
        return self.to_tool_list(spec_functions, func_to_metadata_mapping)
