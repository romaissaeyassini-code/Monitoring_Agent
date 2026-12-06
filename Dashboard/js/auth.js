import { getApiUrl } from "./api.js";

const TOKEN_KEY = "monitorpro_token";
const USER_KEY = "monitorpro_user";
const EXPIRY_KEY = "monitorpro_expiry";

const onLoginPage = location.pathname.endsWith("login.html");

export function saveSession(token, username, expiresInSeconds) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, username);
    localStorage.setItem(EXPIRY_KEY, String(Date.now() + expiresInSeconds * 1000));
}

export function clearSession() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    localStorage.removeItem(EXPIRY_KEY);
}

export function getToken() {
    const token = localStorage.getItem(TOKEN_KEY);
    const expiry = Number(localStorage.getItem(EXPIRY_KEY) || 0);

    if (!token || Date.now() > expiry) {
        clearSession();
        return null;
    }
    return token;
}

export function getUsername() {
    return localStorage.getItem(USER_KEY) || "";
}

export function logout() {
    clearSession();
    location.replace("login.html");
}

// Every page except the login page needs a valid session
if (!onLoginPage && !getToken()) {
    location.replace("login.html");
}

// Add the token to every request sent to the Central API
const nativeFetch = window.fetch.bind(window);

window.fetch = async (input, init = {}) => {
    const url = typeof input === "string" ? input : input.url;
    const isApi = url.startsWith(getApiUrl());
    const isLogin = url.endsWith("/auth/login");

    if (isApi && !isLogin) {
        const token = getToken();
        if (token) {
            init = {
                ...init,
                headers: { ...(init.headers || {}), Authorization: `Bearer ${token}` }
            };
        }
    }

    const response = await nativeFetch(input, init);

    if (response.status === 401 && isApi && !isLogin && !onLoginPage) {
        logout();
    }

    return response;
};