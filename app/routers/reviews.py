from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import services
from app.auth import require_user
from app.db import get_db
from app.models import Review, User
from app.schemas import ReviewIn, ReviewOut, Seller, SellerReviews

router = APIRouter(prefix="/api", tags=["reviews"])


def _get_seller(db: Session, seller_id: int) -> User:
    seller = db.get(User, seller_id)
    if seller is None:
        raise HTTPException(404, "Seller not found.")
    return seller


@router.get("/sellers/{seller_id}/reviews", response_model=SellerReviews)
def seller_reviews(seller_id: int, db: Session = Depends(get_db)):
    seller = _get_seller(db, seller_id)
    reviews = db.scalars(
        select(Review).where(Review.seller_id == seller.id).order_by(Review.created_at.desc()).limit(100)
    ).all()
    return SellerReviews(seller=Seller.model_validate(seller), reviews=[ReviewOut.build(r) for r in reviews])


@router.post("/sellers/{seller_id}/reviews", response_model=ReviewOut)
def review_seller(
    seller_id: int, body: ReviewIn, db: Session = Depends(get_db), user: User = Depends(require_user)
):
    seller = _get_seller(db, seller_id)
    if seller.id == user.id:
        raise HTTPException(400, "You can't review yourself.")
    return ReviewOut.build(services.save_review(db, seller, user, body.rating, body.comment))


@router.delete("/reviews/{review_id}", status_code=204)
def delete_review(review_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    review = db.get(Review, review_id)
    if review is None:
        raise HTTPException(404, "Review not found.")
    if review.reviewer_id != user.id and not user.is_admin:
        raise HTTPException(403, "You can only delete your own reviews.")
    services.delete_review(db, review)
    return Response(status_code=204)
