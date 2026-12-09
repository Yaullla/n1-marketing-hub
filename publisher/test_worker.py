
import json
import sqlite3
import unittest
from pathlib import Path
from worker import iso, post, run
from unittest.mock import patch

class WorkerTest(unittest.TestCase):
    chat = "-10012345"
    at = "2026-12-09T12:00:00+03:00"
    env = {"TELEGRAM_TEST_CHANNEL_ID":chat,"TELEGRAM_BOT_TOKEN":"1234567890:synthetic_example_token_123456","ENABLE_TELEGRAM_TEST_PUBLISH":"1"}
    def setUp(self):
        self.calls=[]
        self.job={"chat_id":self.chat,"publish_at":self.at,"text":"Synthetic dry run"}
        self.db=sqlite3.connect(":memory:")
        self.patch=patch.object(Path,"read_text", side_effect=lambda **kw:json.dumps(self.job))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(self.db.close)
    def fake(self, token, method, payload, parts=()):
        self.calls.append(method)
        return {"getMe":{"id":42,"username":"TestBot"},
                "getChat":{"type":"channel","id":int(self.chat)},
                "getChatMember":{"status":"administrator","can_post_messages":True},
                "sendMessage":{"message_id":123}}[method]
    def runjob(self, **kw):
        return run(Path("job.json"), transport=self.fake, env=self.env, db=self.db,
                   now=iso(self.at), **kw)
    def approve(self):
        self.job["approved_sha256"]=self.runjob()["sha256"]
    def test_dry_run_silent(self):
        self.assertEqual(self.runjob()["state"],"dry_run")
        self.assertEqual(self.calls,[])
    def test_channel_verification(self):
        self.assertEqual(self.runjob(verify=True)["state"],"verified_no_post")
        self.assertEqual(self.calls,["getMe","getChat","getChatMember"])
    def test_approval_and_mutation(self):
        self.approve()
        self.job["text"]="Changed"
        with self.assertRaisesRegex(ValueError,"must be approved"):
            self.runjob(live=True)
        self.assertEqual(self.calls,[])
    def test_destination_mismatch(self):
        self.job["chat_id"]="-10067890"
        self.approve()
        with self.assertRaisesRegex(ValueError,"must match"):
            self.runjob(live=True)
        self.assertEqual(self.calls,[])
    def test_cannot_post_twice(self):
        self.approve()
        self.assertEqual(self.runjob(live=True)["state"],"sent")
        self.assertEqual(self.runjob(live=True)["message_ids"],[123])
        self.assertEqual(self.calls.count("sendMessage"),1)
    def test_timing(self):
        self.job["publish_at"]="2026-12-09T13:00:00+03:00"
        self.approve()
        self.assertEqual(self.runjob(live=True)["state"],"not_due")
        self.assertEqual(self.calls,[])
        self.job["publish_at"]="2026-12-09T08:00:00+03:00"
        self.approve()
        with self.assertRaisesRegex(ValueError,"Expired"):
            self.runjob(live=True)
        self.assertEqual(self.calls,[])
    def test_ambiguous_delivery_does_not_retry(self):
        self.approve()
        original=self.fake
        def interrupted(token, method, payload, parts=()):
            if method=="sendMessage":
                self.calls.append(method)
                raise TimeoutError
            return original(token, method, payload, parts)
        self.fake=interrupted
        with self.assertRaisesRegex(RuntimeError,"automatic retry blocked"):
            self.runjob(live=True)
        self.assertEqual(self.runjob(live=True)["state"],"needs_review")
        self.assertEqual(self.calls.count("sendMessage"),1)
    def test_album_keeps_order_and_caption(self):
        def testcall(method, payload, parts):
            self.assertEqual(method, "sendMediaGroup")
            self.assertEqual([n for n,_ in parts], ["image0","image1"])
            media=json.loads(payload["media"])
            self.assertEqual(media[0]["caption"],"test")
            self.assertNotIn("caption",media[1])
            self.assertEqual(media[1]["media"],"attach://image1")
            return [{"message_id":3},{"message_id":4}]
        self.assertEqual(post(testcall, {"chat_id":self.chat,"text":"test"},[("image/png",b"a"),("image/png",b"b")]),[3,4])
if __name__ == "__main__":
    unittest.main(verbosity=2)
