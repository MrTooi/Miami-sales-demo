"""The second-tab message (trial_access.SECOND_TAB_SCRIPT): a fixed script added to the HTML of "/" only.

A second tab's live connection is refused by the gate while another tab holds the consent (unchanged); the page
used to sit on Streamlit's grey loading screen forever. The gate now adds a fixed script to the page's HTML that
explains it. These tests check where it goes and that nothing about access changes; the gate's own tests
(test_trial_access, test_trial_uploads, test_trial_review_*) still check every refusal.
"""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import trial_access as ta
import tests.test_trial_access as t

ROOT = Path(__file__).resolve().parents[1]

PAGE_HTML = (b"<!doctype html><html><head><meta charset=\"utf-8\"><script>window.x=1</script></head>"
             b"<body><div id=\"root\"></div></body></html>")


class HtmlApp:
    """Stands in for Streamlit: answers with the given body and headers, and records the request it got."""

    def __init__(self, body=PAGE_HTML, headers=((b"content-type", b"text/html; charset=utf-8"),), chunks=1):
        self.body, self.headers, self.chunks = body, list(headers), chunks
        self.scopes = []

    async def __call__(self, scope, receive, send):
        self.scopes.append(scope)
        await send({"type": "http.response.start", "status": 200,
                    "headers": [*self.headers, (b"content-length", str(len(self.body)).encode())]})
        size = max(1, len(self.body) // self.chunks)
        parts = [self.body[i:i + size] for i in range(0, len(self.body), size)] or [b""]
        for n, part in enumerate(parts):
            await send({"type": "http.response.body", "body": part, "more_body": n < len(parts) - 1})


def serve(app, scope):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    gate = ta.TrialGate(app, config=t.CONFIG, checker=t.checker(), register=ta.SessionRegister())
    asyncio.run(gate(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start, body


class SecondTabScriptTests(unittest.TestCase):
    def test_the_page_carries_exactly_the_fixed_script(self):
        for chunks in (1, 3):  # one piece or several: the same result
            app = HtmlApp(chunks=chunks)
            start, body = serve(app, t.http_scope("/", tok=t.token(),
                                                  extra=[(b"accept-encoding", b"gzip, deflate, br")]))
            self.assertEqual(200, start["status"])
            self.assertEqual(1, body.count(ta.SECOND_TAB_SCRIPT.encode()))
            self.assertEqual(PAGE_HTML.replace(b"</head>", ta.SECOND_TAB_SCRIPT.encode() + b"</head>"), body)
            headers = dict(start["headers"])
            self.assertEqual(str(len(body)).encode(), headers[b"content-length"])
            self.assertEqual(1, [k for k, _ in start["headers"]].count(b"content-length"))
            self.assertEqual(b"no-store", headers[b"cache-control"])  # the security headers are still there
            # The page is asked for uncompressed, so the script can be added.
            self.assertNotIn(b"accept-encoding", [k for k, _ in app.scopes[0]["headers"]])

    def test_no_other_path_gets_it(self):
        for path in ("/_stcore/health", "/static/js/index.js", "/media/abc.png", "/other", "/index.html"):
            app = HtmlApp()
            start, body = serve(app, t.http_scope(path, tok=t.token(), extra=[(b"accept-encoding", b"gzip")]))
            self.assertEqual(PAGE_HTML, body, path)
            self.assertIn(b"accept-encoding", [k for k, _ in app.scopes[0]["headers"]], path)

    def test_only_an_uncompressed_html_page_is_changed(self):
        for headers in (((b"content-type", b"application/json"),),
                        ((b"content-type", b"text/html"), (b"content-encoding", b"gzip"))):
            start, body = serve(HtmlApp(headers=headers), t.http_scope("/", tok=t.token()))
            self.assertEqual(PAGE_HTML, body)
        start, body = serve(HtmlApp(body=b"<html>no head</html>"), t.http_scope("/", tok=t.token()))
        self.assertEqual(b"<html>no head</html>", body)
        start, body = serve(HtmlApp(), t.http_scope("/", method="HEAD", tok=t.token()))
        self.assertNotIn(ta.SECOND_TAB_SCRIPT.encode(), body)

    def test_refusals_are_unchanged_and_carry_no_script(self):
        for scope in (t.http_scope("/"), t.http_scope("/", tok=t.token(email="someone@example.com")),
                      t.http_scope("/", tok=t.token(), host="other.example.com")):
            app = HtmlApp()
            start, body = serve(app, scope)
            self.assertEqual(403, start["status"])
            self.assertEqual([], app.scopes)  # never reached the app
            self.assertNotIn(b"<script", body)

    def test_the_script_is_fixed_and_carries_no_data(self):
        script = ta.SECOND_TAB_SCRIPT
        self.assertTrue(script.startswith("<script>") and script.endswith("</script>"))
        self.assertEqual(1, script.count("<script"))
        self.assertIn(ta.SECOND_TAB_MESSAGE, script)
        self.assertEqual("MargenX may already be open in another tab. If it is, close this tab and use the other "
                         "one, or press End session there. If not, wait a moment or reload this page.",
                         ta.SECOND_TAB_MESSAGE)
        self.assertFalse(set("'\"\\<>") & set(ta.SECOND_TAB_MESSAGE))  # safe inside the script's quotes
        self.assertNotIn("http", script)  # no outside address: it asks this copy's own health check only
        self.assertIn("fetch('/_stcore/health'", script)
        # The conditions: never before 8 seconds, never before two connections closed without opening, never
        # once one opened or the app's content is there, and gone again as soon as either happens.
        for part in ("Date.now()-start<8000", "failed<2", "if(opened||content()){hide();return;}",
                     "addEventListener('open',function(){ok=true;opened=true;hide();",
                     "addEventListener('close',function(){if(!ok){failed++;}})"):
            self.assertIn(part, script)


    def test_a_restarting_tab_never_shows_it(self):
        # The PR #154 review, finding 4: the owner's only tab, reloading after End session ("?ended=1") or after a
        # reload of the consented tab (its own live connection opened before in this tab session), is never told
        # it's "another tab", whatever its connections do while the copy restarts.
        script = ta.SECOND_TAB_SCRIPT
        self.assertIn("var restarting=/(^|[?&])ended=1(&|$)/.test(window.location.search);", script)
        self.assertIn("try{was=(window.name==='mx-tab-connected');}catch(e){}", script)
        self.assertIn("try{window.name='mx-tab-connected';}catch(e){}", script)
        self.assertNotIn("sessionStorage", script)  # a tab opened from another page can copy it (round 2, warning 3)
        # Both stop the message before anything else is checked; the reload one for 30 seconds only.
        self.assertIn("if(restarting||(was&&Date.now()-start<30000)||Date.now()-start<8000||failed<2||asking)return;",
                      script)
        self.assertEqual(1, script.count("show();"))  # the one place it can be shown is behind that check
        self.assertLess(script.index("if(restarting||(was&&"), script.index("show();"))
        # The flag is per tab and holds no data: a fixed key and a fixed value.
        self.assertEqual(2, script.count("'mx-tab-connected'"))


# The script's behaviour, executed (the PR #154 review, warning 1): a small harness gives the script a fake page, a
# fake WebSocket, a fake clock and a fake health check, plays each case, and reports whether the message showed. It
# runs under Node.js where there is one (GitHub's Ubuntu runners have it); the test skips cleanly where there isn't.
HARNESS = r"""
async function play(code, c) {
  let now = 0, tick = null, box = null;
  const sockets = [];
  const store = {};
  const body = {appendChild(el) { box = el; el.remove = () => { box = null; }; }};
  const document = {
    body,
    createElement() { return {style: {}, setAttribute() {}, textContent: ""}; },
    querySelectorAll(sel) {
      if (!c.content) return [];
      return [{querySelector() { return null; }}];  // real app content, not the grey skeleton
    },
    querySelector() { return null; },
  };
  class FakeSocket {
    constructor(u) { this.handlers = {}; sockets.push(this); }
    addEventListener(kind, fn) { (this.handlers[kind] = this.handlers[kind] || []).push(fn); }
    fire(kind) { (this.handlers[kind] || []).forEach(fn => fn()); }
  }
  const window = {
    name: c.name || "",
    WebSocket: FakeSocket,
    location: {search: c.search || ""},
    sessionStorage: {getItem(k) { return k in store ? store[k] : null; }, setItem(k, v) { store[k] = String(v); }},
  };
  if (c.flag) store["mx-tab-connected"] = "1";
  const fetch = () => c.offline ? Promise.reject(new Error("offline")) : Promise.resolve({ok: true});
  const setInterval = (fn) => { tick = fn; return 1; };
  const DateStub = {now: () => now};
  const run = new Function("window", "document", "fetch", "setInterval", "Date", code);
  run(window, document, fetch, setInterval, DateStub);
  const seen = [];
  for (let second = 1; second <= c.seconds; second++) {
    now = second * 1000;
    for (const [at, what] of c.events) {
      if (at === second) {
        if (what === "new") new window.WebSocket("ws://x/_stcore/stream");
        else sockets[sockets.length - 1].fire(what);
      }
    }
    tick();
    for (let i = 0; i < 5; i++) await Promise.resolve();  // the health check's answer
    seen.push(box ? (box.textContent || "") : "");
  }
  return seen;
}
async function main(code) {
  const refused = [[1, "new"], [1, "close"], [3, "new"], [3, "close"]];
  const cases = {
    slow: {seconds: 15, events: [[1, "new"]]},
    refused: {seconds: 14, events: [...refused, [12, "new"], [12, "open"]]},
    slowAfterTwoFailures: {seconds: 10, events: [...refused, [5, "new"]]},
    offline: {seconds: 12, events: refused, offline: true},
    ended: {seconds: 12, events: refused, search: "?ended=1"},
    reload: {seconds: 12, events: refused, name: "mx-tab-connected"},
    longReload: {seconds: 34, events: refused, name: "mx-tab-connected"},
    openedFromAnotherPage: {seconds: 12, events: refused, flag: true},
    content: {seconds: 12, events: refused, content: true},
    oneFailure: {seconds: 12, events: [[1, "new"], [1, "close"], [3, "new"]]},
  };
  const out = {};
  for (const name in cases) out[name] = await play(code, cases[name]);
  return out;
}
"""


class ScriptBehaviourTests(unittest.TestCase):
    """The script itself, executed with Node.js (skipped where Node.js isn't installed)."""

    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if node is None:
            raise unittest.SkipTest("Node.js isn't installed here; this runs where it is (GitHub's Ubuntu runners)")
        code = ta.SECOND_TAB_SCRIPT[len("<script>"):-len("</script>")]
        program = HARNESS + "\nmain(" + json.dumps(code) + ").then(r => console.log(JSON.stringify(r)));\n"
        done = subprocess.run([node, "-"], input=program, capture_output=True, text=True, timeout=60)
        if done.returncode != 0:
            raise AssertionError(done.stderr)
        cls.seen = json.loads(done.stdout)

    def shown_at(self, case):
        return [second + 1 for second, text in enumerate(self.seen[case]) if text]

    def test_a_refused_tab_shows_the_qualified_message_and_hides_it_once_connected(self):
        self.assertEqual(list(range(8, 12)), self.shown_at("refused"))  # from 8 s, until a connection opens at 12 s
        self.assertEqual(ta.SECOND_TAB_MESSAGE, next(t for t in self.seen["refused"] if t))

    def test_a_slow_load_whose_connection_is_still_pending_never_shows_it(self):
        self.assertEqual([], self.shown_at("slow"))
        self.assertEqual([], self.shown_at("oneFailure"))

    def test_a_slow_load_after_two_failures_gets_words_that_are_honest_for_it(self):
        # It can't be told apart from a refused tab, so the words say what to do in both cases.
        self.assertEqual(list(range(8, 11)), self.shown_at("slowAfterTwoFailures"))
        self.assertIn("If not, wait a moment or reload this page.", self.seen["slowAfterTwoFailures"][-1])

    def test_offline_restarting_or_connected_tabs_never_show_it(self):
        for case in ("offline", "ended", "reload", "content"):
            self.assertEqual([], self.shown_at(case), case)

    def test_a_tab_opened_from_another_page_still_gets_the_explanation(self):
        # It may copy the opener's sessionStorage (the old flag), but not its window.name: the round-2 review,
        # warning 3.
        self.assertEqual(list(range(8, 13)), self.shown_at("openedFromAnotherPage"))

    def test_the_reload_guard_only_lasts_30_seconds(self):
        self.assertEqual(list(range(30, 35)), self.shown_at("longReload"))


DRIVER = textwrap.dedent(r'''
    import asyncio, gzip, json, os, socket, sys
    sys.path.insert(0, os.getcwd())
    read_fd, write_fd = os.pipe()
    os.environ["MARGINX_SUPERVISOR_FD"] = str(write_fd)  # a copy that takes uploads, as on the website
    import tests.test_trial_access as t
    os.environ.update(t.SETTINGS)
    import trial_access as ta
    ta._CHECKERS[ta.TrialConfig.from_environ(os.environ)] = t.checker()  # the made-up login's key
    import trial_app
    import uvicorn

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = t.token()

    async def get(path, encoding="gzip, deflate, br"):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write((f"GET {path} HTTP/1.1\r\nHost: {t.HOST}\r\ncf-access-jwt-assertion: {token}\r\n"
                      f"Accept-Encoding: {encoding}\r\nConnection: close\r\n\r\n").encode())
        data = await asyncio.wait_for(reader.read(), 30)
        writer.close()
        head, _, body = data.partition(b"\r\n\r\n")
        if b"content-encoding: gzip" in head.lower():
            body = gzip.decompress(body)
        return int(head.split()[1]), body.decode("utf-8", "replace")

    async def main():
        server = uvicorn.Server(uvicorn.Config(trial_app.app, host="127.0.0.1", port=port, log_level="warning",
                                               lifespan="on"))
        serving = asyncio.ensure_future(server.serve())
        while not server.started:
            await asyncio.sleep(0.05)
        out = {}
        for path in ("/", "/_stcore/health", "/?ended=1"):
            status, body = await get(path)
            out[path] = [status, body.count(ta.SECOND_TAB_SCRIPT), "<div id=\"root\">" in body]
        server.should_exit = True
        await serving
        print("RESULT " + json.dumps(out))

    asyncio.run(main())
''')


class RealServerTests(unittest.TestCase):
    """The real stack (uvicorn, Streamlit's real page and its compression, the real gate), in its own process, with
    a made-up login: the page carries the script exactly once, whatever compression the browser asks for."""

    def test_the_real_page_carries_the_script_once(self):
        with tempfile.TemporaryDirectory() as folder:
            driver = Path(folder) / "driver.py"
            driver.write_text(DRIVER)
            nowhere = "http://127.0.0.1:9"
            env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""),
                   "HTTPS_PROXY": nowhere, "https_proxy": nowhere}
            done = subprocess.run([sys.executable, str(driver)], cwd=str(ROOT), env=env, capture_output=True,
                                  text=True, timeout=240)
        lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
        self.assertTrue(lines, done.stderr[-3000:])
        result = json.loads(lines[-1][len("RESULT "):])
        self.assertEqual([200, 1, True], result["/"])
        self.assertEqual([200, 1, True], result["/?ended=1"])  # the page after End session reloads: the same page
        self.assertEqual(200, result["/_stcore/health"][0])
        self.assertEqual(0, result["/_stcore/health"][1])


if __name__ == "__main__":
    unittest.main()
