
import {
    getApiUrl,
    saveApiUrl,
    testConnection,
    getAgents,
    getLatestMetric,
    getMetricHistory
} from "./api.js";

import {
    initializeHistoryCharts,
    updateCPUHistory,
    updateRAMHistory,
    updateDiskHistory
} from "./charts.js";

import "./network-config.js";

// =====================================
// HTML ELEMENTS
// =====================================

const apiInput = document.getElementById("central-api-url");
const saveButton = document.getElementById("save-api-url");
const statusMessage = document.getElementById("connection-status");
const agentSelect = document.getElementById("agent-select");

const cpuValue = document.getElementById("cpu-value");
const ramValue = document.getElementById("ram-value");
const diskValue = document.getElementById("disk-value");

apiInput.value = getApiUrl();

// =====================================
// LOAD AGENTS
// =====================================




async function loadAgents() {

    if (!getApiUrl()) {
        agentSelect.innerHTML =
            '<option value="">Configure Central API first</option>';
        return;
    }

    try {
        const agents = await getAgents();

        agentSelect.innerHTML = "";

        if (agents.length === 0) {
            agentSelect.innerHTML =
                '<option value="">No registered Agents</option>';

            cpuValue.textContent = "-- %";
            ramValue.textContent = "-- %";
            diskValue.textContent = "-- %";

            updateCPUHistory([]);
            updateRAMHistory([]);
            updateDiskHistory([]);

            return;
        }

        agents.forEach(agent => {
            const option = document.createElement("option");

            option.value = agent.agent_id;
            option.textContent =
                `${agent.agent_id} — ${agent.hostname}`;

            agentSelect.appendChild(option);
        });

        // Restore the previously selected Agent
        const savedAgent = localStorage.getItem("selected_agent_id");

        if (
            savedAgent &&
            agents.some(agent => agent.agent_id === savedAgent)
        ) {
            agentSelect.value = savedAgent;
        }

        await loadMetrics();

    } catch (error) {
        agentSelect.innerHTML =
            '<option value="">Failed to load Agents</option>';

        console.error("Agent loading error:", error);
    }
}

// Save the selected Agent whenever it changes
agentSelect.addEventListener("change", () => {
    localStorage.setItem("selected_agent_id", agentSelect.value);
});



// =====================================
// LOAD LATEST METRICS
// =====================================

async function loadMetrics() {

    const agentId = agentSelect.value;

    if (!agentId) return;
    // LOAD NETWORK METRICS

    try {
        const [cpu, ram, disk] = await Promise.all([
            getLatestMetric("cpu", agentId),
            getLatestMetric("ram", agentId),
            getLatestMetric("disk", agentId)
        ]);

        // CPU
        cpuValue.textContent =
            cpu && typeof cpu.cpu_percent === "number"
                ? `${cpu.cpu_percent.toFixed(1)} %`
                : "-- %";

        // RAM
        if (ram && ram.ram_total > 0) {
            const ramPercent =
                (ram.ram_used / ram.ram_total) * 100;

            ramValue.textContent =
                `${ramPercent.toFixed(1)} %`;
        } else {
            ramValue.textContent = "-- %";
        }

        // DISK
        if (disk && disk.disk_total > 0) {
            const diskPercent =
                (disk.disk_used / disk.disk_total) * 100;

            diskValue.textContent =
                `${diskPercent.toFixed(1)} %`;
        } else {
            diskValue.textContent = "-- %";
        }

    } catch (error) {
        console.error("Latest metrics loading error:", error);
    }

    // =====================================
    // LOAD HISTORICAL METRICS
    // =====================================

    try {
        const results = await Promise.allSettled([
            getMetricHistory("cpu", agentId, 60),
            getMetricHistory("ram", agentId, 60),
            getMetricHistory("disk", agentId, 60)
        ]);

        if (results[0].status === "fulfilled") {
            updateCPUHistory(results[0].value);
        } else {
            console.error("CPU history error:", results[0].reason);
        }

        if (results[1].status === "fulfilled") {
            updateRAMHistory(results[1].value);
        } else {
            console.error("RAM history error:", results[1].reason);
        }

        if (results[2].status === "fulfilled") {
            updateDiskHistory(results[2].value);
        } else {
            console.error("Disk history error:", results[2].reason);
        }

    } catch (error) {
        console.error("History loading error:", error);
    }
}

// =====================================
// AGENT SELECTION
// =====================================

agentSelect.addEventListener("change", loadMetrics);

// =====================================
// SAVE CENTRAL API SETTINGS
// =====================================

saveButton.addEventListener("click", async () => {

    try {
        const url = saveApiUrl(apiInput.value);

        statusMessage.textContent = "Testing connection...";
        statusMessage.style.color = "#f59e0b";

        saveButton.disabled = true;

        await testConnection(url);

        statusMessage.textContent =
            "Connected to Central Server";

        statusMessage.style.color = "#22c55e";

        await loadAgents();

    } catch (error) {
        statusMessage.textContent = error.message;
        statusMessage.style.color = "#ef4444";

    } finally {
        saveButton.disabled = false;
    }
});

// =====================================
// INITIALIZE DASHBOARD
// =====================================

async function initializeDashboard() {

    initializeHistoryCharts();

    if (!getApiUrl()) {
        agentSelect.innerHTML =
            '<option value="">Configure Central API first</option>';
        return;
    }

    try {
        await testConnection(getApiUrl());

        statusMessage.textContent =
            "Connected to Central Server";

        statusMessage.style.color = "#22c55e";

        await loadAgents();

    } catch (error) {
        statusMessage.textContent =
            "Connection failed: " + error.message;

        statusMessage.style.color = "#ef4444";

        console.error("Initialization error:", error);
    }
}

// START DASHBOARD

initializeDashboard();

// AUTOMATIC REFRESH EVERY 5 SECONDS

setInterval(() => {
    if (agentSelect.value) {
        loadMetrics();
    }
}, 5000);
