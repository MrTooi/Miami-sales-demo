"""The uploads PR (issue #131, plan v7): regressions for PR #152's round-1 manual review (5 blockers, 5 warnings).

Each test reproduces the reviewer's sequence and checks the fixed behavior. Everything is made up: a local
signing key, example.com emails, stand-in processes, real pipes, made-up files with marker text. No network.
"""
import asyncio
import contextlib
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from starlette.datastructures import Headers
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
from streamlit.web.server.starlette.starlette_websocket import _parse_subprotocols

import tests.quickbooks_fixtures as qf
import tests.test_trial_access as t
import tests.test_trial_supervisor as sup
import tests.test_trial_uploads as up
import trial_access as ta
import trial_control as tc
import upload_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy" / "trial"))
import launch  # noqa: E402


def hello(session):
    """Streamlit's first message on a live connection, naming its session."""
    msg = ForwardMsg()
    msg.new_session.initialize.session_id = session
    return {"type": "websocket.send", "bytes": msg.SerializeToString()}


def post(state, path, register, clock=time.time):
    """A same-site POST (End session or Log out) to the gate; returns what the browser got."""
    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        raise AssertionError("the body is never read")
    gate = ta.TrialGate(lambda *a: None, config=t.CONFIG, checker=t.checker(), register=register, state=state,
                        clock=clock)
    asyncio.run(gate(t.http_scope(path, method="POST", tok=t.token(), origin=t.ORIGIN, length=0), receive, send))
    return sent


class LogoutAfterEndSessionTests(unittest.TestCase):
    """Blocker 1: a Log out arriving after End session had already asked for the recycle."""

    def test_the_logout_cutoff_survives_the_replacement_and_the_old_login_is_refused(self):
        s = sup.SupervisorTests.supervisor(self)
        now = s.clock()
        state, pipe, register = up.consented(self)
        old = t.token(iat=time.time() - 600)  # the login being logged out (real time, valid at Cloudflare)
        self.assertEqual(200, post(state, ta.END_PATH, register)[0]["status"])  # End session: the recycle is sent
        answer = post(state, ta.LOGOUT_PATH, register, clock=lambda: now)  # Log out, before the replacement
        self.assertEqual(303, answer[0]["status"])  # success is claimed only because the logout time is on
        # the launcher's pipe, after the recycle; the launcher reads it below.
        # The launcher: MargenX dies (its write end closes), the old pipe is read to its end, replacement.
        proc = sup.sleeper()
        self.addCleanup(launch.kill_app, proc)
        os.close(pipe.write_fd)
        pipe.write_fd = -1  # closed here: never closed again by the cleanup
        gen = launch.Generation(proc, os.dup(pipe.read_fd), s.monotonic())
        self.addCleanup(gen.close)
        reason = s.check(gen)
        self.assertEqual("session ended", reason)
        self.assertEqual(now + tc.CUTOFF_MARGIN_SECONDS, gen.reader.cutoff)  # the logout after the recycle
        self.assertTrue(s.end(gen, reason))  # an explained End session...
        self.assertEqual(now + tc.CUTOFF_MARGIN_SECONDS, s.cutoff)  # ...that still keeps the logout's cutoff
        fresh = s.start()
        self.addCleanup(fresh.close)
        self.addCleanup(launch.kill_app, fresh.proc)
        env = self.spawned[-1][1]["env"]
        replacement = ta.SessionRegister.from_environ(env)
        rec = t.run({"register": replacement, "state": ta.TrialState()}, t.http_scope(tok=old))  # the replay
        self.assertEqual(403, rec.status())
        self.assertFalse(rec.app_called)
        self.assertIn(b"Log in again", b"".join(m.get("body", b"") for m in rec.sent))

    def test_a_logout_that_cant_reach_the_launcher_after_an_ending_is_refused_never_claimed(self):
        state, pipe, register = up.consented(self)
        post(state, ta.END_PATH, register)
        self.assertEqual(["recycle"], pipe.read())
        os.close(pipe.read_fd)  # the launcher has already read the old pipe to its end and closed it
        pipe.read_fd = -1
        answer = post(state, ta.LOGOUT_PATH, register)
        self.assertEqual(403, answer[0]["status"])  # "Not allowed.": press Log out again (on the fresh copy)
        self.assertEqual(b"Not allowed.", answer[1]["body"])
        self.assertFalse(any(m.get("status") == 303 for m in answer))
        self.assertTrue(state.ending)

    def test_after_a_recycle_only_a_logout_is_still_written_and_send_says_so(self):
        state, pipe, _ = up.consented(self)
        control = state.control
        self.assertTrue(control.send(tc.RECYCLE))
        self.assertFalse(control.send(tc.ARM))
        self.assertFalse(control.send(tc.DISARM))
        self.assertTrue(control.send(tc.LOGOUT, 1234))
        self.assertEqual(["recycle", "logout"], pipe.read())


class EndingBeforeTheBrowserTests(unittest.TestCase):
    """Blocker 2: the consented connection's expiry (or a failed key re-check) ends the process before
    waiting on the browser's close or on Streamlit's handler."""

    def run_stalled(self, stall, trigger):
        """Serve the consented connection; once consent is granted, `trigger` ends its login. Returns what
        was true while the browser's send (or the handler) was still stalled."""
        pipe = up.Pipe(self)
        register = ta.SessionRegister()
        register.bind("s1", t.INVITED, t.ISSUED)
        state = ta.TrialState(ta.Control(pipe.write_fd, up.never_returns), register)
        clock = sup.Clock(time.time())
        flags = {"bad_key": False}

        class Checks(ta.TokenChecks):
            async def claims(self, checker, token):
                return None if flags["bad_key"] else await super().claims(checker, token)

        never = asyncio.Event

        async def app(scope, receive, send):
            await send({"type": "websocket.accept"})
            await send(hello("s1"))
            self.assertEqual("granted", state.grant("s1", t.INVITED))
            # The ending comes while the browser's send (or the handler) is already stalled.
            asyncio.get_running_loop().call_later(0.1, trigger, clock, flags)
            if stall == "browser":
                await send({"type": "websocket.send", "bytes": b"results"})  # the browser never takes it
            await never().wait()  # the handler never returns either way

        async def browser_send(message):
            if message.get("bytes") == b"results" or message["type"] == "websocket.close":
                await never().wait()  # a browser that stops reading

        async def browser_receive():
            await never().wait()

        async def main():
            gate = ta.TrialGate(app, config=t.CONFIG, checker=t.checker(), register=register, state=state,
                                clock=clock, check_every=0.01, recheck_every=0.01, checks=Checks())
            task = asyncio.ensure_future(gate(t.ws_scope(tok=t.token()), browser_receive, browser_send))
            deadline = time.monotonic() + 3
            while not state.ending and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            seen = {"ending": state.ending, "words": list(pipe.read()), "handler_done": task.done(),
                    "upload": state.begin_upload("s1", (state.issue("s1", 1) or ["x"])[0])}
            task.cancel()
            with contextlib.suppress(BaseException):
                await task
            return seen
        return asyncio.run(main())

    def expire(self, clock, flags):
        clock.now += 7200  # past the token's exp

    def bad_key(self, clock, flags):
        flags["bad_key"] = True

    def test_an_expiry_with_a_stalled_browser_send_recycles_at_once(self):
        seen = self.run_stalled("browser", self.expire)
        self.assertEqual({"ending": True, "words": ["recycle"], "handler_done": False, "upload": False}, seen)

    def test_an_expiry_with_a_handler_that_never_returns_recycles_at_once(self):
        seen = self.run_stalled("handler", self.expire)
        self.assertEqual({"ending": True, "words": ["recycle"], "handler_done": False, "upload": False}, seen)

    def test_a_failed_key_recheck_with_a_stalled_browser_send_recycles_at_once(self):
        seen = self.run_stalled("browser", self.bad_key)
        self.assertEqual({"ending": True, "words": ["recycle"], "handler_done": False, "upload": False}, seen)

    def test_leaving_twice_ends_once_and_a_non_consented_connection_ends_nothing(self):
        state, pipe, _ = up.consented(self)
        other = ta.TrialState(state.control, state.register)
        conn = other.admit()
        other.leave(conn)
        other.leave(conn)
        self.assertFalse(other.ending)
        state.leave(state.consented_connection)
        state.leave(state.consented_connection)
        self.assertEqual(["recycle"], pipe.read())


class OneSessionOneConnectionTests(unittest.TestCase):
    """Blocker 3: a consent click queued on connection A can never grant to the same session on B."""

    def state(self):
        return up.ConsentTests.state(self)

    def test_the_same_session_on_a_second_connection_is_refused_and_the_queued_click_grants_nothing(self):
        state = self.state()
        a = state.admit()
        self.assertTrue(state.learn(a, "s1"))  # the consent card is shown on A; its click is queued
        state.leave(a)  # A disconnects
        b = state.admit()
        self.assertFalse(state.learn(b, "s1"))  # the same session resumed on B: refused (the gate closes B)
        self.assertEqual("tabs", state.grant("s1", t.INVITED))  # the queued click continues: nothing granted
        self.assertIsNone(state.consented_session)
        self.assertFalse(state.is_consented("s1"))

    def test_grant_also_needs_the_sessions_first_connection(self):
        """A second guard: even if a connection were ever mapped to a session first served elsewhere (the
        gate closes such a connection, and learn refuses it), the consent is not granted to it."""
        state = self.state()
        a = state.admit()
        state.learn(a, "s1")
        state.leave(a)
        b = state.admit()
        state._connections[b] = "s1"  # as if learn's refusal had been bypassed
        self.assertEqual("tabs", state.grant("s1", t.INVITED))
        self.assertIsNone(state.consented_session)

    def test_the_gate_removes_every_request_to_resume_a_session(self):
        state = self.state()
        seen = {}

        async def app(scope, receive, send):
            seen["protocols"] = _parse_subprotocols(Headers(scope=scope))  # exactly as Streamlit reads them
            seen["subprotocols"] = scope.get("subprotocols")
            await send({"type": "websocket.close", "code": 1000})
        scope = t.ws_scope(tok=t.token(), resume="s1")
        scope["subprotocols"] = ["streamlit", "xsrf-token", "s1"]
        rec = t.Recorder()
        rec.app = app
        t.run({"register": state.register, "state": state}, scope, rec)
        self.assertEqual(("streamlit", "xsrf-token", None), seen["protocols"])  # no session to resume
        self.assertEqual(["streamlit", "xsrf-token"], seen["subprotocols"])

    def test_without_the_launcher_resumption_is_left_to_the_register(self):
        register = ta.SessionRegister()
        register.bind("s1", t.INVITED, t.ISSUED)
        seen = {}

        async def app(scope, receive, send):
            seen["protocols"] = _parse_subprotocols(Headers(scope=scope))
            await send({"type": "websocket.close", "code": 1000})
        rec = t.Recorder()
        rec.app = app
        t.run({"register": register, "state": ta.TrialState(None, register)}, t.ws_scope(tok=t.token(), resume="s1"),
              rec)
        self.assertEqual(("streamlit", "xsrf-token", "s1"), seen["protocols"])  # samples only: unchanged

    def test_a_connection_reporting_a_session_already_served_elsewhere_is_closed(self):
        state = self.state()
        first = state.admit()
        state.learn(first, "s1")
        state.leave(first)
        sent = []

        async def app(scope, receive, send):
            await send({"type": "websocket.accept"})
            await send(hello("s1"))  # Streamlit says this connection serves s1 again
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
        asyncio.run(gate(t.ws_scope(tok=t.token()), receive, send))
        self.assertTrue(any(m["type"] == "websocket.close" for m in sent))
        self.assertFalse(any(m.get("bytes") == b"page" for m in sent))
        self.assertEqual("tabs", state.grant("s1", t.INVITED))


class PausingControl(ta.Control):
    """A real control pipe that pauses just before (or just after) writing `arm`, as a busy thread might."""

    def __init__(self, fd, after=False):
        super().__init__(fd, up.never_returns)
        self.after = after
        self.at, self.go = threading.Event(), threading.Event()

    def send(self, word, when=None):
        if word == tc.ARM and not self.after:
            self.at.set()
            self.go.wait(5)
        ok = super().send(word, when)
        if word == tc.ARM and self.after:
            self.at.set()
            self.go.wait(5)
        return ok


class ProcessingAdmissionTests(unittest.TestCase):
    """Blocker 4 (plan section 10's paused-admission test): an ending that wins the race means no reading."""

    def race(self, after):
        pipe = up.Pipe(self)
        control = PausingControl(pipe.write_fd, after=after)
        state = ta.TrialState(control, ta.SessionRegister())
        result = {"entered": False, "raised": None}

        def run():
            try:
                with state.processing(wait=1):
                    result["entered"] = True
            except Exception as error:  # noqa: BLE001
                result["raised"] = type(error)
        worker = threading.Thread(target=run)
        worker.start()
        self.assertTrue(control.at.wait(5))  # paused at the arm
        state.end()  # End session wins the race
        control.go.set()
        worker.join(5)
        return result, pipe.read(), state

    def test_paused_before_the_arm_then_ended_never_enters(self):
        result, words, state = self.race(after=False)
        self.assertEqual({"entered": False, "raised": ta.Ending}, result)
        self.assertEqual(["recycle"], words)  # the arm was refused, not silently dropped
        self.assertFalse(state._slot.locked())

    def test_an_arm_the_launcher_never_got_means_no_reading_even_before_ending_is_set(self):
        pipe = up.Pipe(self)
        control = ta.Control(pipe.write_fd, up.never_returns)
        state = ta.TrialState(control, ta.SessionRegister())
        control.send(tc.RECYCLE)  # the recycle already sent (the process is being ended), `ending` not yet set
        self.assertFalse(state.ending)
        entered = []
        with self.assertRaises(ta.Ending):
            with state.processing(wait=1):
                entered.append(True)
        self.assertEqual([], entered)
        self.assertEqual(["recycle"], pipe.read())  # no arm, and no disarm for an arm never written
        self.assertFalse(state._slot.locked())

    def test_paused_just_after_the_arm_then_ended_never_enters(self):
        result, words, state = self.race(after=True)
        self.assertEqual({"entered": False, "raised": ta.Ending}, result)
        self.assertEqual(["arm", "recycle"], words)  # armed then recycled: the launcher ends the process
        self.assertFalse(state._slot.locked())


def page_text(at) -> str:
    """Everything the page put on screen (every element's own protobuf, as text)."""
    out = []

    def walk(node):
        proto = getattr(node, "proto", None)
        if proto is not None:
            out.append(str(proto))
        for child in getattr(node, "children", {}).values():
            walk(child)
    walk(at._tree)
    return "\n".join(out)


def qflow_upload(data):
    """A real upload record for an "other" file (the page reads its name and bytes to check for a cash-basis report)."""
    import quickbooks_upload
    return quickbooks_upload.Upload(1, "File in box 2.xlsx", data)


class NoFileNameTests(unittest.TestCase):
    """Blocker 5: no refusal, error or title on the trial page repeats the shop's own file name."""

    def page(self, uploads, **patches):
        pieces = up.TrialPagePieces()
        pieces.addCleanup = self.addCleanup
        state, consent = up.TrialPagePieces.consented_state(pieces)
        self.pipe = pieces.pipe
        with contextlib.ExitStack() as stack:
            stack.enter_context(consent)
            for target, value in patches.items():
                stack.enter_context(mock.patch(target.replace("__", "."), **value))
            at = up.TrialPagePieces.run_page(pieces, state, uploads=uploads)
        self.assertFalse(at.exception, at.exception)
        return at

    def named(self, data):
        return up.FakeUpload(f"{up.NAME_MARKER}.xlsx", data)

    def test_no_validation_failure_shows_the_file_name(self):
        cases = {
            "broken": ((self.named(b"not an excel file"), None), upload_limits.BROKEN, {}),
            "too big": ((self.named(b"PK" + b"x" * 5_000_001), None), upload_limits.TOO_BIG, {}),
            "too much inside": ((self.named(up.workbook(part_size=3_000_000)), None), upload_limits.TOO_MUCH, {}),
            "not QuickBooks": ((self.named(up.workbook()), None), "reads only two reports for now", {}),
            "another file alongside": ((self.named(up.workbook()), up.FakeUpload(f"{up.NAME_MARKER}2.xlsx",
                                                                                up.workbook())),
                                       "reads only two reports for now",
                                       {"quickbooks_upload__sort_files": {"return_value": SimpleNamespace(
                                           quickbooks=True, other=[qflow_upload(up.workbook())])}}),
            "a reader failure": ((self.named(up.workbook()), None), "MargenX couldn't read this file",
                                 {"quickbooks_upload__sort_files": {"side_effect": ValueError(up.NAME_MARKER)}}),
        }
        for name, (uploads, expected, patches) in cases.items():
            with self.subTest(name):
                at = self.page(uploads, **patches)
                shown = page_text(at)
                self.assertIn(expected, " ".join(e.value for e in at.error))
                self.assertNotIn(up.NAME_MARKER, shown)

    def test_a_refusal_names_the_box(self):
        at = self.page((self.named(b"not an excel file"), None))
        self.assertTrue(at.error[0].value.startswith("File in box 1:"), at.error[0].value)

    def test_a_real_quickbooks_report_is_shown_under_its_box_never_its_file_name(self):
        at = self.page((self.named(qf.xlsx(qf.pnl_rows())), None))
        shown = page_text(at)
        self.assertNotIn(up.NAME_MARKER, shown)
        self.assertIn("File in box 1", shown)
        self.assertEqual(["arm", "disarm"], self.pipe.read())


class LauncherOrderTests(unittest.TestCase):
    """Warnings: arm/disarm in their order, a read error is unexplained, the 0.1 s control polling."""

    supervisor = sup.SupervisorTests.supervisor
    generation = sup.SupervisorTests.generation

    def test_a_disarm_then_arm_read_together_starts_a_new_deadline(self):
        s = self.supervisor()
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        os.set_blocking(read_fd, False)
        proc = sup.sleeper()
        self.addCleanup(launch.kill_app, proc)
        gen = launch.Generation(proc, read_fd, self.mono())
        self.addCleanup(gen.close)
        os.write(write_fd, b"alive\narm\n")
        self.assertIsNone(s.check(gen))
        self.mono.now += 50
        os.write(write_fd, b"alive\ndisarm\narm\n")  # the first run done, a second one started: one read
        self.assertIsNone(s.check(gen))
        self.assertEqual(self.mono(), gen.armed_at)  # the new run's own start
        self.mono.now += 50  # 100 s after the first arm, 50 s into the second run
        os.write(write_fd, b"alive\n")
        self.assertIsNone(s.check(gen))  # not killed early
        self.mono.now += launch.WORK_SECONDS - 49
        os.write(write_fd, b"alive\n")
        self.assertEqual("work took too long", s.check(gen))

    def test_a_read_error_on_the_pipe_is_unexplained(self):
        s = self.supervisor()
        gen = self.generation(s, b"recycle\n")
        with mock.patch.object(launch.os, "read", side_effect=OSError(5, "I/O error")):
            reason = s.check(gen)
        self.assertEqual("a control pipe read error", reason)
        self.assertFalse(s.end(gen, reason))
        self.assertGreaterEqual(s.cutoff, self.wall() + tc.CUTOFF_MARGIN_SECONDS)
        # A read error during the run, then a clean end on the final read: still not a full, clean read.
        s = self.supervisor()
        gen = self.generation(s, b"recycle\n")
        with mock.patch.object(launch.os, "read", side_effect=OSError(5, "I/O error")):
            gen.read(self.mono())
        self.assertFalse(gen.drain())
        self.assertTrue(gen.reached_end)
        # During the final read of a dead MargenX's pipe too: never taken as its clean end.
        s = self.supervisor()
        gen = self.generation(s, b"recycle\n")
        with mock.patch.object(launch.os, "read", side_effect=OSError(5, "I/O error")):
            self.assertFalse(gen.drain())
        self.assertTrue(gen.read_failed)

    def test_the_launcher_reads_the_control_pipe_every_tenth_of_a_second(self):
        self.assertEqual(0.1, launch.POLL_SECONDS)
        import inspect
        self.assertEqual(launch.POLL_SECONDS, inspect.signature(launch.run).parameters["poll_seconds"].default)


class StorageReservationTests(unittest.TestCase):
    """Warning: uploads still arriving count against the cap of two stored files."""

    def test_stored_plus_receiving_never_passes_the_cap(self):
        state, _, _ = up.consented(self)
        first = state.issue("s1", 1)[0]
        self.assertTrue(state.begin_upload("s1", first))
        self.assertTrue(state.commit("s1", SimpleNamespace(file_id=first, data=b"x")))
        state.finish_upload(first)
        second, third = state.issue("s1", 1)[0], state.issue("s1", 1)[0]
        self.assertTrue(state.begin_upload("s1", second))  # one stored + one arriving = the cap
        self.assertFalse(state.begin_upload("s1", third))  # a third would make three stored files
        state.finish_upload(second)  # the second failed: its room is free again
        fourth = state.issue("s1", 1)[0]
        self.assertTrue(state.begin_upload("s1", fourth))


RELOAD_HARNESS = r"""
(function(){
  var now=0, timers=[], location=null, fetches=0;
  var at=null;var w={location:{replace:function(p){location=p;at=now;}}};
  function setInterval(f,ms){timers.push({f:f,ms:ms,at:ms,every:true});return timers.length;}
  function setTimeout(f,ms){timers.push({f:f,ms:ms,at:now+ms,every:false});return timers.length;}
  function clearInterval(i){timers[i-1].dead=true;}
  function clearTimeout(i){timers[i-1].dead=true;}
  var D={now:function(){return now;}};
  function AbortController(){var self=this;this.signal={aborted:false};this.abort=function(){self.signal.aborted=true;};}
  function fetch(){fetches++;return new Promise(function(){});}  // never answers, never fails
  var run=new Function('window','setInterval','setTimeout','clearInterval','clearTimeout','Date','AbortController',
                       'fetch', SCRIPT);
  run(w,setInterval,setTimeout,clearInterval,clearTimeout,D,AbortController,fetch);
  for(now=0; now<=40000 && location===null; now+=100){
    timers.forEach(function(t){if(!t.dead && t.at<=now){t.f(); if(t.every){t.at+=t.ms;}else{t.dead=true;}}});
  }
  return JSON.stringify({location:location, at:at, fetches:fetches});
})()
"""


class ReloadScriptTests(unittest.TestCase):
    """Warning: a check that never finishes can't keep the page from reloading."""

    def test_the_script_gives_each_check_a_timeout_and_reloads_after_30_seconds_without_an_answer(self):
        script = ta.reload_script("0" * 32)
        self.assertIn("new AbortController()", script)
        self.assertIn("c.abort();},5000)", script)
        self.assertIn("if(Date.now()-heard>30000){go('/?ended=1');return;}", script)  # checked before any fetch
        self.assertIn("if(busy)return;", script)  # checks never pile up

    @unittest.skipUnless(shutil.which("node") or shutil.which("osascript"), "needs a JavaScript engine")
    def test_with_every_check_pending_forever_the_page_still_reloads_after_30_seconds(self):
        import json
        code = RELOAD_HARNESS.replace("SCRIPT", json.dumps(ta.reload_script("0" * 32)))
        if shutil.which("node"):
            out = subprocess.run(["node", "-e", f"console.log({code})"], capture_output=True, text=True, timeout=30)
        else:
            out = subprocess.run(["osascript", "-l", "JavaScript", "-e", code], capture_output=True, text=True,
                                 timeout=30)
        result = json.loads(out.stdout.strip())
        self.assertEqual("/?ended=1", result["location"])
        self.assertLessEqual(result["at"], 32000)
        self.assertLessEqual(result["fetches"], 1)  # the one pending check was never joined by others


if __name__ == "__main__":
    unittest.main()
