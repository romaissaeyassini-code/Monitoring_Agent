import database
import models

def create_tables():
    database.Base.metadata.create_all(bind=database.engine)
