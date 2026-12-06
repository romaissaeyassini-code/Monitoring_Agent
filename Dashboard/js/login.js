import { getApiUrl } from "./api.js";
import { getToken, saveSession } from "./auth.js";

if (getToken()) location.replace("index.html");

const form = document.getElementById("login-form");
const userInput = document.getElementById("username");
const passInput = document.getElementById("password");
const button = document.getElementById("login-btn");
const errorBox = document.getElementById("login-error");

form.addEventListener("submit", async event => {
    event.preventDefault();
    errorBox.textContent = "";
    button.disabled = true;

    try {
        const response = await fetch(`${getApiUrl()}/auth/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                username: userInput.value.trim(),
                password: passInput.value
            })
        });

        const data = await response.json().catch(() => ({}));

        if (!response.ok) {
            throw new Error(data.detail || `Login failed (${response.status})`);
        }

        saveSession(data.token, data.username, data.expires_in);
        location.replace("index.html");

    } catch (error) {
        errorBox.textContent = error instanceof TypeError
            ? "Cannot reach the Central API."
            : error.message;
        passInput.value = "";

    } finally {
        button.disabled = false;
    }
});