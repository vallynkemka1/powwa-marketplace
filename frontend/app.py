"""Streamlit front end for the community marketplace.

Run the FastAPI backend first (uvicorn app.main:app), then:
    streamlit run frontend/app.py
"""

import os
import re
from datetime import datetime, timezone
from urllib.parse import quote

import streamlit as st

from marketplace_api import Api, ApiError

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
PAGE_SIZE = 20

st.set_page_config(page_title=os.getenv("SITE_NAME", "POWWA Marketplace"), page_icon="🛒", layout="wide")


# ---------- helpers ----------

def api() -> Api:
    return Api(API_URL, st.session_state.get("token"))


@st.cache_data(ttl=300, show_spinner=False)
def site() -> dict:
    return Api(API_URL).site()


def me() -> dict | None:
    """Current member plus plan details, refreshed on every run."""
    return st.session_state.get("me")


def log_in(auth: dict) -> None:
    st.session_state.token = auth["token"]
    st.session_state.me = api().me()


def log_out() -> None:
    for key in ("token", "me"):
        st.session_state.pop(key, None)


def flash(message: str, kind: str = "success") -> None:
    st.session_state["_flash"] = (kind, message)


def show_flash() -> None:
    if "_flash" in st.session_state:
        kind, message = st.session_state.pop("_flash")
        getattr(st, kind)(message)


def esc(text: str) -> str:
    """Escape member-written text so it displays literally in markdown."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~$])", r"\\\1", text)


def money(value: float | None) -> str:
    if value is None:
        return "Ask for price"
    if not value:
        return "Free"
    amount = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"
    return f"{site()['currency']}{amount}"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _span(seconds: float) -> str:
    seconds = int(abs(seconds))
    if seconds < 3600:
        return f"{max(seconds // 60, 1)} min"
    if seconds < 86400:
        return f"{seconds // 3600} h"
    return f"{seconds // 86400} days"


def ago(ts: str) -> str:
    seconds = (_utcnow() - datetime.fromisoformat(ts)).total_seconds()
    return "just now" if seconds < 60 else f"{_span(seconds)} ago"


def until(ts: str) -> str:
    return f"in {_span((datetime.fromisoformat(ts) - _utcnow()).total_seconds())}"


def rating_label(seller: dict) -> str:
    if not seller["rating_count"]:
        return "No reviews yet"
    plural = "review" if seller["rating_count"] == 1 else "reviews"
    return f"★ {seller['rating_avg']:.1f} ({seller['rating_count']} {plural})"


def stars(rating: int) -> str:
    return "★" * rating + "☆" * (5 - rating)


def listing_link(listing_id: int) -> str:
    return f"{site()['frontend_url']}/?listing={listing_id}"


@st.cache_data(ttl=3600, max_entries=500, show_spinner=False)
def image_bytes(path: str) -> bytes | None:
    # Photos are fetched here rather than by the browser, so the API never has to be public.
    # Photo file names are unique and never reused, so caching them is safe.
    return Api(API_URL).image(path)


def photo(item: dict) -> None:
    data = image_bytes(item["image_url"]) if item["image_url"] else None
    if data:
        st.image(data, width="stretch")
    else:
        st.markdown("<div style='font-size:3rem;text-align:center'>📦</div>", unsafe_allow_html=True)


# ---------- browse ----------

def listing_card(item: dict) -> None:
    with st.container(border=True):
        photo(item)
        badges = []
        if item["featured"]:
            badges.append(":orange[**⭐ Featured**]")
        if item["seller"]["is_verified"]:
            badges.append(":green[**✓ Verified**]")
        if badges:
            st.markdown(" ".join(badges))
        st.markdown(f"**{esc(item['title'])}**")
        st.markdown(f"### {money(item['price'])}")
        st.caption(f"{item['category']} · {ago(item['bumped_at'])}  \n{rating_label(item['seller'])}")
        if st.button("View", key=f"view-{item['id']}", width="stretch"):
            st.query_params["listing"] = str(item["id"])
            st.rerun()


def listing_detail(listing_id: str) -> None:
    if st.button("← Back to all items"):
        del st.query_params["listing"]
        st.rerun()
    try:
        item = api().listing(int(listing_id))
    except (ApiError, ValueError):
        st.error("That listing doesn't exist any more.")
        return

    left, right = st.columns([1, 1], gap="large")
    with left:
        photo(item)
    with right:
        if item["featured"]:
            st.markdown(":orange[**⭐ Featured seller**]")
        st.header(esc(item["title"]))
        st.subheader(money(item["price"]))
        st.caption(f"Sold by {esc(item['seller']['name'])} · {item['category']} · posted {ago(item['bumped_at'])}")
        st.markdown(f"**{rating_label(item['seller'])}**")
        if item["seller"]["is_verified"]:
            st.markdown(":green[**✓ Verified POWWA group member**]")
        else:
            st.caption("⚠️ This seller's number hasn't been confirmed as a POWWA group member yet.")
        if item["state"] != "active":
            st.warning(f"This item is {item['state']}.")
        st.markdown(esc(item["description"]).replace("\n", "  \n"))

        link = listing_link(item["id"])
        ask = f"Hi {item['seller']['name']}, is this still available? {item['title']} — {link}"
        share = f"{item['title']} — {money(item['price'])}\n{link}"
        st.link_button(
            "💬 Message seller on WhatsApp",
            f"https://wa.me/{item['seller']['phone']}?text={quote(ask)}",
            type="primary",
            width="stretch",
        )
        st.link_button("📤 Share to WhatsApp", f"https://wa.me/?text={quote(share)}", width="stretch")

    st.divider()
    seller_reviews_section(item["seller"])


def seller_reviews_section(seller: dict) -> None:
    st.subheader(f"Reviews of {esc(seller['name'])}")
    try:
        data = api().seller_reviews(seller["id"])
    except ApiError as exc:
        st.error(exc.message)
        return
    viewer = me()["user"] if me() else None
    reviews = data["reviews"]
    if reviews:
        st.markdown(f"**{rating_label(data['seller'])}**")

    if viewer is None:
        st.caption("Log in to review this seller.")
    elif viewer["id"] != seller["id"]:
        mine = next((r for r in reviews if r["reviewer_id"] == viewer["id"]), None)
        with st.expander("✏️ Edit your review" if mine else "⭐ Review this seller", expanded=not reviews):
            with st.form(f"review-{seller['id']}"):
                rating = st.radio(
                    "Your rating", [5, 4, 3, 2, 1], horizontal=True, format_func=stars,
                    index=[5, 4, 3, 2, 1].index(mine["rating"]) if mine else 0,
                )
                comment = st.text_area(
                    "Comment (optional)", value=mine["comment"] if mine else "", max_chars=1000,
                    placeholder="How was the food / service? Was the seller on time and easy to deal with?",
                )
                if st.form_submit_button("Save review", type="primary"):
                    try:
                        api().review_seller(seller["id"], rating, comment)
                        flash("Thanks — your review is posted.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(exc.message)

    if not reviews:
        st.caption("No reviews yet. Bought from this seller? Be the first to review them.")
    for review in reviews:
        with st.container(border=True):
            badge = " :green[✓]" if review["reviewer_verified"] else ""
            st.markdown(f"{stars(review['rating'])} · **{esc(review['reviewer_name'])}**{badge}")
            st.caption(ago(review["created_at"]))
            if review["comment"]:
                st.markdown(esc(review["comment"]).replace("\n", "  \n"))
            if viewer and (viewer["id"] == review["reviewer_id"] or viewer["is_admin"]):
                if st.button("Delete review", key=f"del-review-{review['id']}"):
                    api().delete_review(review["id"])
                    flash("Review deleted.")
                    st.rerun()


def browse_page() -> None:
    show_flash()
    if "listing" in st.query_params:
        listing_detail(st.query_params["listing"])
        return

    info = site()
    st.title(f"🛒 {info['site_name']}")
    st.caption(info["tagline"])
    search_col, category_col = st.columns([3, 1])
    q = search_col.text_input("Search", placeholder="Search items…", label_visibility="collapsed")
    category = category_col.selectbox(
        "Category", ["All categories", *info["categories"]], label_visibility="collapsed"
    )
    category = "" if category == "All categories" else category

    # Go back to page 1 whenever the search changes.
    if st.session_state.get("_filters") != (q, category):
        st.session_state["_filters"] = (q, category)
        st.session_state["page"] = 1
    page = st.session_state["page"]

    try:
        data = api().listings(q=q, category=category, page=page, page_size=PAGE_SIZE)
    except ApiError as exc:
        st.error(exc.message)
        return

    if not data["items"]:
        st.info("No items found." if q or category else "Nothing for sale yet — be the first to post!")
        return

    st.caption(f"{data['total']} items · ⭐ Featured items are from Premium members")
    for start in range(0, len(data["items"]), 4):
        for col, item in zip(st.columns(4), data["items"][start : start + 4]):
            with col:
                listing_card(item)

    pages = max(1, -(-data["total"] // PAGE_SIZE))
    if pages > 1:
        prev_col, label_col, next_col = st.columns([1, 2, 1])
        if prev_col.button("← Previous", disabled=page <= 1, width="stretch"):
            st.session_state.page -= 1
            st.rerun()
        label_col.markdown(f"<p style='text-align:center'>Page {page} of {pages}</p>", unsafe_allow_html=True)
        if next_col.button("Next →", disabled=page >= pages, width="stretch"):
            st.session_state.page += 1
            st.rerun()


# ---------- selling ----------

def listing_fields(prefix: str, item: dict | None = None) -> dict:
    """Shared inputs for the new-listing and edit forms."""
    categories = site()["categories"]
    item = item or {}
    title = st.text_input("Title", value=item.get("title", ""), max_chars=120, key=f"{prefix}-title")
    category = st.selectbox(
        "Category", categories, key=f"{prefix}-cat",
        index=categories.index(item["category"]) if item.get("category") in categories else 0,
    )
    description = st.text_area(
        "Description", value=item.get("description", ""), max_chars=2000, key=f"{prefix}-desc",
        placeholder="What's included, area you serve, condition, pickup/delivery, availability…",
    )
    current = item.get("price")
    price = st.text_input(
        f"Price ({site()['currency']})",
        value="" if current is None else f"{current:g}",
        key=f"{prefix}-price",
        placeholder="e.g. 25 — leave blank for 'Ask for price', 0 for free",
        help="Services that depend on the job (repairs, catering, moving…) can leave this blank.",
    )
    return {"title": title, "description": description, "price": price, "category": category}


def sell_page() -> None:
    show_flash()
    st.title("Sell an item")
    plan = me()
    if plan["max_active_listings"] is not None and plan["active_listings"] >= plan["max_active_listings"]:
        st.warning(
            f"You have {plan['active_listings']} active listings, the limit for free members. "
            "Mark something as sold on **My listings**, or go **Premium** for unlimited listings."
        )
        return

    version = st.session_state.setdefault("sell_form", 0)
    with st.form(f"sell-{version}"):
        fields = listing_fields(f"new{version}")
        upload = st.file_uploader("Photo (optional)", type=["jpg", "jpeg", "png", "webp"])
        submitted = st.form_submit_button("Post item", type="primary")

    if submitted:
        st.session_state.pop("duplicate_id", None)
        try:
            item = api().create_listing(fields, upload)
        except ApiError as exc:
            if exc.status == 409:
                st.session_state.duplicate_id = exc.data.get("duplicate_id")
            else:
                st.error(exc.message)
        else:
            st.session_state.sell_form += 1  # fresh empty form
            flash(f"Posted “{item['title']}”. Members can see it now.")
            st.rerun()

    duplicate_id = st.session_state.get("duplicate_id")
    if duplicate_id:
        st.warning(
            "You already have this item listed. Instead of posting it again, bump your existing "
            "listing to move it back to the top."
        )
        if st.button("⬆️ Bump my existing listing", type="primary"):
            st.session_state.pop("duplicate_id")
            try:
                api().bump(duplicate_id)
                flash("Your listing is back at the top.")
            except ApiError as exc:
                flash(exc.message, "warning")
            st.rerun()


def my_listings_page() -> None:
    show_flash()
    st.title("My listings")
    plan = me()
    if plan["user"]["is_premium"]:
        st.success(
            f"⭐ Premium until {plan['user']['premium_until'][:10]} — your items show first, "
            f"unlimited listings, bump every {plan['bump_every_days']} day(s)."
        )
    else:
        st.info(
            f"Free plan: {plan['active_listings']}/{plan['max_active_listings']} active listings, "
            f"bump every {plan['bump_every_days']} days. Go Premium to have your items always show first."
        )
    try:
        my_rating = api().seller_reviews(plan["user"]["id"])["seller"]
        st.markdown(f"**Your seller rating:** {rating_label(my_rating)}")
    except ApiError:
        pass
    if plan["user"]["is_verified"]:
        st.markdown(":green[✓ Your number is verified — buyers see a Verified badge on your items.]")
    else:
        st.caption(
            "Your number isn't verified yet. The admin checks new members against the POWWA "
            "WhatsApp group; once confirmed, your items get a ✓ Verified badge."
        )

    try:
        items = api().my_listings()
    except ApiError as exc:
        st.error(exc.message)
        return
    if not items:
        st.write("You haven't posted anything yet.")
        return

    badges = {"active": ":green[Active]", "expired": ":orange[Expired — bump to relist]", "sold": ":gray[Sold]"}
    for item in items:
        with st.container(border=True):
            img_col, info_col, action_col = st.columns([1, 3, 2])
            with img_col:
                photo(item)
            with info_col:
                st.markdown(f"**{esc(item['title'])}** — {money(item['price'])}")
                st.markdown(badges[item["state"]])
                st.caption(f"Posted {ago(item['created_at'])} · last bumped {ago(item['bumped_at'])}")
            with action_col:
                listing_actions(item)
            if item["state"] != "sold":
                with st.expander("Edit"):
                    with st.form(f"edit-{item['id']}"):
                        fields = listing_fields(f"edit{item['id']}", item)
                        upload = st.file_uploader("Replace photo", type=["jpg", "jpeg", "png", "webp"])
                        if st.form_submit_button("Save changes"):
                            try:
                                api().update_listing(item["id"], fields, upload)
                                flash("Listing updated.")
                                st.rerun()
                            except ApiError as exc:
                                st.error(exc.message)


def listing_actions(item: dict) -> None:
    lid = item["id"]
    if item["state"] != "sold":
        help_text = None if item["can_bump"] else f"You can bump again {until(item['next_bump_at'])}"
        if st.button("⬆️ Bump to top", key=f"bump-{lid}", disabled=not item["can_bump"], help=help_text, width="stretch"):
            try:
                api().bump(lid)
                flash("Bumped to the top of the list.")
            except ApiError as exc:
                flash(exc.message, "warning")
            st.rerun()
        if not item["can_bump"]:
            st.caption(f"Next bump {until(item['next_bump_at'])}")
        if st.button("✅ Mark as sold", key=f"sold-{lid}", width="stretch"):
            api().mark_sold(lid)
            flash("Marked as sold — it's off the list now.")
            st.rerun()
    with st.popover("🗑️ Delete", width="stretch"):
        st.write("Delete this listing for good?")
        if st.button("Yes, delete", key=f"del-{lid}", type="primary"):
            api().delete_listing(lid)
            flash("Listing deleted.")
            st.rerun()


# ---------- premium ----------

def premium_page() -> None:
    info = site()
    st.title("⭐ Go Premium")
    plan = me()
    if plan and plan["user"]["is_premium"]:
        st.success(f"You're Premium until {plan['user']['premium_until'][:10]}. Thank you!")

    st.markdown(
        f"""
**{info['currency']}{info['premium_price']}** gets you:

- **Your items always show first** in the marketplace, with a ⭐ Featured badge
- **Featured in the daily WhatsApp digest** posted to the group
- **Unlimited active listings** (free members: {info['free_max_active']})
- **Bump every {info['premium_bump_days']} day** (free members: every {info['free_bump_days']} days)
"""
    )
    st.subheader("How to pay")
    st.write(info["payment_instructions"])
    if not plan:
        st.caption("You'll need an account first — use **Log in / Join** in the sidebar.")


# ---------- admin ----------

def admin_page() -> None:
    show_flash()
    st.title("Admin")
    try:
        stats = api().summary()
    except ApiError as exc:
        st.error(exc.message)
        return
    cols = st.columns(4)
    cols[0].metric("Members", stats["members"])
    cols[1].metric("Verified", stats["verified"])
    cols[2].metric("Premium", stats["premium"])
    cols[3].metric("Group numbers on file", stats["group_numbers"])

    digest_tab, verify_tab, members_tab = st.tabs(
        ["📣 Daily WhatsApp digest", "✅ Verify members", "👥 Members & Premium"]
    )

    with verify_tab:
        verify_members()

    with digest_tab:
        st.write("Copy this into the WhatsApp group once a day (copy button is top-right of the box).")
        try:
            text = api().digest()
        except ApiError as exc:
            st.error(exc.message)
        else:
            st.code(text, language=None, wrap_lines=True)
            st.link_button("Open in WhatsApp", f"https://wa.me/?text={quote(text)}")

    with members_tab:
        q = st.text_input("Find a member by name or phone")
        try:
            users = api().users(q)
        except ApiError as exc:
            st.error(exc.message)
            return
        if not users:
            st.write("No members found.")
        for user in users:
            with st.container(border=True):
                info_col, verify_col, days_col, grant_col, revoke_col = st.columns(
                    [3, 1, 1, 1, 1], vertical_alignment="center"
                )
                status = f"⭐ Premium until {user['premium_until'][:10]}" if user["is_premium"] else "Free"
                verified = ":green[✓ Verified]" if user["is_verified"] else ":orange[Not verified]"
                admin = " · Admin" if user["is_admin"] else ""
                info_col.markdown(f"**{esc(user['name'])}** · +{user['phone']}  \n{status} · {verified}{admin}")
                if user["is_verified"]:
                    if verify_col.button("Unverify", key=f"unverify-{user['id']}", width="stretch"):
                        api().unverify(user["id"])
                        flash(f"{user['name']} is no longer marked as verified.")
                        st.rerun()
                elif verify_col.button("Verify", key=f"verify-{user['id']}", width="stretch"):
                    api().verify(user["id"])
                    flash(f"{user['name']} is now verified.")
                    st.rerun()
                days = days_col.number_input(
                    "Days", min_value=1, max_value=366, value=30, key=f"days-{user['id']}", label_visibility="collapsed"
                )
                if grant_col.button("Add Premium", key=f"grant-{user['id']}", type="primary", width="stretch"):
                    api().grant_premium(user["id"], int(days))
                    flash(f"Added {int(days)} days of Premium for {user['name']}.")
                    st.rerun()
                if user["is_premium"] and revoke_col.button("Remove", key=f"revoke-{user['id']}", width="stretch"):
                    api().revoke_premium(user["id"])
                    flash(f"Removed Premium from {user['name']}.")
                    st.rerun()


def verify_members() -> None:
    st.markdown(
        """
**Check members against the POWWA WhatsApp group.** Paste the group's phone numbers below —
anyone who has signed up (or signs up later) with one of these numbers gets a **✓ Verified** badge.

How to get the numbers:
- **WhatsApp Web / Desktop:** open the group → group name → *View all* members, select the list and copy it.
- **Export chat:** group → ⋮ → *More* → *Export chat* (without media), then paste the text file.
  Members saved in your contacts show as names there, so verify those by hand below.

Any format works — one per line, commas, with or without `+`, spaces or dashes.
"""
    )
    with st.form("group-numbers", clear_on_submit=True):
        text = st.text_area("Group numbers", height=180, placeholder="+1 555 123 4567\n+44 7700 900123\n…")
        if st.form_submit_button("Match numbers", type="primary"):
            try:
                result = api().import_group_numbers(text)
            except ApiError as exc:
                st.error(exc.message)
            else:
                names = ", ".join(result["newly_verified"]) or "nobody new"
                flash(
                    f"Found {result['numbers_found']} numbers ({result['numbers_added']} new, "
                    f"{result['total_numbers']} on file). Newly verified: {names}."
                )
                st.rerun()

    st.subheader("Members not verified yet")
    try:
        waiting = api().users(unverified=True)
    except ApiError as exc:
        st.error(exc.message)
        return
    if not waiting:
        st.success("Everyone who has signed up is verified.")
    for user in waiting:
        with st.container(border=True):
            info_col, chat_col, verify_col = st.columns([3, 1, 1], vertical_alignment="center")
            info_col.markdown(f"**{esc(user['name'])}** · +{user['phone']}")
            chat_col.link_button("Open chat", f"https://wa.me/{user['phone']}", width="stretch")
            if verify_col.button("Verify", key=f"wait-verify-{user['id']}", type="primary", width="stretch"):
                api().verify(user["id"])
                flash(f"{user['name']} is now verified.")
                st.rerun()


# ---------- account ----------

def account_page() -> None:
    show_flash()
    st.title("Welcome")
    login_tab, join_tab = st.tabs(["Log in", "Join"])
    with login_tab:
        with st.form("login"):
            phone = st.text_input("WhatsApp number", placeholder="+1 555 123 4567")
            password = st.text_input("Password", type="password")
            if st.form_submit_button("Log in", type="primary"):
                try:
                    log_in(api().login(phone, password))
                    flash(f"Welcome back, {me()['user']['name']}!")
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.message)
    with join_tab:
        with st.form("join"):
            name = st.text_input("Your name")
            phone = st.text_input(
                "WhatsApp number (with country code)", placeholder="+1 555 123 4567",
                help="Buyers use this to message you on WhatsApp.",
            )
            password = st.text_input("Password (8+ characters)", type="password")
            if st.form_submit_button("Create account", type="primary"):
                try:
                    log_in(api().register(name, phone, password))
                    flash("Account created — you can post items now.")
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.message)


# ---------- navigation ----------

def main() -> None:
    try:
        site()
    except ApiError as exc:
        st.error(f"{exc.message} Is the API running at {API_URL}?")
        st.stop()

    if st.session_state.get("token"):
        try:
            st.session_state.me = api().me()
        except ApiError as exc:
            if exc.status == 401:
                log_out()
                flash(exc.message, "warning")

    plan = me()
    browse = st.Page(browse_page, title="Browse", icon="🛒", default=True)
    premium = st.Page(premium_page, title="Go Premium", icon="⭐")
    if plan:
        pages = [
            browse,
            st.Page(sell_page, title="Sell an item", icon="➕"),
            st.Page(my_listings_page, title="My listings", icon="📋"),
            premium,
        ]
        if plan["user"]["is_admin"]:
            pages.append(st.Page(admin_page, title="Admin", icon="🛠️"))
    else:
        pages = [browse, st.Page(account_page, title="Log in / Join", icon="🔑"), premium]

    nav = st.navigation(pages)
    with st.sidebar:
        if plan:
            badge = "⭐ Premium" if plan["user"]["is_premium"] else "Free plan"
            st.markdown(f"**{esc(plan['user']['name'])}**  \n{badge}")
            if st.button("Log out"):
                log_out()
                st.rerun()
    nav.run()


main()
