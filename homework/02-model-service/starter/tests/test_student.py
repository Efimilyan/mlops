import base64
from io import BytesIO

import pytest
from fastapi import HTTPException
from PIL import Image

from model import CaptionInput
from service import HttpCaptionInput, predict_http


def test_pixel_limit_boundary():
    buffer = BytesIO()
    Image.new("RGB", (1024, 1024)).save(buffer, format="PNG")
    image_bytes = buffer.getvalue()

    value = CaptionInput(image=image_bytes)

    assert value.image == image_bytes


def test_invalid_base64():
    buffer = BytesIO()
    Image.new("RGB", (10, 10)).save(buffer, format="PNG")

    encoded = base64.b64encode(buffer.getvalue()).decode()
    encoded = encoded[:10] + "%" + encoded[10:]

    request = HttpCaptionInput(image_base64=encoded)

    with pytest.raises(HTTPException) as error:
        predict_http(request)

    assert error.value.status_code == 422