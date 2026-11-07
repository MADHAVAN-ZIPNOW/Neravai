"""One lock for every PDF open/render done from OCR threads.

PyMuPDF (MuPDF) is not thread-safe: two threads opening a document at the same moment crash the whole worker with a
segmentation fault ("Fatal Python error: Segmentation fault" in fz_open_document). A scanned PDF with several pages
did this on every OCR run, and RabbitMQ redelivered the job to the restarted worker, so it crashed again and again.
Only the open and render steps need the lock; Tesseract and the image clean-up still run in parallel.
"""
import threading

PDF_LOCK = threading.RLock()
