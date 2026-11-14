
#!/bin/bash

set -e

echo "=================================="
echo "  MONITORING AGENT INSTALLER"
echo "=================================="

# ==============================
# CONFIGURATION
# ==============================

AGENT_ID="Debian01"

DB_USER="roro"
DB_NAME="fastapi_database"
DB_HOST="127.0.0.1"
DB_PORT="5432"

CENTRAL_API_URL="http://192.168.40.131:8000"

read -rsp "Enter PostgreSQL password for ${DB_USER}: " DB_PASSWORD
echo

if [ -z "$DB_PASSWORD" ]; then
    echo "Error: PostgreSQL password is required."
    exit 1
fi

# ==============================
# CHECK PROJECT FILES
# ==============================

if [ ! -f requirements.txt ] || [ ! -f main.py ]; then
    echo "Error: Run this script inside the project directory."
    exit 1
fi

# ==============================
# 1. INSTALL SYSTEM PACKAGES
# ==============================

echo "[1/7] Installing system packages..."

sudo apt update

sudo apt install -y \
    python3 \
    python3-venv \
    python3-pip \
    postgresql \
    postgresql-contrib

# ==============================
# 2. START POSTGRESQL
# ==============================

echo "[2/7] Starting PostgreSQL..."

sudo systemctl enable postgresql
sudo systemctl start postgresql

# ==============================
# 3. CONFIGURE DATABASE
# ==============================

echo "[3/7] Configuring PostgreSQL..."

if sudo -u postgres psql -tAc \
"SELECT 1 FROM pg_roles WHERE rolname='${DB_USER}'" | grep -q 1; then

    sudo -u postgres psql -v ON_ERROR_STOP=1 \
        -c "ALTER ROLE \"${DB_USER}\" WITH LOGIN;"

else

    sudo -u postgres psql -v ON_ERROR_STOP=1 \
        -c "CREATE ROLE \"${DB_USER}\" WITH LOGIN;"

fi

# Set PostgreSQL password

sudo -u postgres psql -v ON_ERROR_STOP=1 \
    -c "\\password ${DB_USER}" <<EOF
${DB_PASSWORD}
${DB_PASSWORD}
EOF

# Create database if it does not exist

if ! sudo -u postgres psql -tAc \
"SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1; then

    sudo -u postgres createdb -O "${DB_USER}" "${DB_NAME}"

fi

sudo -u postgres psql -v ON_ERROR_STOP=1 \
    -c "ALTER DATABASE \"${DB_NAME}\" OWNER TO \"${DB_USER}\";"

# ==============================
# 4. CREATE VIRTUAL ENVIRONMENT
# ==============================

echo "[4/7] Creating virtual environment..."

if [ ! -d venv ]; then
    python3 -m venv venv
fi

source venv/bin/activate

# ==============================
# 5. INSTALL DEPENDENCIES
# ==============================

echo "[5/7] Installing Python dependencies..."

python -m pip install --upgrade pip

python -m pip install -r requirements.txt

python -m pip install python-dotenv

# ==============================
# 6. CONFIGURE ENVIRONMENT
# ==============================

echo "[6/7] Configuring environment..."

DB_PASSWORD_ENCODED=$(python -c \
'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' \
"$DB_PASSWORD")

cat > .env <<EOF
AGENT_ID=${AGENT_ID}
DATABASE_URL=postgresql+psycopg://${DB_USER}:${DB_PASSWORD_ENCODED}@${DB_HOST}:${DB_PORT}/${DB_NAME}
CENTRAL_API_URL=${CENTRAL_API_URL}
EOF

chmod 600 .env

unset DB_PASSWORD
unset DB_PASSWORD_ENCODED

echo "Environment configuration created."

# ==============================
# 7. START AGENT
# ==============================

echo "[7/7] Starting Monitoring Agent..."

echo "=================================="
echo "Installation completed!"
echo "Agent ID: ${AGENT_ID}"
echo "Database: ${DB_NAME}"
echo "Central API: ${CENTRAL_API_URL}"
echo "=================================="

exec ./venv/bin/python -m uvicorn main:app \
    --host 0.0.0.0 \
    --port 8000
