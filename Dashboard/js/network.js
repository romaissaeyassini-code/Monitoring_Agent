
import { getApiUrl } from "./api.js";

export async function loadNetworkMetrics(agentId) {
    const baseUrl = getApiUrl();

    if (!baseUrl || !agentId) {
        console.error("Central API URL or Agent ID is missing");
        return;
    }

    const endpoints = [
        {
            url: `/metrics/ping/latest?agent_id=${encodeURIComponent(agentId)}`,
            element: "ping-value",
            type: "ping"
        },
        {
            url: `/metrics/dns/latest?agent_id=${encodeURIComponent(agentId)}`,
            element: "dns-value",
            type: "dns"
        },
        {
            url: `/metrics/tcp_ping/latest?agent_id=${encodeURIComponent(agentId)}`,
            element: "tcp-ping-value",
            type: "tcp"
        }
    ];

    for (const endpoint of endpoints) {
        try {
            const response = await fetch(baseUrl + endpoint.url);

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const data = await response.json();

            displayNetworkMetric(endpoint, data);

        } catch (error) {
            console.error(`${endpoint.type} monitoring error:`, error);

            const element = document.getElementById(endpoint.element);

            if (element) {
                element.textContent = "Unable to load";
            }
        }
    }
}

function displayNetworkMetric(endpoint, data) {
    const element = document.getElementById(endpoint.element);

    if (!element) return;

    if (!Array.isArray(data) || data.length === 0) {
        element.textContent = "No data yet";
        return;
    }

    const result = data[0];

    if (endpoint.type === "ping") {
        element.textContent = result.connected
            ? `Connected · ${result.latency ?? "N/A"} ms`
            : "Disconnected";
    }

    if (endpoint.type === "dns") {
        element.textContent = result.resolved
            ? `Resolved · ${result.ip_address}`
            : "DNS Failed";
    }

    if (endpoint.type === "tcp") {
        element.textContent = result.connected
            ? `Connected · ${result.host}:${result.port}`
            : `Disconnected · ${result.host}:${result.port}`;
    }
}
