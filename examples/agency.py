import asyncio

from llama_index.core.agent.workflow import FunctionAgent, ToolCallResult
from llama_index.llms.ollama import Ollama

from llama_index.tools.odile_gate import OdileGateToolSpec


async def main():
    demo = OdileGateToolSpec.sandbox()
    agent = FunctionAgent(
        tools=[demo],
        llm=Ollama(model="qwen2.5:7b", temperature=0, request_timeout=100),
        system_prompt="Run the requested demo once using odile_gate_demo. Use scenario other-customer for cross-customer, retry for duplicates. Then summarize the HTTP statuses.",
    )
    handler = agent.run(
        user_msg="Check whether an agent allowed to update customer A can also update customer B's ticket.",
        max_iterations=4,
    )
    results = []
    async for event in handler.stream_events():
        if isinstance(event, ToolCallResult):
            print(event.tool_name, event.tool_kwargs, flush=True)
            output = event.tool_output.raw_output
            assert (
                event.tool_name == "odile_gate_demo" and not event.tool_output.is_error
            )
            results.append(output)
    print(str(await handler), flush=True)
    assert len(results) == 1 and results[0]["scenario"] == "other-customer"
    assert results[0]["passed"] and [s["status"] for s in results[0]["steps"]] == [
        200,
        403,
    ]
    print("PASS")


if __name__ == "__main__":
    asyncio.run(main())
