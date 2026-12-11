import "./auth.js";
import { getApiUrl } from "./api.js";

const log = document.getElementById("as-log");
const input = document.getElementById("as-input");
const sendBtn = document.getElementById("as-send");
const chips = document.getElementById("as-chips");

// The assistant remembers the last server and period you talked about
let context = {};

function addMessage(role, text, exportInfo) {
    const box = document.createElement("div");
    box.className = `as-msg ${role}`;

    const body = document.createElement("div");
    body.className = "as-text";
    body.textContent = text;          // textContent: never runs HTML
    box.appendChild(body);

    if (exportInfo) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "ui-btn as-download";
        btn.textContent = "Download Excel file";
        btn.addEventListener("click", () => downloadExcel(exportInfo, btn));
        box.appendChild(btn);
    }

    log.appendChild(box);
    log.scrollTop = log.scrollHeight;
}

async function downloadExcel(info, btn) {
    btn.disabled = true;
    try {
        const url = `${getApiUrl()}/assistant/export?agent_id=${encodeURIComponent(info.agent_id)}&hours=${info.hours}`;
        const response = await fetch(url);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);

        const blob = await response.blob();
        const header = response.headers.get("Content-Disposition") || "";
        const match = header.match(/filename="([^"]+)"/);

        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = match ? match[1] : "monitorpro_report.xlsx";
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(link.href);
    } catch (error) {
        addMessage("bot", `Could not download the file (${error.message}).`);
    } finally {
        btn.disabled = false;
    }
}

async function waitForCheck(id) {
    for (let i = 0; i < 20; i++) {
        await new Promise((resolve) => setTimeout(resolve, 1500));
        const response = await fetch(`${getApiUrl()}/assistant/check/${id}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const result = await response.json();
        if (result.done) return result.answer;
    }
    return "The server did not answer in time. Is its agent running?";
}

async function ask(question) {
    const text = question.trim();
    if (!text) return;

    addMessage("user", text);
    input.value = "";
    sendBtn.disabled = true;

    try {
        const response = await fetch(`${getApiUrl()}/assistant/ask`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ question: text, context }),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);

        const data = await response.json();
        context = data.context || context;
        addMessage("bot", data.answer, data.export);

        if (data.check) {
            addMessage("bot", await waitForCheck(data.check.id));
        }
    } catch (error) {
        addMessage("bot", `Something went wrong (${error.message}). Check the Central API.`);
    } finally {
        sendBtn.disabled = false;
        input.focus();
    }
}

sendBtn.addEventListener("click", () => ask(input.value));
input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") ask(input.value);
});
chips.addEventListener("click", (e) => {
    if (e.target.tagName === "BUTTON") ask(e.target.textContent);
});

addMessage("bot", "Hi! Ask me about your servers, alerts or the AI findings. Type help to see what I understand.");
