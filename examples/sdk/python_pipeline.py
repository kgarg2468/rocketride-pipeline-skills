# explicit SDK-code example only: normal execution uses rocketride-mcp; never use as fallback for MCP failure.
"""Pinned RocketRide Python SDK v1.3.0 pipeline lifecycle example."""

import asyncio
import os
from typing import Any, Dict

from rocketride import RocketRideClient


def required_environment(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Set {name} before running this explicit SDK example.")
    return value


def pipeline_config(project_id: str) -> Dict[str, Any]:
    """Return the canonical parsed, in-memory pipeline object (never a cloud filepath)."""
    return {
        "components": [
            {
                "id": "webhook_1",
                "provider": "webhook",
                "name": "SDK input",
                "config": {"hideForm": True, "mode": "Source", "type": "webhook"},
            },
            {
                "id": "response_1",
                "provider": "response",
                "config": {"lanes": []},
                "input": [{"lane": "text", "from": "webhook_1"}],
            },
        ],
        "source": "webhook_1",
        "project_id": project_id,
    }


async def run_sdk_code_example() -> None:
    uri = required_environment("ROCKETRIDE_URI")
    api_key = required_environment("ROCKETRIDE_APIKEY")
    pipeline = pipeline_config(required_environment("ROCKETRIDE_PROJECT_ID"))

    async with RocketRideClient(uri=uri, auth=api_key) as client:
        services = await client.get_services()
        webhook_description = await client.get_service("webhook")
        print({"services": services, "webhook": webhook_description})

        validation = await client.validate(pipeline)
        if validation.get("errors"):
            raise RuntimeError(f"Pipeline validation failed: {validation['errors']}")

        token = None
        try:
            started = await client.use(pipeline=pipeline, pipelineTraceLevel="full")
            token = started["token"]
            await client.send(
                token,
                "A single inline SDK payload.",
                objinfo={"name": "sdk-example.txt"},
                mimetype="text/plain",
            )

            for _ in range(10):
                status = await client.get_task_status(token)
                if status.get("completed"):
                    break
                await asyncio.sleep(1)
            else:
                raise TimeoutError("Pipeline did not reach a terminal status within 10 polls.")
        finally:
            if token is not None:
                await client.terminate(token)


if __name__ == "__main__":
    asyncio.run(run_sdk_code_example())
