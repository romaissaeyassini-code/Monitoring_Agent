
import { getApiUrl } from "./api.js";
import "./auth.js";

const agentSelect = document.getElementById("agent-select");

const checks = [
    {
        type: "ping",
        button: "run-ping",
        input: "ping-host",
        status: "ping-status",
        result: "ping-value"
    },
    {
        type: "tcp_ping",
        button: "run-tcp-ping",
        input: "tcp-host",
        port: "tcp-port",
        status: "tcp-ping-status",
        result: "tcp-ping-value"
    },
    {
        type: "dns",
        button: "run-dns",
        input: "dns-hostname",
        status: "dns-status",
        result: "dns-value"
    }
];

function showResult(type, element, data) {
    if (data.error) {
        element.textContent = `ERROR: ${data.error}`;
        return;
    }

    if (type === "ping") {
        element.textContent = data.connected
            ? `UP · ${data.latency ?? "N/A"} ms`
            : "DOWN";
    }

    if (type === "tcp_ping") {
        element.textContent = data.connected
            ? `OPEN · ${data.host}:${data.port}`
            : `CLOSED · ${data.host}:${data.port}`;
    }

    if (type === "dns") {
        element.textContent = data.resolved
            ? `OK · ${data.ip_address}`
            : "FAILED · DNS resolution failed";
    }
}

async function getResult(requestId, baseUrl) {
    for (let i = 0; i < 30; i++) {
        await new Promise(resolve => setTimeout(resolve, 1000));

        const response = await fetch(
            `${baseUrl}/network/checks/${requestId}`
        );

        if (!response.ok) {
            throw new Error(`Central API error: ${response.status}`);
        }

        const data = await response.json();

        if (data.status === "completed" || data.status === "failed") {
            return data;
        }
    }

    throw new Error("Agent did not return a result within 30 seconds.");
}

function initializeCheck(check) {
    const button = document.getElementById(check.button);
    const input = document.getElementById(check.input);
    const result = document.getElementById(check.result);
    const status = document.getElementById(check.status);

    button.addEventListener("click", async () => {
        const baseUrl = getApiUrl().replace(/\/+$/, "");
        const agentId = agentSelect.value;
        const target = input.value.trim();

        result.textContent = "";
        status.hidden = true;
        status.textContent = "";

        if (!baseUrl || !agentId || !target) {
            result.textContent = !baseUrl
                ? "Configure Central API first."
                : !agentId
                    ? "Select an Agent."
                    : "Enter a host.";
            return;
        }

        const payload = {
            agent_id: agentId,
            check_type: check.type,
            target
        };

        if (check.type === "tcp_ping") {
            const port = Number(
                document.getElementById(check.port).value
            );

            if (!Number.isInteger(port) || port < 1 || port > 65535) {
                result.textContent = "Invalid port.";
                return;
            }

            payload.port = port;
        }

        button.disabled = true;

        try {
            const response = await fetch(`${baseUrl}/network/checks`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify(payload)
            });

            if (!response.ok) {
                throw new Error(await response.text());
            }

            const request = await response.json();

            const completed = await getResult(request.id, baseUrl);

            showResult(
                check.type,
                result,
                completed.result || {
                    error: "No result returned by Agent."
                }
            );

        } catch (error) {
            result.textContent = `ERROR: ${error.message}`;
            console.error(error);

        } finally {
            button.disabled = false;
        }
    });
}

checks.forEach(initializeCheck);
