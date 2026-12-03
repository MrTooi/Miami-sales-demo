"""The uploads PR (issue #131, plan v7): regressions for PR #152's round-2 manual review (B2, and its follow-ups).

The gate on its own, with a stand-in Streamlit and a stand-in browser (the real server stack is in
tests/test_trial_live_server.py). Everything is made up: a local signing key, example.com emails, real pipes.
"""
import asyncio
import contextlib
import time
import unittest
from unittest import mock

import tests.test_trial_access as t
import tests.test_trial_review_round1 as r1
import tests.test_trial_uploads as up
import trial_access as ta


def consenting(test, control=True):
    """A fresh process state, the invited person's session s1 bound, a real pipe (or no launcher)."""
    pipe = up.Pipe(test)
    register = ta.SessionRegister()
    register.bind("s1", t.INVITED, t.ISSUED)
    return ta.TrialState(ta.Control(pipe.write_fd, up.never_returns) if control else None, register), pipe


RELEASED = [False]  # set only when a test is over, so the stuck tasks can finish cleanly


async def forever():
    """Something that never finishes and ignores cancellation (a stuck transport or a stuck cleanup), until
    the test is over."""
    while not RELEASED[0]:
        try:
            await asyncio.sleep(0.02)
        except asyncio.CancelledError:
            continue


class StalledClosingTests(unittest.TestCase):
    """Round-2 B2, at the gate: Streamlit closing the connection, and the browser's disconnect, retire the
    consented connection (and ask for the recycle) before anything waits on the browser or on cleanup."""

    def serve(self, app, browser_receive, browser_send, state):
        """Run the consented connection until the recycle (or 3 s); then what was true at that moment."""
        async def main():
            gate = ta.TrialGate(app, config=t.CONFIG, checker=t.checker(), register=state.register, state=state,
                                check_every=0.01)
            task = asyncio.ensure_future(gate(t.ws_scope(tok=t.token()), browser_receive, browser_send))
            deadline = time.monotonic() + 3
            while not state.ending and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            later = (state.issue("s1", 1) or ["x"])[0]
            seen = {"ending": state.ending, "handler_done": task.done(), "upload": state.begin_upload("s1", later)}
            RELEASED[0] = True  # the test is over: let everything stuck finish
            task.cancel()
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(task, 5)
            for other in asyncio.all_tasks() - {asyncio.current_task()}:
                other.cancel()
            await asyncio.sleep(0.1)
            return seen
        try:
            return asyncio.run(main())
        finally:
            RELEASED[0] = False

    def test_streamlit_closing_the_connection_with_a_stalled_transport_recycles_first(self):
        state, pipe = consenting(self)

        async def app(scope, receive, send):
            await send({"type": "websocket.accept"})
            await send(r1.hello("s1"))
            self.assertEqual("granted", state.grant("s1", t.INVITED))
            await send({"type": "websocket.close", "code": 1002})  # Streamlit refusing a bad message
            await forever()

        async def browser_send(message):
            if message["type"] == "websocket.close":
                await forever()  # the transport never takes the close

        async def browser_receive():
            await forever()
        seen = self.serve(app, browser_receive, browser_send, state)
        self.assertEqual({"ending": True, "handler_done": False, "upload": False}, seen)
        self.assertEqual(["recycle"], pipe.read())

    def test_streamlit_closing_while_another_send_holds_the_lock_recycles_first(self):
        state, pipe = consenting(self)

        async def app(scope, receive, send):
            await send({"type": "websocket.accept"})
            await send(r1.hello("s1"))
            self.assertEqual("granted", state.grant("s1", t.INVITED))
            asyncio.ensure_future(send({"type": "websocket.send", "bytes": b"results"}))  # stalls, holding the lock
            await asyncio.sleep(0.05)
            await send({"type": "websocket.close", "code": 1002})
            await forever()

        async def browser_send(message):
            if message.get("bytes") == b"results" or message["type"] == "websocket.close":
                await forever()

        async def browser_receive():
            await forever()
        seen = self.serve(app, browser_receive, browser_send, state)
        self.assertEqual({"ending": True, "handler_done": False, "upload": False}, seen)

    def test_the_browser_going_away_while_streamlits_cleanup_is_stuck_recycles_first(self):
        state, pipe = consenting(self)
        granted = {}

        def event():  # made on the running event loop
            return granted.setdefault("event", asyncio.Event())

        async def app(scope, receive, send):
            await send({"type": "websocket.accept"})
            await send(r1.hello("s1"))
            self.assertEqual("granted", state.grant("s1", t.INVITED))
            event().set()
            while (await receive())["type"] != "websocket.disconnect":
                pass
            await forever()  # Streamlit's cleanup after the disconnect never finishes

        async def browser_receive():
            await event().wait()
            return {"type": "websocket.disconnect", "code": 1006}  # the browser has gone

        async def browser_send(message):
            return None
        seen = self.serve(app, browser_receive, browser_send, state)
        self.assertEqual({"ending": True, "handler_done": False, "upload": False}, seen)
        self.assertEqual(["recycle"], pipe.read())

    def test_a_disconnect_on_a_connection_without_consent_ends_nothing(self):
        state, pipe = consenting(self)
        connection = state.admit()
        state.learn(connection, "s1")
        other = state.admit()
        state.leave(other)  # leaving twice, or a connection that never consented: no ending
        state.leave(other)
        self.assertFalse(state.ending)
        self.assertEqual([], pipe.read())


class SamplesOnlyReconnectTests(unittest.TestCase):
    """Follow-up: without the launcher (samples only), a reconnecting tab resumes its session as before."""

    def test_the_same_session_on_a_new_connection_is_kept_without_the_launcher(self):
        state, _ = consenting(self, control=False)
        first = state.admit()
        self.assertTrue(state.learn(first, "s1"))
        state.leave(first)
        again = state.admit()
        self.assertTrue(state.learn(again, "s1"))  # resumed: kept
        self.assertEqual("unavailable", state.grant("s1", t.INVITED))  # and still no uploads without the launcher

    def test_the_gate_keeps_a_resumed_samples_only_connection_open(self):
        state, _ = consenting(self, control=False)
        first = state.admit()
        state.learn(first, "s1")
        state.leave(first)
        sent = []

        async def app(scope, receive, send):
            await send({"type": "websocket.accept"})
            await send(r1.hello("s1"))
            await send({"type": "websocket.send", "bytes": b"page"})
            while (await receive())["type"] != "websocket.disconnect":
                pass

        async def send(message):
            sent.append(message)

        async def receive():
            await asyncio.sleep(0.05)
            return {"type": "websocket.disconnect", "code": 1000}
        gate = ta.TrialGate(app, config=t.CONFIG, checker=t.checker(), register=state.register, state=state,
                            check_every=0.01)
        asyncio.run(gate(t.ws_scope(tok=t.token(), resume="s1"), receive, send))
        self.assertIn({"type": "websocket.send", "bytes": b"page"}, sent)
        self.assertFalse(any(m["type"] == "websocket.close" for m in sent))

    def test_with_the_launcher_the_same_sequence_is_still_closed(self):
        state, _ = consenting(self)
        first = state.admit()
        state.learn(first, "s1")
        state.leave(first)
        self.assertFalse(state.learn(state.admit(), "s1"))


class ClearingPageLogoutTests(unittest.TestCase):
    """Follow-up: the Clearing page has its own Log out, as the release check says."""

    def test_the_clearing_page_has_a_log_out_form_the_gate_answers(self):
        state, pipe, register = up.consented(self)
        sent = r1.post(state, ta.END_PATH, register)
        page = sent[1]["body"].decode()
        self.assertIn(f"<form method='post' action='{ta.LOGOUT_PATH}'>", page)
        self.assertIn(">Log out</button>", page)
        answer = r1.post(state, ta.LOGOUT_PATH, register)  # what that button sends: a same-site POST
        self.assertEqual(303, answer[0]["status"])
        self.assertEqual(["recycle", "logout"], pipe.read())


class AddressLimitTests(unittest.TestCase):
    """Follow-up: plain words when the 4 upload addresses of a session are used up."""

    def test_addresses_left_counts_down_to_zero_for_the_consented_session_only(self):
        state, _, _ = up.consented(self)
        self.assertEqual(ta.MAX_ADDRESSES, state.addresses_left("s1"))
        self.assertEqual(0, state.addresses_left("s2"))
        for left in range(ta.MAX_ADDRESSES - 1, -1, -1):
            state.issue("s1", 1)
            self.assertEqual(left, state.addresses_left("s1"))
        state.issue("s1", 1)  # a fifth: never recorded
        self.assertEqual(0, state.addresses_left("s1"))

    def page(self, left):
        pieces = up.TrialPagePieces()
        pieces.addCleanup = self.addCleanup
        state, consent = up.TrialPagePieces.consented_state(pieces)
        with consent, mock.patch.object(state, "addresses_left", return_value=left):
            at = up.TrialPagePieces.run_page(pieces, state)
        self.assertFalse(at.exception, at.exception)
        return at

    def test_the_page_says_to_end_the_session_when_none_are_left(self):
        at = self.page(0)
        self.assertIn("press **End session and clear everything**", " ".join(w.value for w in at.warning))
        self.assertEqual(2, len(at.get("file_uploader")))

    def test_otherwise_the_page_says_how_many_tries_a_session_has(self):
        at = self.page(3)
        self.assertIn(ta.ADDRESSES_NOTE.format(n=ta.MAX_ADDRESSES), " ".join(c.value for c in at.caption))
        self.assertNotIn("End session and clear everything**, then", " ".join(w.value for w in at.warning))


if __name__ == "__main__":
    unittest.main()
