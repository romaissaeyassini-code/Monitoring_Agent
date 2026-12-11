"""
MonitorPro - rule-based assistant (no language model, free).

POST /assistant/ask          {"question": "...", "context": {...}}
GET  /assistant/check/{id}   result of a network check started from the chat
GET  /assistant/export       ?agent_id=X&hours=6  -> Excel report (.xlsx)
schedule_loop()              sends scheduled Excel reports to Telegram

Needs: pip install openpyxl   (httpx is already used by alerts.py)
"""
import asyncio
import io
import json
import logging
import math
import os
import re
import threading
from collections import defaultdict
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from pydantic import BaseModel
from sqlalchemy import func

import alerts
import database as db
import models

log = logging.getLogger("assistant")
logging.getLogger("httpx").setLevel(logging.WARNING)   # never log the bot token

router = APIRouter(prefix="/assistant", tags=["assistant"])

ONLINE_AFTER = 60
MAX_ROWS = 70000
MAX_SCHEDULES = 20
SCHEDULE_FILE = Path(__file__).with_name("schedules.json")
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

HELP = (
    "I understand these kinds of questions:\n"
    "- how is UBUNTU doing? / compare UBUNTU and debian00\n"
    "- which server uses the most CPU (or RAM) in the last 6 hours\n"
    "- and RAM? (I remember the last server you asked about)\n"
    "- disk usage / which servers are offline\n"
    "- last alerts / unusual behaviour found by the AI\n"
    "- ping 8.8.8.8 from UBUNTU / dns google.com / check port 443 on google.com\n"
    "- export UBUNTU to Excel last 24 hours\n"
    "- send me the Excel of UBUNTU tomorrow at 12pm (or: every day at 8:00)\n"
    "- my schedules / cancel schedule 1"
)

FOLLOW_RE = re.compile(r"\b(it|its|that|this|same|and|also|there|him)\b")
SCHED_RE = re.compile(
    r"\b(tomorrow|next day|every\s*day|daily|each day|every (?:morning|night)|schedul\w*)\b")
HOST = r"([a-z0-9][a-z0-9.\-]{0,252})"
BAD_HOSTS = {"from", "on", "the", "a", "it", "server", "to", "at", "for", "of"}


class Question(BaseModel):
    question: str
    context: Optional[dict] = None


# ---------------- small helpers ----------------

def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _period(q: str):
    """Hours mentioned in the question, or None."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:min|mins|minutes?)\b", q)
    if m:
        return max(5.0, float(m.group(1))) / 60
    m = re.search(r"(\d+)\s*(?:h|hr|hrs|hours?)\b", q)
    if m:
        return max(1, min(int(m.group(1)), 168))
    m = re.search(r"(\d+)\s*days?\b", q)
    if m:
        return max(1, min(int(m.group(1)), 7)) * 24
    if "week" in q:
        return 168
    if re.search(r"yesterday|today|\bday\b", q):
        return 24
    return None


def _fmt_period(hours: float) -> str:
    if hours < 1:
        return f"{round(hours * 60)} minutes"
    return f"{hours:g} hour" + ("" if hours == 1 else "s")


def _is_online(agent) -> bool:
    ts = agent.last_seen
    if ts is None:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - ts).total_seconds() <= ONLINE_AFTER


def _ago(ts) -> str:
    if ts is None:
        return "never"
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    s = int((datetime.now(timezone.utc) - ts).total_seconds())
    if s < 60:
        return f"{s} s ago"
    if s < 3600:
        return f"{s // 60} min ago"
    if s < 86400:
        return f"{s // 3600} h ago"
    return f"{s // 86400} d ago"


def _uptime(seconds) -> str:
    if seconds is None:
        return "not reported"
    s = int(seconds)
    return f"{s // 86400}d {s % 86400 // 3600}h {s % 3600 // 60}m"


def _find_agents(q: str, agents):
    """Servers named in the question, in the order they appear."""
    def search(key):
        if not key or len(key) < 3:
            return None
        m = re.search(rf"(?<![a-z0-9_]){re.escape(key.lower())}(?![a-z0-9_])", q)
        return m.start() if m else None

    hits = [(search(a.agent_id), a) for a in agents]
    hits = [(i, a) for i, a in hits if i is not None]
    if not hits:
        hits = [(search(a.hostname), a) for a in agents]
        hits = [(i, a) for i, a in hits if i is not None]
    hits.sort(key=lambda h: h[0])
    out = []
    for _, a in hits:
        if a not in out:
            out.append(a)
    return out


# ---------------- data helpers ----------------

def _cpu_ram(session, agent_id, hours):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    cpu = session.query(func.avg(models.CPU.percent), func.max(models.CPU.percent)).filter(
        models.CPU.agent_id == agent_id, models.CPU.date >= since).one()
    pct = models.RAM.ram_used * 100.0 / models.RAM.ram_total
    ram = session.query(func.avg(pct), func.max(pct)).filter(
        models.RAM.agent_id == agent_id, models.RAM.date >= since,
        models.RAM.ram_total > 0).one()
    return cpu, ram


def _disk_now(session, agent_id):
    d = session.query(models.Disk).filter(models.Disk.agent_id == agent_id
                                          ).order_by(models.Disk.date.desc()).first()
    return d.disk_used / d.disk_total * 100 if d and d.disk_total else None


def _ranking(session, metric: str, hours: float) -> str:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    if metric == "cpu":
        label = "CPU"
        rows = session.query(models.CPU.agent_id, func.avg(models.CPU.percent)).filter(
            models.CPU.date >= since).group_by(models.CPU.agent_id).all()
    else:
        label = "RAM"
        rows = session.query(
            models.RAM.agent_id, func.avg(models.RAM.ram_used * 100.0 / models.RAM.ram_total)
        ).filter(models.RAM.date >= since, models.RAM.ram_total > 0
                 ).group_by(models.RAM.agent_id).all()
    rows = sorted([(a, v) for a, v in rows if v is not None], key=lambda r: r[1], reverse=True)
    if not rows:
        return f"No {label} data in the last {_fmt_period(hours)}."
    lines = [f"Average {label} usage, last {_fmt_period(hours)}:"]
    lines += [f"{i}. {a}: {v:.1f}%" for i, (a, v) in enumerate(rows[:5], 1)]
    return "\n".join(lines)


def _agent_metric(session, agent, metric: str, hours: float) -> str:
    if metric == "disk":
        v = _disk_now(session, agent.agent_id)
        return (f"{agent.agent_id}: disk is {v:.1f}% used." if v is not None
                else f"No disk data for {agent.agent_id}.")
    cpu, ram = _cpu_ram(session, agent.agent_id, hours)
    avg, peak = cpu if metric == "cpu" else ram
    if avg is None:
        return f"No {metric.upper()} data for {agent.agent_id} in the last {_fmt_period(hours)}."
    return (f"{agent.agent_id} {metric.upper()}, last {_fmt_period(hours)}: "
            f"average {avg:.1f}%, peak {peak:.1f}%.")


def _alert_lines(only_ai: bool, agent_id=None) -> str:
    items = alerts.get_history()
    if agent_id:
        items = [i for i in items if i["agent_id"] == agent_id]
    if only_ai:
        items = [i for i in items if i["message"].startswith("AI:")]
    if not items:
        return "No AI anomalies recorded yet." if only_ai else "No recent alerts."
    lines = ["Latest AI anomalies:" if only_ai else "Latest alerts:"]
    for i in items[:10]:
        when = _local(datetime.fromisoformat(i["time"])).strftime("%d/%m %H:%M")
        lines.append(f"- {when} | {i['agent_id']} | {i['message']}")
    return "\n".join(lines)


def _health(session, agent, hours: float) -> str:
    (c_avg, c_max), (r_avg, r_max) = _cpu_ram(session, agent.agent_id, hours)
    disk = _disk_now(session, agent.agent_id)
    ai = [i for i in alerts.get_history()
          if i["agent_id"] == agent.agent_id and i["message"].startswith("AI:")]
    lines = [f"Health of {agent.agent_id} ({agent.hostname}), last {_fmt_period(hours)}:",
             f"- Status: {'online' if _is_online(agent) else 'OFFLINE'} "
             f"(last data {_ago(agent.last_seen)})"]
    lines.append(f"- CPU: average {c_avg:.1f}%, peak {c_max:.1f}%" if c_avg is not None
                 else "- CPU: no data")
    lines.append(f"- RAM: average {r_avg:.1f}%, peak {r_max:.1f}%" if r_avg is not None
                 else "- RAM: no data")
    lines.append(f"- Disk: {disk:.1f}% used" if disk is not None else "- Disk: no data")
    lines.append(f"- Uptime: {_uptime(agent.uptime_seconds)}")
    lines.append(f"- AI: {len(ai)} unusual event(s) recorded" if ai
                 else "- AI: no unusual behaviour recorded")
    return "\n".join(lines)


def _compare(session, a, b, hours: float) -> str:
    rows = []
    for ag in (a, b):
        (c_avg, _), (r_avg, _) = _cpu_ram(session, ag.agent_id, hours)
        rows.append((ag, c_avg, r_avg, _disk_now(session, ag.agent_id)))

    def f(v):
        return "n/a" if v is None else f"{v:.1f}%"

    lines = [f"{a.agent_id} vs {b.agent_id}, last {_fmt_period(hours)}:"]
    for ag, c, r, d in rows:
        lines.append(f"- {ag.agent_id}: CPU {f(c)}, RAM {f(r)}, disk {f(d)}, "
                     f"{'online' if _is_online(ag) else 'offline'}")
    if rows[0][1] is not None and rows[1][1] is not None:
        hi = rows[0] if rows[0][1] >= rows[1][1] else rows[1]
        lines.append(f"{hi[0].agent_id} uses more CPU.")
    return "\n".join(lines)


# ---------------- network checks from the chat ----------------

def _parse_check(q: str):
    m = re.search(rf"\b(?:tcp(?:\s+ping)?|port)\s*(\d{{1,5}})\s*(?:on|of|at|for|to)\s+{HOST}", q)
    if m:
        return "tcp_ping", m.group(2), int(m.group(1))
    m = re.search(rf"\btcp(?:\s+ping)?\s+{HOST}\s*(?::|\s)\s*(\d{{1,5}})\b", q)
    if m:
        return "tcp_ping", m.group(1), int(m.group(2))
    m = re.search(rf"\b(?:dns|resolve|lookup|nslookup)\s+(?:for\s+|of\s+)?{HOST}", q)
    if m:
        return "dns", m.group(1), None
    m = re.search(rf"\bping\s+{HOST}", q)
    if m:
        return "ping", m.group(1), None
    return None


def _format_check(row) -> str:
    res = row.result if isinstance(row.result, dict) else {}
    if row.status == "failed":
        return f"The check failed: {res.get('error', 'unknown error')}"
    if row.check_type == "ping":
        if res.get("connected"):
            lat = res.get("latency")
            extra = f", latency {lat:.1f} ms" if isinstance(lat, (int, float)) else ""
            return f"{row.target} is reachable from {row.agent_id}{extra}."
        return f"{row.target} is NOT reachable from {row.agent_id}."
    if row.check_type == "dns":
        if res.get("resolved"):
            return f"{row.target} resolves to {res.get('ip_address')} (asked from {row.agent_id})."
        return f"{row.target} could not be resolved from {row.agent_id}."
    if res.get("connected"):
        return f"Port {row.port} on {row.target} is OPEN (checked from {row.agent_id})."
    return f"Port {row.port} on {row.target} is closed or unreachable (checked from {row.agent_id})."


@router.get("/check/{check_id}")
def check_result(check_id: int):
    session = db.sessionlocal()
    try:
        row = session.query(models.NetworkCheckRequest).filter(
            models.NetworkCheckRequest.id == check_id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Check not found")
        if row.status in ("pending", "running"):
            return {"done": False}
        return {"done": True, "answer": _format_check(row)}
    finally:
        session.close()


# ---------------- schedules (saved in schedules.json) ----------------

_lock = threading.Lock()
_FMT = "%Y-%m-%d %H:%M"


def _read():
    try:
        return json.loads(SCHEDULE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except Exception:
        log.exception("could not read %s", SCHEDULE_FILE)
        return []


def _write(items):
    tmp = SCHEDULE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
    os.replace(tmp, SCHEDULE_FILE)


def _describe(s) -> str:
    nxt = datetime.strptime(s["next_run"], _FMT)
    when = (f"every day at {nxt:%H:%M}" if s["repeat"]
            else f"once on {nxt:%d/%m} at {nxt:%H:%M}")
    return (f"#{s['id']} {s['agent_id']}, last {_fmt_period(s['hours'])}, {when} "
            f"(next: {nxt:%d/%m %H:%M})")


def _parse_clock(q: str):
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", q)
    if m:
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if not 1 <= h <= 12 or mi > 59:
            return None
        return h % 12 + (12 if ap == "pm" else 0), mi
    m = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", q)
    if m:
        return int(m.group(1)), int(m.group(2))
    if "noon" in q or "midday" in q:
        return 12, 0
    if "midnight" in q:
        return 0, 0
    m = re.search(r"\bat\s+([01]?\d|2[0-3])\b(?!\s*(?:hours?|hrs?|h|min))", q)
    if m:
        return int(m.group(1)), 0
    return None


def _parse_when(q: str, clock, now: datetime):
    repeat = bool(re.search(r"every\s*day|daily|each day|every (?:morning|night)", q))
    day = now.date() + (timedelta(days=1) if re.search(r"tomorrow|next day", q) else timedelta())
    first = datetime.combine(day, dtime(*clock))
    if first <= now:
        if "today" in q and not repeat:
            raise ValueError("That time has already passed today.")
        first += timedelta(days=1)
    return first, repeat


def _add_schedule(agent_id, hours, repeat, first):
    with _lock:
        items = _read()
        if len(items) >= MAX_SCHEDULES:
            raise ValueError(f"You already have {MAX_SCHEDULES} schedules. Cancel one first.")
        item = {"id": max([s["id"] for s in items], default=0) + 1, "agent_id": agent_id,
                "hours": hours, "repeat": repeat, "next_run": first.strftime(_FMT)}
        items.append(item)
        _write(items)
    return item


def _cancel(q: str) -> str:
    with _lock:
        items = _read()
        if not items:
            return "You have no schedules."
        if re.search(r"\ball\b", q):
            _write([])
            return f"Cancelled {len(items)} schedule(s)."
        ids = {int(n) for n in re.findall(r"\d+", q)}
        keep = [s for s in items if s["id"] not in ids]
        if not ids or len(keep) == len(items):
            return "Which one? Say for example: cancel schedule 1\n" + \
                   "\n".join(_describe(s) for s in items)
        _write(keep)
        return f"Cancelled schedule(s): {', '.join('#' + str(i) for i in sorted(ids))}."


async def _send_document(data: bytes, filename: str, caption: str) -> bool:
    s = alerts.get_settings()
    token, chat = s["telegram_bot_token"], s["telegram_chat_id"]
    if not token or not chat:
        return False
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                f"https://api.telegram.org/bot{token}/sendDocument",
                data={"chat_id": chat, "caption": caption},
                files={"document": (filename, data, XLSX_MIME)})
        if r.status_code != 200:
            log.warning("Telegram sendDocument error: HTTP %s", r.status_code)
        return r.status_code == 200
    except Exception as e:
        log.warning("Telegram sendDocument failed: %s", type(e).__name__)
        return False


def _note(agent_id: str, message: str):
    alerts._history.appendleft({"time": datetime.now(timezone.utc).isoformat(),
                                "agent_id": agent_id, "message": message})


async def _run_due():
    now = datetime.now()
    with _lock:
        due = [s for s in _read() if datetime.strptime(s["next_run"], _FMT) <= now]
    for s in due:
        try:
            data, name = await asyncio.to_thread(_excel_bytes, s["agent_id"], s["hours"])
            ok = await _send_document(
                data, name, f"MonitorPro report: {s['agent_id']}, last {_fmt_period(s['hours'])}")
            _note(s["agent_id"], "Scheduled Excel report sent to Telegram" if ok
                  else "Scheduled Excel report could NOT be sent (check Telegram settings)")
        except Exception:
            log.exception("scheduled report failed")
            _note(s["agent_id"], "Scheduled Excel report failed")
        with _lock:
            items = _read()
            for it in items:
                if it["id"] == s["id"]:
                    if it["repeat"]:
                        nxt = datetime.strptime(it["next_run"], _FMT)
                        while nxt <= datetime.now():
                            nxt += timedelta(days=1)
                        it["next_run"] = nxt.strftime(_FMT)
                    else:
                        items.remove(it)
                    break
            _write(items)


async def schedule_loop():
    await asyncio.sleep(20)
    while True:
        try:
            await _run_due()
        except Exception:
            log.exception("schedule loop failed")
        await asyncio.sleep(30)


# ---------------- ask ----------------

@router.post("/ask")
def ask(data: Question):
    q = re.sub(r"\s+", " ", data.question.lower()).strip()
    ctx = data.context or {}
    if not q or re.search(r"\bhelp\b|what can you", q):
        return {"answer": HELP, "context": ctx}

    session = db.sessionlocal()
    try:
        agents = session.query(models.Agent).all()
        named = _find_agents(q, agents)
        ctx_agent = next((a for a in agents if a.agent_id == ctx.get("agent_id")), None)
        follow = bool(FOLLOW_RE.search(q)) or len(q.split()) <= 3
        agent_any = named[0] if named else ctx_agent
        agent_follow = named[0] if named else (ctx_agent if follow else None)
        stated = _period(q)
        hours = stated or _num(ctx.get("hours")) or 6
        clock = _parse_clock(q)

        def out(text, agent=None, keep_hours=False, **extra):
            used = agent or agent_any
            return {"answer": text, "context": {
                "agent_id": used.agent_id if used else None,
                "hours": _num(ctx.get("hours")) if keep_hours else
                         (stated or _num(ctx.get("hours")))}, **extra}

        def which():
            ids = ", ".join(a.agent_id for a in agents) or "none registered"
            return out(f"Which server? Available: {ids}")

        # --- schedules: cancel / list / create ---
        if re.search(r"\b(cancel|delete|remove|stop|clear)\b", q) and \
                re.search(r"schedul|report|excel", q):
            return out(_cancel(q))
        if clock is None and (re.fullmatch(r"schedules?", q) or
                              re.search(r"\b(list|show|my|what|which|see)\b.*schedul", q)):
            items = _read()
            return out("Scheduled reports:\n" + "\n".join(_describe(s) for s in items)
                       if items else "You have no scheduled reports.")

        wants_file = re.search(r"export|excel|xlsx|report|file|spreadsheet", q)
        if wants_file and (clock or SCHED_RE.search(q)):
            if not agent_any:
                return which()
            if not clock:
                return out("At what time? For example: every day at 12:00, "
                           "or tomorrow at 9am.")
            try:
                first, repeat = _parse_when(q, clock, datetime.now())
                item = _add_schedule(agent_any.agent_id,
                                     max(1, math.ceil(stated or 24)), repeat, first)
            except ValueError as e:
                return out(str(e))
            text = "Scheduled: " + _describe(item) + ". It will be sent to Telegram " \
                   "(times use the central server's clock)."
            if not alerts.public_settings()["telegram_configured"]:
                text += "\nTelegram is not configured yet, so nothing can be sent. " \
                        "Set it up on the Alerts page."
            return out(text, keep_hours=True)

        # --- immediate Excel export ---
        if wants_file:
            if not agent_any:
                return which()
            h = max(1, math.ceil(hours))
            return out(f"Ready: Excel report for {agent_any.agent_id}, "
                       f"last {_fmt_period(h)}.",
                       export={"agent_id": agent_any.agent_id, "hours": h})

        # --- network checks ---
        check = _parse_check(q)
        if check and check[1] not in BAD_HOSTS:
            ctype, target, port = check
            if port is not None and not 1 <= port <= 65535:
                return out("The port must be between 1 and 65535.")
            agent = named[0] if named else ctx_agent
            if agent is None:
                online = [a for a in agents if _is_online(a)]
                if len(online) == 1:
                    agent = online[0]
                else:
                    return out("From which server? Say for example: "
                               f"{ctype.replace('_', ' ')} {target} from "
                               f"{(online or agents)[0].agent_id}" if agents
                               else "No servers are registered yet.")
            row = models.NetworkCheckRequest(
                agent_id=agent.agent_id, check_type=ctype, target=target,
                port=port, status="pending")
            session.add(row)
            session.commit()
            session.refresh(row)
            warn = "" if _is_online(agent) else "\nWarning: this server looks offline."
            label = {"ping": "ping", "dns": "DNS", "tcp_ping": "TCP port"}[ctype]
            return out(f"Running {label} check for {target}"
                       f"{'' if port is None else ':' + str(port)} "
                       f"(from {agent.agent_id})...{warn}", agent=agent,
                       check={"id": row.id})

        # --- compare / health ---
        if len(named) >= 2 and re.search(r"compare|\bvs\b|versus|difference|between", q):
            return out(_compare(session, named[0], named[1], hours), agent=named[0])
        health = re.search(r"how is|how's|hows|health|doing|summary of|status of|"
                           r"tell me about|overview of", q)
        if agent_any and (health or (named and len(q.split()) <= 2)):
            return out(_health(session, agent_any, hours), agent=agent_any)

        # --- alerts / AI ---
        if re.search(r"anomal|unusual|\bai\b", q):
            return out(_alert_lines(True, named[0].agent_id if named else None))
        if "alert" in q:
            return out(_alert_lines(False, named[0].agent_id if named else None))

        # --- metrics ---
        metric = ("cpu" if "cpu" in q else "ram" if re.search(r"\bram\b|memory", q)
                  else "disk" if re.search(r"disk|storage", q) else None)
        if metric:
            if agent_follow:
                return out(_agent_metric(session, agent_follow, metric, hours),
                           agent=agent_follow)
            if metric == "disk":
                lines = ["Current disk usage:"]
                for a in agents:
                    v = _disk_now(session, a.agent_id)
                    if v is not None:
                        lines.append(f"- {a.agent_id}: {v:.1f}% used")
                return out("\n".join(lines) if len(lines) > 1 else "No disk data yet.")
            return out(_ranking(session, metric, hours))

        if re.search(r"offline|online|status|server|list", q):
            lines = [f"{len(agents)} servers registered:"]
            for a in agents:
                lines.append(f"- {a.agent_id} ({a.hostname}): "
                             f"{'online' if _is_online(a) else 'offline'}")
            online = sum(_is_online(a) for a in agents)
            lines.append(f"Online: {online} | Offline: {len(agents) - online}")
            return out("\n".join(lines))

        return out("I did not understand that.\n\n" + HELP)
    finally:
        session.close()


# ---------------- Excel export ----------------

PURPLE, SOFT = "6A59D5", "F5F3FE"
GREEN, AMBER, RED, GREY = "D4F7E8", "FFEDC2", "FFE0E6", "ECEAF5"
TIME_FMT = "dd/mm hh:mm"
_THIN = Side(style="thin", color="D6CFF7")
BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _local(d):
    """UTC datetime from the database -> naive local time (what Excel shows)."""
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone().replace(tzinfo=None)


def _bucket_minutes(hours: int) -> int:
    return 1 if hours <= 2 else 5 if hours <= 12 else 15 if hours <= 48 else 60


def _stats(points):
    if not points:
        return None
    peak = max(points, key=lambda p: p[1])
    low = min(points, key=lambda p: p[1])
    vals = [v for _, v in points]
    return {"avg": sum(vals) / len(vals), "max": peak[1], "max_at": peak[0],
            "min": low[1], "last": points[-1][1], "first": points[0][1]}


def _header(ws, row, headers, col=1):
    for i, h in enumerate(headers, col):
        c = ws.cell(row, i, h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=PURPLE)
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = BORDER


def _fill(cell, color):
    cell.fill = PatternFill("solid", fgColor=color)


def _status(st, limit):
    if st is None:
        return "No data", GREY
    if st["max"] >= limit:
        return "Above limit", RED
    if st["max"] >= limit * 0.9:
        return "Watch", AMBER
    return "Healthy", GREEN


def _chart(summary, trends, last_row, cols, colors, title, anchor):
    ch = LineChart()
    ch.title, ch.height, ch.width = title, 8, 24
    ch.y_axis.title = "%"
    ch.y_axis.scaling.min, ch.y_axis.scaling.max = 0, 100
    ch.x_axis.number_format = TIME_FMT
    ch.x_axis.tickLblSkip = max(1, (last_row - 1) // 10)
    ch.x_axis.delete = False
    ch.y_axis.delete = False
    for col, color in zip(cols, colors):
        ch.add_data(Reference(trends, min_col=col, min_row=1, max_row=last_row),
                    titles_from_data=True)
    ch.set_categories(Reference(trends, min_col=1, min_row=2, max_row=last_row))
    for s, color in zip(ch.series, colors):
        s.smooth = False
        s.graphicalProperties.line.solidFill = color
        s.graphicalProperties.line.width = 20000
    summary.add_chart(ch, anchor)


def _build_workbook(info, cpu, ram, disk, procs, alert_items, hours, limits):
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    tr = wb.create_sheet("Trends")
    pr = wb.create_sheet("Top processes")
    al = wb.create_sheet("Alerts")
    for sheet in (ws, tr, pr, al):
        sheet.sheet_properties.tabColor = PURPLE

    # ---- Trends: one row per time bucket (avg / peak), not 6000 raw rows ----
    size = _bucket_minutes(hours) * 60
    agg = defaultdict(lambda: {"cpu": [], "ram": [], "disk": []})
    for name, pts in (("cpu", cpu), ("ram", ram), ("disk", disk)):
        for d, v in pts:
            agg[int(d.timestamp() // size)][name].append(v)

    def avg(v):
        return round(sum(v) / len(v), 1) if v else None

    _header(tr, 1, ["Time", "CPU avg %", "CPU peak %", "RAM %", "Disk %"])
    for key in sorted(agg):
        g = agg[key]
        tr.append([datetime.fromtimestamp(key * size), avg(g["cpu"]),
                   round(max(g["cpu"]), 1) if g["cpu"] else None,
                   avg(g["ram"]), avg(g["disk"])])
    last_row = tr.max_row
    for row in tr.iter_rows(min_row=2, max_row=last_row):
        row[0].number_format = TIME_FMT
        for c in row[1:]:
            c.number_format = "0.0"
    tr.column_dimensions["A"].width = 18
    for col in "BCDE":
        tr.column_dimensions[col].width = 14
    tr.freeze_panes = "A2"
    if last_row >= 2:
        tr.conditional_formatting.add(
            f"B2:E{last_row}",
            ColorScaleRule(start_type="num", start_value=0, start_color="FFFFFF",
                           end_type="num", end_value=100, end_color="E0B1FD"))

    # ---- Summary ----
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 22
    for col in "BCDEFG":
        ws.column_dimensions[col].width = 16

    ws.merge_cells("A1:G1")
    ws["A1"] = "MonitorPro report"
    ws["A1"].font = Font(size=20, bold=True, color="FFFFFF")
    _fill(ws["A1"], PURPLE)
    ws["A1"].alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[1].height = 36

    ws.merge_cells("A2:G2")
    ws["A2"] = (f"{info['agent_id']}  |  last {hours} hours  |  "
                f"generated {datetime.now():%d/%m/%Y %H:%M}")
    ws["A2"].font = Font(italic=True, color="5F5A7A")

    all_times = [d for pts in (cpu, ram, disk) for d, _ in pts]
    first = min(all_times) if all_times else None
    last = max(all_times) if all_times else None
    period = (f"{first:%d/%m %H:%M} to {last:%d/%m %H:%M}" if first else "no data")
    samples = len(cpu)

    facts = [("Server ID", info["agent_id"]), ("Hostname", info["hostname"] or "-"),
             ("IP address", info["ip"] or "-"), ("Operating system", info["os"] or "-"),
             ("Status now", "Online" if info["online"] else "Offline"),
             ("Data period", period), ("Samples", f"{samples} (grouped in the Trends sheet)")]
    for i, (k, v) in enumerate(facts, 4):
        ws.cell(i, 1, k).font = Font(bold=True, color="4A3CA8")
        ws.merge_cells(start_row=i, start_column=2, end_row=i, end_column=4)
        ws.cell(i, 2, v)
        if k == "Status now":
            _fill(ws.cell(i, 2), GREEN if info["online"] else RED)

    row = 4 + len(facts) + 1
    _header(ws, row, ["Metric", "Average", "Peak", "Peak time", "Lowest", "Latest", "Status"])
    series = [("CPU", _stats(cpu), limits["cpu"]), ("RAM", _stats(ram), limits["ram"]),
              ("Disk", _stats(disk), limits["disk"])]
    for name, st, limit in series:
        row += 1
        label, color = _status(st, limit)
        values = [name, None, None, None, None, None, label]
        if st:
            values = [name, st["avg"] / 100, st["max"] / 100, st["max_at"],
                      st["min"] / 100, st["last"] / 100, label]
        for col, v in enumerate(values, 1):
            c = ws.cell(row, col, v)
            c.border = BORDER
            c.alignment = Alignment(horizontal="center")
            if col in (2, 3, 5, 6):
                c.number_format = "0.0%"
            if col == 4:
                c.number_format = TIME_FMT
        ws.cell(row, 1).font = Font(bold=True)
        _fill(ws.cell(row, 7), color)

    # ---- highlights in plain words ----
    ai = [i for i in alert_items if i["message"].startswith("AI:")]
    lines = []
    for name, st, limit in series[:2]:
        if st:
            lines.append(f"{name} averaged {st['avg']:.1f}% and peaked at {st['max']:.1f}% "
                         f"on {st['max_at']:%d/%m at %H:%M} (alert limit {limit}%).")
    d = series[2][1]
    if d:
        change = d["last"] - d["first"]
        lines.append(f"Disk is {d['last']:.1f}% full, {change:+.2f} points over the period.")
    lines.append(f"The AI found {len(ai)} unusual event(s)." if ai
                 else "The AI found no unusual behaviour.")
    other = len(alert_items) - len(ai)
    lines.append(f"{other} threshold alert(s) were recorded." if other
                 else "No threshold alerts were recorded.")
    if first and (last - first).total_seconds() < hours * 3600 * 0.9:
        covered = (last - first).total_seconds() / 3600
        lines.append(f"Only {covered:.1f} h of data exist for the {hours} h requested.")

    row += 2
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=7)
    ws.cell(row, 1, "Highlights").font = Font(bold=True, size=13, color="FFFFFF")
    _fill(ws.cell(row, 1), "8B78EE")
    for text in lines:
        row += 1
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=7)
        ws.cell(row, 1, "- " + text).alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[row].height = 22

    if last_row >= 2:
        _chart(ws, tr, last_row, [2, 3, 4], ["6A59D5", "E0B1FD", "17A76C"],
               "CPU and RAM usage (%)", f"A{row + 2}")
        _chart(ws, tr, last_row, [5], ["E87A1E"], "Disk usage (%)", f"A{row + 19}")

    # ---- Top processes ----
    pr["A1"] = "Latest process snapshot (top 20 by CPU + RAM)"
    pr["A1"].font = Font(bold=True, size=13, color="4A3CA8")
    _header(pr, 3, ["Process", "PID", "Status", "CPU %", "RAM %"])
    for p in procs:
        pr.append([p["name"], p["pid"], p["status"],
                   round(p["cpu"], 1), round(p["ram"], 1)])
    for col, w in zip("ABCDE", (30, 10, 14, 12, 12)):
        pr.column_dimensions[col].width = w

    # ---- Alerts ----
    _header(al, 1, ["Time", "Type", "Message"])
    for i in alert_items:
        t = _local(datetime.fromisoformat(i["time"]))
        al.append([t, "AI" if i["message"].startswith("AI:") else "Threshold", i["message"]])
    if al.max_row == 1:
        al.append(["", "", "No alerts recorded for this server."])
    for r in al.iter_rows(min_row=2):
        r[0].number_format = TIME_FMT
    al.column_dimensions["A"].width = 18
    al.column_dimensions["B"].width = 12
    al.column_dimensions["C"].width = 70
    al.freeze_panes = "A2"
    return wb


def _excel_bytes(agent_id: str, hours: int):
    """Build the Excel report. Returns (bytes, filename)."""
    hours = max(1, min(int(hours), 168))
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    session = db.sessionlocal()
    try:
        agent = session.query(models.Agent).filter(
            models.Agent.agent_id == agent_id).first()
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")
        info = {"agent_id": agent.agent_id, "hostname": agent.hostname,
                "ip": agent.ip_address, "os": agent.operating_system,
                "online": _is_online(agent)}

        cpu = [(_local(d), float(v)) for d, v in session.query(
            models.CPU.date, models.CPU.percent).filter(
            models.CPU.agent_id == agent_id, models.CPU.date >= since
        ).order_by(models.CPU.date).limit(MAX_ROWS).all() if d and v is not None]
        ram = [(_local(d), u / t * 100) for d, u, t in session.query(
            models.RAM.date, models.RAM.ram_used, models.RAM.ram_total).filter(
            models.RAM.agent_id == agent_id, models.RAM.date >= since
        ).order_by(models.RAM.date).limit(MAX_ROWS).all() if d and t]
        disk = [(_local(d), u / t * 100) for d, u, t in session.query(
            models.Disk.date, models.Disk.disk_used, models.Disk.disk_total).filter(
            models.Disk.agent_id == agent_id, models.Disk.date >= since
        ).order_by(models.Disk.date).limit(MAX_ROWS).all() if d and t]
        procs = [{"name": p.name, "pid": p.pid, "status": p.status,
                  "cpu": p.cpu_percent or 0.0, "ram": p.ram_percent or 0.0}
                 for p in session.query(models.Processes).filter(
                     models.Processes.agent_id == agent_id).order_by(
                     (models.Processes.cpu_percent + models.Processes.ram_percent).desc()
                 ).limit(20).all()]
    finally:
        session.close()

    s = alerts.get_settings()
    limits = {"cpu": s["cpu_percent"], "ram": s["ram_percent"], "disk": s["disk_percent"]}
    items = [i for i in alerts.get_history() if i["agent_id"] == agent_id]

    wb = _build_workbook(info, cpu, ram, disk, procs, items, hours, limits)
    buf = io.BytesIO()
    wb.save(buf)
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", agent_id)
    return buf.getvalue(), f"monitorpro_{safe}_{datetime.now():%Y%m%d_%H%M}.xlsx"


@router.get("/export")
def export_excel(agent_id: str, hours: int = 6):
    data, name = _excel_bytes(agent_id, hours)
    return StreamingResponse(
        io.BytesIO(data), media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{name}"'})
