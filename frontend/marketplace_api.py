"""Small client for the marketplace FastAPI backend."""

from typing import Any

import httpx


class ApiError(Exception):
    def __init__(self, status: int, detail: Any):
        self.status = status
        self.data = detail if isinstance(detail, dict) else {}
        if isinstance(detail, dict):
            message = detail.get("message", str(detail))
        elif isinstance(detail, list):  # FastAPI's own validation errors
            message = "; ".join(str(d.get("msg", d)) for d in detail)
        else:
            message = str(detail)
        super().__init__(message)
        self.message = message


class Api:
    def __init__(self, base_url: str, token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.token = token

    def _request(self, method: str, path: str, **kwargs) -> Any:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            r = httpx.request(method, self.base_url + path, headers=headers, timeout=20, **kwargs)
        except httpx.HTTPError as exc:
            raise ApiError(503, f"Can't reach the marketplace server ({exc.__class__.__name__}).")
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise ApiError(r.status_code, detail)
        return r.json() if r.content else None

    def image(self, path: str) -> bytes | None:
        """Download a listing photo (served by the API under /uploads)."""
        try:
            r = httpx.get(self.base_url + path, timeout=20)
            r.raise_for_status()
        except httpx.HTTPError:
            return None
        return r.content

    # accounts
    def site(self):
        return self._request("GET", "/api/site")

    def register(self, name: str, phone: str, password: str):
        return self._request("POST", "/api/auth/register", json={"name": name, "phone": phone, "password": password})

    def login(self, phone: str, password: str):
        return self._request("POST", "/api/auth/login", json={"phone": phone, "password": password})

    def me(self):
        return self._request("GET", "/api/me")

    # listings
    def listings(self, q: str = "", category: str = "", page: int = 1, page_size: int = 20):
        params = {"q": q, "category": category, "page": page, "page_size": page_size}
        return self._request("GET", "/api/listings", params=params)

    def listing(self, listing_id: int):
        return self._request("GET", f"/api/listings/{listing_id}")

    def my_listings(self):
        return self._request("GET", "/api/my/listings")

    def create_listing(self, fields: dict, photo=None):
        return self._request("POST", "/api/listings", data=fields, files=_photo(photo))

    def update_listing(self, listing_id: int, fields: dict, photo=None):
        return self._request("PUT", f"/api/listings/{listing_id}", data=fields, files=_photo(photo))

    def bump(self, listing_id: int):
        return self._request("POST", f"/api/listings/{listing_id}/bump")

    def mark_sold(self, listing_id: int):
        return self._request("POST", f"/api/listings/{listing_id}/sold")

    def delete_listing(self, listing_id: int):
        return self._request("DELETE", f"/api/listings/{listing_id}")

    # reviews
    def seller_reviews(self, seller_id: int):
        return self._request("GET", f"/api/sellers/{seller_id}/reviews")

    def review_seller(self, seller_id: int, rating: int, comment: str):
        return self._request("POST", f"/api/sellers/{seller_id}/reviews", json={"rating": rating, "comment": comment})

    def delete_review(self, review_id: int):
        return self._request("DELETE", f"/api/reviews/{review_id}")

    # admin
    def summary(self):
        return self._request("GET", "/api/admin/summary")

    def users(self, q: str = "", unverified: bool = False):
        return self._request("GET", "/api/admin/users", params={"q": q, "unverified": unverified})

    def verify(self, user_id: int):
        return self._request("POST", f"/api/admin/users/{user_id}/verify")

    def unverify(self, user_id: int):
        return self._request("POST", f"/api/admin/users/{user_id}/unverify")

    def import_group_numbers(self, text: str):
        return self._request("POST", "/api/admin/group-numbers", json={"text": text})

    def grant_premium(self, user_id: int, days: int):
        return self._request("POST", f"/api/admin/users/{user_id}/premium", json={"days": days})

    def revoke_premium(self, user_id: int):
        return self._request("POST", f"/api/admin/users/{user_id}/revoke")

    def digest(self):
        return self._request("GET", "/api/admin/digest")["text"]


def _photo(photo) -> dict | None:
    """Turn a Streamlit UploadedFile into an httpx multipart file."""
    if photo is None:
        return None
    return {"image": (photo.name, photo.getvalue(), photo.type)}
