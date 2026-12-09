#!/usr/bin/env bash
set -Eeuo pipefail

# =====================================================
#              MONITORING AGENT INSTALLER
# =====================================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$PROJECT_DIR/.env"
VENV_DIR="$PROJECT_DIR/venv"
VENV_PYTHON="$VENV_DIR/bin/python"
DEFAULT_DB_NAME="monitoring_agent"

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
[[ -f "$PROJECT_DIR/requirements.txt" ]] || { error "requirements.txt not found"; exit 1; }

# ---------- system packages ----------
info "Installing system packages..."
$SUDO apt-get update
$SUDO apt-get install -y python3 python3-full python3-venv python3-pip \
    postgresql postgresql-contrib libpq-dev gcc
success "System packages installed."

# ---------- virtual environment ----------
if [[ ! -x "$VENV_PYTHON" ]]; then
    info "Creating virtual environment..."
    rm -rf "$VENV_DIR"
    python3 -m venv "$VENV_DIR"
fi

info "Installing Python packages..."
"$VENV_PYTHON" -m pip install --upgrade pip
"$VENV_PYTHON" -m pip install -r "$PROJECT_DIR/requirements.txt"
"$VENV_PYTHON" -m pip install python-dotenv "uvicorn[standard]"
success "Python packages installed."

# ---------- read existing values ----------
existing() {
    [[ -f "$ENV_FILE" ]] || return 0
    "$VENV_PYTHON" -c 'import sys; from dotenv import dotenv_values; print(dotenv_values(sys.argv[1]).get(sys.argv[2]) or "")' \
        "$ENV_FILE" "$1"
}

OLD_ID="$(existing AGENT_ID)"
OLD_URL="$(existing CENTRAL_API_URL)"
OLD_KEY="$(existing AGENT_KEY)"
OLD_DB_USER="$(existing DB_USER)"
OLD_DB_PASS="$(existing DB_PASSWORD)"
OLD_DB_NAME="$(existing DB_NAME)"

echo
echo "=========================================="
echo "       MONITORING AGENT CONFIGURATION"
echo "=========================================="

# ---------- agent id ----------
while true; do
    read -r -p "Agent ID${OLD_ID:+ [$OLD_ID]}: " AGENT_ID
    AGENT_ID="${AGENT_ID:-$OLD_ID}"
    [[ "$AGENT_ID" =~ ^[A-Za-z0-9_-]+$ ]] && break
    error "Use letters, numbers, - or _."
done

# ---------- central url ----------
while true; do
    read -r -p "Central API URL${OLD_URL:+ [$OLD_URL]}: " CENTRAL_API_URL
    CENTRAL_API_URL="${CENTRAL_API_URL:-$OLD_URL}"
    CENTRAL_API_URL="${CENTRAL_API_URL%/}"
    [[ "$CENTRAL_API_URL" =~ ^https?://[^[:space:]]+$ ]] && break
    error "Enter a valid HTTP or HTTPS URL."
done

# ---------- agent key ----------
while true; do
    if [[ -n "$OLD_KEY" ]]; then
        read -r -p "Agent key (Enter keeps the current one): " AGENT_KEY
        AGENT_KEY="${AGENT_KEY:-$OLD_KEY}"
    else
        read -r -p "Agent key from the Central API server (.env file) : " AGENT_KEY
    fi
    [[ -n "$AGENT_KEY" ]] && break
    error "Agent key is required. Copy it from the Central API machine (.env file) "
done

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

DB_NAME="${OLD_DB_NAME:-$DEFAULT_DB_NAME}"

# ---------- postgresql ----------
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

# give the central user ownership of tables/sequences that already exist
pg psql -v ON_ERROR_STOP=1 -d "$DB_NAME" -v db_user="$DB_USER" <<'SQL'
SELECT format('GRANT USAGE, CREATE ON SCHEMA public TO %I', :'db_user')
\gexec
SELECT format('ALTER %s public.%I OWNER TO %I',
       CASE c.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW'
            WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END,
       c.relname, :'db_user')
FROM pg_class c
WHERE c.relnamespace = 'public'::regnamespace
  AND c.relkind IN ('r','p','v','m','S')
  AND NOT (c.relkind = 'S' AND EXISTS (
        SELECT 1 FROM pg_depend d
        WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid
          AND d.deptype IN ('a','i')))
\gexec
SQL

# give the agent user ownership of tables/sequences that already exist
pg psql -v ON_ERROR_STOP=1 -d "$DB_NAME" -v db_user="$DB_USER" <<'SQL'
SELECT format('GRANT USAGE, CREATE ON SCHEMA public TO %I', :'db_user')
\gexec
SELECT format('ALTER %s public.%I OWNER TO %I',
       CASE c.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW'
            WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END,
       c.relname, :'db_user')
FROM pg_class c
WHERE c.relnamespace = 'public'::regnamespace
  AND c.relkind IN ('r','p','v','m','S')
  -- sequences tied to a column follow their table automatically
  AND NOT (c.relkind = 'S' AND EXISTS (
        SELECT 1 FROM pg_depend d
        WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid
          AND d.deptype IN ('a','i')))
\gexec
SQL

# ---------- write .env (keeps unknown keys, backs up the old file) ----------
[[ -f "$ENV_FILE" ]] && cp "$ENV_FILE" "$ENV_FILE.bak.$(date +%Y%m%d%H%M%S)"

export AGENT_ID CENTRAL_API_URL AGENT_KEY DB_USER DB_PASSWORD DB_NAME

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
    "AGENT_ID": os.environ["AGENT_ID"],
    "CENTRAL_API_URL": os.environ["CENTRAL_API_URL"],
    "CENTRAL_URL": os.environ["CENTRAL_API_URL"],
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

# ---------- make sure config.py reads the key ----------
CONFIG_FILE="$PROJECT_DIR/config.py"
if [[ -f "$CONFIG_FILE" ]] && ! grep -q "AGENT_HEADERS" "$CONFIG_FILE"; then
    cp "$CONFIG_FILE" "$CONFIG_FILE.bak"
    cat >> "$CONFIG_FILE" <<'PYCFG'

# --- agent key (added by install.sh) ---
import os
AGENT_KEY = os.getenv("AGENT_KEY", "")
AGENT_HEADERS = {"X-Agent-Key": AGENT_KEY} if AGENT_KEY else {}
PYCFG
    info "Added AGENT_KEY / AGENT_HEADERS to config.py (backup: config.py.bak)."
fi

"$VENV_PYTHON" -m pip check || warning "pip reported dependency issues."

unset DB_PASSWORD

echo
echo "=========================================="
echo "        INSTALLATION COMPLETED"
echo "=========================================="
echo "Agent ID   : $AGENT_ID"
echo "Central API: $CENTRAL_API_URL"
echo "Database   : $DB_NAME ($DB_USER)"
echo
echo "Start the agent:"
echo "  cd $PROJECT_DIR"
echo "  source venv/bin/activate"
echo "  python -m uvicorn main:app --host 0.0.0.0 --port 8001"
echo "=========================================="