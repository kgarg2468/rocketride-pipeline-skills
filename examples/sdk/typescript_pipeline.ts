// explicit SDK-code example only: normal execution uses rocketride-mcp; never use as fallback for MCP failure.
import { RocketRideClient } from "rocketride";

declare const process: { env: Record<string, string | undefined> };

function requiredEnvironment(name: string): string {
	const value = process.env[name];
	if (!value) throw new Error(`Set ${name} before running this explicit SDK example.`);
	return value;
}

function pipelineConfig(projectId: string) {
	// This is the canonical parsed, in-memory pipeline object, never a cloud filepath.
	return {
		components: [
			{
				id: "webhook_1",
				provider: "webhook",
				name: "SDK input",
				config: { hideForm: true, mode: "Source", type: "webhook" }
			},
			{
				id: "response_1",
				provider: "response",
				config: { lanes: [] },
				input: [{ lane: "text", from: "webhook_1" }]
			}
		],
		source: "webhook_1",
		project_id: projectId
	};
}

export async function runSdkCodeExample(): Promise<void> {
	const client = new RocketRideClient({
		uri: requiredEnvironment("ROCKETRIDE_URI"),
		auth: requiredEnvironment("ROCKETRIDE_APIKEY")
	});
	const pipeline = pipelineConfig(requiredEnvironment("ROCKETRIDE_PROJECT_ID"));

	await client.connect();
	try {
		const services = await client.getServices();
		const webhookDescription = await client.getService("webhook");
		console.log({ services, webhookDescription });

		const validation = await client.validate({ pipeline });
		if (validation.errors?.length) throw new Error(`Pipeline validation failed: ${validation.errors.join(", ")}`);

		let token: string | undefined;
		try {
			const started = await client.use({ pipeline, pipelineTraceLevel: "full" });
			token = started.token;
			await client.send(token, "A single inline SDK payload.", { name: "sdk-example.txt" }, "text/plain");

			for (let attempt = 0; attempt < 10; attempt += 1) {
				const status = await client.getTaskStatus(token);
				if (status.completed) break;
				await new Promise<void>((resolve) => setTimeout(resolve, 1000));
				if (attempt === 9) throw new Error("Pipeline did not reach a terminal status within 10 polls.");
			}
		} finally {
			if (token !== undefined) await client.terminate(token);
		}
	} finally {
		await client.disconnect();
	}
}
