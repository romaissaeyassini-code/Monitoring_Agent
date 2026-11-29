import platform
import socket
import time
from urllib.parse import urlparse

import requests

from config import AGENT_ID, CENTRAL_URL, HEARTBEAT_INTERVAL
from config_logges import logg


def get_ip():
    # IP of this machine on the network used to reach the central server
    u = urlparse(CENTRAL_URL)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((u.hostname, u.port or 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def register_agent():
    data = {
        "agent_id": AGENT_ID,
        "hostname": socket.gethostname(),
        "ip_address": get_ip(),
        "operating_system": platform.system(),
    }
    try:
        r = requests.post(f"{CENTRAL_URL}/agents/register", json=data, timeout=5)
        logg.info(f"Register -> {r.status_code} {r.text}")
    except requests.RequestException as e:
        logg.warning(f"Central API unreachable: {e}")


def heartbeat_loop():
    while True:
        register_agent()  # the central API updates last_seen on every call
        time.sleep(HEARTBEAT_INTERVAL)



def get_network_config():
    """Get this Agent's network configuration from Central API."""

    try:
        response = requests.get(
            f"{CENTRAL_URL}/network/config/{AGENT_ID}",
            timeout=5
        )

        if response.status_code == 404:
            logg.warning(f"No network configuration for {AGENT_ID}")
            return None

        response.raise_for_status()

        config = response.json()
        logg.info(f"Network configuration received for {AGENT_ID}")

        return config

    except requests.RequestException as error:
        logg.error(f"Cannot get network configuration: {error}")
        return None


def send_network_result(endpoint, data):
    """Send a network monitoring result to Central API."""

    try:
        response = requests.post(
            f"{CENTRAL_URL}/metrics/{endpoint}",
            json=data,
            timeout=5
        )

        response.raise_for_status()

        logg.info(f"{endpoint} result sent successfully")
        return True

    except requests.RequestException as error:
        logg.error(f"Failed to send {endpoint} result: {error}")
        return False


def send_ping_result(result):
    data = {
        "agent_id": AGENT_ID,
        "host": result["host"],
        "connected": result["connected"],
        "latency": result["latency"],
        "date": datetime.now(timezone.utc).isoformat()
    }

    return send_network_result("ping", data)


def send_dns_result(result):
    data = {
        "agent_id": AGENT_ID,
        "hostname": result["hostname"],
        "ip_address": result["ip_address"],
        "resolved": result["resolved"],
        "date": datetime.now(timezone.utc).isoformat()
    }

    return send_network_result("dns", data)


def send_tcp_ping_result(result):
    data = {
        "agent_id": AGENT_ID,
        "host": result["host"],
        "port": result["port"],
        "connected": result["connected"],
        "date": datetime.now(timezone.utc).isoformat()
    }

    return send_network_result("tcp_ping", data)
