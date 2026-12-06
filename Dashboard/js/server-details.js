import { getApiUrl, getAgents, getMetricHistory } from "./api.js";
import "./auth.js";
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


// ---------- Processes table ----------
const procState = { rows: [], sortKey: "cpu_percent", sortDir: -1 };

async function loadProcesses() {
    const response = await fetch(
        `${getApiUrl()}/metrics/processes/latest?agent_id=${encodeURIComponent(agentId)}&limit=200`
    );
    if (!response.ok) return;

    const rows = await response.json();

    // The API also returns older snapshots, so keep only the newest one
    const newest = Math.max(...rows.map(r => Date.parse(r.date)));
    procState.rows = rows.filter(r => Date.parse(r.date) === newest);

    renderProcesses();
}

function barCell(value) {
    const cell = document.createElement("td");
    const wrap = document.createElement("div");
    wrap.className = "sd-bar-cell";

    const bar = document.createElement("div");
    bar.className = "sd-bar";
    const fill = document.createElement("span");
    const v = Math.max(0, Math.min(100, Number(value) || 0));
    fill.style.width = `${Math.max(v, 2)}%`;
    fill.className = v >= 80 ? "danger" : v >= 50 ? "warn" : "";
    bar.appendChild(fill);

    const num = document.createElement("span");
    num.className = "sd-bar-num";
    num.textContent = `${v.toFixed(1)}%`;

    wrap.append(bar, num);
    cell.appendChild(wrap);
    return cell;
}

function renderProcesses() {
    const body = $("proc-body");
    const search = $("proc-search").value.trim().toLowerCase();
    const limit = Number($("proc-limit").value);
    const { sortKey, sortDir } = procState;

    let rows = procState.rows.filter(r =>
        !search ||
        String(r.name).toLowerCase().includes(search) ||
        String(r.pid).includes(search)
    );

    rows.sort((a, b) => {
        const x = a[sortKey], y = b[sortKey];
        const cmp = typeof x === "number" && typeof y === "number"
            ? x - y
            : String(x).localeCompare(String(y));
        // Ties (many processes use 0% CPU) fall back to RAM
        return (cmp || a.ram_percent - b.ram_percent) * sortDir;
    });

    $("proc-count").textContent =
        `Showing ${Math.min(limit, rows.length)} of ${rows.length} processes`;

    rows = rows.slice(0, limit);
    body.innerHTML = "";

    if (rows.length === 0) {
        body.innerHTML = '<tr><td colspan="5" class="sd-empty">No processes found</td></tr>';
        return;
    }

    rows.forEach(r => {
        const tr = document.createElement("tr");

        const name = document.createElement("td");
        name.className = "sd-proc-name";
        name.textContent = r.name || "unknown";

        const pid = document.createElement("td");
        pid.className = "sd-pid";
        pid.textContent = r.pid;

        const statusCell = document.createElement("td");
        const pill = document.createElement("span");
        pill.className = `sd-status-pill ${String(r.status).toLowerCase()}`;
        pill.textContent = r.status;
        statusCell.appendChild(pill);

        tr.append(name, pid, statusCell, barCell(r.cpu_percent), barCell(r.ram_percent));
        body.appendChild(tr);
    });

    // Arrow on the active column header
    document.querySelectorAll(".sd-table th").forEach(th => {
        th.classList.remove("asc", "desc");
        if (th.dataset.sort === sortKey) th.classList.add(sortDir === 1 ? "asc" : "desc");
    });
}

document.querySelectorAll(".sd-table th").forEach(th => {
    th.addEventListener("click", () => {
        const key = th.dataset.sort;
        if (procState.sortKey === key) {
            procState.sortDir *= -1;
        } else {
            procState.sortKey = key;
            procState.sortDir = (key === "name" || key === "status") ? 1 : -1;
        }
        renderProcesses();
    });
});

$("proc-search").addEventListener("input", renderProcesses);
$("proc-limit").addEventListener("change", renderProcesses);


async function refresh() {
    try {
        await Promise.all([loadServerInfo(), loadMetrics(), loadProcesses()]);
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