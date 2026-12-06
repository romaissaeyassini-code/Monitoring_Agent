import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

from dotenv import load_dotenv

# Always read the Central API's own .env, never the agent's
load_dotenv(Path(__file__).resolve().parent / ".env")

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
AGENT_KEY = os.getenv("AGENT_KEY", "")
TOKEN_TTL = int(os.getenv("TOKEN_TTL_HOURS", "8")) * 3600

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    # Tokens stop working whenever the API restarts
    print("WARNING: SECRET_KEY is not set in .env. Logins will reset on every restart.")
    SECRET_KEY = secrets.token_hex(32)


def credentials_configured():
    return bool(ADMIN_USERNAME and ADMIN_PASSWORD)


def check_credentials(username, password):
    if not credentials_configured():
        return False
    user_ok = hmac.compare_digest(username.encode(), ADMIN_USERNAME.encode())
    pass_ok = hmac.compare_digest(password.encode(), ADMIN_PASSWORD.encode())
    return user_ok and pass_ok


def _sign(text):
    digest = hmac.new(SECRET_KEY.encode(), text.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def create_token(username):
    body = json.dumps({"sub": username, "exp": int(time.time()) + TOKEN_TTL})
    payload = base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")
    return f"{payload}.{_sign(payload)}"


def verify_token(token):
    try:
        payload, signature = token.split(".")
        if not hmac.compare_digest(signature, _sign(payload)):
            return None
        padded = payload + "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded))
        return data["sub"] if data["exp"] > time.time() else None
    except Exception:
        return None


def agent_key_ok(key):
    # No AGENT_KEY configured = agent routes stay open (staged rollout)
    return (not AGENT_KEY) or hmac.compare_digest(key.encode(), AGENT_KEY.encode())


# Brute-force protection: 5 failures per IP, then 60 seconds locked
_failures = {}


def is_locked(ip):
    count, first = _failures.get(ip, (0, 0))
    if count and time.time() - first >= 60:
        _failures.pop(ip, None)
        return False
    return count >= 5


def register_failure(ip):
    count, first = _failures.get(ip, (0, time.time()))
    _failures[ip] = (count + 1, first)


def clear_failures(ip):
    _failures.pop(ip, None)