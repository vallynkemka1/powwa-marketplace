from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, services
from app.auth import get_current_user, require_user
from app.db import get_db
from app.models import ACTIVE, SOLD, Listing, User
from app.schemas import ListingOut, ListingPage

router = APIRouter(prefix="/api", tags=["listings"])


def _get_listing(db: Session, listing_id: int) -> Listing:
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(404, "Listing not found.")
    return listing


def _owned_listing(db: Session, listing_id: int, user: User, allow_admin: bool = False) -> Listing:
    listing = _get_listing(db, listing_id)
    if listing.owner_id != user.id and not (allow_admin and user.is_admin):
        raise HTTPException(403, "That isn't your listing.")
    return listing


def _validate(title: str, description: str, price: str, category: str) -> dict:
    data, errors = services.validate_listing(title, description, price, category)
    if errors:
        raise HTTPException(422, " ".join(errors))
    return data


def _reject_duplicate(db: Session, user: User, data: dict, exclude_id: int | None = None) -> None:
    duplicate = services.find_duplicate(db, user, data["title"], data["description"], exclude_id)
    if duplicate is not None:
        raise HTTPException(
            409,
            {
                "message": "You already have this item listed. Bump your existing listing "
                "to move it back to the top instead of posting it again.",
                "duplicate_id": duplicate.id,
            },
        )


def _limit_message() -> str:
    return (
        f"Free members can have {config.FREE_MAX_ACTIVE} active listings. "
        "Mark an item as sold, or go Premium for unlimited listings."
    )


@router.get("/listings", response_model=ListingPage)
def browse(
    q: str = "",
    category: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=60),
    db: Session = Depends(get_db),
    viewer: User | None = Depends(get_current_user),
):
    items, total = services.search_listings(db, q=q, category=category, page=page, page_size=page_size)
    return ListingPage(
        items=[ListingOut.build(item, viewer) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/listings/{listing_id}", response_model=ListingOut)
def detail(listing_id: int, db: Session = Depends(get_db), viewer: User | None = Depends(get_current_user)):
    return ListingOut.build(_get_listing(db, listing_id), viewer)


@router.post("/listings", response_model=ListingOut, status_code=201)
async def create(
    title: str = Form(""),
    description: str = Form(""),
    price: str = Form(""),
    category: str = Form(""),
    image: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    data = _validate(title, description, price, category)
    if services.at_listing_limit(db, user):
        raise HTTPException(403, _limit_message())
    _reject_duplicate(db, user, data)
    try:
        image_name = await services.save_image(image)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    listing = services.create_listing(db, user, data, image_name)
    return ListingOut.build(listing, user)


@router.put("/listings/{listing_id}", response_model=ListingOut)
async def update(
    listing_id: int,
    title: str = Form(""),
    description: str = Form(""),
    price: str = Form(""),
    category: str = Form(""),
    image: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    listing = _owned_listing(db, listing_id, user)
    data = _validate(title, description, price, category)
    _reject_duplicate(db, user, data, exclude_id=listing.id)
    try:
        image_name = await services.save_image(image)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if image_name:
        services.delete_image(listing.image)
        listing.image = image_name
    for field, value in data.items():
        setattr(listing, field, value)
    db.commit()
    return ListingOut.build(listing, user)


@router.post("/listings/{listing_id}/bump", response_model=ListingOut)
def bump(listing_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    listing = _owned_listing(db, listing_id, user)
    if listing.status != ACTIVE:
        raise HTTPException(409, "Sold items can't be bumped.")
    if not services.can_bump(listing, user):
        next_at = services.next_bump_at(listing, user)
        raise HTTPException(429, f"You can bump this item again on {next_at:%d %b at %H:%M} UTC.")
    if listing.state == "expired" and services.at_listing_limit(db, user):
        raise HTTPException(403, _limit_message())
    services.bump(listing)
    db.commit()
    return ListingOut.build(listing, user)


@router.post("/listings/{listing_id}/sold", response_model=ListingOut)
def mark_sold(listing_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    listing = _owned_listing(db, listing_id, user)
    listing.status = SOLD
    db.commit()
    return ListingOut.build(listing, user)


@router.delete("/listings/{listing_id}", status_code=204)
def delete(listing_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    listing = _owned_listing(db, listing_id, user, allow_admin=True)
    services.delete_image(listing.image)
    db.delete(listing)
    db.commit()
    return Response(status_code=204)


@router.get("/my/listings", response_model=list[ListingOut])
def my_listings(db: Session = Depends(get_db), user: User = Depends(require_user)):
    rows = db.scalars(
        select(Listing).where(Listing.owner_id == user.id).order_by(Listing.created_at.desc())
    ).all()
    return [ListingOut.build(row, user) for row in rows]
