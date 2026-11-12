
#!/bin/bash

set -e

echo "=================================="
echo "  MONITORING AGENT INSTALLER"
echo "=================================="

# DATABASE CONFIGURATION
DB_USER="roro"
DB_NAME="fastapi_database"
read -rsp "Enter PostgreSQL password for ${DB_USER}: " DB_PASSWORD
echo

if [ -z "$DB_PASSWORD" ]; then
    echo "Error: Password cannot be empty."
    exit 1
fi
DB_HOST="127.0.0.1"
AGENT_ID="server01"

# Check project files
if [ ! -f requirements.txt ] || [ ! -f main.py ]; then
    echo "Error: Run this script inside Monitoring_Agent."
    exit 1
fi

# 1. Install system packages
echo "[1/7] Installing system packages..."

sudo apt update
sudo apt install -y python3 python3-venv python3-pip postgresql postgresql-contrib

# 2. Start PostgreSQL
echo "[2/7] Starting PostgreSQL..."

sudo systemctl enable postgresql
sudo systemctl start postgresql

# 3. Create database user and database
echo "[3/7] Configuring PostgreSQL..."

sudo -u postgres psql -v ON_ERROR_STOP=1 \
-c "ALTER ROLE $DB_USER WITH LOGIN PASSWORD '$DB_PASSWORD';" \
|| sudo -u postgres psql -v ON_ERROR_STOP=1 \
-c "CREATE ROLE $DB_USER WITH LOGIN PASSWORD '$DB_PASSWORD';"

if ! sudo -u postgres psql -tAc \
"SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1; then

    sudo -u postgres createdb -O "$DB_USER" "$DB_NAME"
fi

sudo -u postgres psql -c \
"ALTER DATABASE $DB_NAME OWNER TO $DB_USER;"

# 4. Create Python virtual environment
echo "[4/7] Creating virtual environment..."

if [ ! -d venv ]; then
    python3 -m venv venv
fi

source venv/bin/activate

# 5. Install dependencies
echo "[5/7] Installing Python dependencies..."

python -m pip install --upgrade pip
pip install -r requirements.txt
pip install python-dotenv

# 6. Configure environment
echo "[6/7] Configuring database connection..."

cat > .env <<EOF
AGENT_ID=${AGENT_ID}
DATABASE_URL="postgresql+psycopg://${DB_USER}:${DB_PASSWORD}@${DB_HOST}:5432/${DB_NAME}"
EOF

chmod 600 .env

echo "Database configuration created."

# 7. Launch FastAPI
echo "[7/7] Starting Monitoring Agent..."

echo "=================================="
echo "Installation completed!"
echo "Database: $DB_NAME"
echo "User: $DB_USER"
echo "=================================="

exec python -m uvicorn main:app --host 0.0.0.0 --port 8000
