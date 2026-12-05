from datetime import datetime, timezone
import sqlalchemy as sql
from database import Base


class Agent(Base):
    __tablename__ = "agents"

    id = sql.Column(sql.Integer, primary_key=True, index=True)
    agent_id = sql.Column(sql.String, unique=True, nullable=False, index=True)
    hostname = sql.Column(sql.String, nullable=False)
    ip_address = sql.Column(sql.String, nullable=True)
    operating_system = sql.Column(sql.String, nullable=True)
    uptime_seconds = sql.Column(sql.Float, nullable=True)

    registered_at = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    last_seen = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    
    
class RAM(Base):
    __tablename__ = "ram"

    id = sql.Column(sql.Integer, primary_key=True, index=True)
    agent_id = sql.Column(sql.String, index=True)
    ram_used = sql.Column(sql.Float)
    ram_total = sql.Column(sql.Float)
    date = sql.Column(sql.DateTime(timezone=True))


class CPU(Base):
    __tablename__ = "cpu"

    id = sql.Column(sql.Integer, primary_key=True, index=True)
    agent_id = sql.Column(sql.String, index=True)
    percent = sql.Column(sql.Float)
    coures_logical = sql.Column(sql.Integer)
    coures_pysical = sql.Column(sql.Integer)
    date = sql.Column(sql.DateTime(timezone=True))


class Disk(Base):
    __tablename__ = "disk"

    id = sql.Column(sql.Integer, primary_key=True, index=True)
    agent_id = sql.Column(sql.String, index=True)
    disk_total = sql.Column(sql.Float)
    disk_used = sql.Column(sql.Float)
    disk_free = sql.Column(sql.Float)
    date = sql.Column(sql.DateTime(timezone=True))


class Processes(Base):
    __tablename__ = "processes"

    id = sql.Column(sql.Integer, primary_key=True, index=True)
    agent_id = sql.Column(sql.String, index=True)
    pid = sql.Column(sql.Integer, index=True)
    name = sql.Column(sql.String, index=True)
    cpu_percent = sql.Column(sql.Float, index=True)
    ram_percent = sql.Column(sql.Float, index=True)
    status = sql.Column(sql.String)
    date = sql.Column(sql.DateTime(timezone=True))
    
    
class TcpPing(Base):
    __tablename__ = "tcp_ping"

    id = sql.Column(sql.Integer, primary_key=True, index=True)
    agent_id = sql.Column(sql.String, index=True)
    host = sql.Column(sql.String, nullable=False, index=True)
    port = sql.Column(sql.Integer, nullable=False, index=True)
    connected = sql.Column(sql.Boolean, nullable=False, index=True)
    date = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )


class Ping(Base):
    __tablename__ = "ping"

    id = sql.Column(sql.Integer, primary_key=True, index=True)
    agent_id = sql.Column(sql.String, index=True)
    host = sql.Column(sql.String, nullable=False, index=True)
    connected = sql.Column(sql.Boolean, nullable=False, index=True)
    latency = sql.Column(sql.Float, nullable=True)
    date = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )


class DNS(Base):
    __tablename__ = "dns"

    id = sql.Column(sql.Integer, primary_key=True, index=True)
    agent_id = sql.Column(sql.String, index=True)
    hostname = sql.Column(sql.String, nullable=False, index=True)
    ip_address = sql.Column(sql.String, nullable=True)
    resolved = sql.Column(sql.Boolean, nullable=False, index=True)
    date = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

class NetworkConfig(Base):
    __tablename__ = "network_configs"

    id = sql.Column(sql.Integer, primary_key=True, index=True)

    agent_id = sql.Column(sql.String, nullable=False, index=True)

    ping_host = sql.Column(sql.String, nullable=True)
    dns_hostname = sql.Column(sql.String, nullable=True)

    tcp_host = sql.Column(sql.String, nullable=True)
    tcp_port = sql.Column(sql.Integer, nullable=True)

    enabled = sql.Column(
        sql.Boolean,
        default=True,
        nullable=False
    )

    created_at = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

class NetworkCheckRequest(Base):
    __tablename__ = "network_check_requests"

    id = sql.Column(sql.Integer, primary_key=True, index=True)
    agent_id = sql.Column(sql.String, nullable=False, index=True)

    check_type = sql.Column(sql.String, nullable=False)
    target = sql.Column(sql.String, nullable=False)
    port = sql.Column(sql.Integer, nullable=True)

    status = sql.Column(
        sql.String,
        nullable=False,
        default="pending",
        index=True
    )

    result = sql.Column(sql.JSON, nullable=True)

    created_at = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    completed_at = sql.Column(
        sql.DateTime(timezone=True),
        nullable=True
    )
