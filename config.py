import os
from dotenv import load_dotenv

load_dotenv()

AGENT_ID = os.getenv("AGENT_ID", "server01")
DATABASE_URL = os.getenv("DATABASE_URL")

CENTRAL_URL = os.getenv("CENTRAL_URL", "http://192.168.40.131:8000")
HEARTBEAT_INTERVAL = int(os.getenv("HEARTBEAT_INTERVAL", "30"))

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing!")