
// CENTRAL API CONFIGURATION

const API_URL_KEY = "central_api_url";

// Get saved Central API URL
export function getApiUrl() {
    return localStorage.getItem(API_URL_KEY) || "";
}

// Save Central API URL
export function saveApiUrl(url) {
    const cleanUrl = url.trim().replace(/\/+$/, "");

    if (!cleanUrl) {
        throw new Error("Please enter the Central API URL");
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
