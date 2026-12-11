"""
MonitorPro - AI anomaly detection (Isolation Forest).

For every agent it learns what "normal" looks like (CPU, RAM, hour of day)
from the stored history, then checks the latest minutes every 60 seconds.
If the server behaves unusually for 3 minutes in a row AND CPU or RAM is
clearly above its normal level, it creates an alert (dashboard + Telegram)
through the existing alerts.py code.

Needs: pip install scikit-learn numpy
"""
import asyncio
import logging
import math
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

import alerts
import database as db
import models

log = logging.getLogger("ai_anomaly")

CHECK_EVERY = 60            # seconds between checks
TRAIN_DAYS = 7              # history used to learn "normal"
MIN_TRAIN_MINUTES = 360      # TEST VALUE. Use 360 (6 hours) for real use
RETRAIN_EVERY = 3600        # retrain each hour
HOLDOUT_MINUTES = 10        # the newest minutes are never used for training
SCORE_MINUTES = 3           # abnormal this many minutes in a row = alert
MIN_Z = 3.0                 # CPU/RAM must be 3 standard deviations above normal
COOLDOWN = 1800             # seconds before the same server can alert again

_models: dict[str, dict] = {}
_last_alert: dict[str, float] = {}


# ---------------- features ----------------

def _buckets(rows):
    out = defaultdict(list)
    for date, value in rows:
        if date is None or value is None:
            continue
        out[int(date.timestamp() // 60)].append(float(value))
    return out


def build_features(cpu_rows, ram_rows):
    """Per-minute features: [cpu_mean, cpu_max, ram_pct, ram_change, hour_sin, hour_cos]."""
    cpu = _buckets(cpu_rows)
    ram = _buckets(ram_rows)
    minutes = sorted(set(cpu) & set(ram))
    out_minutes, out_rows, prev = [], [], None
    for m in minutes:
        cpu_mean = sum(cpu[m]) / len(cpu[m])
        ram_pct = sum(ram[m]) / len(ram[m])
        change = 0.0 if prev is None else ram_pct - prev
        prev = ram_pct
        hour = (m // 60) % 24
        angle = 2 * math.pi * hour / 24
        out_minutes.append(m)
        out_rows.append([cpu_mean, max(cpu[m]), ram_pct, change,
                         math.sin(angle), math.cos(angle)])
    return out_minutes, np.array(out_rows, dtype=float)


# ---------------- database (sync, run in a thread) ----------------

def _load(agent_id: str, since: datetime):
    session = db.sessionlocal()
    try:
        cpu = session.query(models.CPU.date, models.CPU.percent).filter(
            models.CPU.agent_id == agent_id, models.CPU.date >= since).all()
        ram_raw = session.query(
            models.RAM.date, models.RAM.ram_used, models.RAM.ram_total).filter(
            models.RAM.agent_id == agent_id, models.RAM.date >= since).all()
        ram = [(d, used / total * 100) for d, used, total in ram_raw if total]
        return cpu, ram
    finally:
        session.close()


def _agent_ids():
    session = db.sessionlocal()
    try:
        return [a for (a,) in session.query(models.Agent.agent_id).all()]
    finally:
        session.close()


# ---------------- training and scoring ----------------

def _train(agent_id: str, now: float):
    since = datetime.fromtimestamp(now, timezone.utc) - timedelta(days=TRAIN_DAYS)
    cpu, ram = _load(agent_id, since)
    minutes, X = build_features(cpu, ram)
    if len(minutes) == 0:
        return None
    keep = [i for i, m in enumerate(minutes) if m < now // 60 - HOLDOUT_MINUTES]
    if len(keep) < MIN_TRAIN_MINUTES:
        return None
    X = X[keep]
    scaler = StandardScaler().fit(X)
    forest = IsolationForest(n_estimators=100, contamination=0.01, random_state=42)
    forest.fit(scaler.transform(X))
    return {
        "scaler": scaler,
        "forest": forest,
        "trained_at": now,
        "cpu_normal": float(np.median(X[:, 0])),
        "cpu_std": max(float(X[:, 0].std()), 5.0),
        "ram_normal": float(np.median(X[:, 2])),
        "ram_std": max(float(X[:, 2].std()), 3.0),
    }


def _score(agent_id: str, model: dict, now: float):
    """Return a dict describing the anomaly, or None if everything is normal."""
    since = datetime.fromtimestamp(now, timezone.utc) - timedelta(minutes=15)
    cpu, ram = _load(agent_id, since)
    minutes, X = build_features(cpu, ram)
    # ignore the current, still incomplete minute
    idx = [i for i, m in enumerate(minutes) if m < now // 60]
    if len(idx) < SCORE_MINUTES:
        return None
    last = X[idx[-SCORE_MINUTES:]]
    flags = model["forest"].predict(model["scaler"].transform(last))
    if not (flags == -1).all():
        return None

    cpu_now, ram_now = float(last[:, 0].mean()), float(last[:, 2].mean())
    z_cpu = (cpu_now - model["cpu_normal"]) / model["cpu_std"]
    z_ram = (ram_now - model["ram_normal"]) / model["ram_std"]
    if cpu_now - model["cpu_normal"] < 15 and ram_now - model["ram_normal"] < 10:
        return None                      # too small a change to matter
    if max(z_cpu, z_ram) < MIN_Z:        # unusual, but not higher than normal
        return None
    if z_cpu >= z_ram:
        return {"resource": "CPU", "now": cpu_now, "normal": model["cpu_normal"]}
    return {"resource": "Memory", "now": ram_now, "normal": model["ram_normal"]}


# ---------------- main loop ----------------

async def _check_agent(agent_id: str):
    now = time.time()
    if alerts._state.get(agent_id, {}).get("offline"):
        return

    model = _models.get(agent_id)
    if model is None or now - model["trained_at"] > RETRAIN_EVERY:
        trained = await asyncio.to_thread(_train, agent_id, now)
        if trained is None and model is None:
            return                      # not enough history yet
        if trained is not None:
            _models[agent_id] = model = trained
            log.warning("AI model trained for %s", agent_id)

    result = await asyncio.to_thread(_score, agent_id, model, now)
    if not result:
        return
    if now - _last_alert.get(agent_id, 0) < COOLDOWN:
        return
    _last_alert[agent_id] = now

    r = result
    short = (f"AI: unusual {r['resource']} behaviour, "
             f"{r['now']:.0f}% (usually about {r['normal']:.0f}%)")
    report = alerts._report(
        "AI ANOMALY", "Unusual Resource Behaviour", agent_id,
        "ANALYSIS (Isolation Forest)",
        [("Resource", r["resource"]),
         ("Current usage", f"{r['now']:.1f}%"),
         ("Normal level", f"{r['normal']:.1f}%"),
         ("Duration", f"{SCORE_MINUTES}+ minutes")],
        "REVIEW RECOMMENDED")
    await alerts._notify(agent_id, short, report)


async def ai_loop():
    await asyncio.sleep(30)             # let the server finish starting
    while True:
        try:
            if alerts.get_settings()["enabled"]:
                for agent_id in await asyncio.to_thread(_agent_ids):
                    try:
                        await _check_agent(agent_id)
                    except Exception:
                        log.exception("AI check failed for %s", agent_id)
        except Exception:
            log.exception("AI loop failed")
        await asyncio.sleep(CHECK_EVERY)
