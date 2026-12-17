"""Central Rainsoft-Book fulfillment. Inactive until explicit production enablement.
No changes to booking payments or old UFO/Die Ader routes.
"""
import json
import os
import sqlite3
import time
import urllib.parse
import urllib.error
from flask import Blueprint, jsonify, request
from ufo_fulfillment import signature_ok, send, systeme, upsert_contact, RE_EMAIL, RE_SESSION

bp = Blueprint("rainsoft_books_fulfillment", __name__)
COURSE_ID = 703718
# Verified individual payment-link, price and protected module mappings.
CATALOG = {
    "plink_1UnlaJICCKa4PPf7SqxvAuKw": {
        "slug": "griechenland-2027",
        "price": "price_1UnlZKICCKa4PPf70yrASieD",
        "amount": 990,
        "modules": [
            2883835,
            2883908,
            2883909,
            2883911,
            2883912,
            2883914,
            2883916,
            2883920,
            2883921,
            2883922
        ]
    },
    "plink_1Unla9ICCKa4PPf7IzfgW6rt": {
        "slug": "ungarn-2027",
        "price": "price_1UnlZCICCKa4PPf7iCYW5Osp",
        "amount": 990,
        "modules": [
            2884318,
            2884319,
            2884320,
            2884323,
            2884325,
            2884327,
            2884329
        ]
    },
    "plink_1UnlaEICCKa4PPf7vpNn44dn": {
        "slug": "bulgarien",
        "price": "price_1UnlZGICCKa4PPf7VfFSc5UQ",
        "amount": 990,
        "modules": [
            2889297
        ]
    },
    "plink_1UnlaQICCKa4PPf74fbZUos9": {
        "slug": "bali",
        "price": "price_1UnlZRICCKa4PPf7DelvuPFK",
        "amount": 990,
        "modules": [
            2889533
        ]
    },
    "plink_1UnlacICCKa4PPf7Uv8VTIyG": {
        "slug": "45-jahre",
        "price": "price_1UnlZVICCKa4PPf7h2qdbcZg",
        "amount": 990,
        "modules": [
            2889941
        ]
    },
    "plink_1UnlaWICCKa4PPf703ZbMFVC": {
        "slug": "die-stadt-darunter",
        "price": "price_1UnlZOICCKa4PPf7EOy6IlgD",
        "amount": 990,
        "modules": [
            2891115
        ]
    },
    "plink_1UnlaoICCKa4PPf7KFOatcLn": {
        "slug": "unter-uns",
        "price": "price_1UnlZYICCKa4PPf7QdAvjogL",
        "amount": 990,
        "modules": [
            2891182
        ]
    },
    "plink_1UnlajICCKa4PPf7DillReJJ": {
        "slug": "die-ader",
        "price": "price_1UnlZdICCKa4PPf7ql9lrrya",
        "amount": 990,
        "modules": [
            2891397
        ]
    },
    "plink_1UnlasICCKa4PPf7ARO4qkbC": {
        "slug": "ufo",
        "price": "price_1UnlZgICCKa4PPf7wiZpq1XC",
        "amount": 990,
        "modules": [
            2893054
        ]
    },
    "plink_1UniWeICCKa4PPf7xtJ78lFz": {
        "slug": "unter-druck",
        "price": "price_1UniSnICCKa4PPf7txv69UDE",
        "amount": 990,
        "modules": [
            2993602
        ]
    }
}
SUCCESS = {"checkout.session.completed", "checkout.session.async_payment_succeeded"}


def configured():
    return (os.getenv("RAINSOFT_BOOK_FULFILLMENT_ENABLED") == "true"
            and os.getenv("STRIPE_RAINSOFT_BOOK_KEY", "").startswith(("rk_live_", "sk_live_"))
            and os.getenv("STRIPE_RAINSOFT_BOOK_WEBHOOK_SECRET", "").startswith("whsec_")
            and bool(os.getenv("SYSTEME_UFO_API_KEY")))


def stripe(path):
    return send("GET", "https://api.stripe.com/v1/" + path,
                {"Authorization": "Bearer " + os.environ["STRIPE_RAINSOFT_BOOK_KEY"],
                 "Stripe-Version": "2025-11-17.clover"})


def validate(session_id):
    """Return canonical buyer and allowlisted book, or None for irrelevant/unpaid."""
    if not isinstance(session_id, str) or not RE_SESSION.fullmatch(session_id) or not session_id.startswith("cs_live_"):
        return None
    sid = urllib.parse.quote(session_id, safe="")
    session = stripe("checkout/sessions/" + sid)
    book = CATALOG.get(session.get("payment_link"))
    if not book or not (session.get("id") == session_id
            and session.get("livemode") is True
            and session.get("mode") == "payment"
            and session.get("status") == "complete"
            and session.get("payment_status") == "paid"
            and session.get("currency") == "eur"
            and session.get("amount_total") == book["amount"]):
        return None
    items = stripe("checkout/sessions/" + sid + "/line_items?limit=20")
    lines = items.get("data")
    if not isinstance(lines, list) or len(lines) != 1 or items.get("has_more") is not False:
        return None
    line = lines[0]
    price = line.get("price") or {}
    if not (isinstance(price, dict) and price.get("id") == book["price"]
            and line.get("quantity") == 1 and line.get("currency") == "eur"
            and line.get("amount_total") == book["amount"]):
        return None
    intent_id = session.get("payment_intent")
    if not isinstance(intent_id, str) or not intent_id.startswith("pi_"):
        return None
    intent = stripe("payment_intents/" + urllib.parse.quote(intent_id, safe="") + "?expand[]=latest_charge")
    charge = intent.get("latest_charge")
    if not (intent.get("status") == "succeeded"
            and intent.get("amount_received") == book["amount"]
            and intent.get("currency") == "eur" and isinstance(charge, dict)
            and charge.get("paid") is True and charge.get("refunded") is False
            and charge.get("amount_refunded") == 0 and charge.get("disputed") is False):
        return None
    email = ((session.get("customer_details") or {}).get("email") or "").strip().lower()
    if not RE_EMAIL.fullmatch(email) or len(email) > 254:
        return None
    return email, book


def resource_id(value):
    if isinstance(value, dict):
        value = value.get("id")
    if type(value) is not int or value <= 0:
        raise RuntimeError("Unknown enrollment identifier schema")
    return value


def get_enrollments(contact_id):
    """Resolve documented enrollment identity; modules are not included in the public API."""
    found = []
    cursor = None
    for _ in range(50):
        query = {"course": COURSE_ID, "contact": contact_id, "limit": 100}
        if cursor:
            query["startingAfter"] = cursor
        result = systeme("GET", "/school/enrollments?" + urllib.parse.urlencode(query))
        rows = result.get("items")
        if not isinstance(rows, list) or type(result.get("hasMore")) is not bool:
            raise RuntimeError("Unverified enrollment response schema")
        for row in rows:
            if not isinstance(row, dict):
                raise RuntimeError("Invalid enrollment row")
            cid = resource_id(row.get("contactId", row.get("contact")))
            course = resource_id(row.get("courseId", row.get("course")))
            if cid == contact_id and course == COURSE_ID:
                found.append(row)
        if not result["hasMore"]:
            return found
        if not rows:
            break
        new_cursor = resource_id(rows[-1].get("id"))
        if new_cursor == cursor:
            break
        cursor = new_cursor
    raise RuntimeError("Unfinished enrollment lookup")


def existing_modules(rows):
    if len(rows) > 1:
        raise RuntimeError("Multiple course enrollments require verification")
    if not rows:
        return set(), False
    row = rows[0]
    if row.get("active") is not True:
        raise RuntimeError("Inactive or unverified enrollment")
    access = row.get("accessType")
    if access == "full_access":
        return set(), True
    if access != "partial_access" or not isinstance(row.get("modules"), list):
        raise RuntimeError("Cannot safely preserve previous access")
    return {resource_id(x) for x in row["modules"]}, False


def confirm_enrollment(row, contact_id, expected_id):
    """Validate the documented enrollment response (it does not expose modules)."""
    if not isinstance(row, dict) or resource_id(row.get("id")) != expected_id:
        raise RuntimeError("Unexpected enrollment ID")
    if (resource_id(row.get("contactId", row.get("contact"))) != contact_id
            or resource_id(row.get("courseId", row.get("course"))) != COURSE_ID
            or row.get("active") is not True
            or row.get("accessType") != "partial_access"):
        raise RuntimeError("Enrollment identity or partial-access state mismatch")


def grant(email, modules):
    contact_id = upsert_contact(email)
    required = {resource_id(x) for x in modules}
    if not required:
        raise RuntimeError("No modules specified")
    prior_rows = get_enrollments(contact_id)
    if prior_rows:
        # The public API currently does not return the modules of an enrollment.
        # Do not overwrite or delete an existing reader's access. An operator
        # must review a new purchase by an already enrolled partial-access reader.
        prior, full = existing_modules(prior_rows)
        if full or required.issubset(prior):
            return
        raise RuntimeError("Existing reader: additional-module grant needs verified API update")
    result = systeme("POST", "/school/courses/" + str(COURSE_ID) + "/enrollments",
                     {"contactId": contact_id, "accessType": "partial_access", "modules": sorted(required)})
    if not isinstance(result, dict):
        raise RuntimeError("Enrollment creation not confirmed")
    enrollment_id = resource_id(result.get("id"))
    confirm_enrollment(result, contact_id, enrollment_id)
    after = get_enrollments(contact_id)
    if len(after) != 1:
        raise RuntimeError("Enrollment read-back mismatch")
    confirm_enrollment(after[0], contact_id, enrollment_id)
    # The documented GET/POST response omits modules. If a later API version
    # returns them, validate them too. The allowlisted module request itself
    # was independently verified by the owner in the protected reader.
    for row in (result, after[0]):
        if "modules" in row:
            if not isinstance(row["modules"], list) or {resource_id(x) for x in row["modules"]} != required:
                raise RuntimeError("Enrollment module read-back mismatch")


def db_connect():
    filename = os.getenv("RAINSOFT_BOOK_FULFILLMENT_DB", "/data/rainsoft-book-fulfillment.sqlite3")
    os.makedirs(os.path.dirname(os.path.abspath(filename)), exist_ok=True)
    db = sqlite3.connect(filename, timeout=30, isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS fulfilled (session_id TEXT PRIMARY KEY, slug TEXT NOT NULL, state TEXT NOT NULL, updated INTEGER NOT NULL)")
    return db


@bp.get("/integrations/books/health")
def health():
    return jsonify(service="rainsoft-book-fulfillment", configured=configured(),
                   catalog_size=len(CATALOG), end_to_end_tested=False)


@bp.post("/integrations/books/stripe-webhook")
def webhook():
    if not configured():
        return "", 503
    if request.content_length is None or request.content_length > 131072:
        return "", 413
    raw = request.get_data()
    secret = os.environ["STRIPE_RAINSOFT_BOOK_WEBHOOK_SECRET"]
    if not signature_ok(raw, request.headers.get("Stripe-Signature", ""), secret):
        return "", 400
    try:
        event = json.loads(raw)
        if not isinstance(event, dict):
            return "", 400
        if event.get("type") not in SUCCESS:
            return "", 200
        obj = (event.get("data") or {}).get("object") or {}
        # Separate from booking and other unrelated Stripe products.
        if obj.get("payment_link") not in CATALOG:
            return "", 200
        session_id = obj.get("id")
        if not isinstance(session_id, str) or not RE_SESSION.fullmatch(session_id):
            return "", 400
        buyer = validate(session_id)
        if buyer is None:
            # Unpaid async checkout can later generate a success event.
            return "", 200
        email, book = buyer
        db = db_connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT slug,state FROM fulfilled WHERE session_id=?", (session_id,)).fetchone()
            if row:
                if row[0] != book["slug"]:
                    raise RuntimeError("Session mapping changed")
                if row[1] == "enrolled":
                    db.commit()
                    return "", 200
            db.execute("INSERT INTO fulfilled(session_id,slug,state,updated) VALUES(?,?,?,?) "
                       "ON CONFLICT(session_id) DO UPDATE SET updated=excluded.updated",
                       (session_id, book["slug"], "pending", int(time.time())))
            grant(email, book["modules"])
            db.execute("UPDATE fulfilled SET state='enrolled',updated=? WHERE session_id=?",
                       (int(time.time()), session_id))
            db.commit()
            return "", 200
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception:
        # Never log email, tokens or payment payload. Stripe retries non-2xx.
        return "", 503
