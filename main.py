from urllib.parse import urlsplit
import time

import os
from pathlib import Path
from fastapi.staticfiles import StaticFiles


from fastapi import FastAPI
import psutil
from ram import get_ram_total , get_ram_used
from cpu import get_cpu_percent , get_cpu_count
from disk import get_disk_total , get_disk_usage , get_disk_free
from network import ping, dns_lookup, tcp_ping
from processes import  head , get_process 
import database as db
import models 
from service import create_tables
import socket
from config_logges import logg 
import asyncio
import platform
import httpx
import requests

from datetime import datetime, timezone
from config import AGENT_ID, CENTRAL_API_URL, AGENT_HEADERS

HEARTBEAT_INTERVAL = 10

# Crée les tables PostgreSQL
create_tables()


app = FastAPI()



# -------------------------
# Local IP address
# -------------------------

def get_agent_ip():

    central = urlsplit(CENTRAL_API_URL)

    if not central.hostname:
        raise ValueError("Invalid CENTRAL_API_URL")

    port = central.port or (
        443 if central.scheme == "https" else 80
    )

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((central.hostname, port))
            return sock.getsockname()[0]

    except OSError as error:
        logg.error(f"Could not detect agent network IP: {error}")
        raise





# Register Agent on Central Server


async def register_with_central(client):

    agent_info = {
        "agent_id": AGENT_ID,
        "hostname": socket.gethostname(),
        "ip_address": get_agent_ip(),
        "operating_system": platform.system(),
        "uptime_seconds": time.time() - psutil.boot_time()
    }

    response = await client.post(
        f"{CENTRAL_API_URL}/agents/register",
        json=agent_info
    )

    response.raise_for_status()
    print("CENTRAL REGISTRATION:", response.json())


# -------------------------
# HEARTBEAT LOOP
# -------------------------

async def heartbeat_loop():
    async with httpx.AsyncClient(timeout=5.0, headers=AGENT_HEADERS) as client:
        while True:
            try:
                await register_with_central(client)

            except asyncio.CancelledError:
                raise

            except Exception as error:
                logg.error(f"Heartbeat failed: {error}")

            await asyncio.sleep(HEARTBEAT_INTERVAL)



# Collect metrics, save locally, and push to Central
async def collect_and_push():

    session = db.sessionlocal()

    try:
        timestamp = datetime.now(timezone.utc)

        # -------------------------
        # 1. Collect RAM
        # -------------------------
        ram_used = get_ram_used()
        ram_total = get_ram_total()

        ram_data = models.RAM(
            agent_id=AGENT_ID,
            ram_used=ram_used,
            ram_total=ram_total,
            date=timestamp
        )

        session.add(ram_data)

        # -------------------------
        # 2. Collect CPU
        # -------------------------
        cpu_percent = get_cpu_percent()

        cpu_logical = get_cpu_count(logical=True)
        cpu_physical = get_cpu_count(logical=False)

        cpu_data = models.CPU(
            agent_id=AGENT_ID,
            percent=cpu_percent,
            coures_logical=cpu_logical,
            coures_pysical=cpu_physical,
            date=timestamp
        )

        session.add(cpu_data)

        # -------------------------
        # 3. Collect Disk
        # -------------------------
        disk_total = get_disk_total()
        disk_used = get_disk_usage()
        disk_free = get_disk_free()

        disk_data = models.Disk(
            agent_id=AGENT_ID,
            disk_total=disk_total,
            disk_used=disk_used,
            disk_free=disk_free,
            date=timestamp
        )

        session.add(disk_data)

        # -------------------------
        # 4. Collect Processes
        # -------------------------
        process_list = []

        for process in psutil.process_iter(
            ["pid", "name", "cpu_percent", "memory_percent", "status"]
        ):
            try:
                info = process.info

                process_list.append({
                    "pid": info["pid"],
                    "name": info["name"],
                    "cpu_percent": info["cpu_percent"] or 0.0,
                    "ram_percent": info["memory_percent"] or 0.0,
                    "status": info["status"]
                })

            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        process_list.sort(
            key=lambda p: p["cpu_percent"] + p["ram_percent"],
            reverse=True
        )

        process_list = process_list[:100]

        # Delete previous process snapshots for this Agent
        session.query(models.Processes).filter(
            models.Processes.agent_id == AGENT_ID
        ).delete(synchronize_session=False)

        for process in process_list:
            session.add(
                models.Processes(
                    agent_id=AGENT_ID,
                    pid=process["pid"],
                    name=process["name"],
                    cpu_percent=process["cpu_percent"],
                    ram_percent=process["ram_percent"],
                    status=process["status"],
                    date=timestamp
                )
            )

        # Save all collected metrics locally
        session.commit()


        # -------------------------
        # 5. Push to Central API
        # -------------------------
        async with httpx.AsyncClient(timeout=5.0, headers=AGENT_HEADERS) as client:

            response = await client.post(
                f"{CENTRAL_API_URL}/metrics/ram",
                json={
                    "agent_id": AGENT_ID,
                    "ram_used": ram_used,
                    "ram_total": ram_total,
                    "date": timestamp.isoformat()
                }
            )
            response.raise_for_status()

            response = await client.post(
                f"{CENTRAL_API_URL}/metrics/cpu",
                json={
                    "agent_id": AGENT_ID,
                    "percent": cpu_percent,
                    "coures_logical": cpu_logical,
                    "coures_pysical": cpu_physical,
                    "date": timestamp.isoformat()
                }
            )
            response.raise_for_status()

            response = await client.post(
                f"{CENTRAL_API_URL}/metrics/disk",
                json={
                    "agent_id": AGENT_ID,
                    "disk_total": disk_total,
                    "disk_used": disk_used,
                    "disk_free": disk_free,
                    "date": timestamp.isoformat()
                }
            )
            response.raise_for_status()

            response = await client.post(
                f"{CENTRAL_API_URL}/metrics/processes",
                json={
                    "agent_id": AGENT_ID,
                    "processes": process_list,
                    "date": timestamp.isoformat()
                }
            )
            response.raise_for_status()

        logg.info("Metrics successfully pushed to Central Server")

    except Exception as error:
        session.rollback()
        logg.error(f"Monitoring push failed: {error}")

    finally:
        session.close()        


# ------------------------------------------
# NETWORK MONITORING - SEPARATE COLLECTION
# ------------------------------------------

async def collect_network_metrics():

    session = db.sessionlocal()
    timestamp = datetime.now(timezone.utc)

    try:
        async with httpx.AsyncClient(timeout=10.0, headers=AGENT_HEADERS) as client:

            # Get network configuration from Central API
            response = await client.get(
                f"{CENTRAL_API_URL}/network/config/{AGENT_ID}"
            )

            if response.status_code == 404:
                logg.info("No network configuration found")
                return

            response.raise_for_status()
            config = response.json()

            if not config.get("enabled", False):
                logg.info("Network monitoring is disabled")
                return

            results = []

            # PING
            ping_host = config.get("ping_host")

            if ping_host:
                result = await asyncio.to_thread(ping, ping_host)

                session.add(models.Ping(
                    agent_id=AGENT_ID,
                    host=result["host"],
                    connected=result["connected"],
                    latency=result["latency"],
                    date=timestamp
                ))

                results.append((
                    "/metrics/ping",
                    {
                        "agent_id": AGENT_ID,
                        **result,
                        "date": timestamp.isoformat()
                    }
                ))

            # DNS - executed every 5 minutes
            # The scheduler controls this separately below.

            # TCP PING
            tcp_host = config.get("tcp_host")
            tcp_port = config.get("tcp_port")

            if tcp_host and tcp_port:
                result = await asyncio.to_thread(
                    tcp_ping, tcp_host, int(tcp_port)
                )

                session.add(models.TcpPing(
                    agent_id=AGENT_ID,
                    host=result["host"],
                    port=result["port"],
                    connected=result["connected"],
                    date=timestamp
                ))

                results.append((
                    "/metrics/tcp_ping",
                    {
                        "agent_id": AGENT_ID,
                        "host": result["host"],
                        "port": result["port"],
                        "connected": result["connected"],
                        "date": timestamp.isoformat()
                    }
                ))

            # Save locally first
            session.commit()

            # Push results to Central API
            for endpoint, data in results:
                push_response = await client.post(
                    f"{CENTRAL_API_URL}{endpoint}",
                    json=data
                )
                push_response.raise_for_status()

            logg.info("Ping and TCP monitoring completed")

    except Exception as error:
        session.rollback()
        logg.error(f"Network monitoring failed: {error}")

    finally:
        session.close()






# ------------------------------------------
# MANUAL NETWORK CHECK REQUESTS
# ------------------------------------------

async def process_pending_network_checks():

    async with httpx.AsyncClient(timeout=15.0, headers=AGENT_HEADERS) as client:

        while True:

            try:
                # Ask Central API for pending requests
                response = await client.get(
                    f"{CENTRAL_API_URL}/network/checks/pending/{AGENT_ID}"
                )

                response.raise_for_status()

                requests_list = response.json()


                logg.info(
                    f"Received {len(requests_list)} pending network checks"
                )

                for request in requests_list:

                    request_id = request["id"]
                    check_type = request["check_type"]
                    target = request["target"]

                    try:
                        # Execute PING
                        if check_type == "ping":
                            result = await asyncio.to_thread(
                                ping, target
                            )

                        # Execute DNS
                        elif check_type == "dns":
                            result = await asyncio.to_thread(
                                dns_lookup, target
                            )

                        # Execute TCP PING
                        elif check_type == "tcp_ping":
                            port = int(request["port"])

                            result = await asyncio.to_thread(
                                tcp_ping, target, port
                            )

                        else:
                            raise ValueError(
                                f"Unknown check type: {check_type}"
                            )

                        result_status = "completed"

                    except Exception as check_error:

                        result = {
                            "error": str(check_error)
                        }

                        result_status = "failed"

                    # Send result back to Central API
                    result_response = await client.post(
                        f"{CENTRAL_API_URL}/network/checks/{request_id}/result",
                        json={
                            "status": result_status,
                            "result": result
                        }
                    )

                    result_response.raise_for_status()

                    logg.info(
                        f"Manual {check_type} check #{request_id}: "
                        f"{result_status}"
                    )

            except asyncio.CancelledError:
                raise

            except Exception as error:
                logg.error(
                    f"Manual network check listener failed: {error}"
                )

            await asyncio.sleep(2)





# ------------------------------------------
# NETWORK BACKGROUND LOOP
# ------------------------------------------

# Background task: repeat every 10 seconds
async def monitoring_loop():

    while True:
        await collect_and_push()
        await asyncio.sleep(10)



    
# Start and stop background task

@app.on_event("startup")
async def start_monitoring():

    app.state.monitoring_task = asyncio.create_task(monitoring_loop())

    app.state.manual_network_task = asyncio.create_task(
        process_pending_network_checks()
    )

    app.state.heartbeat_task = asyncio.create_task(heartbeat_loop())

    logg.info("Monitoring, heartbeat and network workers started")


@app.on_event("shutdown")
async def stop_monitoring():

    tasks = [
    app.state.monitoring_task,
    app.state.manual_network_task,
    app.state.heartbeat_task,
]

    for task in tasks:
        task.cancel()

    for task in tasks:
        try:
            await task
        except asyncio.CancelledError:
            pass


@app.get("/Home")
def Welcom():
    return {"Welcome to Process Monitor! "
            "Monitor your system processes in real time, check CPU and RAM usage, and easily identify which processes are consuming the most resources."}

@app.get("/Ram_Monitoring")
def ram():
    session = db.sessionlocal()

    try:#database= postgres
        agent_id= AGENT_ID
        used = get_ram_used()
        total = get_ram_total()

        data = models.RAM(
            agent_id=agent_id,
            ram_used=used,
            ram_total=total
        )

        session.add(data)
        session.commit()
        session.refresh(data)

        #aficher sur fatapi ui
        return {
            "The ID": data.id ,
            "The Agent ID":data.agent_id,
            "The Ram in Used": f" {data.ram_used} GB",
            "The Ram Total": f"{data.ram_total} GB"
        } 

    except Exception: #Une erreur est arrivée → annule la transaction → puis montre-moi l'erreur
        session.rollback()
        raise

        # exécuté dans tous les cas.
    finally:
        session.close()



@app.get("/Cpu_Monitoring")
def cpu():

    session= db.sessionlocal()

    try: #pour postgres table
        agent_id=AGENT_ID
        percent= get_cpu_percent() 
        count_logical= get_cpu_count(logical=True) 
        count_pysical= get_cpu_count(logical=False) 
        

        data=models.CPU(
            agent_id=AGENT_ID,
            percent= percent ,
            coures_logical= count_logical ,
            coures_pysical= count_pysical
        )

        session.add(data)
        session.commit()
        session.refresh(data)

        #pour fastapi

        return {
            "The ID" :data.id ,
            "The Agent ID": data.agent_id,
            "The CPU Persent ":f"{data.percent} %" , 
            "The coures Logical ":f"{data.coures_logical} coures" ,
            "The Course Pysical ":f"{data.coures_pysical} coures"
        }
    except Exception:
        session.rollback()
        raise
    
        # exécuté dans tous les cas.
    finally:
        session.close()




@app.get('/Disk_Monitoring')
def disk():
    session = db.sessionlocal()

        #postgre table 
    try:
        agent_id=AGENT_ID
        total=get_disk_total()
        used=get_disk_usage()
        free=get_disk_free()

        data=models.Disk(
            agent_id=AGENT_ID,
            disk_total=total,
            disk_used=used,
            disk_free=free )   

        session.add(data)
        session.commit()
        session.refresh(data)

            #fastapi
        return { 
        "The ID " :data.id ,
        "The Agent ID": data.agent_id,
        "The Disk Total ": f"{data.disk_total} GB" ,
        "The Disk Used " : f"{data.disk_used} GB" ,
        "The Disk Free ": f"{data.disk_free} GB"
        }
     
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    


@app.get("/PING/{host}")
def PING(host: str):

    session = db.sessionlocal()

    try:
        agent_id = AGENT_ID

        # Execute the ping test
        result = ping(host)

        # Save the result in PostgreSQL
        data = models.Ping(
            agent_id=agent_id,
            host=result["host"],
            connected=result["connected"],
            latency=result["latency"]
        )

        session.add(data)
        session.commit()
        session.refresh(data)

                # Send Ping result to Central API
        response = requests.post(
            f"{CENTRAL_API_URL}/metrics/ping",
            json={
                "agent_id": AGENT_ID,
                "host": data.host,
                "connected": data.connected,
                "latency": data.latency,
                "date": data.date.isoformat()
            },
            timeout=5
        )

        response.raise_for_status()

        return {
            "The ID": data.id,
            "The Agent ID": data.agent_id,
            "The Host": data.host,
            "The Connected": data.connected,
            "The Latency": data.latency,
            "The Date": data.date
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()

    


@app.get("/TCP_PING/{host}/{port}")
def TCP_PING(host:str , port:int):

    session = db.sessionlocal()

    try:
        agent_id = AGENT_ID
        connected = False

        try:
            with socket.create_connection((host, port), timeout=3):
                connected = True

            logg.info(f"Port is connected: {host}:{port}")

        except (socket.timeout, OSError):
            logg.warning(
                f"TCP connection failed: {host}:{port}. "
                "Check the host name or port."
            )

        # Save the result
        ping = models.TcpPing(
            agent_id=agent_id,
            host=host,
            port=port,
            connected=connected
        )

        session.add(ping)
        session.commit()

                # Send TCP Ping result to Central API
        response = requests.post(
            f"{CENTRAL_API_URL}/metrics/tcp_ping",
            json={
                "agent_id": AGENT_ID,
                "host": ping.host,
                "port": ping.port,
                "connected": ping.connected,
                "date": ping.date.isoformat()
            },
            timeout=5
        )

        response.raise_for_status()
        
    #for fastapi 
        return {
            "The ID": ping.id,
            "The Agent ID": ping.agent_id,
            "The Host": host,
            "The Port": port,
            "The Connected": connected,
            "The Date": ping.date
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()




@app.get("/DNS/{hostname}")
def DNS(hostname: str):

    session = db.sessionlocal()

    try:
        agent_id = AGENT_ID

        # Execute DNS lookup
        result = dns_lookup(hostname)

        # Save the result in PostgreSQL
        data = models.DNS(
            agent_id=agent_id,
            hostname=result["hostname"],
            ip_address=result["ip_address"],
            resolved=result["resolved"]
        )

        session.add(data)
        session.commit()
        session.refresh(data)


                # Send DNS result to Central API
        import requests

        response = requests.post(
            f"{CENTRAL_API_URL}/metrics/dns",
            json={
                "agent_id": AGENT_ID,
                "hostname": data.hostname,
                "ip_address": data.ip_address,
                "resolved": data.resolved,
                "date": data.date.isoformat()
            },
            timeout=5
        )

        response.raise_for_status()


        return {
            "The ID": data.id,
            "The Agent ID": data.agent_id,
            "The Hostname": data.hostname,
            "The IP Address": data.ip_address,
            "The Resolved": data.resolved,
            "The Date": data.date
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


@app.get("/process")
def process():

    session = db.sessionlocal()
    
    try:
        agent_id=AGENT_ID
        processes = []

        # get all the processes
        for process in psutil.process_iter(
            ["pid", "name", "cpu_percent", "memory_percent", "status"]
        ):
            try:
                info = process.info

                processes.append({
                    "pid": info["pid"],
                    "name": info["name"],
                    "cpu_percent": info["cpu_percent"] or 0.0,
                    "ram_percent": info["memory_percent"] or 0.0,
                    "status": info["status"]
                })

            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        # Sort by CPU + RAM consumption
        processes.sort(
            key=lambda p: p["cpu_percent"] + p["ram_percent"],
            reverse=True
        )

        # keep only the top 100
        processes = processes[:100]

        # dlete the priveios 100 row caus it alot of rows
        session.query(models.Processes).delete(
            synchronize_session=False
        )
 

        # Insert the new 100
        for p in processes:

            data = models.Processes(
                agent_id=agent_id,
                pid=p["pid"],
                name=p["name"],
                cpu_percent=p["cpu_percent"],
                ram_percent=p["ram_percent"],
                status=p["status"]
            )

            session.add(data)

        session.commit()
        return {
            "The Agnet ID": agent_id,
            "The Processes": processes
        }
    
    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


DASHBOARD_DIR = Path(__file__).resolve().parent.parent / "Dashboard"

if DASHBOARD_DIR.exists():
    app.mount(
        "/dashboard",
        StaticFiles(directory=DASHBOARD_DIR, html=True),
        name="dashboard"
    )
       




