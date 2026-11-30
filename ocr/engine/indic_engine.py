
import os
import base64
import mimetypes
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


class IndicOCRError(Exception):
    """Raised when IndicOCR processing fails."""


def extract_image_text(image_path: str) -> str:
    """
    Extract text from one PNG/JPEG image using Bodhan IndicOCR.
    """

    load_dotenv()

    api_key = os.getenv("BODHAN_API_KEY")
    base_url = os.getenv(
        "BODHAN_API_BASE_URL",
        "https://api.bodhan.ai/v1"
    )
    model = os.getenv(
        "BODHAN_OCR_MODEL",
        "indic-ocr"
    )

    if not api_key:
        raise IndicOCRError(
            "BODHAN_API_KEY is missing"
        )

    if not model:
        raise IndicOCRError(
            "BODHAN_OCR_MODEL is missing"
        )

    image = Path(image_path)

    if not image.exists():
        raise FileNotFoundError(
            f"Image not found: {image}"
        )

    mime_type, _ = mimetypes.guess_type(str(image))

    if mime_type not in ("image/png", "image/jpeg"):
        raise IndicOCRError(
            f"Unsupported image format: {mime_type}"
        )

    try:
        encoded_image = base64.b64encode(
            image.read_bytes()
        ).decode("utf-8")

        image_url = (
            f"data:{mime_type};base64,{encoded_image}"
        )

        client = OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=120.0,
            max_retries=0
        )

        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": image_url
                            }
                        }
                    ]
                }
            ]
        )

        content = response.choices[0].message.content

        if isinstance(content, str):
            extracted_text = content.strip()

        elif isinstance(content, list):
            extracted_text = "\n".join(
                str(getattr(part, "text", "") or "")
                for part in content
            ).strip()

        else:
            extracted_text = ""

        if not extracted_text:
            raise IndicOCRError(
                "IndicOCR returned an empty response"
            )

        return extracted_text

    except IndicOCRError:
        raise

    except Exception as error:
        raise IndicOCRError(
            f"IndicOCR API request failed: {type(error).__name__}: {error}"
        ) from error
