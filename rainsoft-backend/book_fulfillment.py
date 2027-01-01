"""Central Rainsoft-Book fulfillment. Inactive until explicit production enablement.
No changes to booking payments or old UFO/Die Ader routes.
"""
import json
import os
import sqlite3
import time
import urllib.parse
import urllib.error
import urllib.request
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


def confirm_enrollment(row, contact_id, expected_id):
    """Validate the documented enrollment response (it does not expose modules)."""
    if not isinstance(row, dict) or resource_id(row.get("id")) != expected_id:
        raise RuntimeError("Unexpected enrollment ID")
    if (resource_id(row.get("contactId", row.get("contact"))) != contact_id
            or resource_id(row.get("courseId", row.get("course"))) != COURSE_ID
            or row.get("active") is not True
            or row.get("accessType") != "partial_access"):
        raise RuntimeError("Enrollment identity or partial-access state mismatch")


# Accept only explicit enrollment-duplicate messages, never a generic 422.
# The vendor has not supplied the exact production error text. Unknown
# variants remain retryable and require reconciliation rather than granting.
DUPLICATE_MESSAGES = frozenset({
    "duplicate enrollment",
    "duplicate enrollment error",
    "enrollment already exists",
    "this enrollment already exists",
    "an identical enrollment already exists",
    "identical enrollment already exists",
    "the identical enrollment already exists and is active",
})


def duplicate_enrollment(error):
    if error.code != 422:
        return False
    try:
        body = json.loads(error.read(65536))
    except (ValueError, TypeError, OSError):
        return False
    if not isinstance(body, dict):
        return False
    # Structured violations can carry other simultaneous validation errors.
    # Require exactly one explicit duplicate and no unrelated violation.
    if body.get("errors"):
        return False
    violations = body.get("violations")
    if violations is not None:
        if not isinstance(violations, list) or len(violations) != 1:
            return False
        item = violations[0]
        if not isinstance(item, dict):
            return False
        message = item.get("message")
    else:
        message = body.get("message", body.get("detail"))
    return (isinstance(message, str)
            and message.strip().rstrip(".").lower() in DUPLICATE_MESSAGES)


def canonical_modules(modules):
    result = sorted({resource_id(x) for x in modules})
    if not result:
        raise RuntimeError("No modules specified")
    return result


def post_enrollment(payload):
    base = os.getenv("SYSTEME_UFO_API_BASE", "https://api.systeme.io/api").rstrip("/")
    if base != "https://api.systeme.io/api":
        raise RuntimeError("Unexpected Systeme.io API origin")
    req = urllib.request.Request(base + "/school/courses/" + str(COURSE_ID) + "/enrollments",
        method="POST", data=json.dumps(payload).encode(),
        headers={"X-API-Key": os.environ["SYSTEME_UFO_API_KEY"],
                 "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        if response.status != 201:
            raise RuntimeError("Unexpected enrollment HTTP status")
        return json.loads(response.read(512 * 1024))


def grant(contact_id, modules):
    """Add exactly one independent, partial enrollment; never edit old rights."""
    required = canonical_modules(modules)
    try:
        result = post_enrollment({"contactId": contact_id, "accessType": "partial_access", "modules": required})
    except urllib.error.HTTPError as error:
        if duplicate_enrollment(error):
            # The API confirms the exact set is active, but GET cannot identify
            # its ID reliably. Never guess which of several IDs it is.
            return None, "duplicate_confirmed"
        raise RuntimeError("Enrollment rejected or temporarily unavailable") from None
    if not isinstance(result, dict):
        raise RuntimeError("Enrollment creation not confirmed")
    enrollment_id = resource_id(result.get("id"))
    confirm_enrollment(result, contact_id, enrollment_id)
    if "modules" in result and canonical_modules(result["modules"]) != required:
        raise RuntimeError("Enrollment module response mismatch")
    return enrollment_id, "created"


def verify_receipt(contact_id, modules, enrollment_id):
    rows = get_enrollments(contact_id)
    matched = [row for row in rows if row.get("id") == enrollment_id]
    if len(matched) != 1:
        raise RuntimeError("Recorded enrollment not uniquely visible")
    confirm_enrollment(matched[0], contact_id, enrollment_id)
    if "modules" in matched[0] and canonical_modules(matched[0]["modules"]) != modules:
        raise RuntimeError("Enrollment module read-back mismatch")


def db_connect():
    filename = os.getenv("RAINSOFT_BOOK_FULFILLMENT_DB", "/data/rainsoft-book-fulfillment.sqlite3")
    os.makedirs(os.path.dirname(os.path.abspath(filename)), exist_ok=True)
    db = sqlite3.connect(filename, timeout=30, isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS fulfilled (session_id TEXT PRIMARY KEY, slug TEXT NOT NULL, state TEXT NOT NULL, updated INTEGER NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS book_enrollment_receipts (
        session_id TEXT PRIMARY KEY, contact_id INTEGER NOT NULL,
        course_id INTEGER NOT NULL, modules_json TEXT NOT NULL,
        enrollment_id INTEGER, outcome TEXT NOT NULL,
        updated INTEGER NOT NULL)""")
    return db


def fulfill_purchase(db, session_id, email, book):
    """Keep immutable retry payload and receipts across restarts/API failures."""
    modules = canonical_modules(book["modules"])
    module_json = json.dumps(modules, separators=(",", ":"))
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT slug,state FROM fulfilled WHERE session_id=?", (session_id,)).fetchone()
    if row:
        if row[0] != book["slug"]:
            raise RuntimeError("Session mapping changed")
        if row[1] == "enrolled":
            saved = db.execute("SELECT course_id,modules_json FROM book_enrollment_receipts WHERE session_id=?",
                               (session_id,)).fetchone()
            if saved and saved != (COURSE_ID, module_json):
                raise RuntimeError("Completed session mapping changed")
            db.commit()
            return
    receipt = db.execute("SELECT contact_id,course_id,modules_json FROM book_enrollment_receipts WHERE session_id=?",
                         (session_id,)).fetchone()
    contact_id = upsert_contact(email)
    if receipt and receipt != (contact_id, COURSE_ID, module_json):
        raise RuntimeError("Immutable enrollment retry payload changed")
    db.execute("INSERT INTO fulfilled(session_id,slug,state,updated) VALUES(?,?,?,?) "
               "ON CONFLICT(session_id) DO UPDATE SET updated=excluded.updated",
               (session_id, book["slug"], "pending", int(time.time())))
    db.execute("""INSERT OR IGNORE INTO book_enrollment_receipts
                  (session_id,contact_id,course_id,modules_json,enrollment_id,outcome,updated)
                  VALUES(?,?,?,?,NULL,'pending',?)""",
               (session_id, contact_id, COURSE_ID, module_json, int(time.time())))
    db.commit()  # Durably record exact payload BEFORE any enrollment POST.

    db.execute("BEGIN IMMEDIATE")
    # Another process could have completed between the two transactions.
    if db.execute("SELECT state FROM fulfilled WHERE session_id=?", (session_id,)).fetchone()[0] == "enrolled":
        db.commit()
        return
    enrollment_id, outcome = db.execute(
        "SELECT enrollment_id,outcome FROM book_enrollment_receipts WHERE session_id=?",
        (session_id,)).fetchone()
    if outcome == "pending":
        enrollment_id, outcome = grant(contact_id, modules)
        db.execute("""UPDATE book_enrollment_receipts SET enrollment_id=?,outcome=?,updated=?
                      WHERE session_id=?""", (enrollment_id, outcome, int(time.time()), session_id))
        db.commit()  # Save the 201 identity before any subsequent GET.
    else:
        db.commit()

    db.execute("BEGIN IMMEDIATE")
    if outcome == "created":
        verify_receipt(contact_id, modules, enrollment_id)
    elif outcome == "duplicate_confirmed":
        # Explicit duplicate confirms the identical active enrollment. If a
        # previous locally recorded 201 for this exact set is available, reuse
        # its ID only after verified active read-back.
        matches = db.execute("""SELECT DISTINCT enrollment_id FROM book_enrollment_receipts
             WHERE contact_id=? AND course_id=? AND modules_json=?
             AND outcome='created' AND enrollment_id IS NOT NULL""",
             (contact_id, COURSE_ID, module_json)).fetchall()
        if len(matches) == 1:
            verify_receipt(contact_id, modules, matches[0][0])
            db.execute("UPDATE book_enrollment_receipts SET enrollment_id=? WHERE session_id=?",
                       (matches[0][0], session_id))
    else:
        raise RuntimeError("Unknown enrollment receipt state")
    db.execute("UPDATE fulfilled SET state='enrolled',updated=? WHERE session_id=?",
               (int(time.time()), session_id))
    db.commit()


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
            fulfill_purchase(db, session_id, email, book)
            return "", 200
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception:
        # Never log email, tokens or payment payload. Stripe retries non-2xx.
        return "", 503
