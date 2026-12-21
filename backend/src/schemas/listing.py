from pydantic import BaseModel, Field, computed_field, AliasChoices, field_validator
from datetime import datetime
from typing import List, Optional
import base64
import binascii
from io import BytesIO
from PIL import Image, ImageOps

###### POMOĆNE SHEME ZA ČITANJE RELACIJA IZ BAZE ######
class CategoryORM(BaseModel):
    name: str

    class Config:
        from_attributes = True

class LocationORM(BaseModel):
    public_location: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    class Config:
        from_attributes = True

#######################################################

# vlasnik oglasa
class OwnerInfo(BaseModel):
    id: str         # u bazi je ownerID String(255)
    full_name: str = Field(validation_alias=AliasChoices("full_name", "name"))
    rating: float = 5.0 # defaultna vrijednost ratinga je 5.0
    reviews_count: int = 0

    class Config:
        from_attributes = True

# frontend šalje prilikom kreiranja oglasa (POST /api/v2/listings)
class ListingCreate(BaseModel):
    title: str = Field(..., example = "Bušilica Bosch")
    description: Optional[str] = Field(None, example= "Aku bušilica s dvije baterije.")
    price_per_day: int = Field(..., ge=0, example = 500)    # cijena u centima
    deposit: int = Field(..., ge=0, example = 2000)           # polog u centima
    category: str = Field(..., example = "Alati")  
    location: str = Field(..., example = "Zagreb, Trešnjevka")  
    tags: List[str] = Field(default_factory=list, example = ["faks", "matematika"])
    features: List[str] = Field(default_factory=list, example = ["Baterije uključene"])
    images: List[str] = Field(default_factory=list, example = ["https://example.com/slika.jpg"], max_length=3)

    @field_validator("images")
    @classmethod
    def validate_images(cls, images: list[str]) -> list[str]:
        validated_images = []

        for image in images:
            prefix = "data:image/jpeg;base64,"

            if not image.startswith(prefix):
                raise ValueError("Only JPEG images are supported")

            encoded = image[len(prefix):]

            if len(encoded) > 4 * ((1024 * 1024 + 2) // 3):
                raise ValueError("Image exceeds 1 MiB")

            try:
                image_bytes = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as e:
                raise ValueError("Invalid Base64 image") from e

            if len(image_bytes) > 1024 * 1024:
                raise ValueError("Image exceeds 1 MiB")

            try:
                with Image.open(BytesIO(image_bytes)) as img:
                    if img.format != "JPEG":
                        raise ValueError("Invalid JPEG format")

                    if img.width > 2048 or img.height > 2048:
                        raise ValueError("image dimensions exceed 2048x2048")

                    img.load()

                    buffer = BytesIO()

                    ImageOps.exif_transpose(img).convert("RGB").save(buffer, format="JPEG", quality=85)
            except (OSError, Image.DecompressionBombError) as e:
                raise ValueError("Invalid image file") from e

            if buffer.tell() > 1024 * 1024:
                raise ValueError("Processed image exceeds 1 MiB")

            validated_images.append(
                prefix + base64.b64encode(buffer.getvalue()).decode("utf-8")
            )
        return validated_images

class ListingUpdate(ListingCreate):
    content_version: int = Field(ge=1)

# backend vraća klijentu (GET /api/v2/listings i POST /api/v2/listings)
class ListingResponse(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    status: str
    content_version: int

    price_per_day: int = Field(..., validation_alias = "price_cents")
    deposit: int = Field(default = 0, validation_alias="deposit_cents")
    currency: str = "EUR"

    distance: Optional[float] = None
    tags: List[str] = Field(default_factory=list)
    features: List[str] = Field(default_factory=list)
    images: List[str] = Field(default_factory=list, max_length=3)
    created_at: datetime
    owner: OwnerInfo

    # skrivanje iz JSON-a
    price_cents: int = Field(exclude = True)
    category_rel: Optional[CategoryORM] = Field(None, validation_alias = "category", exclude = True)
    location_rel: Optional[LocationORM] = Field(None, validation_alias = "location", exclude = True)
    # category i location (validation_alias) su atributi iz klase Listing (listings.py)

    # u JSON prema frontendu ide is_available -> boolean
    @computed_field
    @property
    def is_available(self) -> bool:
        return self.status == "active"

    # u JSON prema frontendu ide category -> str
    @computed_field
    @property
    def category(self) -> str:
        if self.category_rel and self.category_rel.name:
            return self.category_rel.name
        return "Nekategorizirano"

    # u JSON prema frontendu ide location -> str
    @computed_field
    @property
    def location(self) -> str:
        if self.location_rel and self.location_rel.public_location:
            return self.location_rel.public_location
        return "Nepoznata lokacija"

    # ova klasa omogućava pravilno čitanje objekata iz baze (dot-notacijom) bez potrebe da dobijemo dictionary
    class Config:
        from_attributes = True
        populate_by_name = True # fleksibilnost za nazive polja

# Dodatni podatci dostupni samo vlasniku oglasa
class MyListingResponse(ListingResponse):
    rejection_reason: str | None = None