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

from datetime import datetime, timezone
from config import AGENT_ID, CENTRAL_API_URL

# Crée les tables PostgreSQL
create_tables()


app = FastAPI()



# Register Agent on Central Server
async def register_with_central(client):
    agent_info = {
        "agent_id": AGENT_ID,
        "hostname": socket.gethostname(),
        "ip_address": socket.gethostbyname(socket.gethostname()),
        "operating_system": platform.system()
    }

    response = await client.post(
        f"{CENTRAL_API_URL}/agents/register",
        json=agent_info
    )

    response.raise_for_status()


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
        async with httpx.AsyncClient(timeout=5.0) as client:

            # Register before sending metrics
            await register_with_central(client)

            await client.post(
                f"{CENTRAL_API_URL}/metrics/ram",
                json={
                    "agent_id": AGENT_ID,
                    "ram_used": ram_used,
                    "ram_total": ram_total,
                    "date": timestamp.isoformat()
                }
            )

            await client.post(
                f"{CENTRAL_API_URL}/metrics/cpu",
                json={
                    "agent_id": AGENT_ID,
                    "percent": cpu_percent,
                    "coures_logical": cpu_logical,
                    "coures_pysical": cpu_physical,
                    "date": timestamp.isoformat()
                }
            )

            await client.post(
                f"{CENTRAL_API_URL}/metrics/disk",
                json={
                    "agent_id": AGENT_ID,
                    "disk_total": disk_total,
                    "disk_used": disk_used,
                    "disk_free": disk_free,
                    "date": timestamp.isoformat()
                }
            )

            await client.post(
                f"{CENTRAL_API_URL}/metrics/processes",
                json={
                    "agent_id": AGENT_ID,
                    "processes": process_list,
                    "date": timestamp.isoformat()
                }
            )

        logg.info("Metrics successfully pushed to Central Server")

    except Exception as error:
        session.rollback()
        logg.error(f"Monitoring push failed: {error}")

    finally:
        session.close()


# Background task: repeat every 10 seconds
async def monitoring_loop():

    while True:
        await collect_and_push()
        await asyncio.sleep(10)


# Start and stop background task
@app.on_event("startup")
async def start_monitoring():
    app.state.monitoring_task = asyncio.create_task(monitoring_loop())


@app.on_event("shutdown")
async def stop_monitoring():
    app.state.monitoring_task.cancel()

    try:
        await app.state.monitoring_task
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
    return ping(host)
    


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



       




