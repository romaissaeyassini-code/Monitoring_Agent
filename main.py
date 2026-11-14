from fastapi import FastAPI
import psutil
from ram import get_ram_total , get_ram_used
from cpu import get_cpu_percent , get_cpu_count
from disk import get_disk_total , get_disk_usage , get_disk_free
from network import ping , tcp_ping
from processes import  head , get_process 
import database as db
import models 
from service import create_tables
import socket
from config_logges import logg 
from config import AGENT_ID
from fastapi.middleware.cors import CORSMiddleware

import platform
from fastapi import HTTPException

import subprocess
import re

import threading
from central_client import heartbeat_loop

app = FastAPI()

# Allow your frontend to communicate with FastAPI
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Create the PostgreSQL tables

create_tables()

@app.on_event("startup")
def start_heartbeat():
    threading.Thread(target=heartbeat_loop, daemon=True).start()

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
        connected = False
        latency = None

        try:
            result = subprocess.run(
                ["ping", "-c", "1", "-W", "3", host],
                capture_output=True,
                text=True,
                timeout=5
            )

            if result.returncode == 0:
                connected = True

                match = re.search(r"time[=<]([\d.]+)\s*ms", result.stdout)

                if match:
                    latency = float(match.group(1))

                logg.info(f"Host is reachable: {host}")

            else:
                logg.warning(f"Ping failed: {host}")

        except subprocess.TimeoutExpired:
            logg.warning(f"Ping timeout: {host}")

        # Save the result
        ping = models.Ping(
            agent_id=agent_id,
            host=host,
            connected=connected,
            latency=latency
        )

        session.add(ping)
        session.commit()

        return {
            "The ID": ping.id,
            "The Agent ID": ping.agent_id,
            "The Host": host,
            "The connection": connected,
            "The Latency": latency,
            "The Date": ping.date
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
        resolved = False
        ip_address = None

        try:
            ip_address = socket.gethostbyname(hostname)
            resolved = True

            logg.info(f"DNS resolution successful: {hostname} -> {ip_address}")

        except socket.gaierror:
            logg.warning(f"DNS resolution failed: {hostname}")

        # Save the result
        dns = models.DNS(
            agent_id=agent_id,
            hostname=hostname,
            ip_address=ip_address,
            resolved=resolved
        )

        session.add(dns)
        session.commit()

        return {
            "The ID": dns.id,
            "The Agent ID": dns.agent_id,
            "The Hostname": hostname,
            "The IP Address": ip_address,
            "The Resolved": resolved,
            "The Date": dns.date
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



       




