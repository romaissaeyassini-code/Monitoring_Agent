from pydantic import BaseModel

class AgentRegistration(BaseModel):
    agent_id: str
    hostname: str
    ip_address: str
    operating_system: str