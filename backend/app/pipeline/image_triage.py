"""Tell a scanned document apart from a photo, among standalone image files (JPG, PNG, ...).

Until now every image was parked in the Images tab until a person clicked OK, even a photographed letter or notice.
Now a quick OCR pass decides:
  document -> goes through the pipeline like a scanned page (OCR, chunks, vectors)
  id_card  -> held: personal ID must never become searchable
  photo    -> held for a person to look at (a face, a place, a stamp: little or no readable text)
"""
from dataclasses import dataclass
from typing import Optional

from app.pipeline.identity_documents import looks_like_identity_card
from app.pipeline.text_quality import assess

MAX_SIDE = 1600  # long side in pixels for the quick read: enough for text, fast enough for hundreds of files
MIN_WORD_CONFIDENCE = 60.0
MIN_WORDS = 20  # readable words a document page has; a photo gives a handful of junk words at most
MIN_AVERAGE_CONFIDENCE = 0.55


@dataclass
class ImageVerdict:
    kind: str  # "document", "photo" or "id_card"
    words: int
    confidence: float
    reason: str

    def as_dict(self) -> dict:
        return {"kind": self.kind, "words": self.words, "confidence": round(self.confidence, 2), "reason": self.reason}


def decide(text: str, words: int, confidence: float) -> ImageVerdict:
    """The rule, separate from OCR so it can be tested: readable text of a document, an ID card, or neither."""
    if looks_like_identity_card(text):
        return ImageVerdict("id_card", words, confidence, "reads like an identity card (PAN, Aadhaar, licence...)")
    if words >= MIN_WORDS and confidence >= MIN_AVERAGE_CONFIDENCE and assess(text).verdict != "garbled":
        return ImageVerdict("document", words, confidence, f"{words} readable words, confidence {confidence:.2f}")
    return ImageVerdict("photo", words, confidence,
                        f"only {words} readable word(s), confidence {confidence:.2f}: looks like a photo")


def read_quickly(path: str) -> tuple:
    """(text, readable word count, average confidence 0-1) from one downsized OCR pass over the whole image."""
    import cv2
    import numpy as np

    from app.core.config import settings
    from app.pipeline.ocr_engine import Output, pytesseract  # importing it also points pytesseract at the 1-thread wrapper

    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        return "", 0, 0.0
    scale = MAX_SIDE / max(image.shape)
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    data = pytesseract.image_to_data(image, lang=settings.ocr_languages, config="--oem 1 --psm 3", output_type=Output.DICT)
    good = [(word.strip(), float(conf)) for word, conf in zip(data["text"], data["conf"])
            if word.strip() and float(conf) >= MIN_WORD_CONFIDENCE and sum(c.isalpha() for c in word) >= 2]
    text = " ".join(word for word, _conf in good)
    return text, len(good), (sum(conf for _w, conf in good) / len(good) / 100.0) if good else 0.0


def classify_image(path: str, reader=read_quickly) -> ImageVerdict:
    text, words, confidence = reader(path)
    return decide(text, words, confidence)
