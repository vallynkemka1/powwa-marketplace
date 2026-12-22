from datetime import timedelta

from app import config
from app.db import SessionLocal
from app.models import Listing, utcnow

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def post_item(client, headers, title="Blue bicycle", description="Good condition, 26 inch wheels", **extra):
    form = {"title": title, "description": description, "price": "120", "category": "Other", **extra}
    return client.post("/api/listings", data=form, headers=headers)


def backdate(listing_id: int, days: int) -> None:
    with SessionLocal() as db:
        listing = db.get(Listing, listing_id)
        listing.bumped_at -= timedelta(days=days)
        db.commit()


def test_first_member_is_admin_and_login_works(client, signup):
    signup("Admin", "+1 555 000 0001")
    signup("Member", "+1 555 000 0002")
    r = client.post("/api/auth/login", json={"phone": "15550000002", "password": "password123"})
    assert r.status_code == 200
    assert r.json()["user"]["is_admin"] is False
    me = client.get("/api/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert me["max_active_listings"] == config.FREE_MAX_ACTIVE

    r = client.post("/api/auth/login", json={"phone": "+1 555 000 0001", "password": "wrong-pass"})
    assert r.status_code == 401


def test_duplicate_phone_rejected(client, signup):
    signup("Ann", "+44 7700 900000")
    r = client.post("/api/auth/register", json={"name": "Bob", "phone": "447700900000", "password": "password123"})
    assert r.status_code == 409


def test_posting_requires_login(client):
    assert post_item(client, {}).status_code == 401


def test_create_listing_with_photo(client, signup):
    h = signup("Seller", "15550000001")
    r = client.post(
        "/api/listings",
        data={"title": "Sofa", "description": "Three seater sofa", "price": "250", "category": "Decoration"},
        files={"image": ("sofa.png", PNG, "image/png")},
        headers=h,
    )
    assert r.status_code == 201, r.text
    image_url = r.json()["image_url"]
    assert image_url.endswith(".png")
    assert client.get(image_url).status_code == 200


def test_blank_price_means_ask_for_price(client, signup):
    h = signup("Mechanic", "15550000001")
    r = post_item(client, h, title="Brake pad replacement", description="Mobile mechanic, I come to you", price="")
    assert r.status_code == 201 and r.json()["price"] is None
    assert post_item(client, h, title="Oil change", description="Full synthetic", price="abc").status_code == 422


def test_fake_image_rejected(client, signup):
    h = signup("Seller", "15550000001")
    r = client.post(
        "/api/listings",
        data={"title": "Sofa", "description": "Three seater sofa", "price": "250", "category": "Decoration"},
        files={"image": ("x.png", b"not really a png", "image/png")},
        headers=h,
    )
    assert r.status_code == 422


def test_repost_is_blocked(client, signup):
    h = signup("Seller", "15550000001")
    first = post_item(client, h).json()
    r = post_item(client, h, title="BLUE BICYCLE!!", description="good condition 26 inch wheels")
    assert r.status_code == 409
    assert r.json()["detail"]["duplicate_id"] == first["id"]

    # A different seller can list a similar item.
    other = signup("Other", "15550000002")
    assert post_item(client, other).status_code == 201


def test_bump_cooldown_for_free_members(client, signup):
    h = signup("Seller", "15550000001")
    item = post_item(client, h).json()
    assert client.post(f"/api/listings/{item['id']}/bump", headers=h).status_code == 429

    backdate(item["id"], config.FREE_BUMP_DAYS)
    r = client.post(f"/api/listings/{item['id']}/bump", headers=h)
    assert r.status_code == 200
    assert r.json()["can_bump"] is False


def test_free_listing_limit(client, signup):
    h = signup("Seller", "15550000001")
    items = ["Microwave oven", "Leather jacket", "Baby stroller", "Gaming laptop", "Garden hose", "Spare tyre"]
    for title in items[: config.FREE_MAX_ACTIVE]:
        assert post_item(client, h, title=title, description=f"{title} for sale").status_code == 201
    assert post_item(client, h, title="One too many", description="Something else entirely").status_code == 403


def test_premium_listings_show_first(client, signup):
    admin = signup("Admin", "15550000001")
    free = signup("Free", "15550000002")
    paid = signup("Paid", "15550000003")

    paid_item = post_item(client, paid, title="Premium lamp", description="Brass desk lamp").json()
    post_item(client, free, title="Free chair", description="Wooden kitchen chair")  # newer, but not premium

    paid_user_id = client.get("/api/me", headers=paid).json()["user"]["id"]
    r = client.post(f"/api/admin/users/{paid_user_id}/premium", json={"days": 30}, headers=admin)
    assert r.status_code == 200 and r.json()["is_premium"]

    items = client.get("/api/listings").json()["items"]
    assert [i["title"] for i in items] == ["Premium lamp", "Free chair"]
    assert items[0]["featured"] is True

    # Premium members can bump daily and have no listing limit.
    backdate(paid_item["id"], config.PREMIUM_BUMP_DAYS)
    assert client.post(f"/api/listings/{paid_item['id']}/bump", headers=paid).status_code == 200
    assert client.get("/api/me", headers=paid).json()["max_active_listings"] is None


def test_admin_only_routes(client, signup):
    signup("Admin", "15550000001")
    member = signup("Member", "15550000002")
    assert client.get("/api/admin/users", headers=member).status_code == 403


def test_sold_and_expired_listings_hidden(client, signup):
    h = signup("Seller", "15550000001")
    sold = post_item(client, h, title="Old TV", description="Works fine, 40 inch").json()
    expired = post_item(client, h, title="Desk", description="Small study desk").json()
    client.post(f"/api/listings/{sold['id']}/sold", headers=h)
    with SessionLocal() as db:
        db.get(Listing, expired["id"]).expires_at = utcnow() - timedelta(minutes=1)
        db.commit()

    assert client.get("/api/listings").json()["total"] == 0
    states = {i["title"]: i["state"] for i in client.get("/api/my/listings", headers=h).json()}
    assert states == {"Old TV": "sold", "Desk": "expired"}


def test_only_owner_can_edit(client, signup):
    owner = signup("Owner", "15550000001")
    other = signup("Other", "15550000002")
    item = post_item(client, owner).json()
    form = {"title": "Hacked", "description": "changed text", "price": "1", "category": "Other"}
    assert client.put(f"/api/listings/{item['id']}", data=form, headers=other).status_code == 403
    r = client.put(f"/api/listings/{item['id']}", data={**form, "title": "Red bicycle"}, headers=owner)
    assert r.status_code == 200 and r.json()["title"] == "Red bicycle"


def test_group_list_verifies_members(client, signup):
    admin = signup("Admin", "15550000001")
    member = signup("Member", "+44 7700 900123")
    signup("Stranger", "15550000009")

    # Pasted from WhatsApp: a mix of formats, one per line, plus an exported-chat line.
    pasted = "+44 7700 900123\n+1 (555) 000-0001\n12/21/26, 8:01 PM - +234 803 123 4567: hello all"
    r = client.post("/api/admin/group-numbers", json={"text": pasted}, headers=admin).json()
    assert r["numbers_found"] == 3 and r["total_numbers"] == 3
    assert sorted(r["newly_verified"]) == ["Admin", "Member"]
    assert client.get("/api/me", headers=member).json()["user"]["is_verified"] is True

    # Someone on the list who joins later is verified straight away.
    late = signup("Late Joiner", "2348031234567")
    assert client.get("/api/me", headers=late).json()["user"]["is_verified"] is True

    unverified = client.get("/api/admin/users?unverified=true", headers=admin).json()
    assert [u["name"] for u in unverified] == ["Stranger"]

    # Badge shows on listings, and admins can verify by hand.
    item = post_item(client, member).json()
    assert item["seller"]["is_verified"] is True
    stranger_id = unverified[0]["id"]
    assert client.post(f"/api/admin/users/{stranger_id}/verify", headers=admin).json()["is_verified"]
    assert not client.post(f"/api/admin/users/{stranger_id}/unverify", headers=admin).json()["is_verified"]
    assert client.get("/api/admin/summary", headers=admin).json()["verified"] == 3


def test_seller_reviews(client, signup):
    admin = signup("Admin", "15550000001")
    seller = signup("Caterer", "15550000002")
    buyer = signup("Buyer", "15550000003")
    item = post_item(client, seller, title="Party jollof", description="Trays for events").json()
    seller_id = item["seller"]["id"]
    assert item["seller"]["rating_avg"] is None and item["seller"]["rating_count"] == 0

    # Can't review yourself; must be logged in; rating must be 1-5.
    assert client.post(f"/api/sellers/{seller_id}/reviews", json={"rating": 5}, headers=seller).status_code == 400
    assert client.post(f"/api/sellers/{seller_id}/reviews", json={"rating": 5}).status_code == 401
    assert client.post(f"/api/sellers/{seller_id}/reviews", json={"rating": 6}, headers=buyer).status_code == 422

    client.post(f"/api/sellers/{seller_id}/reviews", json={"rating": 2, "comment": "Late"}, headers=buyer)
    # Writing again replaces the earlier review instead of adding a second one.
    r = client.post(f"/api/sellers/{seller_id}/reviews", json={"rating": 5, "comment": "Delicious!"}, headers=buyer)
    assert r.status_code == 200
    client.post(f"/api/sellers/{seller_id}/reviews", json={"rating": 4}, headers=admin)

    data = client.get(f"/api/sellers/{seller_id}/reviews").json()
    assert data["seller"]["rating_count"] == 2 and data["seller"]["rating_avg"] == 4.5
    assert [rv["comment"] for rv in data["reviews"]] == ["", "Delicious!"]
    assert client.get(f"/api/listings/{item['id']}").json()["seller"]["rating_avg"] == 4.5

    # Only the author or an admin can delete a review.
    buyer_review = data["reviews"][1]["id"]
    assert client.delete(f"/api/reviews/{buyer_review}", headers=seller).status_code == 403
    assert client.delete(f"/api/reviews/{buyer_review}", headers=admin).status_code == 204
    assert client.get(f"/api/sellers/{seller_id}/reviews").json()["seller"]["rating_avg"] == 4.0


def test_digest_lists_featured_and_new(client, signup):
    admin = signup("Admin", "15550000001")
    post_item(client, admin, title="Rice cooker", description="Barely used rice cooker")
    text = client.get("/api/admin/digest", headers=admin).json()["text"]
    assert "Rice cooker" in text and "?listing=" in text
