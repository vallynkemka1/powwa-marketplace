"""Marketplace rules: ranking, repost detection, bumping, limits and premium."""

import difflib
import re
import uuid
from datetime import datetime, timedelta

from fastapi import UploadFile
from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.orm import Session, contains_eager

from app import config
from app.auth import normalize_phone
from app.models import ACTIVE, GroupNumber, Listing, Review, User, utcnow

# Content types we accept, with the file signature each must start with.
IMAGE_TYPES = {
    "image/jpeg": (".jpg", b"\xff\xd8\xff"),
    "image/png": (".png", b"\x89PNG"),
    "image/webp": (".webp", b"RIFF"),
}


# ---------- feed ----------

def _visible(now: datetime) -> Select:
    return (
        select(Listing)
        .join(Listing.owner)
        .options(contains_eager(Listing.owner))
        .where(Listing.status == ACTIVE, Listing.expires_at > now)
    )


def _premium_first(now: datetime):
    return case((User.premium_until > now, 0), else_=1)


def search_listings(
    db: Session, q: str = "", category: str = "", page: int = 1, page_size: int = 20
) -> tuple[list[Listing], int]:
    """Active listings, premium members' items first, then most recently posted/bumped."""
    now = utcnow()
    stmt = _visible(now)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Listing.title.ilike(like), Listing.description.ilike(like)))
    if category:
        stmt = stmt.where(Listing.category == category)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(_premium_first(now), Listing.bumped_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def digest_listings(db: Session) -> tuple[list[Listing], list[Listing]]:
    """Featured (premium) listings plus everything new or bumped in the last 24 hours."""
    now = utcnow()
    featured = db.scalars(
        _visible(now).where(User.premium_until > now).order_by(Listing.bumped_at.desc()).limit(10)
    ).all()
    recent = db.scalars(
        _visible(now)
        .where(or_(User.premium_until.is_(None), User.premium_until <= now))
        .where(Listing.bumped_at > now - timedelta(days=1))
        .order_by(Listing.bumped_at.desc())
        .limit(30)
    ).all()
    return list(featured), list(recent)


def format_price(value: float | None) -> str:
    if value is None:
        return "Ask for price"
    if not value:
        return "Free"
    amount = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"
    return f"{config.CURRENCY}{amount}"


def digest_text(db: Session) -> str:
    """A message the admin can paste into the WhatsApp group once a day."""
    featured, recent = digest_listings(db)

    def line(listing: Listing) -> str:
        return (
            f"• {listing.title} — {format_price(listing.price)}\n"
            f"  {config.FRONTEND_URL}/?listing={listing.id}"
        )

    parts = [f"🛒 *{config.SITE_NAME}* — {utcnow():%a %d %b}", f"_{config.SITE_TAGLINE}_"]
    if featured:
        parts += ["", "⭐ *Featured*", *map(line, featured)]
    if recent:
        parts += ["", "🆕 *New today*", *map(line, recent)]
    if not featured and not recent:
        parts += ["", "No new items today."]
    parts += ["", f"📲 Browse everything or post your own item (no need to repost here): {config.FRONTEND_URL}"]
    return "\n".join(parts)


# ---------- posting rules ----------

def validate_listing(title: str, description: str, price: str, category: str) -> tuple[dict, list[str]]:
    errors = []
    title, description = title.strip(), description.strip()
    if not 3 <= len(title) <= 120:
        errors.append("Title must be 3-120 characters.")
    if not 5 <= len(description) <= 2000:
        errors.append("Description must be 5-2000 characters.")
    price = price.replace(",", "").strip().lstrip(config.CURRENCY)
    price_value: float | None = None  # blank = "ask for price"
    if price:
        try:
            price_value = round(float(price), 2)
            if price_value < 0:
                raise ValueError
        except ValueError:
            errors.append("Price must be a number, 0 for free, or blank for 'ask for price'.")
    if category not in config.CATEGORIES:
        errors.append("Pick a category.")
    return {"title": title, "description": description, "price": price_value, "category": category}, errors


def _normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def find_duplicate(
    db: Session, owner: User, title: str, description: str, exclude_id: int | None = None
) -> Listing | None:
    """Return the owner's existing unsold listing that this post repeats, if any."""
    new_title = _normalize(title)
    new_full = _normalize(f"{title} {description}")
    stmt = select(Listing).where(Listing.owner_id == owner.id, Listing.status == ACTIVE)
    if exclude_id is not None:
        stmt = stmt.where(Listing.id != exclude_id)
    for existing in db.scalars(stmt):
        old_full = _normalize(f"{existing.title} {existing.description}")
        if (
            _normalize(existing.title) == new_title
            or difflib.SequenceMatcher(None, new_full, old_full).ratio() >= config.DUPLICATE_THRESHOLD
        ):
            return existing
    return None


def active_count(db: Session, owner: User) -> int:
    return db.scalar(
        select(func.count(Listing.id)).where(
            Listing.owner_id == owner.id, Listing.status == ACTIVE, Listing.expires_at > utcnow()
        )
    ) or 0


def at_listing_limit(db: Session, owner: User) -> bool:
    return not owner.is_premium and active_count(db, owner) >= config.FREE_MAX_ACTIVE


def create_listing(db: Session, owner: User, data: dict, image: str | None) -> Listing:
    now = utcnow()
    listing = Listing(
        owner=owner,
        image=image,
        created_at=now,
        bumped_at=now,
        expires_at=now + timedelta(days=config.LISTING_DAYS),
        **data,
    )
    db.add(listing)
    db.commit()
    return listing


# ---------- bumping ----------

def bump_cooldown(user: User) -> timedelta:
    return timedelta(days=config.PREMIUM_BUMP_DAYS if user.is_premium else config.FREE_BUMP_DAYS)


def next_bump_at(listing: Listing, user: User) -> datetime:
    return listing.bumped_at + bump_cooldown(user)


def can_bump(listing: Listing, user: User) -> bool:
    return listing.status == ACTIVE and utcnow() >= next_bump_at(listing, user)


def bump(listing: Listing) -> None:
    """Move a listing back to the top of the feed and renew its expiry."""
    now = utcnow()
    listing.bumped_at = now
    listing.expires_at = now + timedelta(days=config.LISTING_DAYS)


# ---------- premium ----------

def grant_premium(user: User, days: int = config.PREMIUM_PERIOD_DAYS) -> None:
    """Add `days` of premium, stacking on top of any time the member has left."""
    start = max(utcnow(), user.premium_until or utcnow())
    user.premium_until = start + timedelta(days=days)


def revoke_premium(user: User) -> None:
    user.premium_until = None


# ---------- group membership ----------

# A run of digits with optional +, spaces, dots, dashes or brackets — but never a line break,
# so a pasted list of one number per line isn't merged into one long number.
_PHONE_PATTERN = re.compile(r"\+?\d[\d \t().-]{6,}\d")


def extract_phones(text: str) -> set[str]:
    """Every phone number in pasted text: a list, group info, or an exported chat."""
    return {phone for match in _PHONE_PATTERN.findall(text) if (phone := normalize_phone(match))}


def in_group(db: Session, phone: str) -> bool:
    return db.scalar(select(GroupNumber.id).where(GroupNumber.phone == phone)) is not None


def import_group_numbers(db: Session, text: str) -> dict:
    """Save the group's numbers and verify every member whose number is among them."""
    found = extract_phones(text)
    known = set(db.scalars(select(GroupNumber.phone).where(GroupNumber.phone.in_(found))))
    db.add_all(GroupNumber(phone=phone) for phone in found - known)

    now = utcnow()
    newly_verified = db.scalars(
        select(User).where(User.phone.in_(found), User.verified_at.is_(None))
    ).all()
    for user in newly_verified:
        user.verified_at = now
    db.commit()
    return {
        "numbers_found": len(found),
        "numbers_added": len(found - known),
        "total_numbers": db.scalar(select(func.count(GroupNumber.id))) or 0,
        "newly_verified": [user.name for user in newly_verified],
    }


def set_verified(user: User, verified: bool) -> None:
    user.verified_at = (user.verified_at or utcnow()) if verified else None


# ---------- reviews ----------

def save_review(db: Session, seller: User, reviewer: User, rating: int, comment: str) -> Review:
    """Create the reviewer's review of this seller, or replace their earlier one."""
    review = db.scalar(
        select(Review).where(Review.seller_id == seller.id, Review.reviewer_id == reviewer.id)
    )
    if review is None:
        review = Review(seller=seller, reviewer=reviewer)
        db.add(review)
    review.rating = rating
    review.comment = comment.strip()
    review.created_at = utcnow()
    db.flush()
    refresh_rating(db, seller)
    db.commit()
    return review


def delete_review(db: Session, review: Review) -> None:
    seller = review.seller
    db.delete(review)
    db.flush()
    refresh_rating(db, seller)
    db.commit()


def refresh_rating(db: Session, seller: User) -> None:
    total, count = db.execute(
        select(func.coalesce(func.sum(Review.rating), 0), func.count(Review.id)).where(
            Review.seller_id == seller.id
        )
    ).one()
    seller.rating_total, seller.rating_count = total, count


# ---------- photos ----------

async def save_image(upload: UploadFile | None) -> str | None:
    """Store an uploaded photo and return its file name. Raises ValueError if invalid."""
    if upload is None or not upload.filename:
        return None
    kind = IMAGE_TYPES.get(upload.content_type or "")
    if kind is None:
        raise ValueError("Photo must be a JPG, PNG or WEBP image.")
    ext, signature = kind
    data = await upload.read(config.MAX_IMAGE_BYTES + 1)
    if len(data) > config.MAX_IMAGE_BYTES:
        raise ValueError("Photo must be smaller than 5 MB.")
    if not data.startswith(signature):
        raise ValueError("That file doesn't look like a valid image.")
    name = f"{uuid.uuid4().hex}{ext}"
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (config.UPLOAD_DIR / name).write_bytes(data)
    return name


def delete_image(name: str | None) -> None:
    if name:
        (config.UPLOAD_DIR / name).unlink(missing_ok=True)
