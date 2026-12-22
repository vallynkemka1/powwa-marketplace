import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
BASE_DIR = APP_DIR.parent

SITE_NAME = os.getenv("SITE_NAME", "POWWA Marketplace")
SITE_TAGLINE = os.getenv("SITE_TAGLINE", "Proud of Who We Are · Buy, sell and support our community")
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'marketplace.db'}")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "uploads")))
# Public address of the Streamlit site, used in WhatsApp share links and the daily digest.
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:8501").rstrip("/")
TOKEN_MAX_AGE = 60 * 60 * 24 * 30  # members stay logged in for 30 days

# Money
CURRENCY = os.getenv("CURRENCY", "$")
PREMIUM_PRICE = os.getenv("PREMIUM_PRICE", "5 / month")
PAYMENT_INSTRUCTIONS = os.getenv(
    "PAYMENT_INSTRUCTIONS",
    "Send the fee to the group admin, then message them your registered phone number. "
    "Premium is activated within 24 hours.",
)

# Listing rules
LISTING_DAYS = 30          # listings drop off the feed after this many days unless bumped
FREE_MAX_ACTIVE = 5        # free members may have this many active listings
FREE_BUMP_DAYS = 7         # free members may bump a listing once every N days
PREMIUM_BUMP_DAYS = 1      # premium members may bump once every N days
PREMIUM_PERIOD_DAYS = 30   # length of one paid premium period
DUPLICATE_THRESHOLD = 0.85 # 0-1 text similarity above which a new post counts as a repost

# Photos
MAX_IMAGE_BYTES = 5 * 1024 * 1024

CATEGORIES = [
    "Cooked Food",
    "Catering Services",
    "Decoration",
    "Hair & Beauty",
    "Cars for Sale",
    "Car Maintenance",
    "Car Repairs",
    "Ride Sharing",
    "House Repairs",
    "Real Estate",
    "Insurance & Financial Services",
    "Gardening",
    "Moving Support",
    "Other",
]
