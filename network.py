
import subprocess
import socket
import time
from config_logges import logg


# ------------------------------------------
# PING
# ------------------------------------------

def ping(host: str):
    start_time = time.perf_counter()

    try:
        result = subprocess.run(
            ["ping", "-c", "1", "-W", "3", host],
            capture_output=True,
            text=True,
            timeout=5
        )

        latency = None

        if result.returncode == 0:
            for line in result.stdout.splitlines():
                if "time=" in line:
                    latency = float(
                        line.split("time=")[1].split()[0]
                    )
                    break

        connected = result.returncode == 0

        data = {
            "host": host,
            "connected": connected,
            "latency": latency
        }

        logg.info(f"Ping result: {data}")
        return data

    except (subprocess.TimeoutExpired, OSError) as error:
        logg.warning(f"Ping failed for {host}: {error}")

        return {
            "host": host,
            "connected": False,
            "latency": None
        }


# ------------------------------------------
# DNS
# ------------------------------------------

def dns_lookup(hostname: str):
    try:
        ip_address = socket.gethostbyname(hostname)

        data = {
            "hostname": hostname,
            "ip_address": ip_address,
            "resolved": True
        }

        logg.info(f"DNS result: {data}")
        return data

    except socket.gaierror as error:
        logg.warning(f"DNS resolution failed for {hostname}: {error}")

        return {
            "hostname": hostname,
            "ip_address": None,
            "resolved": False
        }


# ------------------------------------------
# TCP PING
# ------------------------------------------

def tcp_ping(host: str, port: int):
    start_time = time.perf_counter()

    try:
        with socket.create_connection((host, port), timeout=3):
            latency = (time.perf_counter() - start_time) * 1000

        data = {
            "host": host,
            "port": port,
            "connected": True,
            "latency": round(latency, 2)
        }

        logg.info(f"TCP Ping result: {data}")
        return data

    except (socket.timeout, OSError) as error:
        logg.warning(f"TCP Ping failed for {host}:{port}: {error}")

        return {
            "host": host,
            "port": port,
            "connected": False,
            "latency": None
        }
