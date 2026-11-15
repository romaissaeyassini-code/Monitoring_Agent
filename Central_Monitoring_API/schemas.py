from pydantic import BaseModel
from datetime import datetime


class AgentRegistration(BaseModel):
    agent_id: str
    hostname: str
    ip_address: str
    operating_system: str
    
    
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