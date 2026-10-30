FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HOME=/models \
    TESSERACT_CMD=/usr/local/bin/tesseract-1t PYTHONPATH=/app

RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-tam \
        libreoffice-writer libreoffice-calc libreoffice-impress \
        fonts-noto-core libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    # One OCR thread per tesseract process; parallelism comes from OCR_MAX_WORKERS pages at a time.
    && printf '#!/bin/sh\nOMP_THREAD_LIMIT=1 exec /usr/bin/tesseract "$@"\n' > /usr/local/bin/tesseract-1t \
    && chmod +x /usr/local/bin/tesseract-1t

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY . .
CMD ["python", "-m", "app.workers.worker"]
