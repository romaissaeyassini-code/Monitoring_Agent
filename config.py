
import os
from pathlib import Path
from dotenv import load_dotenv

# Load the Agent .env from the project root
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Agent configuration
AGENT_ID = os.getenv("AGENT_ID", "server01")

# Agent authentication
AGENT_KEY = os.getenv("AGENT_KEY", "")
AGENT_HEADERS = {"X-Agent-Key": AGENT_KEY} if AGENT_KEY else {}

# Database configuration
DATABASE_URL = os.getenv("DATABASE_URL")

# Central API configuration
CENTRAL_URL = (
    os.getenv("CENTRAL_URL")
    or os.getenv("CENTRAL_API_URL")
    or "http://192.168.40.131:8000"
)

CENTRAL_API_URL = CENTRAL_URL

# Monitoring configuration
HEARTBEAT_INTERVAL = int(os.getenv("HEARTBEAT_INTERVAL", "30"))

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing!")
