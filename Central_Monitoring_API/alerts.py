import asyncio, json, logging, os, re, time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("alerts")
# httpx logs full request URLs at INFO level, which would expose the bot token
logging.getLogger("httpx").setLevel(logging.WARNING)

SETTINGS_FILE = Path(__file__).with_name("alert_settings.json")
SEED_WINDOW = 24 * 3600          # on startup, only watch servers seen in the last 24h
LABELS = {"cpu": "CPU", "ram": "Memory", "disk": "Disk"}

_state: dict[str, dict] = {}
_history: deque = deque(maxlen=50)
_settings: dict | None = None


# ---------------- settings ----------------

def _int_env(name, default):
    try:
        return int(float(os.getenv(name, str(default))))
    except ValueError:
        return default


def _load() -> dict:
    s = {
        "enabled": True,
        "telegram_bot_token": os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        "telegram_chat_id": os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        "offline_after": _int_env("ALERT_OFFLINE_AFTER", 60),
        "cpu_percent": _int_env("ALERT_CPU_PERCENT", 90),
        "ram_percent": _int_env("ALERT_RAM_PERCENT", 90),
        "disk_percent": _int_env("ALERT_DISK_PERCENT", 90),
        "cooldown": _int_env("ALERT_COOLDOWN", 600),
    }
    try:
        if SETTINGS_FILE.exists():
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            s.update({k: v for k, v in saved.items() if k in s})
    except Exception:
        log.exception("could not read %s", SETTINGS_FILE)
    return s


def get_settings() -> dict:
    global _settings
    if _settings is None:
        _settings = _load()
    return _settings


def public_settings() -> dict:
    s = dict(get_settings())
    token = s.pop("telegram_bot_token")
    s["token_set"] = bool(token)
    s["token_hint"] = token[-4:] if token else ""
    s["telegram_configured"] = bool(token and s["telegram_chat_id"])
    return s


def save_settings(patch: dict) -> dict:
    global _settings
    new = dict(get_settings())
    new.update({k: v for k, v in patch.items() if k in new})

    token = str(new["telegram_bot_token"]).strip()
    if token and not re.fullmatch(r"\d+:[A-Za-z0-9_-]{30,}", token):
        raise ValueError("Invalid Telegram bot token format")
    chat = str(new["telegram_chat_id"]).strip()
    if chat and not re.fullmatch(r"-?\d+|@\w+", chat):
        raise ValueError("Chat ID must be a number (negative for groups)")
    new["telegram_bot_token"], new["telegram_chat_id"] = token, chat

    ranges = {
        "offline_after": (10, 3600), "cpu_percent": (1, 100),
        "ram_percent": (1, 100), "disk_percent": (1, 100),
        "cooldown": (30, 86400),
    }
    for key, (lo, hi) in ranges.items():
        v = new[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise ValueError(f"{key} must be between {lo} and {hi}")
        new[key] = int(v)
    new["enabled"] = bool(new["enabled"])

    tmp = SETTINGS_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(new, f, indent=2)
    os.replace(tmp, SETTINGS_FILE)

    _settings = new
    return public_settings()


# ---------------- messages ----------------

def _duration(seconds) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m"
    return f"{m}m {s}s" if m else f"{s}s"


def _report(kind, title, agent_id, section, details, status) -> str:
    """Detailed plain-text report for Telegram."""
    return "\n".join([
        f"MONITORPRO | {kind}",
        "================================",
        "",
        title,
        "",
        "SERVER INFORMATION",
        f"Server: {agent_id}",
        "",
        section,
        *[f"{name}: {value}" for name, value in details],
        "",
        "STATUS",
        status,
        "",
        f"Timestamp: {datetime.now():%Y-%m-%d %H:%M:%S}",
        "",
        "MONITORPRO | INFRASTRUCTURE MONITORING",
    ])


# ---------------- sending ----------------

async def send_telegram(message: str) -> bool:
    s = get_settings()
    token, chat = s["telegram_bot_token"], s["telegram_chat_id"]
    if not token or not chat:
        log.warning("Telegram token or chat ID is missing")
        return False
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat, "text": message},
            )
        if r.status_code != 200:
            log.warning("Telegram API error: HTTP %s - %s", r.status_code, r.text)
        return r.status_code == 200
    except Exception as e:
        log.warning("Telegram request failed: %s", type(e).__name__)
        return False


async def _notify(agent_id: str, short: str, report: str):
    # short line for the dashboard, detailed report for Telegram
    _history.appendleft({
        "time": datetime.now(timezone.utc).isoformat(),
        "agent_id": agent_id,
        "message": short,
    })
    if not await send_telegram(report):
        log.warning("Notification not delivered for agent %s", agent_id)


def get_history() -> list:
    return list(_history)


# ---------------- state tracking ----------------

def _new_state(last_seen: float) -> dict:
    return {"offline": False, "recovered": False, "breached": {},
            "metrics": {}, "last_seen": last_seen}


def seed(rows):
    """Called at startup with (agent_id, last_seen) from the DB."""
    now = time.time()
    for agent_id, last_seen in rows:
        if last_seen is None:
            continue
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        ts = last_seen.timestamp()
        if now - ts <= SEED_WINDOW:
            _state.setdefault(agent_id, _new_state(ts))


def on_heartbeat(agent_id: str, cpu=None, ram=None, disk=None):
    """Called on every agent request. Memory only, no I/O."""
    st = _state.setdefault(agent_id, _new_state(time.time()))
    st["last_seen"] = time.time()
    for key, value in (("cpu", cpu), ("ram", ram), ("disk", disk)):
        if value is not None:
            st["metrics"][key] = value
    if st["offline"]:
        st["offline"] = False
        st["recovered"] = True


# ---------------- checks ----------------

async def _check():
    s = get_settings()
    if not s["enabled"]:
        return

    now = time.time()
    limits = {"cpu": s["cpu_percent"], "ram": s["ram_percent"], "disk": s["disk_percent"]}

    for agent_id, st in list(_state.items()):
        # server recovery
        if st["recovered"]:
            st["recovered"] = False
            await _notify(agent_id, "Server is back online", _report(
                "RECOVERY NOTICE", "Server Connection Restored", agent_id,
                "CONNECTION DETAILS", [("State", "ONLINE")], "RESOLVED"))

        # offline detection
        silent = now - st["last_seen"]
        if not st["offline"] and silent > s["offline_after"]:
            st["offline"] = True
            st["breached"].clear()
            await _notify(
                agent_id,
                f"Server is offline, no data for {_duration(silent)}",
                _report(
                    "CRITICAL ALERT", "Server Unreachable", agent_id,
                    "CONNECTION DETAILS",
                    [("State", "OFFLINE"),
                     ("No data for", _duration(silent)),
                     ("Configured limit", _duration(s["offline_after"]))],
                    "IMMEDIATE ACTION REQUIRED"))
            continue
        if st["offline"]:
            continue

        # CPU, RAM and disk thresholds
        for key, limit in limits.items():
            value = st["metrics"].get(key)
            if value is None:
                continue

            details = [("Resource", key.upper()),
                       ("Current usage", f"{value:.1f}%"),
                       ("Configured threshold", f"{limit}%")]
            last = st["breached"].get(key)

            if value >= limit:
                if last is None or now - last > s["cooldown"]:
                    st["breached"][key] = now
                    await _notify(
                        agent_id,
                        f"{LABELS[key]} usage is high: {value:.0f}% (limit {limit}%)",
                        _report(
                            "RESOURCE ALERT", "Elevated Resource Utilization", agent_id,
                            "RESOURCE DETAILS", details, "ATTENTION REQUIRED"))
            elif last is not None and value < limit - 5:
                del st["breached"][key]
                await _notify(
                    agent_id,
                    f"{LABELS[key]} usage is back to normal: {value:.0f}%",
                    _report(
                        "RECOVERY NOTICE", "Resource Utilization Normal", agent_id,
                        "RESOURCE DETAILS", details, "RESOLVED"))


async def alert_loop():
    while True:
        try:
            await _check()
        except Exception:
            log.exception("alert check failed")
        await asyncio.sleep(5)


if __name__ == "__main__":
    ok = asyncio.run(send_telegram("✅ MonitorPro test message"))
    print("sent" if ok else "FAILED (check the Telegram token / chat ID)")