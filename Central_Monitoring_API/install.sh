#!/usr/bin/env bash
set -Eeuo pipefail

# =====================================================
#          CENTRAL MONITORING API INSTALLER
# =====================================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$PROJECT_DIR/.env"
DEFAULT_DB_NAME="monitoring_central"

GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
info()    { echo -e "${BLUE}[INFO]${NC} $1"; }
success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
error()   { echo -e "${RED}[ERROR]${NC} $1"; }

trap 'error "Installation failed at line $LINENO."' ERR

if [[ "$EUID" -eq 0 ]]; then SUDO=""; else
    command -v sudo >/dev/null 2>&1 || { error "sudo is required."; exit 1; }
    SUDO="sudo"
fi


if [[ "$EUID" -eq 0 ]]; then SUDO=""; else
    command -v sudo >/dev/null 2>&1 || { error "sudo is required."; exit 1; }
    SUDO="sudo"
fi

# Run a command as the postgres user (works as root or with sudo)
pg() {
    if [[ "$EUID" -eq 0 ]]; then
        runuser -u postgres -- "$@"
    else
        sudo -u postgres "$@"
    fi
}

[[ -f "$PROJECT_DIR/main.py" ]] || { error "main.py not found in $PROJECT_DIR"; exit 1; }



# ---------- system packages ----------
info "Installing system packages..."
$SUDO apt-get update
$SUDO apt-get install -y python3 python3-full python3-venv python3-pip \
    postgresql postgresql-contrib libpq-dev gcc
success "System packages installed."

# ---------- virtual environment (uses ../venv if it exists) ----------
if [[ -x "$PROJECT_DIR/../venv/bin/python" ]]; then
    VENV_DIR="$(cd "$PROJECT_DIR/../venv" && pwd)"
else
    VENV_DIR="$PROJECT_DIR/venv"
    [[ -x "$VENV_DIR/bin/python" ]] || python3 -m venv "$VENV_DIR"
fi
VENV_PYTHON="$VENV_DIR/bin/python"

info "Installing Python packages..."
"$VENV_PYTHON" -m pip install --upgrade pip
[[ -f "$PROJECT_DIR/requirements.txt" ]] && \
    "$VENV_PYTHON" -m pip install -r "$PROJECT_DIR/requirements.txt"
"$VENV_PYTHON" -m pip install python-dotenv psutil psycopg2-binary "uvicorn[standard]"
success "Python packages installed."

# ---------- read existing values ----------
existing() {
    [[ -f "$ENV_FILE" ]] || return 0
    "$VENV_PYTHON" -c 'import sys; from dotenv import dotenv_values; print(dotenv_values(sys.argv[1]).get(sys.argv[2]) or "")' \
        "$ENV_FILE" "$1"
}

OLD_USER="$(existing ADMIN_USERNAME)"
OLD_PASS="$(existing ADMIN_PASSWORD)"
OLD_SECRET="$(existing SECRET_KEY)"
OLD_AGENT_KEY="$(existing AGENT_KEY)"
OLD_DB_USER="$(existing DB_USER)"
OLD_DB_PASS="$(existing DB_PASSWORD)"
OLD_DB_NAME="$(existing DB_NAME)"

echo
echo "=========================================="
echo "        CENTRAL API CONFIGURATION"
echo "=========================================="

# ---------- admin login ----------
while true; do
    read -r -p "Admin username${OLD_USER:+ [$OLD_USER]}: " ADMIN_USERNAME
    ADMIN_USERNAME="${ADMIN_USERNAME:-$OLD_USER}"
    [[ "$ADMIN_USERNAME" =~ ^[A-Za-z0-9_.-]{3,32}$ ]] && break
    error "Use 3-32 characters: letters, numbers, . _ -"
done

while true; do
    if [[ -n "$OLD_PASS" ]]; then
        read -r -s -p "Admin password (Enter keeps the current one): " ADMIN_PASSWORD; echo
        [[ -z "$ADMIN_PASSWORD" ]] && { ADMIN_PASSWORD="$OLD_PASS"; break; }
    else
        read -r -s -p "Admin password (min 8 characters): " ADMIN_PASSWORD; echo
    fi
    [[ ${#ADMIN_PASSWORD} -lt 8 ]] && { error "At least 8 characters."; continue; }
    read -r -s -p "Repeat the password: " CONFIRM; echo
    [[ "$ADMIN_PASSWORD" == "$CONFIRM" ]] && break
    error "Passwords do not match."
done

# ---------- generated keys ----------
gen_key() { "$VENV_PYTHON" -c 'import secrets; print(secrets.token_hex(32))'; }
SECRET_KEY="${OLD_SECRET:-$(gen_key)}"

if [[ -n "$OLD_AGENT_KEY" ]]; then
    read -r -p "Agent key already set. Enter keeps it, or type a new one: " NEW_KEY
    AGENT_KEY="${NEW_KEY:-$OLD_AGENT_KEY}"
else
    read -r -p "Agent key (Enter to generate one): " AGENT_KEY
    AGENT_KEY="${AGENT_KEY:-$(gen_key)}"
fi

# ---------- database ----------
while true; do
    read -r -p "PostgreSQL username${OLD_DB_USER:+ [$OLD_DB_USER]}: " DB_USER
    DB_USER="${DB_USER:-$OLD_DB_USER}"
    [[ "$DB_USER" =~ ^[a-zA-Z_][a-zA-Z0-9_]{0,62}$ && "$DB_USER" != "postgres" ]] && break
    error "Invalid database username."
done

while true; do
    if [[ -n "$OLD_DB_PASS" ]]; then
        read -r -s -p "PostgreSQL password (Enter keeps the current one): " DB_PASSWORD; echo
        DB_PASSWORD="${DB_PASSWORD:-$OLD_DB_PASS}"
    else
        read -r -s -p "PostgreSQL password: " DB_PASSWORD; echo
    fi
    [[ -n "$DB_PASSWORD" ]] && break
    error "Password cannot be empty."
done

read -r -p "Database name [${OLD_DB_NAME:-$DEFAULT_DB_NAME}]: " DB_NAME
DB_NAME="${DB_NAME:-${OLD_DB_NAME:-$DEFAULT_DB_NAME}}"

info "Configuring PostgreSQL..."
$SUDO systemctl enable --now postgresql

pg psql -v ON_ERROR_STOP=1 \
    -v db_user="$DB_USER" -v db_password="$DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'db_user', :'db_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'db_user')
\gexec
SELECT format('ALTER ROLE %I WITH LOGIN PASSWORD %L', :'db_user', :'db_password')
\gexec
SQL

pg psql -v ON_ERROR_STOP=1 \
    -v db_name="$DB_NAME" -v db_user="$DB_USER" <<'SQL'
SELECT format('CREATE DATABASE %I OWNER %I', :'db_name', :'db_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db_name')
\gexec
SELECT format('ALTER DATABASE %I OWNER TO %I', :'db_name', :'db_user')
\gexec
SQL
success "PostgreSQL ready."

# ---------- write .env ----------
[[ -f "$ENV_FILE" ]] && cp "$ENV_FILE" "$ENV_FILE.bak.$(date +%Y%m%d%H%M%S)"

export ADMIN_USERNAME ADMIN_PASSWORD SECRET_KEY AGENT_KEY DB_USER DB_PASSWORD DB_NAME

"$VENV_PYTHON" - "$ENV_FILE" <<'PY'
import os, sys
from urllib.parse import quote
from dotenv import dotenv_values

path = sys.argv[1]

def q(v):
    v = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return '"' + v.replace("\n", "\\n").replace("\r", "\\r") + '"'

values = {k: v for k, v in dotenv_values(path).items() if v is not None} \
    if os.path.exists(path) else {}

u = quote(os.environ["DB_USER"], safe="")
p = quote(os.environ["DB_PASSWORD"], safe="")

values.update({
    "ADMIN_USERNAME": os.environ["ADMIN_USERNAME"],
    "ADMIN_PASSWORD": os.environ["ADMIN_PASSWORD"],
    "SECRET_KEY": os.environ["SECRET_KEY"],
    "AGENT_KEY": os.environ["AGENT_KEY"],
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "5432",
    "DB_NAME": os.environ["DB_NAME"],
    "DB_USER": os.environ["DB_USER"],
    "DB_PASSWORD": os.environ["DB_PASSWORD"],
    "DATABASE_URL": f"postgresql://{u}:{p}@127.0.0.1:5432/{os.environ['DB_NAME']}",
})

with open(path, "w", encoding="utf-8") as f:
    for k, v in values.items():
        f.write(f"{k}={q(v)}\n")
os.chmod(path, 0o600)
PY
success ".env written with restricted permissions."

unset DB_PASSWORD ADMIN_PASSWORD

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"

echo
echo "=========================================="
echo "        INSTALLATION COMPLETED"
echo "=========================================="
echo "Admin user : $ADMIN_USERNAME"
echo "Database   : $DB_NAME ($DB_USER)"
echo
echo "AGENT KEY (enter it when installing each agent):"
echo "  $AGENT_KEY"
echo
echo "Start the Central API:"
echo "  cd $PROJECT_DIR"
echo "  source $VENV_DIR/bin/activate"
echo "  python -m uvicorn main:app --host 0.0.0.0 --port 8000"
echo
echo "Dashboard: http://${IP:-YOUR_IP}:8000/dashboard/"
echo "=========================================="