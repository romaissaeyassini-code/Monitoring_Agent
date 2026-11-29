import sqlalchemy as sql
from sqlalchemy.orm import sessionmaker, declarative_base

from config import DATABASE_URL

Base = declarative_base()

engine = sql.create_engine(DATABASE_URL)

sessionlocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)



import database
import models

def create_tables():
    database.Base.metadata.create_all(bind=database.engine)
