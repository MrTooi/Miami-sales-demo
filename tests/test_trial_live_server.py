"""The uploads PR (issue #131, plan v7; PR #152 round-2 review, B2): the real server stack, with a stalled network.

In its own process: the real uvicorn server, Streamlit's real runtime and page (`trial_app.app`, exactly as the
image builds it), the real trial gate and upload store, and a real control pipe read by this test. A made-up login
(a local signing key) stands in for Cloudflare, and a thin layer between uvicorn and the app stands in for a
network that stops moving: from a chosen moment, it never completes the sends it is asked to stall (and ignores
cancellation, as a stuck transport or a stuck cleanup would). Each case: the consented tab's connection starts
closing while that is stalled; the copy must still ask for its recycle at once, and another upload must be refused.
Round-4 review, blocker 1: with a report already stored, a request for upload addresses naming no file (what the pinned
upload box sends after refusing an oversized file in the browser) gets Streamlit's empty answer and ends nothing; one
naming two files still recycles. Everything is made up; nothing leaves this machine.
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DRIVER = textwrap.dedent(r'''
    import asyncio, json, os, socket, sys, time
    sys.path.insert(0, os.getcwd())
    case = sys.argv[1]
    read_fd, write_fd = os.pipe()
    os.set_blocking(read_fd, False)
    os.environ["MARGINX_SUPERVISOR_FD"] = str(write_fd)  # before trial_access is imported: it reads it then
    import tests.test_trial_access as t
    os.environ.update(t.SETTINGS)
    import trial_access as ta
    assert ta.STATE.control is not None
    ta._CHECKERS[ta.TrialConfig.from_environ(os.environ)] = t.checker()  # the made-up login's key
    import trial_app
    import uvicorn
    import websockets
    from streamlit.proto.BackMsg_pb2 import BackMsg
    from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
    from streamlit.runtime import Runtime
    from streamlit.web.server.starlette.starlette_app_utils import generate_xsrf_token_string

    stall = {"close": False, "sends": False}

    async def stuck():
        while True:  # a send that never completes, and ignores cancellation
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                continue

    async def network(scope, receive, send):
        async def stalling(message):
            kind = message.get("type")
            if (kind == "websocket.close" and stall["close"]) or (kind == "websocket.send" and stall["sends"]):
                await stuck()
            await send(message)
        await trial_app.app(scope, receive, stalling)

    words = []
    def pipe_words():
        try:
            while True:
                data = os.read(read_fd, 65536)
                if not data:
                    break
                words.extend(w for w in data.decode().split() if w != "alive")
        except BlockingIOError:
            pass
        return words

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = t.token()
    xsrf = generate_xsrf_token_string(b"k" * 16)
    cookie = f"_streamlit_xsrf={xsrf}"

    async def upload(session, file_id):
        body = (b"--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"r.xlsx\"\r\n"
                b"Content-Type: application/octet-stream\r\n\r\nmade-up\r\n--b--\r\n")
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        head = (f"PUT /_stcore/upload_file/{session}/{file_id} HTTP/1.1\r\nHost: {t.HOST}\r\nOrigin: {t.ORIGIN}\r\n"
                f"cf-access-jwt-assertion: {token}\r\nX-Xsrftoken: {xsrf}\r\nCookie: {cookie}\r\n"
                f"Content-Type: multipart/form-data; boundary=b\r\nContent-Length: {len(body)}\r\n"
                f"Connection: close\r\n\r\n").encode()
        writer.write(head + body)
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), 10)
        writer.close()
        return int(line.split()[1])

    async def main():
        server = uvicorn.Server(uvicorn.Config(network, host="127.0.0.1", port=port, log_level="warning",
                                               lifespan="on"))
        serving = asyncio.ensure_future(server.serve())
        while not server.started:
            await asyncio.sleep(0.05)
        out = {}
        ws = await websockets.connect(f"ws://{t.HOST}/_stcore/stream", host="127.0.0.1", port=port,
                                      origin=t.ORIGIN, subprotocols=["streamlit", xsrf],
                                      additional_headers={"cf-access-jwt-assertion": token, "Cookie": cookie},
                                      max_size=None, open_timeout=30, proxy=None, ping_interval=None)
        rerun = BackMsg()
        rerun.rerun_script.query_string = ""
        await ws.send(rerun.SerializeToString())
        session = None
        deadline = time.monotonic() + 90
        while session is None and time.monotonic() < deadline:  # Streamlit's own first message names the session
            msg = ForwardMsg.FromString(await asyncio.wait_for(ws.recv(), 90))
            if msg.WhichOneof("type") == "new_session":
                session = msg.new_session.initialize.session_id
        granted = "no session"
        while time.monotonic() < deadline:  # the page binds the session to the login while it runs
            granted = ta.STATE.grant(session, t.INVITED)
            if granted != "unavailable":
                break
            await asyncio.sleep(0.1)
        out["granted"] = granted
        store = Runtime.instance().uploaded_file_mgr
        first = store.get_upload_urls(session, ["r.xlsx"])[0].file_id
        out["before"] = await upload(session, first)  # the consented tab's upload works
        later = store.get_upload_urls(session, ["r.xlsx"])[0].file_id
        generation = ta.STATE.generation
        if case in ("empty", "two"):
            # Round-4 review, blocker 1: what the pinned upload box sends after refusing a file in the browser
            # (no file named), or a request for two files, with the report from box 1 already stored.
            ask = BackMsg()
            ask.file_urls_request.request_id = "r1"
            ask.file_urls_request.session_id = session
            ask.file_urls_request.file_names.extend([] if case == "empty" else ["a.xlsx", "b.xlsx"])
            await ws.send(ask.SerializeToString())
            out["answer"] = None
            until = time.monotonic() + 10
            try:
                while out["answer"] is None and time.monotonic() < until:
                    msg = ForwardMsg.FromString(await asyncio.wait_for(ws.recv(), 10))
                    if msg.WhichOneof("type") == "file_urls_response" and msg.file_urls_response.response_id == "r1":
                        out["answer"] = len(msg.file_urls_response.file_urls)
            except Exception:
                out["answer"] = "closed"
            waited = time.monotonic() + (5 if case == "two" else 1)
            while "recycle" not in pipe_words() and time.monotonic() < waited:
                await asyncio.sleep(0.05)
            out["words"] = pipe_words()
            out["ending"] = ta.STATE.ending
            out["first_stored"] = ta.STATE.stored(first)
            out["after"] = await upload(session, later)  # the session's next file
            out["stored"] = ta.STATE.stored(later)
            out["same_generation"] = ta.STATE.generation == generation
            print("RESULT " + json.dumps(out), flush=True)
            os._exit(0)
        if case == "close":
            stall["close"] = True
            # Not a valid message: Streamlit refuses it by closing the connection (code 1002); that close stalls.
            await ws.send(b"\xff" * 10)
        else:
            stall["sends"] = True
            await ws.send(rerun.SerializeToString())  # Streamlit's sender gets stuck on the stalled network
            await asyncio.sleep(0.5)
            ws.transport.abort()  # then the browser goes away: Streamlit's cleanup waits on the stuck sender
        waited = time.monotonic() + 5
        while "recycle" not in pipe_words() and time.monotonic() < waited:
            await asyncio.sleep(0.05)
        out["words"] = pipe_words()
        out["ending"] = ta.STATE.ending
        out["after"] = await upload(session, later)  # another upload while the closing is still stalled
        out["stored"] = ta.STATE.stored(later)
        out["same_generation"] = ta.STATE.generation == generation
        print("RESULT " + json.dumps(out), flush=True)
        os._exit(0)  # the stalled tasks never finish by design

    asyncio.run(main())
''')


class LiveServerStallTests(unittest.TestCase):
    def run_case(self, case):
        with tempfile.TemporaryDirectory() as folder:
            driver = Path(folder) / "driver.py"
            driver.write_text(DRIVER)
            nowhere = "http://127.0.0.1:9"
            env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""),
                   "HTTPS_PROXY": nowhere, "https_proxy": nowhere}
            done = subprocess.run([sys.executable, str(driver), case], cwd=str(ROOT), env=env, capture_output=True,
                                  text=True, timeout=240)
        lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
        self.assertTrue(lines, done.stderr[-3000:])
        return json.loads(lines[-1][len("RESULT "):])

    def check(self, result):
        self.assertEqual("granted", result["granted"])
        self.assertEqual(204, result["before"])
        self.assertIn("recycle", result["words"])
        self.assertTrue(result["ending"])
        self.assertEqual(403, result["after"])  # refused: the closing connection is already retired
        self.assertFalse(result["stored"])

    def test_streamlit_closing_the_consented_connection_on_a_stalled_network_recycles_at_once(self):
        self.check(self.run_case("close"))

    def test_the_browser_going_away_while_streamlits_cleanup_is_stuck_recycles_at_once(self):
        self.check(self.run_case("cleanup"))

    def test_a_request_naming_no_file_gets_an_empty_answer_and_keeps_the_report(self):
        # Round-4 review, blocker 1: the upload box's request after it refuses an oversized file in the browser.
        result = self.run_case("empty")
        self.assertEqual(("granted", 204), (result["granted"], result["before"]))
        self.assertEqual(0, result["answer"])  # Streamlit's own empty answer
        self.assertNotIn("recycle", result["words"])
        self.assertFalse(result["ending"])
        self.assertTrue(result["first_stored"])  # the report in box 1 is still there
        self.assertEqual(204, result["after"])  # and the session takes its next file
        self.assertTrue(result["stored"])
        self.assertTrue(result["same_generation"])

    def test_a_request_naming_two_files_still_recycles(self):
        result = self.run_case("two")
        self.assertIn("recycle", result["words"])
        self.assertTrue(result["ending"])
        self.assertFalse(result["first_stored"])
        self.assertEqual(403, result["after"])


if __name__ == "__main__":
    unittest.main()
