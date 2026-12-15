import base64
import pytest

from io import BytesIO
from PIL import Image
from pydantic import ValidationError
from src.schemas.listing import ListingCreate

def create_test_image(width=100, height=100, image_format="JPEG"):
    buffer = BytesIO()

    Image.new("RGB", (width, height), "red").save(
        buffer,
        format=image_format
    )

    encoded = base64.b64encode(buffer.getvalue()).decode("utf-8")

    return "data:image/jpeg;base64," + encoded

@pytest.fixture
def listing_data():
    return {
        "title": "Bosch bušilica",
        "description": "Iznajmljujem bušilicu.",
        "category": "Tools & garden",
        "location": "Zagreb",
        "price_per_day": 1500,
        "deposit": 5000
    }

def test_valid_image(listing_data):
    image = create_test_image()

    listing = ListingCreate(
        **listing_data,
        images=[image]
    )

    assert len(listing.images) == 1
    assert listing.images[0].startswith(
        "data:image/jpeg;base64,"
    )

def test_no_images(listing_data):
    listing = ListingCreate(
        **listing_data,
        images=[]
    )

    assert listing.images == []

def test_too_many_images(listing_data):
    image = create_test_image()

    with pytest.raises(ValidationError):
        ListingCreate(
            **listing_data,
            images=[image] * 4
        )

def test_invalid_base64(listing_data):
    with pytest.raises(ValidationError):
        ListingCreate(
            **listing_data,
            images=["data:image/jpeg;base64,!!!"]
        )

def test_invalid_image_format(listing_data):
    image = create_test_image(image_format="PNG")

    with pytest.raises(ValidationError):
        ListingCreate(
            **listing_data,
            images=[image]
        )

def test_image_dimensions(listing_data):
    image = create_test_image(width=3000, height=3000)

    with pytest.raises(ValidationError):
        ListingCreate(
            **listing_data,
            images=[image]
        )

def test_image_size(listing_data):
    data = b"x" * (1024 * 1024 + 1)

    encoded = base64.b64encode(data).decode("utf-8")

    with pytest.raises(ValidationError):
        ListingCreate(
            **listing_data,
            images=["data:image/jpeg;base64," + encoded]
        )