from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app import services
from app.models import Listing, Review, User


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    phone: str
    is_admin: bool
    is_premium: bool
    premium_until: datetime | None
    is_verified: bool


class Seller(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    phone: str
    is_verified: bool
    rating_avg: float | None
    rating_count: int = 0

    @field_validator("rating_count", mode="before")
    @classmethod
    def _none_is_zero(cls, value):
        return value or 0


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class ReviewOut(BaseModel):
    id: int
    rating: int
    comment: str
    reviewer_id: int
    reviewer_name: str
    reviewer_verified: bool
    created_at: datetime

    @classmethod
    def build(cls, review: Review) -> "ReviewOut":
        return cls(
            id=review.id,
            rating=review.rating,
            comment=review.comment,
            reviewer_id=review.reviewer_id,
            reviewer_name=review.reviewer.name,
            reviewer_verified=review.reviewer.is_verified,
            created_at=review.created_at,
        )


class SellerReviews(BaseModel):
    seller: Seller
    reviews: list[ReviewOut]


class ListingOut(BaseModel):
    id: int
    title: str
    description: str
    price: float | None  # None = "ask for price" (common for services)
    category: str
    image_url: str | None
    state: str  # active | expired | sold
    featured: bool  # seller is a premium member
    seller: Seller
    created_at: datetime
    bumped_at: datetime
    expires_at: datetime
    # Only filled in when the seller is the one asking.
    can_bump: bool | None = None
    next_bump_at: datetime | None = None

    @classmethod
    def build(cls, listing: Listing, viewer: User | None = None) -> "ListingOut":
        out = cls(
            id=listing.id,
            title=listing.title,
            description=listing.description,
            price=listing.price,
            category=listing.category,
            image_url=f"/uploads/{listing.image}" if listing.image else None,
            state=listing.state,
            featured=listing.owner.is_premium,
            seller=Seller.model_validate(listing.owner),
            created_at=listing.created_at,
            bumped_at=listing.bumped_at,
            expires_at=listing.expires_at,
        )
        if viewer is not None and viewer.id == listing.owner_id:
            out.can_bump = services.can_bump(listing, viewer)
            out.next_bump_at = services.next_bump_at(listing, viewer)
        return out


class ListingPage(BaseModel):
    items: list[ListingOut]
    total: int
    page: int
    page_size: int


class RegisterIn(BaseModel):
    name: str
    phone: str
    password: str


class LoginIn(BaseModel):
    phone: str
    password: str


class AuthOut(BaseModel):
    token: str
    user: UserOut


class MeOut(BaseModel):
    user: UserOut
    active_listings: int
    max_active_listings: int | None  # None = unlimited
    bump_every_days: int


class GrantIn(BaseModel):
    days: int = Field(default=30, ge=1, le=366)


class GroupImportIn(BaseModel):
    text: str = Field(max_length=500_000)


class GroupImportOut(BaseModel):
    numbers_found: int
    numbers_added: int
    total_numbers: int
    newly_verified: list[str]


class AdminSummary(BaseModel):
    members: int
    verified: int
    premium: int
    group_numbers: int


class SiteInfo(BaseModel):
    site_name: str
    tagline: str
    currency: str
    categories: list[str]
    premium_price: str
    payment_instructions: str
    frontend_url: str
    listing_days: int
    free_max_active: int
    free_bump_days: int
    premium_bump_days: int
