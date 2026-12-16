from sqlalchemy.orm import DeclarativeBase

"""
Shared declarative base for all database entities.
Every class that inheritate this one is equivalent to @Entity in Hibernate
"""
class Base(DeclarativeBase):
    pass