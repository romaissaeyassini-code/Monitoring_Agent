import { getUsername, logout } from "./auth.js";
import { getApiUrl, saveApiUrl, testConnection } from "./api.js";

const input = document.getElementById("central-api-url");
const saveButton = document.getElementById("save-api-url");
const status = document.getElementById("connection-status");

input.value = getApiUrl();
document.getElementById("current-user").textContent = getUsername() || "Unknown";
document.getElementById("logout-btn").addEventListener("click", logout);

function setStatus(text, kind = "") {
    status.textContent = text;
    status.className = `st-status ${kind}`;
}

async function checkConnection() {
    setStatus("Testing connection...");
    try {
        await testConnection(getApiUrl());
        setStatus("Connected to Central Server", "ok");
    } catch (error) {
        setStatus("Connection failed: " + error.message, "error");
    }
}

saveButton.addEventListener("click", async () => {
    const before = getApiUrl();
    saveButton.disabled = true;

    try {
        const url = saveApiUrl(input.value);
        input.value = url;

        setStatus("Testing connection...");
        await testConnection(url);
        setStatus("Connected to Central Server", "ok");

        // A different server has its own login, so sign in again
        if (url !== before) logout();

    } catch (error) {
        setStatus(error.message, "error");

    } finally {
        saveButton.disabled = false;
    }
});

checkConnection();