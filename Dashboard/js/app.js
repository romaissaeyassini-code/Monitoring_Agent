
import {
    getApiUrl,
    saveApiUrl,
    testConnection,
    getAgents
} from "./api.js";

// =====================================
// DOM ELEMENTS
// =====================================
const ONLINE_THRESHOLD = 60; // seconds
const totalServers = document.getElementById("total-servers");
const onlineServers = document.getElementById("online-servers");
const offlineServers = document.getElementById("offline-servers");


// =====================================
// HTML ELEMENTS
// =====================================

const apiInput = document.getElementById("central-api-url");
const saveButton = document.getElementById("save-api-url");
const statusMessage = document.getElementById("connection-status");
const serversGrid = document.getElementById("servers-grid");
const serversMessage = document.getElementById("servers-message");
const serverCount = document.getElementById("server-count");

apiInput.value = getApiUrl();

// =====================================
// UPDATE SERVER COUNTERS
// =====================================

function updateServerCounters(agents) {

    const total = agents.length;

    const online = agents.filter(agent =>
        getServerStatus(agent.last_seen) === "online"
    ).length;

    const offline = total - online;

        totalServers.textContent = String(total).padStart(2, "0");
        onlineServers.textContent = String(online).padStart(2, "0");
        offlineServers.textContent = String(offline).padStart(2, "0");
}

// =====================================
// LOAD ALL REGISTERED SERVERS
// =====================================

async function loadServers() {

    if (!getApiUrl()) {
        serversGrid.innerHTML = "";

        serversMessage.textContent =
            "Configure the Central API connection first.";

        updateServerCounters([]);

        return;
    }

    try {

        const agents = await getAgents();

        serversGrid.innerHTML = "";

        if (!agents || agents.length === 0) {

            serversMessage.textContent =
                "No registered servers found.";

            updateServerCounters([]);

            return;
        }

        serversMessage.textContent = "";

        // Update Total / Online / Offline counters
        updateServerCounters(agents);

        // Create and display server cards
        agents.forEach(agent => {

            const card = createServerCard(agent);

            serversGrid.appendChild(card);

        });

    } catch (error) {

        console.error("Server loading error:", error);

        serversMessage.textContent =
            "Unable to load servers. Check the Central API connection.";

    }
}

// =====================================
// FORMAT FUNCTIONS
// =====================================

function getServerStatus(lastSeen) {

    if (!lastSeen) return "offline";

    const timestamp = new Date(lastSeen).getTime();

    if (Number.isNaN(timestamp)) return "offline";

    const age = (Date.now() - timestamp) / 1000;

    return age <= ONLINE_THRESHOLD ? "online" : "offline";
}



function formatLastHeartbeat(value) {

    if (!value) return "Never received";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return "Unknown";
    }

    const seconds = Math.max(
        0,
        Math.floor((Date.now() - date.getTime()) / 1000)
    );

    if (seconds < 60) return `${seconds} seconds ago`;

    if (seconds < 3600) {
        return `${Math.floor(seconds / 60)} minutes ago`;
    }

    if (seconds < 86400) {
        return `${Math.floor(seconds / 3600)} hours ago`;
    }

    return date.toLocaleString();
}


// =====================================
// CREATE SERVER CARD
// =====================================

function formatUptime(seconds) {
    if (seconds === null || seconds === undefined ||
        !Number.isFinite(Number(seconds)) || Number(seconds) < 0) {
        return "Not reported";
    }

    seconds = Math.floor(Number(seconds));

    const days = Math.floor(seconds / 86400);
    const hours = Math.floor((seconds % 86400) / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);

    return `${days}d ${hours}h ${minutes}m`;
}



function createServerCard(agent) {

    const card = document.createElement("div");
    card.className = "registered-server-card";

    const statusValue = getServerStatus(agent.last_seen);

    // LEFT SIDE: Uptime and heartbeat
    const left = document.createElement("div");
    left.className = "server-card-left";

    function addLeftInfo(label, value) {
        const item = document.createElement("div");
        item.className = "server-left-info";

        const name = document.createElement("span");
        name.textContent = label;

        const data = document.createElement("strong");
        data.textContent = value;

        item.append(name, data);
        left.appendChild(item);
    }

    addLeftInfo("Uptime", formatUptime(agent.uptime_seconds));
    addLeftInfo("Last heartbeat", formatLastHeartbeat(agent.last_seen));

    // RIGHT SIDE: Server identity
    const right = document.createElement("div");
    right.className = "server-card-right";

    const header = document.createElement("div");
    header.className = "server-card-identity";

    const identity = document.createElement("div");

    const title = document.createElement("h3");
    title.textContent = agent.hostname || "Unknown server";

    const id = document.createElement("p");
    id.textContent = `Agent ID: ${agent.agent_id}`;

    identity.append(title, id);

    const status = document.createElement("span");
    status.className = `server-status ${statusValue}`;
    status.textContent =
        statusValue === "online" ? "Online" : "Offline";

    header.append(identity, status);

    const ip = document.createElement("p");
    ip.className = "server-card-ip";
    ip.textContent = `IP address: ${agent.ip_address || "Unknown"}`;

    const details = document.createElement("a");
    details.className = "server-card-details";

    details.href =
        `server-details.html?agent_id=${encodeURIComponent(agent.agent_id)}`;

    details.textContent = "View Details →";

    right.append(header, ip, details);

    // Combine both sides
    card.append(left, right);

    return card;
}



// =====================================
// SAVE CENTRAL API SETTINGS
// =====================================

saveButton.addEventListener("click", async () => {

    try {

        const url = saveApiUrl(apiInput.value);

        statusMessage.textContent = "Testing connection...";

        saveButton.disabled = true;

        await testConnection(url);

        statusMessage.textContent =
            "Connected to Central Server";

        await loadServers();

    } catch (error) {

        statusMessage.textContent = error.message;

        console.error("Connection error:", error);

    } finally {

        saveButton.disabled = false;
    }
});

// =====================================
// INITIALIZE OVERVIEW
// =====================================

async function initializeOverview() {

    if (!getApiUrl()) {

        statusMessage.textContent =
            "Configure Central API first";

        serversMessage.textContent =
            "Enter the Central API URL in Settings.";

        return;
    }

    try {

        await testConnection(getApiUrl());

        statusMessage.textContent =
            "Connected to Central Server";

        await loadServers();

    } catch (error) {

        statusMessage.textContent =
            "Connection failed: " + error.message;

        serversMessage.textContent =
            "Cannot reach Central API.";

        console.error("Initialization error:", error);
    }
}

initializeOverview();

// Refresh every 5 seconds
setInterval(loadServers, 5000);
