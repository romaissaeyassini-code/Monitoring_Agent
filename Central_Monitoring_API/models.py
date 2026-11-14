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

    registered_at = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    last_seen = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )