from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import services
from app.auth import require_admin
from app.db import get_db
from app.models import GroupNumber, User, utcnow
from app.schemas import AdminSummary, GrantIn, GroupImportIn, GroupImportOut, UserOut

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def _get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Member not found.")
    return user


@router.get("/summary", response_model=AdminSummary)
def summary(db: Session = Depends(get_db)):
    def count(*where):
        return db.scalar(select(func.count(User.id)).where(*where)) or 0

    return AdminSummary(
        members=count(),
        verified=count(User.verified_at.is_not(None)),
        premium=count(User.premium_until > utcnow()),
        group_numbers=db.scalar(select(func.count(GroupNumber.id))) or 0,
    )


@router.get("/users", response_model=list[UserOut])
def list_users(q: str = "", unverified: bool = False, db: Session = Depends(get_db)):
    stmt = select(User).order_by(User.created_at.desc()).limit(50)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.name.ilike(like), User.phone.ilike(like)))
    if unverified:
        stmt = stmt.where(User.verified_at.is_(None))
    return db.scalars(stmt).all()


@router.post("/users/{user_id}/premium", response_model=UserOut)
def grant_premium(user_id: int, body: GrantIn, db: Session = Depends(get_db)):
    user = _get_user(db, user_id)
    services.grant_premium(user, body.days)
    db.commit()
    return user


@router.post("/users/{user_id}/revoke", response_model=UserOut)
def revoke_premium(user_id: int, db: Session = Depends(get_db)):
    user = _get_user(db, user_id)
    services.revoke_premium(user)
    db.commit()
    return user


@router.post("/users/{user_id}/verify", response_model=UserOut)
def verify(user_id: int, db: Session = Depends(get_db)):
    user = _get_user(db, user_id)
    services.set_verified(user, True)
    db.commit()
    return user


@router.post("/users/{user_id}/unverify", response_model=UserOut)
def unverify(user_id: int, db: Session = Depends(get_db)):
    user = _get_user(db, user_id)
    services.set_verified(user, False)
    db.commit()
    return user


@router.post("/group-numbers", response_model=GroupImportOut)
def import_group_numbers(body: GroupImportIn, db: Session = Depends(get_db)):
    """Paste the WhatsApp group's member list; matching members become verified."""
    return services.import_group_numbers(db, body.text)


@router.get("/digest")
def digest(db: Session = Depends(get_db)) -> dict[str, str]:
    return {"text": services.digest_text(db)}
