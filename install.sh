#!/usr/bin/env bash

set -Eeuo pipefail

# =====================================================
#           MONITORING AGENT INSTALLER
#                 Debian 13
# =====================================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$PROJECT_DIR/.env"
DB_NAME="monitoring_agent"
VENV_DIR="$PROJECT_DIR/venv"
VENV_PYTHON="$VENV_DIR/bin/python"

# -----------------------------------------------------
# COLORS AND MESSAGES
# -----------------------------------------------------

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# -----------------------------------------------------
# ERROR HANDLING
# -----------------------------------------------------

trap 'error "Installation failed at line $LINENO. Check the error above."' ERR

# -----------------------------------------------------
# CHECK ROOT / SUDO
# -----------------------------------------------------

if [[ "$EUID" -eq 0 ]]; then
    SUDO=""
else
    if ! command -v sudo >/dev/null 2>&1; then
        error "sudo is required. Install sudo or run as root."
        exit 1
    fi
    SUDO="sudo"
fi

# -----------------------------------------------------
# CHECK PROJECT FILES
# -----------------------------------------------------

info "Checking project files..."

if [[ ! -f "$PROJECT_DIR/requirements.txt" ]]; then
    error "requirements.txt not found in $PROJECT_DIR"
    exit 1
fi

if [[ ! -f "$PROJECT_DIR/main.py" ]]; then
    error "main.py not found in $PROJECT_DIR"
    exit 1
fi

# -----------------------------------------------------
# USER CONFIGURATION
# -----------------------------------------------------

echo
echo "=========================================="
echo "       MONITORING AGENT CONFIGURATION"
echo "=========================================="
echo

read -r -p "Agent ID: " AGENT_ID

if [[ -z "$AGENT_ID" ]]; then
    error "Agent ID cannot be empty."
    exit 1
fi

read -r -p "Central API URL (example: http://192.168.40.131:8000): " CENTRAL_API_URL

if [[ ! "$CENTRAL_API_URL" =~ ^https?://[^[:space:]]+$ ]]; then
    error "Invalid Central API URL."
    exit 1
fi

CENTRAL_API_URL="${CENTRAL_API_URL%/}"

read -r -p "PostgreSQL username: " DB_USER

if [[ -z "$DB_USER" ]]; then
    error "Database username cannot be empty."
    exit 1
fi

read -r -s -p "PostgreSQL password: " DB_PASSWORD
echo

if [[ -z "$DB_PASSWORD" ]]; then
    error "Database password cannot be empty."
    exit 1
fi

# -----------------------------------------------------
# SYSTEM PACKAGES
# -----------------------------------------------------

info "Updating Debian packages..."

$SUDO apt-get update

info "Installing system dependencies..."

$SUDO apt-get install -y \
    python3 \
    python3-full \
    python3-venv \
    python3-pip \
    postgresql \
    postgresql-contrib \
    libpq-dev \
    gcc

success "System dependencies installed."

# -----------------------------------------------------
# POSTGRESQL SERVICE
# -----------------------------------------------------

info "Starting PostgreSQL..."

$SUDO systemctl enable postgresql
$SUDO systemctl start postgresql

success "PostgreSQL is running."

# -----------------------------------------------------
# POSTGRESQL USER AND DATABASE
# -----------------------------------------------------

info "Configuring PostgreSQL..."

# Create the PostgreSQL user if it does not exist.
# If it already exists, update its password.

$SUDO -u postgres psql \
    -v ON_ERROR_STOP=1 \
    -v db_user="$DB_USER" \
    -v db_password="$DB_PASSWORD" \
    <<'SQL'

SELECT format(
    'CREATE ROLE %I LOGIN PASSWORD %L',
    :'db_user',
    :'db_password'
)
WHERE NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname = :'db_user'
)
\gexec

SELECT format(
    'ALTER ROLE %I WITH LOGIN PASSWORD %L',
    :'db_user',
    :'db_password'
)
\gexec

SQL

# Create the database only if it does not exist.
# Preserve existing data on reinstall.

$SUDO -u postgres psql \
    -v ON_ERROR_STOP=1 \
    -v db_name="$DB_NAME" \
    -v db_user="$DB_USER" \
    <<'SQL'

SELECT format(
    'CREATE DATABASE %I OWNER %I',
    :'db_name',
    :'db_user'
)
WHERE NOT EXISTS (
    SELECT 1 FROM pg_database WHERE datname = :'db_name'
)
\gexec

SELECT format(
    'ALTER DATABASE %I OWNER TO %I',
    :'db_name',
    :'db_user'
)
\gexec

SQL

success "PostgreSQL user and database configured."

# -----------------------------------------------------
# CREATE / UPDATE .ENV FILE
# -----------------------------------------------------

info "Creating environment configuration..."

export AGENT_ID
export CENTRAL_API_URL
export DB_NAME
export DB_USER
export DB_PASSWORD

# Use Python to safely quote values in the .env file.

python3 - "$ENV_FILE" <<'PY'
import os
import sys
from urllib.parse import quote

env_file = sys.argv[1]

def dotenv_quote(value):
    value = str(value)
    value = value.replace("\\", "\\\\")
    value = value.replace('"', '\\"')
    value = value.replace("\n", "\\n")
    value = value.replace("\r", "\\r")
    return f'"{value}"'

password = quote(os.environ["DB_PASSWORD"], safe="")
username = quote(os.environ["DB_USER"], safe="")

database_url = (
    f"postgresql://{username}:{password}"
    f"@127.0.0.1:5432/{os.environ['DB_NAME']}"
)

values = {
    "AGENT_ID": os.environ["AGENT_ID"],
    "CENTRAL_API_URL": os.environ["CENTRAL_API_URL"],
    "CENTRAL_URL": os.environ["CENTRAL_API_URL"],
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "5432",
    "DB_NAME": os.environ["DB_NAME"],
    "DB_USER": os.environ["DB_USER"],
    "DB_PASSWORD": os.environ["DB_PASSWORD"],
    "DATABASE_URL": database_url,
}

with open(env_file, "w", encoding="utf-8") as file:
    for key, value in values.items():
        file.write(f"{key}={dotenv_quote(value)}\n")

os.chmod(env_file, 0o600)
PY

success ".env created with restricted permissions."

# -----------------------------------------------------
# PYTHON VIRTUAL ENVIRONMENT
# -----------------------------------------------------

info "Setting up Python virtual environment..."

if [[ ! -x "$VENV_PYTHON" ]]; then
    warning "Creating a new virtual environment..."

    if [[ -d "$VENV_DIR" ]]; then
        rm -rf "$VENV_DIR"
    fi

    python3 -m venv "$VENV_DIR"
fi

if [[ ! -x "$VENV_PYTHON" ]]; then
    error "Could not create the virtual environment."
    exit 1
fi

success "Virtual environment ready."

# -----------------------------------------------------
# INSTALL PYTHON DEPENDENCIES
# -----------------------------------------------------

info "Upgrading pip..."

"$VENV_PYTHON" -m pip install --upgrade pip

info "Installing requirements.txt..."

"$VENV_PYTHON" -m pip install -r "$PROJECT_DIR/requirements.txt"

# Make sure Uvicorn is available even if missing
# from requirements.txt.

"$VENV_PYTHON" -m pip install "uvicorn[standard]"

success "Python dependencies installed."

# -----------------------------------------------------
# VERIFY INSTALLATION
# -----------------------------------------------------

info "Checking Python packages..."

"$VENV_PYTHON" -m pip check

"$VENV_PYTHON" -m uvicorn --version

# -----------------------------------------------------
# FINISH
# -----------------------------------------------------

unset DB_PASSWORD

echo
echo "=========================================="
echo "       INSTALLATION COMPLETED"
echo "=========================================="

success "Monitoring Agent is installed."

echo
echo "Project directory: $PROJECT_DIR"
echo "Agent ID: $AGENT_ID"
echo "Central API: $CENTRAL_API_URL"
echo "Database: $DB_NAME"
echo "Database user: $DB_USER"
echo
echo "Virtual environment:"
echo "  $VENV_DIR"
echo
echo "Activate it with:"
echo "  source $VENV_DIR/bin/activate"
echo
echo "Start the Agent API with:"
echo "  cd $PROJECT_DIR"
echo "  source venv/bin/activate"
echo "  python -m uvicorn main:app --host 0.0.0.0 --port 8001"
echo
echo "Agent API documentation:"
echo "  http://YOUR_AGENT_IP:8001/docs"
echo
echo "Central API:"
echo "  $CENTRAL_API_URL/docs"
echo
echo "=========================================="
