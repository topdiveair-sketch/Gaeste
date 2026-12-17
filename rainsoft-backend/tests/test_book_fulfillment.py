"""Offline regression tests for central Rainsoft-Book fulfillment."""
import json
import os
import tempfile
import unittest
from unittest import mock
from flask import Flask
import book_fulfillment as b

SID = "cs_live_abc123"
LINK = "plink_1UniWeICCKa4PPf7xtJ78lFz"
PRICE = "price_1UniSnICCKa4PPf7txv69UDE"
SESSION = {"id": SID, "payment_link": LINK, "livemode": True, "mode":"payment",
           "status":"complete", "payment_status":"paid", "currency":"eur",
           "amount_total":990, "payment_intent":"pi_abc", "customer_details":{"email":"reader@example.invalid"}}
ITEMS = {"data":[{"price":{"id":PRICE}, "quantity":1, "currency":"eur", "amount_total":990}], "has_more":False}
INTENT = {"status":"succeeded","amount_received":990,"currency":"eur",
          "latest_charge":{"paid":True,"refunded":False,"amount_refunded":0,"disputed":False}}

class BooksTest(unittest.TestCase):
    def test_all_ten_catalogue_entries(self):
        self.assertEqual(len(b.CATALOG), 10)
        self.assertEqual(len({entry["price"] for entry in b.CATALOG.values()}), 10)
        modules = [module for entry in b.CATALOG.values() for module in entry["modules"]]
        self.assertEqual(len(modules), len(set(modules)))
        self.assertEqual(len({entry["slug"] for entry in b.CATALOG.values()}), 10)
        for link, entry in b.CATALOG.items():
            with self.subTest(slug=entry["slug"]):
                session = dict(SESSION, payment_link=link)
                items = {"data": [dict(ITEMS["data"][0], price={"id": entry["price"]})], "has_more": False}
                with mock.patch.object(b, "stripe", side_effect=[session, items, INTENT]):
                    self.assertEqual(b.validate(SID), ("reader@example.invalid", entry))
                self.assertEqual(entry["amount"], 990)
                row = {"id": 456, "contact": {"id": 123}, "course": {"id": 703718}, "active": True, "accessType": "partial_access"}
                with mock.patch.object(b, "upsert_contact", return_value=123), mock.patch.object(b, "get_enrollments", side_effect=[[], [row]]), mock.patch.object(b, "systeme", return_value=row) as api:
                    b.grant("reader@example.invalid", entry["modules"])
                    api.assert_called_once_with("POST", "/school/courses/703718/enrollments", {"contactId": 123, "accessType": "partial_access", "modules": sorted(entry["modules"])})
    def test_exact_purchase(self):
        with mock.patch.object(b,"stripe",side_effect=[SESSION, ITEMS, INTENT]):
            email, book = b.validate(SID)
            self.assertEqual(email,"reader@example.invalid")
            self.assertEqual(book["modules"],[2993602])
    def test_reject_other_or_unpaid(self):
        for field,value in [("payment_status","unpaid"),("amount_total",1),
                            ("payment_link","plink_other"),("livemode",False),("id","cs_live_other"),
                            ("currency","usd")]:
            with self.subTest(field=field), mock.patch.object(b,"stripe",return_value=dict(SESSION,**{field:value})):
                self.assertIsNone(b.validate(SID))
    def test_wrong_price(self):
        wrong = {"data":[dict(ITEMS["data"][0],price={"id":"price_other"})],"has_more":False}
        with mock.patch.object(b,"stripe",side_effect=[SESSION,wrong]):
            self.assertIsNone(b.validate(SID))
    def test_refunded_reject(self):
        refunded = dict(INTENT,latest_charge=dict(INTENT["latest_charge"],refunded=True,amount_refunded=990))
        with mock.patch.object(b,"stripe",side_effect=[SESSION,ITEMS,refunded]):
            self.assertIsNone(b.validate(SID))
    def test_new_reader_only_exact_modules(self):
        row = {"id":456,"contact":{"id":123},"course":{"id":703718},"active":True,"accessType":"partial_access"}
        with mock.patch.object(b,"upsert_contact",return_value=123), mock.patch.object(b,"get_enrollments",side_effect=[[],[row]]), mock.patch.object(b,"systeme",return_value=row) as api:
            b.grant("reader@example.invalid",[2993602])
            api.assert_called_once_with("POST","/school/courses/703718/enrollments",
                                         {"contactId":123,"accessType":"partial_access","modules":[2993602]})
    def test_documented_enrollment_query_and_shape(self):
        row = {"id":456,"contact":{"id":123},"course":{"id":703718},"active":True,"accessType":"partial_access"}
        with mock.patch.object(b,"systeme",return_value={"items":[row],"hasMore":False}) as api:
            self.assertEqual(b.get_enrollments(123),[row])
            api.assert_called_once_with("GET","/school/enrollments?course=703718&contact=123&limit=100")
    def test_existing_partial_without_modules_stops(self):
        row = {"id":456,"contact":{"id":123},"course":{"id":703718},"active":True,"accessType":"partial_access"}
        with mock.patch.object(b,"upsert_contact",return_value=123), mock.patch.object(b,"get_enrollments",return_value=[row]), mock.patch.object(b,"systeme") as api:
            with self.assertRaises(RuntimeError):
                b.grant("reader@example.invalid",[2993602])
            api.assert_not_called()
    def test_reject_wrong_enrollment_response(self):
        row = {"id":456,"contact":{"id":999},"course":{"id":703718},"active":True,"accessType":"partial_access"}
        with mock.patch.object(b,"upsert_contact",return_value=123), mock.patch.object(b,"get_enrollments",return_value=[]), mock.patch.object(b,"systeme",return_value=row):
            with self.assertRaises(RuntimeError):
                b.grant("reader@example.invalid",[2993602])
    def test_preserve_existing_modules_and_refuse_unknown_update(self):
        row = {"active":True,"accessType":"partial_access","modules":[2893054]}
        with mock.patch.object(b,"upsert_contact",return_value=123), mock.patch.object(b,"get_enrollments",return_value=[row]), mock.patch.object(b,"systeme") as api:
            with self.assertRaises(RuntimeError):
                b.grant("reader@example.invalid",[2993602])
            api.assert_not_called()
    def test_already_granted(self):
        row = {"active":True,"accessType":"partial_access","modules":[2993602,2893054]}
        with mock.patch.object(b,"upsert_contact",return_value=123), mock.patch.object(b,"get_enrollments",return_value=[row]), mock.patch.object(b,"systeme") as api:
            b.grant("reader@example.invalid",[2993602])
            api.assert_not_called()
    def test_disabled_and_bad_signature(self):
        app=Flask(__name__); app.register_blueprint(b.bp)
        client=app.test_client()
        with mock.patch.object(b,"configured",return_value=False):
            self.assertEqual(client.post("/integrations/books/stripe-webhook",data="{}").status_code,503)
        with mock.patch.object(b,"configured",return_value=True), mock.patch.dict(os.environ,{"STRIPE_RAINSOFT_BOOK_WEBHOOK_SECRET":"whsec_fake"}), mock.patch.object(b,"signature_ok",return_value=False):
            self.assertEqual(client.post("/integrations/books/stripe-webhook",data="{}").status_code,400)
    def test_async_and_duplicate(self):
        app=Flask(__name__); app.register_blueprint(b.bp)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ,{"STRIPE_RAINSOFT_BOOK_WEBHOOK_SECRET":"whsec_fake","RAINSOFT_BOOK_FULFILLMENT_DB":os.path.join(tmp,"orders.db")}), mock.patch.object(b,"configured",return_value=True), mock.patch.object(b,"signature_ok",return_value=True), mock.patch.object(b,"validate",return_value=("reader@example.invalid",b.CATALOG[LINK])), mock.patch.object(b,"grant") as grant:
            client=app.test_client()
            for typ in ("checkout.session.completed","checkout.session.async_payment_succeeded"):
                event={"type":typ,"data":{"object":{"id":SID,"payment_link":LINK}}}
                self.assertEqual(client.post("/integrations/books/stripe-webhook",data=json.dumps(event)).status_code,200)
            grant.assert_called_once_with("reader@example.invalid",[2993602])
    def test_failure_retries(self):
        app=Flask(__name__); app.register_blueprint(b.bp)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ,{"STRIPE_RAINSOFT_BOOK_WEBHOOK_SECRET":"whsec_fake","RAINSOFT_BOOK_FULFILLMENT_DB":os.path.join(tmp,"orders.db")}), mock.patch.object(b,"configured",return_value=True), mock.patch.object(b,"signature_ok",return_value=True), mock.patch.object(b,"validate",return_value=("reader@example.invalid",b.CATALOG[LINK])), mock.patch.object(b,"grant",side_effect=[RuntimeError("fail"),None]) as grant:
            client=app.test_client()
            event={"type":"checkout.session.completed","data":{"object":{"id":SID,"payment_link":LINK}}}
            for status in (503,200):
                self.assertEqual(client.post("/integrations/books/stripe-webhook",data=json.dumps(event)).status_code,status)
            self.assertEqual(grant.call_count,2)

if __name__=="__main__":
    unittest.main()
