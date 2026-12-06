import { getApiUrl, getAgents } from "./api.js";
import "./auth.js";
const ONLINE_THRESHOLD = 60; // seconds
const agentSelect = document.getElementById("agent-select");

function isOnline(lastSeen) {
    const time = new Date(lastSeen).getTime();
    if (Number.isNaN(time)) return false;
    return (Date.now() - time) / 1000 <= ONLINE_THRESHOLD;
}

async function loadAgentOptions() {
    if (!getApiUrl()) {
        agentSelect.innerHTML =
            '<option value="">Configure Central API first</option>';
        return;
    }

    try {
        const agents = await getAgents();

        if (!agents || agents.length === 0) {
            agentSelect.innerHTML =
                '<option value="">No agents found</option>';
            return;
        }

        const previous = agentSelect.value;
        agentSelect.innerHTML = "";

        agents.forEach(agent => {
            const option = document.createElement("option");
            option.value = agent.agent_id;
            option.textContent =
                `${agent.hostname || "Unknown"} (${agent.agent_id})` +
                (isOnline(agent.last_seen) ? "" : " - Offline");
            agentSelect.appendChild(option);
        });

        if (previous) agentSelect.value = previous;

    } catch (error) {
        console.error("Agent list error:", error);
        agentSelect.innerHTML =
            '<option value="">Cannot load agents</option>';
    }
}

loadAgentOptions();
setInterval(loadAgentOptions, 15000);