import { getApiUrl, getAgents, getMetricHistory } from "./api.js";

const ONLINE_THRESHOLD = 60; // seconds

const agentId = new URLSearchParams(location.search).get("agent_id");
const charts = {};

const $ = id => document.getElementById(id);
const pct = (used, total) => (total ? (used / total) * 100 : 0);

const COLORS = {
    "cpu-history-chart":  ["#ff70c8", "rgba(255,112,200,0.18)"],
    "ram-history-chart":  ["#b388ff", "rgba(179,136,255,0.18)"],
    "disk-history-chart": ["#e879f9", "rgba(232,121,249,0.18)"]
};

function formatUptime(seconds) {
    if (seconds === null || seconds === undefined || !Number.isFinite(Number(seconds))) {
        return "Not reported";
    }
    const s = Math.floor(Number(seconds));
    return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

function setRing(ringId, valueId, percent) {
    const ring = $(ringId);
    const value = Math.max(0, Math.min(100, percent));

    ring.style.setProperty("--pct", value);
    ring.dataset.level = value >= 90 ? "danger" : value >= 70 ? "warn" : "ok";
    $(valueId).textContent = `${value.toFixed(1)}%`;
}

async function getLatest(metric) {
    const response = await fetch(
        `${getApiUrl()}/metrics/${metric}/latest?agent_id=${encodeURIComponent(agentId)}`
    );
    return response.ok ? response.json() : null;
}

function drawChart(canvasId, label, labels, values) {
    if (charts[canvasId]) {
        charts[canvasId].data.labels = labels;
        charts[canvasId].data.datasets[0].data = values;
        charts[canvasId].update();
        return;
    }

    const [line, fill] = COLORS[canvasId];

    charts[canvasId] = new Chart($(canvasId), {
        type: "line",
        data: {
            labels,
            datasets: [{
                label,
                data: values,
                borderColor: line,
                backgroundColor: fill,
                borderWidth: 2.5,
                tension: 0.35,
                fill: true,
                pointRadius: 0,
                pointHoverRadius: 5
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            interaction: { mode: "index", intersect: false },
            plugins: { legend: { display: false } },
            scales: {
                x: {
                    ticks: { color: "#b996cc", maxTicksLimit: 6 },
                    grid: { display: false }
                },
                y: {
                    min: 0,
                    max: 100,
                    ticks: { color: "#b996cc", callback: v => v + "%" },
                    grid: { color: "rgba(255,255,255,0.06)" }
                }
            }
        }
    });
}

async function loadServerInfo() {
    const agents = await getAgents();
    const server = agents.find(a => a.agent_id === agentId);

    if (!server) {
        $("server-name").textContent = "Server not found";
        return;
    }

    const lastSeen = new Date(server.last_seen).getTime();
    const online = !Number.isNaN(lastSeen) &&
        (Date.now() - lastSeen) / 1000 <= ONLINE_THRESHOLD;

    $("server-name").textContent = server.hostname || "Unknown server";

    const badge = $("server-status");
    badge.textContent = online ? "Online" : "Offline";
    badge.className = `sd-badge ${online ? "online" : "offline"}`;

    $("server-os").textContent = server.operating_system || "Unknown";
    $("server-ip").textContent = server.ip_address || "Unknown";
    $("server-uptime").textContent = formatUptime(server.uptime_seconds);
    $("server-last-seen").textContent =
        server.last_seen ? new Date(server.last_seen).toLocaleString() : "Unknown";
}

async function loadMetrics() {
    const [cpu, ram, disk] = await Promise.all([
        getLatest("cpu"), getLatest("ram"), getLatest("disk")
    ]);

    if (cpu) {
        setRing("cpu-ring", "cpu-value", Number(cpu.cpu_percent));
        $("cpu-detail").textContent =
            `${cpu.physical_cores} physical / ${cpu.logical_cores} logical cores`;
    } else {
        $("cpu-value").textContent = "No data";
    }

    if (ram) {
        setRing("ram-ring", "ram-value", pct(ram.ram_used, ram.ram_total));
        $("ram-detail").textContent = `${ram.ram_used} / ${ram.ram_total} GB`;
    } else {
        $("ram-value").textContent = "No data";
    }

    if (disk) {
        setRing("disk-ring", "disk-value", pct(disk.disk_used, disk.disk_total));
        $("disk-detail").textContent =
            `${disk.disk_used} / ${disk.disk_total} GB · free ${disk.disk_free} GB`;
    } else {
        $("disk-value").textContent = "No data";
    }

    const [cpuH, ramH, diskH] = await Promise.all([
        getMetricHistory("cpu", agentId),
        getMetricHistory("ram", agentId),
        getMetricHistory("disk", agentId)
    ]);

    const time = row => new Date(row.date).toLocaleTimeString();

    drawChart("cpu-history-chart", "CPU %", cpuH.map(time), cpuH.map(r => r.cpu_percent));
    drawChart("ram-history-chart", "RAM %", ramH.map(time),
        ramH.map(r => pct(r.ram_used, r.ram_total)));
    drawChart("disk-history-chart", "Disk %", diskH.map(time),
        diskH.map(r => pct(r.disk_used, r.disk_total)));
}

async function refresh() {
    try {
        await Promise.all([loadServerInfo(), loadMetrics()]);
    } catch (error) {
        console.error("Server details error:", error);
    }
}

if (!agentId) {
    $("server-name").textContent = "No server selected";
} else {
    $("server-agent-id").textContent = `Agent ID: ${agentId}`;
    refresh();
    setInterval(refresh, 10000);
}