
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, HTTPException
from datetime import datetime, timezone
import time
from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import auth
import database as db
import models
import schemas
import asyncio
from typing import Optional
import alerts
from alerts import alert_loop, on_heartbeat 
import ai_anomaly



app = FastAPI(title="Central Monitoring API")


@app.on_event("startup")
async def start_alerts():
    session = db.sessionlocal()
    try:
        rows = [(a.agent_id, a.last_seen) for a in session.query(models.Agent).all()]
    finally:
        session.close()
    alerts.seed(rows)
    app.state.alert_task = asyncio.create_task(alert_loop())
    app.state.ai_task = asyncio.create_task(ai_anomaly.ai_loop())


# =====================================
# CORS CONFIGURATION
# =====================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://192.168.40.136:5500",
        "http://localhost:5500",
        "http://127.0.0.1:5500"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =====================================
# AUTHENTICATION CONFIGURATION
# =====================================

PUBLIC_PATHS = {
    "/",
    "/auth/login",
    "/docs",
    "/openapi.json",
    "/redoc"
}


def is_agent_route(method, path):
    if method == "POST" and (
        path == "/agents/register"
        or path.startswith("/metrics/")
    ):
        return True

    if method == "POST" and (
        path.startswith("/network/checks/")
        and path.endswith("/result")
    ):
        return True

    if method == "GET" and (
        path.startswith("/network/checks/pending/")
        or path.startswith("/network/config/")
    ):
        return True

    return False


@app.middleware("http")
async def require_auth(request: Request, call_next):
    path = request.url.path

    if (
        request.method == "OPTIONS"
        or path in PUBLIC_PATHS
        or path.startswith("/dashboard")
    ):
        return await call_next(request)

    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else ""

    if token and auth.verify_token(token):
        return await call_next(request)

    if is_agent_route(request.method, path) and auth.agent_key_ok(
        request.headers.get("x-agent-key", "")
    ):
        return await call_next(request)

    return JSONResponse(
        {"detail": "Not authenticated"},
        status_code=401
    )


# =====================================
# LOGIN
# =====================================

class LoginRequest(BaseModel):
    username: str
    password: str


@app.post("/auth/login")
def login(data: LoginRequest, request: Request):
    if not auth.credentials_configured():
        raise HTTPException(
            status_code=503,
            detail="Set ADMIN_USERNAME and ADMIN_PASSWORD in the Central API .env file"
        )

    ip = request.client.host if request.client else "unknown"

    if auth.is_locked(ip):
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Try again in a minute."
        )

    if not auth.check_credentials(data.username, data.password):
        auth.register_failure(ip)
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password"
        )

    auth.clear_failures(ip)

    return {
        "token": auth.create_token(data.username),
        "username": data.username,
        "expires_in": auth.TOKEN_TTL
    }



# =====================================
# ALERT SETTINGS (Telegram)
# =====================================

class AlertSettingsUpdate(BaseModel):
    enabled: Optional[bool] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    offline_after: Optional[int] = None
    cpu_percent: Optional[int] = None
    ram_percent: Optional[int] = None
    disk_percent: Optional[int] = None
    cooldown: Optional[int] = None


@app.get("/alerts/settings")
def get_alert_settings():
    return alerts.public_settings()


@app.put("/alerts/settings")
def update_alert_settings(data: AlertSettingsUpdate):
    try:
        return alerts.save_settings(data.dict(exclude_none=True))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/alerts/test")
async def send_test_alert():
    ok = await alerts.send_telegram("✅ MonitorPro test message")
    if not ok:
        raise HTTPException(
            status_code=502,
            detail="Telegram did not accept the message. Check the token and chat ID."
        )
    return {"status": "success"}


@app.get("/alerts/history")
def get_alert_history():
    return alerts.get_history()

# Create database tables
db.Base.metadata.create_all(bind=db.engine)


@app.get("/")
def home():
    return {
        "message": "Central Monitoring API is running"
    }


# Register Agent
@app.post("/agents/register")
def register_agent(agent_info: schemas.AgentRegistration):

    session = db.sessionlocal()

    try:
        existing = session.query(models.Agent).filter(
            models.Agent.agent_id == agent_info.agent_id
        ).first()

        if existing:
            existing.hostname = agent_info.hostname
            existing.ip_address = agent_info.ip_address
            existing.operating_system = agent_info.operating_system
            existing.last_seen = datetime.now(timezone.utc)
            existing.uptime_seconds = agent_info.uptime_seconds

            session.commit()

            return {
                "status": "success",
                "message": "Agent already registered. Information updated.",
                "agent_id": existing.agent_id,
                "hostname": existing.hostname,
                "ip_address": existing.ip_address
            }

        agent = models.Agent(
            agent_id=agent_info.agent_id,
            hostname=agent_info.hostname,
            ip_address=agent_info.ip_address,
            operating_system=agent_info.operating_system,
            uptime_seconds=agent_info.uptime_seconds
        )

        session.add(agent)
        session.commit()
        session.refresh(agent)

        return {
            "status": "success",
            "message": "Agent registered successfully",
            "agent_id": agent.agent_id,
            "hostname": agent.hostname,
            "ip_address": agent.ip_address
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


# Get all Agents
@app.get("/agents")
def get_agents():

    session = db.sessionlocal()

    try:
        agents = session.query(models.Agent).all()

        return [
            {
                "agent_id": agent.agent_id,
                "hostname": agent.hostname,
                "ip_address": agent.ip_address,
                "operating_system": agent.operating_system,
                "registered_at": agent.registered_at,
                "last_seen": agent.last_seen,
                "uptime_seconds": agent.uptime_seconds,
            }
            for agent in agents
        ]

    finally:
        session.close()




# ==========================================
#       METRIC RECEIVING ENDPOINTS
# ==========================================

def pct(used, total):
    return (used / total * 100) if total else None

def check_agent(session, agent_id):

    agent = session.query(models.Agent).filter(
        models.Agent.agent_id == agent_id
    ).first()

    if not agent:
        raise HTTPException(
            status_code=404,
            detail=f"Agent {agent_id} is not registered"
        )

    agent.last_seen = datetime.now(timezone.utc)
    on_heartbeat(agent_id)


# ------------------------------------------
# RAM
# ------------------------------------------

@app.post("/metrics/ram")
def receive_ram(data: schemas.RAMMetric):

    session = db.sessionlocal()

    try:
        check_agent(session, data.agent_id)

        metric = models.RAM(
            agent_id=data.agent_id,
            ram_used=data.ram_used,
            ram_total=data.ram_total,
            date=data.date
        )

        session.add(metric)
        session.commit()
        on_heartbeat(data.agent_id, ram=pct(data.ram_used, data.ram_total))
        return {
            "status": "success",
            "message": "RAM metric saved",
            "agent_id": data.agent_id
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()



# ------------------------------------------
# RAM - Get historical metrics
# ------------------------------------------

@app.get("/metrics/ram/history")
def get_ram_history(agent_id: str, limit: int = 60):

    session = db.sessionlocal()
    

    try:
        metrics = session.query(models.RAM).filter(
            models.RAM.agent_id == agent_id
        ).order_by(
            models.RAM.date.desc(),
            models.RAM.id.desc()
        ).limit(limit).all()

        return [
            {
                "agent_id": metric.agent_id,
                "ram_used": metric.ram_used,
                "ram_total": metric.ram_total,
                "date": metric.date
            }
            for metric in reversed(metrics)
        ]

    finally:
        session.close()




# ------------------------------------------
# CPU
# ------------------------------------------

@app.post("/metrics/cpu")
def receive_cpu(data: schemas.CPUMetric):

    session = db.sessionlocal()

    try:
        check_agent(session, data.agent_id)

        metric = models.CPU(
            agent_id=data.agent_id,
            percent=data.percent,
            coures_logical=data.coures_logical,
            coures_pysical=data.coures_pysical,
            date=data.date
        )

        session.add(metric)
        session.commit()
        on_heartbeat(data.agent_id, cpu=data.percent)

        return {
            "status": "success",
            "message": "CPU metric saved",
            "agent_id": data.agent_id
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()



# ------------------------------------------
# DISK
# ------------------------------------------

@app.post("/metrics/disk")
def receive_disk(data: schemas.DiskMetric):

    session = db.sessionlocal()

    try:
        check_agent(session, data.agent_id)

        metric = models.Disk(
            agent_id=data.agent_id,
            disk_total=data.disk_total,
            disk_used=data.disk_used,
            disk_free=data.disk_free,
            date=data.date
        )

        session.add(metric)
        session.commit()
        on_heartbeat(data.agent_id, disk=pct(data.disk_used, data.disk_total))

        return {
            "status": "success",
            "message": "Disk metric saved",
            "agent_id": data.agent_id
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()




# ------------------------------------------
# DISK - Get historical metrics
# ------------------------------------------

@app.get("/metrics/disk/history")
def get_disk_history(agent_id: str, limit: int = 60):

    session = db.sessionlocal()

    try:
        metrics = session.query(models.Disk).filter(
            models.Disk.agent_id == agent_id
        ).order_by(
            models.Disk.date.desc(),
            models.Disk.id.desc()
        ).limit(limit).all()

        return [
            {
                "agent_id": metric.agent_id,
                "disk_total": metric.disk_total,
                "disk_used": metric.disk_used,
                "disk_free": metric.disk_free,
                "date": metric.date
            }
            for metric in reversed(metrics)
        ]

    finally:
        session.close()



# ------------------------------------------
# PROCESSES
# ------------------------------------------

@app.post("/metrics/processes")
def receive_processes(data: schemas.ProcessesMetric):

    session = db.sessionlocal()

    try:
        check_agent(session, data.agent_id)

        metrics = [
            models.Processes(
                agent_id=data.agent_id,
                pid=process.pid,
                name=process.name,
                cpu_percent=process.cpu_percent,
                ram_percent=process.ram_percent,
                status=process.status,
                date=data.date
            )
            for process in data.processes
        ]


        session.query(models.Processes).filter(
            models.Processes.agent_id == data.agent_id
        ).delete(synchronize_session=False)


        session.add_all(metrics)
        session.commit()
        

        return {
            "status": "success",
            "message": "Process metrics saved",
            "agent_id": data.agent_id,
            "process_count": len(metrics)
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


# ==========================================
#       METRIC READING ENDPOINTS
# ==========================================



# ------------------------------------------
# PING
# ------------------------------------------

@app.post("/metrics/ping")
def receive_ping(data: schemas.PingMetric):

    session = db.sessionlocal()

    try:
        check_agent(session, data.agent_id)

        metric = models.Ping(
            agent_id=data.agent_id,
            host=data.host,
            connected=data.connected,
            latency=data.latency,
            date=data.date
        )

        session.add(metric)
        session.commit()
        

        return {
            "status": "success",
            "message": "Ping metric saved",
            "agent_id": data.agent_id
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


# ------------------------------------------
# DNS
# ------------------------------------------

@app.post("/metrics/dns")
def receive_dns(data: schemas.DNSMetric):

    session = db.sessionlocal()

    try:
        check_agent(session, data.agent_id)

        metric = models.DNS(
            agent_id=data.agent_id,
            hostname=data.hostname,
            ip_address=data.ip_address,
            resolved=data.resolved,
            date=data.date
        )

        session.add(metric)
        session.commit()
        

        return {
            "status": "success",
            "message": "DNS metric saved",
            "agent_id": data.agent_id
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


# ------------------------------------------
# TCP PING
# ------------------------------------------

@app.post("/metrics/tcp_ping")
def receive_tcp_ping(data: schemas.TcpPingMetric):

    session = db.sessionlocal()

    try:
        check_agent(session, data.agent_id)

        metric = models.TcpPing(
            agent_id=data.agent_id,
            host=data.host,
            port=data.port,
            connected=data.connected,
            date=data.date
        )

        session.add(metric)
        session.commit()
        

        return {
            "status": "success",
            "message": "TCP Ping metric saved",
            "agent_id": data.agent_id
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()




# ------------------------------------------
# CPU - Get historical metrics
# ------------------------------------------

@app.get("/metrics/cpu/history")
def get_cpu_history(agent_id: str, limit: int = 60):

    session = db.sessionlocal()

    try:
        metrics = session.query(models.CPU).filter(
            models.CPU.agent_id == agent_id
        ).order_by(
            models.CPU.date.desc(),
            models.CPU.id.desc(),
        ).limit(limit).all()

        return [
            {
                "agent_id": metric.agent_id,
                "cpu_percent": metric.percent,
                "logical_cores": metric.coures_logical,
                "physical_cores": metric.coures_pysical,
                "date": metric.date
            }
            for metric in reversed(metrics)
        ]

    finally:
        session.close()



# ------------------------------------------
# CPU - Get latest metric
# ------------------------------------------

@app.get("/metrics/cpu/latest")
def get_latest_cpu(agent_id: str):

    session = db.sessionlocal()

    try:
        metric = session.query(models.CPU).filter(
            models.CPU.agent_id == agent_id
        ).order_by(
            models.CPU.date.desc(),
            models.CPU.id.desc()
        ).first()

        if not metric:
            raise HTTPException(
                status_code=404,
                detail=f"No CPU metrics found for Agent {agent_id}"
            )

        return {
            "agent_id": metric.agent_id,
            "cpu_percent": metric.percent,
            "logical_cores": metric.coures_logical,
            "physical_cores": metric.coures_pysical,
            "date": metric.date
        }

    finally:
        session.close()
          
        
        
        

# ------------------------------------------
# RAM - Get latest metric
# ------------------------------------------

@app.get("/metrics/ram/latest")
def get_latest_ram(agent_id: str):

    session = db.sessionlocal()

    try:
        metric = session.query(models.RAM).filter(
            models.RAM.agent_id == agent_id
        ).order_by(
            models.RAM.date.desc(),
            models.RAM.id.desc()
        ).first()

        if not metric:
            raise HTTPException(
                status_code=404,
                detail=f"No RAM metrics found for Agent {agent_id}"
            )

        return {
            "agent_id": metric.agent_id,
            "ram_used": metric.ram_used,
            "ram_total": metric.ram_total,
            "date": metric.date
        }

    finally:
        session.close()
        
        
        
# ------------------------------------------
# DISK - Get latest metric
# ------------------------------------------

@app.get("/metrics/disk/latest")
def get_latest_disk(agent_id: str):

    session = db.sessionlocal()

    try:
        metric = session.query(models.Disk).filter(
            models.Disk.agent_id == agent_id
        ).order_by(
            models.Disk.date.desc(),
            models.Disk.id.desc()
        ).first()

        if not metric:
            raise HTTPException(
                status_code=404,
                detail=f"No Disk metrics found for Agent {agent_id}"
            )

        return {
            "agent_id": metric.agent_id,
            "disk_total": metric.disk_total,
            "disk_used": metric.disk_used,
            "disk_free": metric.disk_free,
            "date": metric.date
        }

    finally:
        session.close()
        

# ==========================================
#       NETWORK & PROCESS READING ENDPOINTS
# ==========================================


# ------------------------------------------
# PROCESSES - Get latest metrics
# ------------------------------------------

@app.get("/metrics/processes/latest")
def get_latest_processes(agent_id: str, limit: int = 50):

    session = db.sessionlocal()

    try:
        metrics = session.query(models.Processes).filter(
            models.Processes.agent_id == agent_id
        ).order_by(
            models.Processes.date.desc(),
            models.Processes.id.desc()
        ).limit(limit).all()

        return [
            {
                "agent_id": m.agent_id,
                "pid": m.pid,
                "name": m.name,
                "cpu_percent": m.cpu_percent,
                "ram_percent": m.ram_percent,
                "status": m.status,
                "date": m.date
            }
            for m in metrics
        ]

    finally:
        session.close()


# ------------------------------------------
# PING - Get latest result per host
# ------------------------------------------

@app.get("/metrics/ping/latest")
def get_latest_ping(agent_id: str):

    session = db.sessionlocal()

    try:
        metrics = session.query(models.Ping).filter(
            models.Ping.agent_id == agent_id
        ).order_by(
            models.Ping.date.desc(),
            models.Ping.id.desc()
        ).all()

        latest = {}

        for m in metrics:
            if m.host not in latest:
                latest[m.host] = {
                    "agent_id": m.agent_id,
                    "host": m.host,
                    "connected": m.connected,
                    "latency": m.latency,
                    "date": m.date
                }

        return list(latest.values())

    finally:
        session.close()


# ------------------------------------------
# TCP PING - Get latest result per host/port
# ------------------------------------------

@app.get("/metrics/tcp_ping/latest")
def get_latest_tcp_ping(agent_id: str):

    session = db.sessionlocal()

    try:
        metrics = session.query(models.TcpPing).filter(
            models.TcpPing.agent_id == agent_id
        ).order_by(
            models.TcpPing.date.desc(),
            models.TcpPing.id.desc()
        ).all()

        latest = {}

        for m in metrics:
            key = (m.host, m.port)

            if key not in latest:
                latest[key] = {
                    "agent_id": m.agent_id,
                    "host": m.host,
                    "port": m.port,
                    "connected": m.connected,
                    "date": m.date
                }

        return list(latest.values())

    finally:
        session.close()


# ------------------------------------------
# DNS - Get latest result per hostname
# ------------------------------------------

@app.get("/metrics/dns/latest")
def get_latest_dns(agent_id: str):

    session = db.sessionlocal()

    try:
        metrics = session.query(models.DNS).filter(
            models.DNS.agent_id == agent_id
        ).order_by(
            models.DNS.date.desc(),
            models.DNS.id.desc()
        ).all()

        latest = {}

        for m in metrics:
            if m.hostname not in latest:
                latest[m.hostname] = {
                    "agent_id": m.agent_id,
                    "hostname": m.hostname,
                    "ip_address": m.ip_address,
                    "resolved": m.resolved,
                    "date": m.date
                }

        return list(latest.values())

    finally:
        session.close()




# ------------------------------------------
# NETWORK CONFIGURATION
# ------------------------------------------

@app.post("/network/config")
def save_network_config(data: schemas.NetworkConfigCreate):

    session = db.sessionlocal()

    try:
        # Check if Agent exists
        agent = session.query(models.Agent).filter(
            models.Agent.agent_id == data.agent_id
        ).first()

        if not agent:
            raise HTTPException(
                status_code=404,
                detail="Agent not found"
            )

        # Find existing configuration
        config = session.query(models.NetworkConfig).filter(
            models.NetworkConfig.agent_id == data.agent_id
        ).first()

        if config:
            # Update existing configuration
            config.ping_host = data.ping_host
            config.dns_hostname = data.dns_hostname
            config.tcp_host = data.tcp_host
            config.tcp_port = data.tcp_port
            config.enabled = data.enabled

            message = "Network configuration updated"

        else:
            # Create new configuration
            config = models.NetworkConfig(
                agent_id=data.agent_id,
                ping_host=data.ping_host,
                dns_hostname=data.dns_hostname,
                tcp_host=data.tcp_host,
                tcp_port=data.tcp_port,
                enabled=data.enabled
            )

            session.add(config)
            message = "Network configuration created"

        session.commit()
        session.refresh(config)

        return {
            "status": "success",
            "message": message,
            "agent_id": config.agent_id,
            "ping_host": config.ping_host,
            "dns_hostname": config.dns_hostname,
            "tcp_host": config.tcp_host,
            "tcp_port": config.tcp_port,
            "enabled": config.enabled
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


@app.get("/network/config/{agent_id}")
def get_network_config(agent_id: str):

    session = db.sessionlocal()

    try:
        config = session.query(models.NetworkConfig).filter(
            models.NetworkConfig.agent_id == agent_id
        ).first()

        if not config:
            raise HTTPException(
                status_code=404,
                detail="Network configuration not found"
            )

        return {
            "agent_id": config.agent_id,
            "ping_host": config.ping_host,
            "dns_hostname": config.dns_hostname,
            "tcp_host": config.tcp_host,
            "tcp_port": config.tcp_port,
            "enabled": config.enabled,
            "created_at": config.created_at
        }

    finally:
        session.close()



# ------------------------------------------
# IMMEDIATE NETWORK CHECKS
# ------------------------------------------

@app.post("/network/checks")
def create_network_check(data: schemas.NetworkCheckCreate):

    session = db.sessionlocal()

    try:
        agent = session.query(models.Agent).filter(
            models.Agent.agent_id == data.agent_id
        ).first()

        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")

        if data.check_type not in ["ping", "dns", "tcp_ping"]:
            raise HTTPException(status_code=400, detail="Invalid check type")

        if not data.target.strip():
            raise HTTPException(status_code=400, detail="Target is required")

        if data.check_type == "tcp_ping":
            if data.port is None or not 1 <= data.port <= 65535:
                raise HTTPException(status_code=400, detail="Invalid TCP port")

        request = models.NetworkCheckRequest(
            agent_id=data.agent_id,
            check_type=data.check_type,
            target=data.target.strip(),
            port=data.port,
            status="pending"
        )

        session.add(request)
        session.commit()
        session.refresh(request)

        return {
            "id": request.id,
            "status": request.status,
            "message": "Network check requested"
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


@app.get("/network/checks/pending/{agent_id}")
def get_pending_network_checks(agent_id: str):

    session = db.sessionlocal()

    try:
        requests = session.query(
            models.NetworkCheckRequest
        ).filter(
            models.NetworkCheckRequest.agent_id == agent_id,
            models.NetworkCheckRequest.status == "pending"
        ).order_by(
            models.NetworkCheckRequest.created_at
        ).limit(10).with_for_update(skip_locked=True).all()

        results = []

        for request in requests:
            request.status = "running"

            results.append({
                "id": request.id,
                "check_type": request.check_type,
                "target": request.target,
                "port": request.port
            })

        session.commit()
        return results

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


@app.post("/network/checks/{request_id}/result")
def receive_network_check_result(
    request_id: int,
    data: schemas.NetworkCheckResult
):

    session = db.sessionlocal()

    try:
        request = session.query(
            models.NetworkCheckRequest
        ).filter(
            models.NetworkCheckRequest.id == request_id
        ).first()

        if not request:
            raise HTTPException(status_code=404, detail="Request not found")

        if request.status != "running":
            raise HTTPException(status_code=409, detail="Request is not running")

        if data.status not in ["completed", "failed"]:
            raise HTTPException(status_code=400, detail="Invalid status")

        request.status = data.status
        request.result = data.result
        request.completed_at = datetime.now(timezone.utc)

        session.commit()

        return {
            "id": request.id,
            "status": request.status,
            "message": "Result received"
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


@app.get("/network/checks/{request_id}")
def get_network_check_result(request_id: int):

    session = db.sessionlocal()

    try:
        request = session.query(
            models.NetworkCheckRequest
        ).filter(
            models.NetworkCheckRequest.id == request_id
        ).first()

        if not request:
            raise HTTPException(status_code=404, detail="Request not found")

        return {
            "id": request.id,
            "agent_id": request.agent_id,
            "check_type": request.check_type,
            "target": request.target,
            "port": request.port,
            "status": request.status,
            "result": request.result,
            "created_at": request.created_at,
            "completed_at": request.completed_at
        }

    finally:
        session.close()

