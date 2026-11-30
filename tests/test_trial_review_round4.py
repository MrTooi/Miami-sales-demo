"""The uploads PR (issue #131, plan v7): regressions for PR #152's round-4 manual review, blocker 1.

The pinned upload box, after refusing a file in the browser (over its own size limit), asks for upload addresses
naming no file. That request must get an empty answer and end nothing: the consented session, its stored report and
its answers stay. A request naming two files or more still ends the connection, and with it the process.
The gate on its own, with a stand-in Streamlit (the real server stack is in tests/test_trial_live_server.py).
Everything is made up: a local signing key, example.com emails, real pipes.
"""
import asyncio
import unittest
from types import SimpleNamespace

from streamlit.proto.BackMsg_pb2 import BackMsg

import tests.test_trial_access as t
import tests.test_trial_review_round1 as r1
import tests.test_trial_review_round2 as r2
import trial_access as ta


def ask(*names):
    message = BackMsg()
    message.file_urls_request.request_id = "r1"
    message.file_urls_request.session_id = "s1"
    message.file_urls_request.file_names.extend(names)
    return {"type": "websocket.receive", "bytes": message.SerializeToString()}


class EmptyAddressRequestTests(unittest.TestCase):
    def serve(self, request):
        """The consented tab with a stored report sends `request`; what the app saw and what was true after."""
        state, pipe = r2.consenting(self)
        seen, stored = [], {}

        async def app(scope, receive, send):
            await send({"type": "websocket.accept"})
            await send(r1.hello("s1"))
            self.assertEqual("granted", state.grant("s1", t.INVITED))
            file_id = state.issue("s1", 1)[0]  # the report already in box 1
            self.assertTrue(state.begin_upload("s1", file_id))
            self.assertTrue(state.commit("s1", SimpleNamespace(file_id=file_id, data=b"made-up report")))
            self.assertTrue(state.finish_upload(file_id))
            stored["id"] = file_id
            stored["left"] = state.addresses_left("s1")
            while True:
                message = await receive()
                seen.append(message)
                if message["type"] == "websocket.receive":  # right after the request, as Streamlit answers it
                    stored["after"] = {"ending": state.ending, "stored": state.stored(file_id),
                                       "left": state.addresses_left("s1")}
                if message["type"] == "websocket.disconnect":
                    return

        queue = [request]
        sent = []

        async def receive():
            await asyncio.sleep(0.05)
            if queue:
                return queue.pop(0)
            await asyncio.sleep(0.1)
            return {"type": "websocket.disconnect", "code": 1000}

        async def send(message):
            sent.append(message)
        gate = ta.TrialGate(app, config=t.CONFIG, checker=t.checker(), register=state.register, state=state,
                            check_every=0.01)
        asyncio.run(gate(t.ws_scope(tok=t.token()), receive, send))
        return state, pipe, seen, sent, stored

    def test_a_request_naming_no_file_reaches_streamlit_and_ends_nothing(self):
        state, pipe, seen, sent, stored = self.serve(ask())
        self.assertIn(ask(), seen)  # Streamlit answers it (with an empty list)
        self.assertFalse(any(m["type"] == "websocket.close" for m in sent))
        # Nothing ended: the report and the tries left are as before (only the tab's own disconnect, later, ends it).
        self.assertEqual({"ending": False, "stored": True, "left": ta.MAX_ADDRESSES - 1}, stored["after"])
        self.assertEqual(stored["left"], ta.MAX_ADDRESSES - 1)
        self.assertEqual(["recycle"], pipe.read())  # the final disconnect's alone

    def test_the_report_and_the_tries_left_stay_after_a_request_naming_no_file(self):
        state, pipe = r2.consenting(self)
        connection = state.admit()
        state.learn(connection, "s1")
        self.assertEqual("granted", state.grant("s1", t.INVITED))
        file_id = state.issue("s1", 1)[0]
        state.begin_upload("s1", file_id)
        state.commit("s1", SimpleNamespace(file_id=file_id, data=b"made-up report"))
        state.finish_upload(file_id)
        self.assertTrue(ta._fair_request(ask()["bytes"]))
        self.assertEqual([], state.issue("s1", 0))  # what Streamlit asks the store for: nothing issued
        self.assertTrue(state.stored(file_id))
        self.assertEqual(ta.MAX_ADDRESSES - 1, state.addresses_left("s1"))
        self.assertFalse(state.ending)
        self.assertEqual([], pipe.read())

    def test_a_request_naming_two_files_still_ends_the_connection_and_the_process(self):
        state, pipe, seen, sent, stored = self.serve(ask("a.xlsx", "b.xlsx"))
        self.assertNotIn(ask("a.xlsx", "b.xlsx"), seen)  # never reaches Streamlit
        self.assertNotIn("after", stored)
        self.assertTrue(state.ending)
        self.assertFalse(state.stored(stored["id"]))
        self.assertIn("recycle", pipe.read())

    def test_only_two_or_more_names_are_unfair(self):
        for names, fair in (((), True), (("a.xlsx",), True), (("a.xlsx", "b.xlsx"), False),
                            (("a.xlsx",) * 3, False)):
            with self.subTest(len(names)):
                self.assertEqual(fair, ta._fair_request(ask(*names)["bytes"]))


if __name__ == "__main__":
    unittest.main()
