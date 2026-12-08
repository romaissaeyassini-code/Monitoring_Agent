import { getApiUrl } from "./api.js";
import "./auth.js";

const $ = id => document.getElementById(id);
let allRows = [];

async function request(path, options = {}) {
    const response = await fetch(`${getApiUrl()}${path}`, {
        headers: { "Content-Type": "application/json" },
        ...options
    });
    if (!response.ok) {
        let detail = response.statusText;
        try { detail = (await response.json()).detail || detail; } catch {}
        throw new Error(typeof detail === "string" ? detail : "Request failed");
    }
    return response.json();
}

function flash(text, ok = true) {
    $("al-msg").textContent = text;
    $("al-msg").className = `al-msg ${ok ? "ok" : "err"}`;
}

function fillForm(s) {
    $("al-enabled").checked = s.enabled;
    $("al-chat").value = s.telegram_chat_id || "";
    $("al-offline").value = s.offline_after;
    $("al-cpu").value = s.cpu_percent;
    $("al-ram").value = s.ram_percent;
    $("al-disk").value = s.disk_percent;
    $("al-cooldown").value = s.cooldown;
    $("al-token").value = "";
    $("al-token").placeholder = s.token_set ? `Saved (ends with ${s.token_hint})` : "123456789:AAH...";
    $("tg-status").textContent = s.telegram_configured ? "Telegram configured" : "Telegram not configured";
    $("tg-status").className = `sd-badge ${s.telegram_configured ? "online" : "offline"}`;
}

async function loadSettings() {
    fillForm(await request("/alerts/settings"));
}

async function saveSettings() {
    const body = {
        enabled: $("al-enabled").checked,
        telegram_chat_id: $("al-chat").value.trim(),
        offline_after: Number($("al-offline").value),
        cpu_percent: Number($("al-cpu").value),
        ram_percent: Number($("al-ram").value),
        disk_percent: Number($("al-disk").value),
        cooldown: Number($("al-cooldown").value)
    };
    const token = $("al-token").value.trim();
    if (token) body.telegram_bot_token = token;
    fillForm(await request("/alerts/settings", { method: "PUT", body: JSON.stringify(body) }));
}

/* ---------- smart table ---------- */

const TYPES = { warn: "Warning", down: "Offline", ok: "Resolved" };

function typeOf(text) {
    if (/back|normal/i.test(text)) return "ok";
    if (/offline/i.test(text)) return "down";
    return "warn";
}

function ago(date) {
    const s = Math.max(0, Math.floor((Date.now() - date) / 1000));
    if (s < 60) return `${s}s ago`;
    if (s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
    return `${Math.floor(s / 86400)}d ago`;
}

function buildToolbar() {
    document.querySelector(".sd-table-wrap").insertAdjacentHTML("beforebegin", `
        <div class="al-toolbar">
            <input class="ui-input" id="f-search" type="search" placeholder="Search alerts..." aria-label="Search alerts">
            <select class="ui-input" id="f-server" aria-label="Server"><option value="">All servers</option></select>
            <select class="ui-input" id="f-type" aria-label="Type"><option value="">All types</option></select>
            <label><input type="checkbox" id="f-group" checked> Group repeats</label>
        </div>`);
    Object.entries(TYPES).forEach(([value, label]) => $("f-type").add(new Option(label, value)));
    ["f-search", "f-server", "f-type", "f-group"].forEach(id => $(id).addEventListener("input", render));
}

function updateOptions() {
    const known = [...$("f-server").options].map(o => o.value);
    allRows.forEach(r => {
        if (!known.includes(r.agent_id)) {
            known.push(r.agent_id);
            $("f-server").add(new Option(r.agent_id, r.agent_id));
        }
    });
    [...$("f-type").options].slice(1).forEach(o => {
        const count = allRows.filter(r => r.type === o.value).length;
        o.textContent = `${TYPES[o.value]} (${count})`;
    });
}

function cell(...content) {
    const td = document.createElement("td");
    td.append(...content);
    return td;
}

function render() {
    const search = $("f-search").value.trim().toLowerCase();
    const server = $("f-server").value;
    const type = $("f-type").value;

    let rows = allRows.filter(r =>
        (!server || r.agent_id === server) &&
        (!type || r.type === type) &&
        `${r.agent_id} ${r.text}`.toLowerCase().includes(search));

    if ($("f-group").checked) {
        const groups = new Map();
        rows.forEach(r => {
            const key = `${r.agent_id}|${r.type}|${r.text.replace(/[\d.]+/g, "")}`;
            if (groups.has(key)) groups.get(key).count++;
            else groups.set(key, { ...r, count: 1 });
        });
        rows = [...groups.values()];
    }

    const body = $("al-history");
    body.innerHTML = "";
    if (!rows.length) {
        body.innerHTML = '<tr><td colspan="3" class="sd-empty">No matching alerts</td></tr>';
        return;
    }

    rows.forEach(r => {
        const date = new Date(r.time);
        const badge = document.createElement("span");
        badge.className = `al-badge ${r.type}`;
        badge.textContent = TYPES[r.type];

        const message = cell(badge, r.text);
        if (r.count > 1) {
            const count = document.createElement("span");
            count.className = "al-count";
            count.textContent = `×${r.count}`;
            message.append(count);
        }

        const time = cell(ago(date));
        time.title = date.toLocaleString();

        const tr = document.createElement("tr");
        tr.append(time, cell(r.agent_id), message);
        body.appendChild(tr);
    });
}

async function loadHistory() {
    const rows = await request("/alerts/history");
    allRows = rows.map(r => {
        const text = r.message.replace(/^(✅|🔴|⚠️)\s*/u, "");
        return { ...r, text, type: typeOf(text) };
    });
    updateOptions();
    render();
}

/* ---------- buttons and startup ---------- */

async function run(button, action, successText) {
    button.disabled = true;
    try {
        await action();
        flash(successText, true);
    } catch (error) {
        flash(error.message, false);
    } finally {
        button.disabled = false;
    }
}

$("al-save").addEventListener("click", e =>
    run(e.currentTarget, saveSettings, "Settings saved."));

$("al-test").addEventListener("click", e =>
    run(e.currentTarget, async () => {
        await saveSettings();
        await request("/alerts/test", { method: "POST" });
    }, "Saved. Test message sent, check Telegram."));

buildToolbar();
loadSettings().catch(error => flash(error.message, false));
loadHistory().catch(() => {});
setInterval(() => loadHistory().catch(() => {}), 10000);