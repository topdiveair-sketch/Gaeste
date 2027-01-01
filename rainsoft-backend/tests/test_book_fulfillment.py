"""Offline regression tests for central Rainsoft-Book fulfillment."""
import json
import io
import hmac
import hashlib
import time
import urllib.error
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
                with mock.patch.object(b, "post_enrollment", return_value=row) as api:
                    self.assertEqual(b.grant(123, entry["modules"]), (456, "created"))
                    api.assert_called_once_with({"contactId": 123, "accessType": "partial_access", "modules": sorted(entry["modules"])})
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
    def test_documented_enrollment_query_and_shape(self):
        row = enrollment(456)
        with mock.patch.object(b,"systeme",return_value={"items":[row],"hasMore":False}) as api:
            self.assertEqual(b.get_enrollments(123),[row])
            api.assert_called_once_with("GET","/school/enrollments?course=703718&contact=123&limit=100")

    def test_reject_wrong_enrollment_response(self):
        row = dict(enrollment(456), contact={"id":999})
        with mock.patch.object(b,"post_enrollment",return_value=row):
            with self.assertRaises(RuntimeError):
                b.grant(123,[2993602])

    def test_duplicate_422_only_explicit(self):
        for body in ({"message":"Duplicate enrollment."},
                     {"violations":[{"message":"The identical enrollment already exists and is active"}]}):
            with self.subTest(body=body), mock.patch.object(b,"post_enrollment",side_effect=httperror(422,body)):
                self.assertEqual(b.grant(123,[2993602]),(None,"duplicate_confirmed"))
        for code, body in [(422,{"message":"Invalid module ID"}),
                           (422,{"message":"Duplicate module ID"}),
                           (422,{"message":"Not an identical enrollment"}),
                           (422,{"violations":[{"message":"Duplicate enrollment"},{"message":"Invalid module ID"}]}),
                           (422,{"message":"Duplicate enrollment","errors":["Invalid module"]}),
                           (400,{"message":"Duplicate enrollment"}),
                           (503,{"message":"Duplicate enrollment"})]:
            with self.subTest(code=code,body=body),mock.patch.object(b,"post_enrollment",side_effect=httperror(code,body)):
                with self.assertRaises(RuntimeError):
                    b.grant(123,[2993602])

    def test_transport_requires_201(self):
        with mock.patch.dict(os.environ,{"SYSTEME_UFO_API_KEY":"fake"}):
            for status in (200, 202, 201):
                response=mock.MagicMock()
                response.__enter__.return_value=response
                response.status=status
                response.read.return_value=json.dumps(enrollment(456)).encode()
                with mock.patch.object(b.urllib.request,"urlopen",return_value=response):
                    if status == 201:
                        self.assertEqual(b.post_enrollment({"modules":[2993602]}),enrollment(456))
                    else:
                        with self.assertRaises(RuntimeError):
                            b.post_enrollment({"modules":[2993602]})

    def test_disabled_and_bad_signature(self):
        app=Flask(__name__); app.register_blueprint(b.bp)
        client=app.test_client()
        with mock.patch.object(b,"configured",return_value=False):
            self.assertEqual(client.post("/integrations/books/stripe-webhook",data="{}").status_code,503)
        with mock.patch.object(b,"configured",return_value=True), mock.patch.dict(os.environ,{"STRIPE_RAINSOFT_BOOK_WEBHOOK_SECRET":"whsec_fake"}), mock.patch.object(b,"signature_ok",return_value=False):
            self.assertEqual(client.post("/integrations/books/stripe-webhook",data="{}").status_code,400)
    def test_three_purchases_and_replays_with_existing_rights(self):
        api=FakeSysteme()
        # A pre-existing, independent enrollment that must survive all purchases.
        api.entries.append((enrollment(99),[777]))
        books=list(b.CATALOG.values())[:3]
        with harness(api) as (client, path):
            for i,book in enumerate(books):
                self.assertEqual(purchase(client,i,book),200)
                self.assertEqual(purchase(client,i,book,"checkout.session.async_payment_succeeded"),200)
                expected={777}
                for bought in books[:i+1]:
                    expected.update(bought["modules"])
                self.assertEqual(api.modules(),expected)
            self.assertEqual(len(api.entries),4)
            self.assertEqual(api.posts,3)
            # Same book in a different paid checkout: explicit duplicate,
            # never another enrollment, known prior ID is reused.
            self.assertEqual(purchase(client,4,books[0]),200)
            self.assertEqual(len(api.entries),4)
            with b.sqlite3.connect(path) as db:
                rows=db.execute("SELECT session_id,modules_json,enrollment_id,outcome FROM book_enrollment_receipts ORDER BY session_id").fetchall()
                self.assertEqual(len(rows),4)
                for i,book in enumerate(books):
                    self.assertEqual(json.loads(rows[i][1]),sorted(book["modules"]))
                    self.assertEqual(rows[i][2],100+i)
                    self.assertEqual(rows[i][3],"created")
                self.assertEqual(rows[3][2:],(100,"duplicate_confirmed"))

    def test_interrupted_post_after_server_created(self):
        api=FakeSysteme()
        api.interrupt=True
        book=list(b.CATALOG.values())[0]
        with harness(api) as (client,path):
            self.assertEqual(purchase(client,0,book),503)
            with b.sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT modules_json,outcome FROM book_enrollment_receipts").fetchone(),
                                 (json.dumps(sorted(book["modules"]),separators=(",",":")),"pending"))
            self.assertEqual(purchase(client,0,book),200)
            self.assertEqual(purchase(client,0,book),200)
            self.assertEqual(api.posts,2)
            self.assertEqual(len(api.entries),1)
            with b.sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT enrollment_id,outcome FROM book_enrollment_receipts").fetchone(),
                                 (None,"duplicate_confirmed"))
                self.assertEqual(db.execute("SELECT state FROM fulfilled").fetchone()[0],"enrolled")

    def test_invalid_module_422_remains_pending(self):
        api=FakeSysteme()
        api.failure=(422,{"message":"Unknown module ID"})
        book=list(b.CATALOG.values())[0]
        with harness(api) as (client,path):
            self.assertEqual(purchase(client,0,book),503)
            self.assertEqual(len(api.entries),0)
            with b.sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT state FROM fulfilled").fetchone()[0],"pending")
            api.failure=None
            self.assertEqual(purchase(client,0,book),200)

    def test_201_saved_before_failed_readback(self):
        api=FakeSysteme()
        api.read_failure=True
        book=list(b.CATALOG.values())[0]
        with harness(api) as (client,path):
            self.assertEqual(purchase(client,0,book),503)
            with b.sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT enrollment_id,outcome FROM book_enrollment_receipts").fetchone(),(100,"created"))
            api.read_failure=False
            self.assertEqual(purchase(client,0,book),200)
            self.assertEqual(api.posts,1)

    def test_changed_retry_payload_rejected(self):
        api=FakeSysteme()
        api.failure=(503,{"message":"Unavailable"})
        book=list(b.CATALOG.values())[0]
        with harness(api) as (client,path):
            self.assertEqual(purchase(client,0,book),503)
            api.failure=None
            altered=dict(book,modules=[999])
            self.assertEqual(purchase(client,0,altered),503)
            self.assertEqual(api.posts,1)

    def test_old_fulfilled_rows_preserved(self):
        api=FakeSysteme()
        book=list(b.CATALOG.values())[0]
        with harness(api) as (client,path):
            with b.db_connect() as db:
                db.execute("INSERT INTO fulfilled VALUES(?,?,?,?)",("cs_live_test0",book["slug"],"enrolled",1))
            self.assertEqual(purchase(client,0,book),200)
            self.assertEqual(api.posts,0)


def enrollment(id):
    return {"id":id,"contact":{"id":123},"course":{"id":703718},"active":True,"accessType":"partial_access"}


def httperror(status,body):
    return urllib.error.HTTPError("https://api.systeme.io/api",status,"test",{},io.BytesIO(json.dumps(body).encode()))


class FakeSysteme:
    def __init__(self):
        self.entries=[]
        self.posts=0
        self.interrupt=False
        self.failure=None
        self.read_failure=False

    def post(self,payload):
        self.posts+=1
        assert payload["contactId"]==123 and payload["accessType"]=="partial_access"
        modules=payload["modules"]
        if self.failure:
            raise httperror(*self.failure)
        if any(m==modules for _,m in self.entries):
            raise httperror(422,{"message":"Duplicate enrollment"})
        row=enrollment(100+sum(x[0]["id"]>=100 for x in self.entries))
        self.entries.append((row,modules))
        if self.interrupt:
            self.interrupt=False
            raise TimeoutError("simulated interruption after creation")
        return row

    def get(self,contact):
        if self.read_failure:
            raise TimeoutError("simulated read-back failure")
        return [r for r,_ in self.entries]

    def modules(self):
        return {module for _,modules in self.entries for module in modules}


from contextlib import contextmanager, ExitStack

@contextmanager
def harness(api):
    app=Flask(__name__); app.register_blueprint(b.bp)
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        path=os.path.join(tmp,"orders.db")
        stack.enter_context(mock.patch.dict(os.environ,{"STRIPE_RAINSOFT_BOOK_WEBHOOK_SECRET":"whsec_fake","RAINSOFT_BOOK_FULFILLMENT_DB":path}))
        stack.enter_context(mock.patch.object(b,"configured",return_value=True))
        stack.enter_context(mock.patch.object(b,"upsert_contact",return_value=123))
        stack.enter_context(mock.patch.object(b,"post_enrollment",side_effect=api.post))
        stack.enter_context(mock.patch.object(b,"get_enrollments",side_effect=api.get))
        yield app.test_client(),path


def purchase(client,i,book,typ="checkout.session.completed"):
    link=next(k for k,v in b.CATALOG.items() if v["slug"]==book["slug"])
    event={"type":typ,"data":{"object":{"id":"cs_live_test"+str(i),"payment_link":link}}}
    with mock.patch.object(b,"validate",return_value=("reader@example.invalid",book)):
        raw=json.dumps(event).encode()
        timestamp=str(int(time.time()))
        signature=hmac.new(b"whsec_fake",timestamp.encode()+b"."+raw,hashlib.sha256).hexdigest()
        return client.post("/integrations/books/stripe-webhook",data=raw,
                           headers={"Stripe-Signature":f"t={timestamp},v1={signature}"}).status_code


if __name__=="__main__":
    unittest.main()
