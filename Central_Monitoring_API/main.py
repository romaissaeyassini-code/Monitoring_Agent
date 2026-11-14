
from fastapi import FastAPI
from datetime import datetime, timezone

import database as db
import models
import schemas

app = FastAPI(title="Central Monitoring API")

# Create database tables
db.Base.metadata.create_all(bind=db.engine)


@app.get("/")
def home():
    return {
        "message": "Central Monitoring API is running"
    }


# Register Agent
@app.post("/agents/register")
def register_agent(agent_info: schemas.AgentRegistration):

    session = db.sessionlocal()

    try:
        existing = session.query(models.Agent).filter(
            models.Agent.agent_id == agent_info.agent_id
        ).first()

        if existing:
            existing.hostname = agent_info.hostname
            existing.ip_address = agent_info.ip_address
            existing.operating_system = agent_info.operating_system
            existing.last_seen = datetime.now(timezone.utc)

            session.commit()

            return {
                "status": "success",
                "message": "Agent already registered. Information updated.",
                "agent_id": existing.agent_id,
                "hostname": existing.hostname,
                "ip_address": existing.ip_address
            }

        agent = models.Agent(
            agent_id=agent_info.agent_id,
            hostname=agent_info.hostname,
            ip_address=agent_info.ip_address,
            operating_system=agent_info.operating_system
        )

        session.add(agent)
        session.commit()
        session.refresh(agent)

        return {
            "status": "success",
            "message": "Agent registered successfully",
            "agent_id": agent.agent_id,
            "hostname": agent.hostname,
            "ip_address": agent.ip_address
        }

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


# Get all Agents
@app.get("/agents")
def get_agents():

    session = db.sessionlocal()

    try:
        agents = session.query(models.Agent).all()

        return [
            {
                "agent_id": agent.agent_id,
                "hostname": agent.hostname,
                "ip_address": agent.ip_address,
                "operating_system": agent.operating_system,
                "registered_at": agent.registered_at,
                "last_seen": agent.last_seen
            }
            for agent in agents
        ]

    finally:
        session.close()
