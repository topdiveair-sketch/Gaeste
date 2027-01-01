"""Opt-in live Systeme.io probe; NO Stripe API, payments or production DB writes.

Run only with the account owner's authorized, fresh Gmail plus-address.
This creates a test contact and three test enrollments; access emails are sent.
The public GET cannot expose modules: visually verify the reader dashboard.
"""
import argparse
import re
import tempfile
import os
import urllib.parse
from pathlib import Path
import book_fulfillment as books


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-email", required=True)
    parser.add_argument("--confirm-test-enrollments", action="store_true", required=True)
    args = parser.parse_args()
    email = args.test_email.strip().lower()
    if not re.fullmatch(r"[a-z0-9.]+\+prem-test-[a-z0-9-]{8,40}@gmail\.com", email):
        parser.error("Use a fresh owner+prem-test-<unique-tag>@gmail.com account alias controlled by the owner.")
    result = books.systeme("GET", "/contacts?email=" + urllib.parse.quote(email, safe=""))
    contacts = result.get("items", result.get("data"))
    if not isinstance(contacts, list):
        raise RuntimeError("Cannot verify isolation")
    if contacts:
        raise RuntimeError("Contact search returned existing contact(s); use a fresh alias")
    contact_id = books.upsert_contact(email)
    if books.get_enrollments(contact_id):
        raise RuntimeError("Contact already has course rights; stopping")
    catalog = {entry["slug"]: entry for entry in books.CATALOG.values()}
    chosen = [catalog[slug] for slug in ("griechenland-2027", "ungarn-2027", "bulgarien")]
    with tempfile.TemporaryDirectory() as folder:
        os.environ["RAINSOFT_BOOK_FULFILLMENT_DB"] = str(Path(folder) / "probe.sqlite3")
        db = books.db_connect()
        ids = set()
        try:
            for i, book in enumerate(chosen, 1):
                sid = "probe-" + str(i)
                books.fulfill_purchase(db, sid, email, book)
                row = db.execute("SELECT enrollment_id,outcome FROM book_enrollment_receipts WHERE session_id=?", (sid,)).fetchone()
                if not row or row[1] != "created" or row[0] in ids:
                    raise RuntimeError("Independent test enrollment not confirmed")
                ids.add(row[0])
                # Same session repeated: no new enrollment.
                books.fulfill_purchase(db, sid, email, book)
                # Same module set, different test transaction: exercise real 422.
                duplicate_id = sid + "-duplicate"
                books.fulfill_purchase(db, duplicate_id, email, book)
                duplicate = db.execute("SELECT enrollment_id,outcome FROM book_enrollment_receipts WHERE session_id=?", (duplicate_id,)).fetchone()
                if duplicate != (row[0], "duplicate_confirmed"):
                    raise RuntimeError("Duplicate semantics not confirmed")
                active_ids = {row["id"] for row in books.get_enrollments(contact_id) if row.get("active") is True}
                if active_ids != ids:
                    raise RuntimeError("Earlier test access no longer visible or unexpected enrollment")
                print(f"PASS {book['slug']}: independent enrollment, repeat, duplicate, prior IDs active")
        finally:
            db.rollback()
            db.close()
    print("API probe passed. Manually open the three books and verify other books remain locked before enabling production.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never output secrets, emails, response body or payment payload.
        raise SystemExit("LIVE PROBE STOPPED: " + type(exc).__name__)
