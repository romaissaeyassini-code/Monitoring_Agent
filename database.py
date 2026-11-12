
import sqlalchemy as sql
from sqlalchemy.orm import sessionmaker, declarative_base

from config import DATABASE_URL

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing from .env")

engine = sql.create_engine(DATABASE_URL)

sessionlocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

base = declarative_base()
