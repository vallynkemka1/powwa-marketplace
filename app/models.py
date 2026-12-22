from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

ACTIVE = "active"
SOLD = "sold"


def utcnow() -> datetime:
    """Naive UTC timestamp (SQLite stores datetimes without a timezone)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    is_admin: Mapped[bool] = mapped_column(default=False)
    premium_until: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    # Set when the number is confirmed to be in the POWWA WhatsApp group.
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    # Running totals of reviews received, kept up to date by services.refresh_rating().
    rating_total: Mapped[int | None] = mapped_column(Integer, default=0)
    rating_count: Mapped[int | None] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    listings: Mapped[list["Listing"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )

    @property
    def is_premium(self) -> bool:
        return self.premium_until is not None and self.premium_until > utcnow()

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None

    @property
    def rating_avg(self) -> float | None:
        return round(self.rating_total / self.rating_count, 1) if self.rating_count else None


class Review(Base):
    """A member's star rating of a seller. One per reviewer per seller."""

    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("seller_id", "reviewer_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    seller_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    seller: Mapped[User] = relationship(foreign_keys=[seller_id])
    reviewer: Mapped[User] = relationship(foreign_keys=[reviewer_id])


class GroupNumber(Base):
    """A phone number known to be in the WhatsApp group (imported by an admin)."""

    __tablename__ = "group_numbers"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Listing(Base):
    __tablename__ = "listings"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    price: Mapped[float | None] = mapped_column(Float, default=None)  # None = "ask for price"
    category: Mapped[str] = mapped_column(String(50), index=True)
    image: Mapped[str | None] = mapped_column(String(100), default=None)
    status: Mapped[str] = mapped_column(String(20), default=ACTIVE, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    bumped_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)

    owner: Mapped[User] = relationship(back_populates="listings")

    @property
    def state(self) -> str:
        """What members see: active, expired or sold."""
        if self.status == SOLD:
            return "sold"
        if self.expires_at <= utcnow():
            return "expired"
        return "active"
