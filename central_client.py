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