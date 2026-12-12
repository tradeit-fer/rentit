from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from datetime import datetime

class ModerationResponse(BaseModel):
   text_appropriate: bool
   image_appropriate: bool
   category_match: bool
   status: Literal["approved", "rejected", "uncertain"]
   reason: str

class AdminModerationRequest(BaseModel):
   status: Literal["approved", "rejected"]
   reason: str | None = None
   content_version: int = Field(ge=1)

class ListingModerationResponse(BaseModel):
   id: int
   listing_id: int
   content_version: int
   status: str
   reason: str | None = None
   result: dict | None = None
   checked_at: datetime

   model_config = ConfigDict(from_attributes=True)