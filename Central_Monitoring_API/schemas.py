from pydantic import BaseModel
from datetime import datetime


class AgentRegistration(BaseModel):
    agent_id: str
    hostname: str
    ip_address: str
    operating_system: str
    uptime_seconds: float | None = None
    
    
class RAMMetric(BaseModel):
    agent_id: str
    ram_used: float
    ram_total: float
    date: datetime


class CPUMetric(BaseModel):
    agent_id: str
    percent: float
    coures_logical: int
    coures_pysical: int
    date: datetime


class DiskMetric(BaseModel):
    agent_id: str
    disk_total: float
    disk_used: float
    disk_free: float
    date: datetime


class ProcessItem(BaseModel):
    pid: int
    name: str
    cpu_percent: float
    ram_percent: float
    status: str


class ProcessesMetric(BaseModel):
    agent_id: str
    processes: list[ProcessItem]
    date: datetime


class PingMetric(BaseModel):
    agent_id: str
    host: str
    connected: bool
    latency: float | None = None
    date: datetime


class DNSMetric(BaseModel):
    agent_id: str
    hostname: str
    ip_address: str | None = None
    resolved: bool
    date: datetime


class TcpPingMetric(BaseModel):
    agent_id: str
    host: str
    port: int
    connected: bool
    date: datetime


class NetworkConfigCreate(BaseModel):
    agent_id: str

    ping_host: str | None = None
    dns_hostname: str | None = None

    tcp_host: str | None = None
    tcp_port: int | None = None

    enabled: bool = True


class NetworkCheckCreate(BaseModel):
    agent_id: str
    check_type: str
    target: str
    port: int | None = None


class NetworkCheckResult(BaseModel):
    status: str
    result: dict