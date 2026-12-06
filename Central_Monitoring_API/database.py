

import sqlalchemy as sql
from sqlalchemy.orm import sessionmaker, declarative_base

from config import DATABASE_URL

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing from .env")

Base = declarative_base()

engine = sql.create_engine(DATABASE_URL, pool_pre_ping=True)

sessionlocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)