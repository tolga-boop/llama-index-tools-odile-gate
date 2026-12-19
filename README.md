# Odile Gate for LlamaIndex

**Watch one model for 30 days.** A request can pass your permission checks and still put a batch over budget. [Compare model costs free](https://splitfetch.com/models) or [set up a SplitFetch budget watch](https://splitfetch.com/workspace?pkg=pypi-llama-index-tools-odile-gate#watchdog). A one-time $5 buys 100 credits for one watch. Review daily estimates in your workspace. Public rates only. No access to your bill, automatic blocking or renewal. The link identifies this package at checkout. Installing it sends no referral and starts no purchase.


Give a support agent permission to update one ticket for one customer. Your application binds the exact API request. [Odile Gate](https://gate.odilelabs.com/docs) checks the request against its app policy and scoped run. The agent receives native LlamaIndex FunctionTools.

## Try customer isolation

Install on Python 3.10 or later with LlamaIndex Core 0.14.26 or a compatible 0.14 release.

```sh
python -m pip install llama-index-tools-odile-gate
```

This example uses fictional tickets on the hosted Demo Desk. It requires no account, local server, model or MCP adapter.

```python
from llama_index.tools.odile_gate import OdileGateToolSpec

demo = OdileGateToolSpec.sandbox()
result = demo.call(scenario="other-customer").raw_output
print(result["steps"])
assert result["passed"]
assert [step["status"] for step in result["steps"]] == [200, 403]
```

The first update is authorized for customer A. The second targets customer B and is refused. Other scenarios include `retry`, `delete`, `changed-body`, `expired` and `loop`. The demo is rate limited. If the service returns HTTP 429, wait before running another scenario.

For a model-driven example, see [examples/agency.py](https://github.com/tolga-boop/llama-index-tools-odile-gate/blob/main/examples/agency.py). It uses a LlamaIndex FunctionAgent, llama-index-llms-ollama and Ollama with qwen2.5:7b. The agent chooses the scenario and summarizes the observed HTTP statuses.

## Bind a real request

Create a Gate project for your upstream API, an app requiring runs for all requests, and a short-lived run authorizing exactly `GET /customers/A/tickets/1`. Supply the project ID, app key and run token to the host application through a secret manager.

```python
import os
from llama_index.tools.odile_gate import OdileGateToolSpec

spec = OdileGateToolSpec(
    project_id=os.environ["ODILE_GATE_PROJECT_ID"],
    app_key=os.environ["ODILE_GATE_APP_KEY"],
    run_token=os.environ["ODILE_GATE_RUN_TOKEN"],
)
read = spec.add_action(
    "read_ticket", "Read the authorized ticket status",
    method="GET", path="/customers/A/tickets/1", fields=("status",),
)
print(read.call().raw_output)
```

Pass `spec.to_tool_list()` to a LlamaIndex FunctionAgent. To expose a subset, pass a list of registered names such as `spec.to_tool_list(["read_ticket"])`. For async calls use `await read.acall()` and read the returned ToolOutput's `raw_output`. The async interface runs the synchronous HTTP function in a worker thread.

## Require approval for a write

Grant the precise PATCH action with approval required in Gate. Bind a stable idempotency key for each logical write. This example sends a real request when called.

```python
update = spec.add_action(
    "raise_priority", "Request high priority for the authorized ticket",
    method="PATCH", path="/customers/A/tickets/1",
    body={"priority": "high"}, idempotency_key="case_123_priority_v1",
)
result = update.call().raw_output
print(result["status"])
```

On HTTP 202 with an action ID, pause and wait for a separate reviewer. After approval, the host can bind the same request on a fresh spec with the same run, body and idempotency key, adding `action_id=result["action_id"]`. Gate verifies the decision. Stop on refusal or expiration. Never provide admin or reviewer credentials to the agent.

## Boundaries

- Use one spec per tenant and run. Provide only the selected tools. Gate can enforce only traffic that passes through it. Keep unrestricted HTTP clients and upstream credentials away from the agent.
- Live tools take no model arguments. The host supplies GET, POST or PATCH, a literal path, and any JSON object for a write. No query strings, redirects, arbitrary hosts or custom headers. Path segments support letters, numbers, underscores and hyphens.
- Inspect the returned HTTP status even if the tool completed. The result can include a refusal code, a pending action ID or selected top-level JSON fields in `data`. Selected values can include nested data. Choose safe fields and treat upstream content as untrusted.
- Transport errors raise GateError. HTTP operations use a 25-second timeout and no automatic retries. Check the audit log before retrying an uncertain write.
- Credentials stay in process memory. Do not serialize bound tools or log headers, and keep secrets out of tool descriptions, arguments, traces and response fields.

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests
```

[Gate documentation](https://gate.odilelabs.com/docs) · [Support](https://odilelabs.com/contact) · MIT license
