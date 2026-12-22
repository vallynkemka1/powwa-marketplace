from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config, services
from app.auth import create_token, hash_password, normalize_phone, require_user, verify_password
from app.db import get_db
from app.models import User, utcnow
from app.schemas import AuthOut, LoginIn, MeOut, RegisterIn, SiteInfo, UserOut

router = APIRouter(prefix="/api", tags=["accounts"])


@router.get("/site", response_model=SiteInfo)
def site_info():
    return SiteInfo(
        site_name=config.SITE_NAME,
        tagline=config.SITE_TAGLINE,
        currency=config.CURRENCY,
        categories=config.CATEGORIES,
        premium_price=config.PREMIUM_PRICE,
        payment_instructions=config.PAYMENT_INSTRUCTIONS,
        frontend_url=config.FRONTEND_URL,
        listing_days=config.LISTING_DAYS,
        free_max_active=config.FREE_MAX_ACTIVE,
        free_bump_days=config.FREE_BUMP_DAYS,
        premium_bump_days=config.PREMIUM_BUMP_DAYS,
    )


@router.post("/auth/register", response_model=AuthOut, status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    name = body.name.strip()
    phone = normalize_phone(body.phone)
    if not 2 <= len(name) <= 100:
        raise HTTPException(422, "Please enter your name.")
    if phone is None:
        raise HTTPException(422, "Enter your WhatsApp number with country code, e.g. +1 555 123 4567.")
    if len(body.password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters.")
    if db.scalar(select(User).where(User.phone == phone)):
        raise HTTPException(409, "That number is already registered. Log in instead.")

    # Whoever signs up while the group has no admin becomes the admin.
    no_admin = (db.scalar(select(func.count(User.id)).where(User.is_admin)) or 0) == 0
    user = User(
        name=name,
        phone=phone,
        password_hash=hash_password(body.password),
        is_admin=no_admin,
        verified_at=utcnow() if services.in_group(db, phone) else None,
    )
    db.add(user)
    db.commit()
    return AuthOut(token=create_token(user), user=UserOut.model_validate(user))


@router.post("/auth/login", response_model=AuthOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    phone = normalize_phone(body.phone)
    user = db.scalar(select(User).where(User.phone == phone)) if phone else None
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong phone number or password.")
    return AuthOut(token=create_token(user), user=UserOut.model_validate(user))


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(require_user), db: Session = Depends(get_db)):
    return MeOut(
        user=UserOut.model_validate(user),
        active_listings=services.active_count(db, user),
        max_active_listings=None if user.is_premium else config.FREE_MAX_ACTIVE,
        bump_every_days=services.bump_cooldown(user).days,
    )
