from pydantic import BaseModel, Field

"""
Supply the new user-facing title for an existing research session.
"""
class SessionUpdate(BaseModel):
    
    title: str = Field(min_length=1, max_length=255)