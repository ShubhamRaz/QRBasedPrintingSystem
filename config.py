# config.py
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
DB_PATH = os.path.join(BASE_DIR, "jobs.db")

# For production, set to False. For initial testing we keep True to see more logs.
DEBUG = True

# QR token expiry (seconds). e.g., 24 hours = 86400
TOKEN_EXPIRY = 24 * 3600

# Camera device (0 for /dev/video0 or 0 for first camera)
CAMERA_DEVICE_INDEX = 0

# Printer name as known to CUPS (lpstat -p to list). Use None to use default.
PRINTER_NAME = None

# Allowed upload types - expanded support
ALLOWED_EXTENSIONS = {
    "pdf", "png", "jpg", "jpeg", "gif", "bmp", "tiff",
    "doc", "docx", "txt", "rtf",
    "xls", "xlsx", "csv",
    "ppt", "pptx",
    "odt", "ods", "odp"
}
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB
MAX_FILES_PER_UPLOAD = 10  # Maximum files in batch upload

# Payment simulation (set to False to require "real" payment)
SIMULATE_PAYMENT = True

# Pricing configuration (in currency units, e.g., cents or paise)
PRICE_PER_PAGE_BW = 2  # Price per page for black & white
PRICE_PER_PAGE_COLOR = 5  # Price per page for color
PRICE_PER_PAGE_DOUBLE_SIDED_DISCOUNT = 0.5  # Discount per page for double-sided

# Preview settings
ENABLE_PREVIEW = True
PREVIEW_MAX_PAGES = 5  # Maximum pages to preview for PDFs
