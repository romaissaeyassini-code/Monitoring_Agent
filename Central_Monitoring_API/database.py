import sqlalchemy as sql
from sqlalchemy.orm import sessionmaker, declarative_base

from config import DATABASE_URL

engine = sql.create_engine(DATABASE_URL)

sessionlocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()