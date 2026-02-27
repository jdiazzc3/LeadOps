from typing import Optional, Any
from pydantic import BaseModel

class Message(BaseModel):
    message: str