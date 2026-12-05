// CENTRAL API CONFIGURATION

const API_URL_KEY = "central_api_url";

// Address detected automatically: the server that served this page
// (dashboard opened at http://<central-ip>:8000/dashboard/)
function getDefaultApiUrl() {
    return window.location.origin;
}

// Get the Central API URL: manual override if saved, otherwise detected
export function getApiUrl() {
    const saved = localStorage.getItem(API_URL_KEY);
    return (saved || getDefaultApiUrl()).replace(/\/+$/, "");
}

// Save a manual Central API URL.
// An empty value (or the detected address) clears the override
// and goes back to automatic detection.
export function saveApiUrl(url) {
    const cleanUrl = (url || "").trim().replace(/\/+$/, "");

    if (!cleanUrl || cleanUrl === getDefaultApiUrl()) {
        localStorage.removeItem(API_URL_KEY);
        return getApiUrl();
    }

    try {
        const parsedUrl = new URL(cleanUrl);

        if (!["http:", "https:"].includes(parsedUrl.protocol)) {
            throw new Error();
        }
    } catch {
        throw new Error("Invalid API URL");
    }

    localStorage.setItem(API_URL_KEY, cleanUrl);

    return cleanUrl;
}


// Test connection with Central Server
export async function testConnection(url) {

    const controller = new AbortController();

    const timeout = setTimeout(() => {
        controller.abort();
    }, 8000);

    try {
        const response = await fetch(`${url}/`, {
            method: "GET",
            signal: controller.signal
        });

        if (!response.ok) {
            throw new Error(
                "Central Server returned HTTP " + response.status
            );
        }

        return true;

    } catch (error) {

        if (error.name === "AbortError") {
            throw new Error(
                "Connection timeout: Central API did not respond within 8 seconds."
            );
        }

        throw error;

    } finally {
        clearTimeout(timeout);
    }
}




// Get all registered Agents
export async function getAgents() {
    const url = getApiUrl();

    if (!url) {
        throw new Error("Central API URL is not configured");
    }

    const response = await fetch(`${url}/agents`);

    if (!response.ok) {
        throw new Error("Failed to retrieve Agents");
    }

    return await response.json();
}


// Get latest metric for a specific Agent
export async function getLatestMetric(metric, agentId) {
    const url = getApiUrl();

    if (!url) {
        throw new Error("Central API URL is not configured");
    }

    const response = await fetch(
        `${url}/metrics/${metric}/latest?agent_id=${encodeURIComponent(agentId)}`
    );

    if (!response.ok) {
        throw new Error(`Failed to retrieve ${metric} data`);
    }

    const data = await response.json();

    // Return the latest record
    return Array.isArray(data) ? data[0] : data;
}




// Get historical metrics for a specific Agent
export async function getMetricHistory(metric, agentId, limit = 60) {

    const url = getApiUrl();

    if (!url) {
        throw new Error("Central API URL is not configured");
    }

    const response = await fetch(
        `${url}/metrics/${metric}/history?agent_id=${encodeURIComponent(agentId)}&limit=${limit}`
    );

    if (!response.ok) {
        throw new Error(`Failed to retrieve ${metric} history`);
    }

    return await response.json();
}
