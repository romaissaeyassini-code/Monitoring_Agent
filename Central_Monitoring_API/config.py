import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")
SECRET_KEY = os.getenv("SECRET_KEY")
AGENT_KEY = os.getenv("AGENT_KEY", "")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing! Run install.sh")

if not ADMIN_USERNAME or not ADMIN_PASSWORD or not SECRET_KEY:
    raise ValueError("Authentication configuration is missing! Run install.sh")