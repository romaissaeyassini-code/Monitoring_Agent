from datetime import datetime, timezone
from database import base
import sqlalchemy as sql
import sqlalchemy.orm as orm




class Agent(base):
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




class RAM(base):
    __tablename__ = "ram"
    id=sql.Column(sql.Integer,primary_key=True,index=True)
    agent_id=sql.Column(sql.String, index=True)
    ram_used=sql.Column(sql.Float , index=True)
    ram_total=sql.Column(sql.Float,index=True)
    from datetime import datetime, timezone 
    date = sql.Column(
    sql.DateTime(timezone=True),
    default=lambda: datetime.now(timezone.utc)
)

class Disk(base):
     __tablename__ = "disk"
     id=sql.Column(sql.Integer,primary_key=True,index=True)
     agent_id=sql.Column(sql.String, index=True)
     disk_total=sql.Column(sql.Float , index=True )
     disk_used=sql.Column(sql.Float , index=True )
     disk_free=sql.Column(sql.Float , index=True )
     date = sql.Column(
         sql.DateTime(timezone=True),
         default=lambda: datetime.now(timezone.utc)
     )


class CPU(base):
     __tablename__ = "cpu"
     id= sql.Column(sql.Integer,primary_key=True,index=True)
     agent_id=sql.Column(sql.String, index=True)
     percent= sql.Column(sql.Float,index=True)
     coures_logical= sql.Column(sql.Integer , index=True )
     coures_pysical= sql.Column(sql.Integer, index=True )
     date = sql.Column(
             sql.DateTime(timezone=True),
             default=lambda: datetime.now(timezone.utc)
         )


class Processes(base):
     __tablename__= "processes"
     id= sql.Column(sql.Integer,primary_key=True,index=True)
     agent_id=sql.Column(sql.String, index=True)
     pid= sql.Column(sql.Integer,index=True)
     name= sql.Column(sql.String ,index=True)
     cpu_percent= sql.Column(sql.Float ,index=True)
     ram_percent= sql.Column(sql.Float ,index=True)
     status= sql.Column(sql.String ,index=True)
     date = sql.Column(
                  sql.DateTime(timezone=True),
                  default=lambda: datetime.now(timezone.utc)
              )
     
     

class TcpPing(base):
    __tablename__ = "tcp_ping"

    id = sql.Column(sql.Integer, primary_key=True, autoincrement=True ,index=True)
    agent_id=sql.Column(sql.String, index=True)
    host = sql.Column(sql.String, nullable=False ,index=True)
    port = sql.Column(sql.Integer , nullable=False ,index=True)
    connected = sql.Column(sql.Boolean, nullable=False ,index=True)
    date = sql.Column(
                    sql.DateTime(timezone=True),
                    default=lambda: datetime.now(timezone.utc)
                       )

     
class Ping(base):
    __tablename__ = "ping"

    id = sql.Column(sql.Integer, primary_key=True, autoincrement=True, index=True)
    agent_id = sql.Column(sql.String, index=True)
    host = sql.Column(sql.String, nullable=False, index=True)
    connected = sql.Column(sql.Boolean, nullable=False, index=True)
    latency = sql.Column(sql.Float, nullable=True)

    date = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )


class DNS(base):
    __tablename__ = "dns"

    id = sql.Column(sql.Integer, primary_key=True, autoincrement=True, index=True)
    agent_id = sql.Column(sql.String, index=True)
    hostname = sql.Column(sql.String, nullable=False, index=True)
    ip_address = sql.Column(sql.String, nullable=True)
    resolved = sql.Column(sql.Boolean, nullable=False, index=True)

    date = sql.Column(
        sql.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )


class NetworkConfig(base):
    __tablename__ = "network_configs"

    id = sql.Column(sql.Integer, primary_key=True, index=True)

    agent_id = sql.Column(
        sql.String,
        nullable=False,
        index=True
    )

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