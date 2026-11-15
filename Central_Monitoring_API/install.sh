
#!/bin/bash

set -Eeuo pipefail

# ==========================================
#       MONITORING AGENT INSTALLER
# ==========================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DB_NAME="monitoring_agent"
ENV_FILE="$PROJECT_DIR/.env"

# ------------------------------------------
# COLORS
# ------------------------------------------

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

success() { echo -e "${GREEN}[OK] $1${NC}"; }
error()   { echo -e "${RED}[ERROR] $1${NC}"; }
info()    { echo -e "${BLUE}[INFO] $1${NC}"; }

# ------------------------------------------
# CHECK ROOT
# ------------------------------------------

if [[ $EUID -ne 0 ]]; then
    error "Please run this installer with sudo."
    echo "Example: sudo bash install.sh"
    exit 1
fi

# ------------------------------------------
# INSTALL SYSTEM PACKAGES
# ------------------------------------------

info "Updating system packages..."

apt-get update

apt-get install -y \
    python3 \
    python3-pip \
    python3-venv \
    postgresql \
    postgresql-client

success "System packages installed."

# ------------------------------------------
# GET USER CONFIGURATION
# ------------------------------------------

echo
echo "=========================================="
echo "       MONITORING AGENT CONFIGURATION"
echo "=========================================="

# AGENT ID

while true; do
    read -rp "Agent ID: " AGENT_ID

    if [[ "$AGENT_ID" =~ ^[a-zA-Z0-9_-]+$ ]]; then
        break
    fi

    error "Invalid Agent ID. Use letters, numbers, - or _."
done

# CENTRAL API URL

while true; do
    read -rp "Central API URL (example http://192.168.40.131:8000): " CENTRAL_API_URL

    if python3 - "$CENTRAL_API_URL" <<'PY'
import sys
from urllib.parse import urlparse

url = urlparse(sys.argv[1])
valid = (
    url.scheme in ("http", "https")
    and bool(url.hostname)
    and not any(c.isspace() for c in sys.argv[1])
)
sys.exit(0 if valid else 1)
PY
    then
        CENTRAL_API_URL="${CENTRAL_API_URL%/}"
        break
    fi

    error "Invalid URL. Enter a valid HTTP or HTTPS URL."
done

# DATABASE USER

while true; do
    read -rp "PostgreSQL DB_USER: " DB_USER

    if [[ "$DB_USER" =~ ^[a-zA-Z_][a-zA-Z0-9_]{0,62}$ ]] &&
       [[ "$DB_USER" != "postgres" ]]; then
        break
    fi

    error "Invalid database username."
done

# DATABASE PASSWORD

while true; do
    read -rsp "PostgreSQL DB_PASSWORD: " DB_PASSWORD
    echo

    if [[ -n "$DB_PASSWORD" ]]; then
        break
    fi

    error "Password cannot be empty."
done

echo
success "Configuration received."

# ------------------------------------------
# START POSTGRESQL
# ------------------------------------------

info "Starting PostgreSQL..."

systemctl enable postgresql
systemctl start postgresql

success "PostgreSQL is running."

# ------------------------------------------
# CREATE OR UPDATE DATABASE USER
# ------------------------------------------

info "Configuring PostgreSQL user and database..."

# SQL is generated safely by Python and piped
# to psql through stdin. Password is not placed
# in the command-line arguments.

AGENT_DB_USER="$DB_USER" \
AGENT_DB_PASSWORD="$DB_PASSWORD" \
AGENT_DB_NAME="$DB_NAME" \
python3 <<'PY' | runuser -u postgres -- psql -v ON_ERROR_STOP=1

import os

def literal(value):
    return "'" + value.replace("'", "''") + "'"

def identifier(value):
    return '"' + value.replace('"', '""') + '"'

user = os.environ["AGENT_DB_USER"]
password = os.environ["AGENT_DB_PASSWORD"]
database = os.environ["AGENT_DB_NAME"]

u = literal(user)
p = literal(password)
d = literal(database)

ui = identifier(user)
di = identifier(database)

# Create the role if missing.
print(
    "SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', "
    f"{u}, {p}) "
    f"WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {u}) "
    "\\gexec"
)

# Ensure the password is updated on reinstall.
print(f"ALTER ROLE {ui} WITH LOGIN PASSWORD {p};")

# Create database if missing.
print(
    "SELECT format('CREATE DATABASE %I OWNER %I', "
    f"{d}, {u}) "
    f"WHERE NOT EXISTS "
    f"(SELECT 1 FROM pg_database WHERE datname = {d}) "
    "\\gexec"
)

# Ensure the selected user owns the database.
print(f"ALTER DATABASE {di} OWNER TO {ui};")

print(f"GRANT ALL PRIVILEGES ON DATABASE {di} TO {ui};")

PY

success "PostgreSQL user and database configured."

# ------------------------------------------
# GENERATE DATABASE URL
# ------------------------------------------

info "Generating database connection URL..."

# Password is URL-encoded to support special
# characters such as @, /, #, and :.

export AGENT_ID
export CENTRAL_API_URL
export DB_USER
export DB_PASSWORD
export DB_NAME

python3 <<'PY'
import os
from urllib.parse import quote_plus

user = quote_plus(os.environ["DB_USER"])
password = quote_plus(os.environ["DB_PASSWORD"])
database = quote_plus(os.environ["DB_NAME"])

database_url = (
    f"postgresql+psycopg2://{user}:{password}"
    f"@localhost:5432/{database}"
)

env_file = os.environ["PROJECT_DIR"] + "/.env"

with open(env_file, "w") as f:
    f.write(f"AGENT_ID={os.environ['AGENT_ID']}\n")
    f.write(f"CENTRAL_API_URL={os.environ['CENTRAL_API_URL']}\n")
    f.write(f"DB_USER={os.environ['DB_USER']}\n")
    f.write(f"DB_PASSWORD={os.environ['DB_PASSWORD']}\n")
    f.write(f"DB_NAME={os.environ['DB_NAME']}\n")
    f.write(f"DATABASE_URL={database_url}\n")
PY

chmod 600 "$ENV_FILE"

success ".env file created securely."

# ------------------------------------------
# PYTHON VIRTUAL ENVIRONMENT
# ------------------------------------------

cd "$PROJECT_DIR"

info "Setting up Python virtual environment..."

if [[ ! -d "venv" ]]; then
    python3 -m venv venv
fi

source venv/bin/activate

python -m pip install --upgrade pip

# ------------------------------------------
# INSTALL REQUIREMENTS
# ------------------------------------------

if [[ -f "requirements.txt" ]]; then
    info "Installing Python requirements..."
    pip install -r requirements.txt
    success "Python requirements installed."
else
    error "requirements.txt not found in $PROJECT_DIR"
    exit 1
fi

# ------------------------------------------
# FINISH
# ------------------------------------------

echo
echo "=========================================="
echo "       INSTALLATION COMPLETED"
echo "=========================================="

success "Agent ID: $AGENT_ID"
success "Central API: $CENTRAL_API_URL"
success "Database: $DB_NAME"
success "Database user: $DB_USER"

echo
info "Configuration file: $ENV_FILE"
info "Virtual environment: $PROJECT_DIR/venv"

echo
echo "To activate the environment:"
echo "source venv/bin/activate"

echo
echo "To start your agent:"
echo "python agent.py"

echo
success "Monitoring Agent is ready!"
