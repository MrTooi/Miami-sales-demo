# The website trial's release checks (PR B and the uploads PR, issue #131)

**Status:** this is the runbook. **Nothing is deployed, bought or switched on by this document or its PR.** The checks run on the operator-only copy (D-009, part 1: Alex only, made-up files only), on PR B's exact head, after Alex approves that commit on PR B (`docs/TRIAL_DEPLOYMENT.md`, section 0). Results go on PR B **in words only**: no email, token, cookie, or screenshot showing them.

**The one combined run (Alex, 2026-11-17 and 2026-11-23):** the whole run, the "Now (PR B)" parts and the "Uploads PR" parts below, happens **once, on the uploads PR's exact head**, after Alex approves that commit on the uploads PR. Every upload uses **made-up files only** (the operator-only copy, D-009 part 1).

**Scope (Alex, 2026-11-17, recorded on #131): PR B without uploads.** Trial uploads stay off (PR #137). So PR B runs every part of the six release checks that works with the made-up samples, and marks the rest **"uploads PR"**: those parts run in the PR that switches trial uploads on, on that PR's exact head. **No shop is invited until every part of all six checks has passed** on the exact version and settings the shop will use (plan section 3.5).

## What PR B changes, in plain words
| Change | Why | Where |
|---|---|---|
| **Stop-now** | Render's Suspend takes about 2 minutes to reach the copy (#141). The stop-now, run in Render's Shell, should cut open tabs within seconds (under 3 s in local tests with stand-ins; Render's time is measured in check 5) | `deploy/trial/stop_now.py`, `launch.py` |
| **Closed mode's own refusal** | B4 could show it only by a log line: with no Access rule, Cloudflare refuses first. Now MargenX's refusal says "This MargenX trial copy is closed." and carries `X-MargenX-Gate: closed` | `trial_access.py` |
| **The self-check** | Proves, from inside a running copy, that MargenX itself refuses requests that skip Cloudflare | `deploy/trial/self_check.py` |
| **A total deadline and a cap on login checks** (PR #137 follow-up) | A slow fetch of Cloudflare's keys could hold up other checks, a logout included. Now a check is refused after 8 s, and at most 8 run at once | `trial_access.py` (`TokenChecks`) |
| **Open tabs checked against Cloudflare's current keys** (PR #137 follow-up) | A key Cloudflare removed didn't cut an already-open tab. Now each open tab's login is checked again every 60 s, and closed if refused or if the check can't finish. A removed key cuts an open tab within about 6 minutes 10 seconds (the 5-minute cached key set, the next re-check 60 s later, and that check's 8-second deadline, plus a moment of scheduling) | `trial_access.py` |

The unit tests are in `tests/test_trial_release.py` and `tests/test_trial_deploy.py`. Each change was undone on purpose, one at a time, and the tests failed every time (list on PR B).

## What the uploads PR changes, in plain words (plan v7, reviewed PASS WITH WARNINGS on #131)
| Change | Why | Where |
|---|---|---|
| **One consent per MargenX process, for one tab** | Only the tab that pressed "I agree" can add files, and only while it is the only MargenX tab | `trial_access.py` (`TrialState`) |
| **Every ending ends the process** | End session, Log out, a closed or reloaded tab, a dropped connection, an expired login: the launcher kills MargenX's process group and starts a fresh, empty one. Nothing from the old one can be read, finished or sent | `deploy/trial/launch.py`, `trial_control.py` |
| **The launcher supervises MargenX** | A 60 s limit on reading a file, a 15 s heartbeat, a 1.2 GB memory limit, enforced from outside MargenX; core-file limits set to 0 (a crash collector reached by `|` or `@` in `core_pattern` can ignore them: check 6) | `deploy/trial/launch.py` |
| **Logouts survive restarts** | The launcher keeps the logout time and gives it to every new MargenX; after an unexplained ending, every earlier login must log in again | `trial_control.py`, `trial_access.py` |
| **Every upload checked before its body is read** | Login, Origin, Streamlit's XSRF token, the consented session, an unused address issued to it, the size; a 120 s deadline | `trial_access.py` (`TrialGate`, the upload store) |
| **Bad files refused first** | At most 5 MB; an Excel file at most 25 MB unpacked, 100 parts, no part over 1 MB packed more than 100 times | `upload_limits.py` |
| **Nothing on disk, nothing in logs** | Uploaded parts stay in memory; errors show a plain message and log no file name or content | `trial_app.py`, the page |
| **No file name in MargenX's own words** | MargenX's messages, refusals and result titles call each file "File in box 1" or "File in box 2", never the shop's own file name. (Streamlit's upload box, in the person's own browser, still lists the file they picked: that is the browser's display, not something MargenX writes.) | the page |
| **One session, one connection** | A copy that takes uploads never resumes a session on a new connection (a reconnecting tab gets a fresh page), so a click queued on a closed connection can't act through another. A samples-only copy (no launcher) still resumes as before | `trial_access.py` |
| **Endings never wait on the browser** | An expired login, a failed key re-check, Streamlit closing the connection, or the browser going away: the connection is retired, and the recycle asked for, before anything waits for the browser or for Streamlit's own cleanup | `trial_access.py` |
| **Plain words at the upload limit** | After 4 upload addresses in one session, the page says to press End session and start again | the page |
| **Plain words for a cash-basis export and the size limit** (release-run preparation) | A Profit and Loss Detail or Sales by Customer Detail exported on the cash basis is refused with what to do (export it with Accounting method: Accrual), not the general "reads only..." refusal; nothing from it is read. Next to the boxes, the page says each file can be at most 5 MB (5,000,000 bytes) and to export a shorter date range for a bigger one: a bigger file is refused by the upload itself and never reaches the page, so only the box's own error can show. A request for upload addresses naming no file (the box sends one after refusing a file in the browser) gets an empty answer and ends nothing (round-4 review) | the page, `quickbooks_upload.py` |
| **A logout is never claimed without its time** | A Log out right after End session still reaches the launcher; if it can't, it answers "Not allowed." (press Log out again) | `trial_access.py`, `trial_control.py` |

The unit and process tests are in `tests/test_trial_uploads.py`, `tests/test_trial_supervisor.py`, `tests/test_trial_stack.py` and `tests/test_trial_review_round1.py` (the round-1 manual review's sequences). Each check was undone on purpose, one at a time (list on the uploads PR).

## Before the run
- The uploads PR's manual review has passed on its exact head (PR B's has too), and Alex has approved that commit for the operator-only run in a comment on the uploads PR giving its full hash.
- **A new tunnel and token** (the operator tunnel was deleted after B4, #141): create it, its one public hostname with Protect with Access, as in `docs/TRIAL_DEPLOYMENT.md`, section 4.5. The token is pasted into Render by Alex only.
- **Made-up upload files ready** (never real ones): a made-up Profit and Loss Detail and Sales by Customer Detail built from `sample_data` (the #128 accuracy fixtures); a copy whose file name and contents carry unique marker text (for check 6); a broken file; a file over 5 MB; a highly compressed one; a file that isn't a QuickBooks report.
- Render: the service's branch is the uploads PR's branch; **Manual Deploy → that exact commit**, then the guide's section 5 order: verified offline first, the token second, Alex's exact-email allow rule last.
- **Budget:** the copy is billed by the second while it runs, within Alex's approved $30 a month. Suspend it as soon as the run ends.

## The six checks

### 1. Access and bypass
**Now (PR B):**
- Signed out, the app's address, `/_stcore/health`, `/media/...`, `/_stcore/upload_file/...` and the live connection all go to Cloudflare's login (B4 part 3 for the page and health; repeat for each).
- **Around the gate, from inside the copy:** in Render's Shell, `python /app/deploy/trial/self_check.py` must end with `all refused by MargenX itself; the copy is in open (invited person only)`. It covers: no login, a forged login for the invited email, another host name, the upload address, data sent to the page, Log out by GET and from another site, media, and the live connection. Each must get MargenX's own marked 403 (`X-MargenX-Gate`), the live connection included; a probe that can't run fails the check. These probes carry no valid login: the cross-site checks for a logged-in person are covered by the unit tests and the next bullets.
- An uninvited email gets no working code (B4 part 7 (b): a plus-alias of Alex's address got none); repeat once on this build.
- **A pending invite** (plan test requirement 1): with the allow rule not yet added (section 5, item 5), Alex's own email gets no working code.
- **Other host names:** only `app.margenx.org` reaches the copy. `margenx.org` and `www` still go to Netlify; any other name under the domain has no route.
- **The server itself** has no public address (B4 part 5, check 3: background worker; only `127.0.0.1:8501` and `127.0.0.1:20241` listening). Repeat the socket check on this build.
- **Cross-site:** a page on another site can't open the live connection (the gate checks Origin) or log Alex out (unit tests in `tests/test_trial_access.py`; the self-check's cross-site Log out probe).

**Uploads PR:**
- **The upload address with a valid login but no consent:** in the browser's developer tools, copy a `PUT` request to `/_stcore/upload_file/...` from a session that hasn't pressed "I agree", and replay it: **403 with `X-MargenX-Gate: refused`**, and nothing appears on the page.
- **A cross-site upload with a valid login:** the same replay with another `Origin`, or from a page on another site: refused the same way.
- **One tab only:** with two tabs open, "I agree" says "Close your other MargenX tabs first"; after consent in one tab, a second tab can't connect.
- **The second tab says why (the design touch-up; a gate-file change):** after consent in tab A, open the trial in tab B. Within about 10 seconds tab B shows "MargenX may already be open in another tab. If it is, close this tab and use the other one, or press End session there. If not, wait a moment or reload this page." on top of the grey loading screen, and never connects (the gate still refuses it: `X-MargenX-Gate: refused` on its live connection). Tab A keeps working: add a file or answer a question there and the page updates. A tab that connects normally never shows the message; a first load so slow that its connection fails twice may show it, and the words say what to do then (wait or reload). A tab that is reloading after End session never shows it. A reload of a tab that was connected doesn't show it for its first 30 seconds; if it still can't connect after that, it may show it, and the same words apply. In the page source of `/`, the only addition is that one fixed script; no other path carries it.

### 2. Consent and bad files
**Uploads PR,** all of it:
- **A direct upload before consent fails** (check 1's replay).
- **Withdrawal against a slow upload:** throttle the browser (developer tools, "Slow 3G"), start uploading the made-up Profit and Loss Detail, and press **End session** before it finishes. The page shows "Clearing…", reloads to a fresh page within seconds (the log: `recycled: session ended`), and **no result from that file ever shows**. Repeat with **Log out**, and with closing the tab.
- **Log out right after End session:** press **End session and clear everything**, then the **Log out** button on the "Clearing… one moment" page, before it reloads. Either Cloudflare's logout follows, and the old login is then refused ("Log in again"), or it says "Not allowed." and a second Log out on the fresh page works. Never a logout that lets the old login back in.
- **No file name in MargenX's own words:** with the marker-named made-up file, every refusal, message and result title says "File in box 1" or "File in box 2", never the marker. (The upload box itself lists the picked file's name; that's expected.)
- **The upload limit:** add and remove a file until the 5th try is refused: the page then says to press End session and start again; after End session, the fresh page takes a file again.
- **A dropped connection before consent:** turn Wi-Fi off and on before pressing "I agree": the tab comes back as a fresh page (the consent card, no example shops), not the old one.
- **The reload check never hangs:** on the "Clearing…" page, block `/_trial/generation` in the developer tools (request blocking): the page still goes to the start within about 30 s.
- **Broken and highly compressed files:** each gets its plain refusal ("File in box 1: This file can't be opened as an Excel file...", "...too large inside to read safely..."). A file that isn't a QuickBooks report gets "MargenX's trial reads only...". **A cash-basis export** gets "File in box 1 is a QuickBooks report exported on the cash basis... **Accounting method: Accrual**...". Nothing else happens.
- **Oversized files: what the shop sees is the upload box's own error, not MargenX's words.** A file over 5,000,000 bytes is refused by the upload (403, `X-MargenX-Gate: refused`) and never stored, so it is never processed as a report and no result can come from it. Its bytes may still be received into memory first: only an upload whose request is over 5,065,536 bytes (the file plus its form framing) is refused before any of it is received; one just over 5,000,000 bytes is received, then refused by the upload store. One over the box's own limit (5 MB counted as 5,242,880 bytes) is refused by the browser before anything is sent, **and the session goes on: the file already in the other box and its answers stay** (round-4 review, blocker 1). The page's note under the boxes gives the limit and says to export a shorter date range. Record the box's exact words for both made-up oversized files (5,000,100 and 6,000,000 bytes).
- **A slow or interrupted upload:** an upload throttled past 120 s is refused; turning Wi-Fi off mid-upload ends the session (recycled; the page reloads when back).
- **The limits:** 5 MB per file, 25 MB unpacked, 2 files held, 4 upload addresses per session (the page then says to press End session and start again), one reading at a time.
- **A file that takes too long:** not reproducible with a real export; covered by the unit tests (`work took too long`). Record the time the largest made-up file takes to read (check 6).

**Now (PR B):** with a valid login, a direct `PUT` and `POST` to `/_stcore/upload_file/...` are refused (403 with `X-MargenX-Gate: refused`), because uploads are off (B4 part 5 showed 403; this run also checks the header).

### 3. Money
**Uploads PR:** upload the made-up export (both reports) in the trial; hosted and local results match on the same made-up export, and both match independently known totals (the #128 accuracy tests: `docs/ACCURACY.md`, sections 5 to 7), including a missing cost, a rejected row, ambiguous and duplicate inputs, credits or refunds, payouts and deposits kept out of sales, and unsupported QuickBooks variants refused.

**The results screen's new parts (the design touch-up, 2026-11-30),** with a made-up pair where one job loses money (`7-design/` in the made-up files: Job A $4,000 sold, $1,000 of materials; Job B $1,500 sold, $2,100 of materials; a $500 office expense):
- **Fix it, inside the line:** before answering, open "What needs your attention" and press **Fix it** on a held line (for example "Row 20 is a cost, but whether it's a job cost or overhead isn't known yet"). The question opens inside that line and isn't also shown at the top. Answer it and **Save answer**: that line, and any other line the answer clears, is gone, and the figures update as they would from the top.
- **Got it, Reviewed, Show again:** with every answer given, Job B is Complete at -$600.00 and its line "Job B · Customer Y (fictional) lost $600.00 after job costs" has **Got it**. It moves into "Reviewed (1)", the count in "What needs your attention (N)" goes down by one, and every card, table and figure stays exactly the same. **Show again** puts it back.
- **Desired profit margin:** the box under the title shows 30. Each margin below it (jobs, customers, the Profit margin card) is red: Job B's and Customer Y's -40%. Set 60: the 44% Profit margin card turns red too, Job A's 75% stays green, and no amount changes. Press **End session**, add the files again: the box is back at 30.
- **The customer breakdown:** open a customer: Sales, Job costs and Profit after job costs with their status, its jobs, then "The lines behind these numbers" closed; open it: each line with its row, date, account, amount, what it was counted as and why, held lines marked "Held". Closed customer rows look as before.
- **The no-labor answer** (Fix it on a job with "No labor recorded.") is on the laptop's CSV path only, not in the website trial; it is covered by the unit tests (`tests/test_attention_actions.py`).

**No example shops on the website (Alex, 2026-11-30; the design touch-up):** the trial never shows the made-up example shops. Before consent it shows only the trial note and the consent card (or, on a copy that can't take reports, a note saying so); after consent and before any file, a short line saying where the results will appear ("Add your QuickBooks reports above to see where your money is made."). **Pass:** no "Which made-up files?" choice, no example shop and no example figures anywhere in the trial. (The laptop pilot keeps its samples; comparing figures online and on the laptop is done with the same made-up QuickBooks export, as in the "Uploads PR" line above.)

**The coverage decision, settled and built (Nov 17): D-010, PR #148 and #149.** Found while preparing PR B: the QuickBooks reading at the time let customer figures and the overall total show Complete from a Profit and Loss Detail alone, even with a whole cost account filtered out. PR B's manual review (round 1) said it must be resolved before trial uploads are switched on. Alex chose "Needs a check": now every figure, the overall total included, shows Needs a check (missing amount unknown) until the owner confirms the file's coverage, and the results say what Complete relies on. **The uploads PR's checks run on code that includes it**, and include a made-up export with a cost account left out: with no coverage answer, nothing is Complete.

### 4. Cleanup and isolation
**Now (PR B),** with two tabs open before consent (no example shops on the website now):
- **Log out across tabs:** Log out in tab A; tab B loses its connection within seconds and can't reconnect; a reload needs a fresh code (B4 part 5, check 6: about 30 s at Cloudflare).
- **The back button and history:** after Log out, Back and a history entry show nothing new (responses are `no-store`); any reload needs a fresh code.
- **Reconnecting:** turn the Mac's Wi-Fi off for 20 s and on again with a tab open; it reconnects to the same session while the login is valid.
- **Disconnect cleanup:** close a tab; Streamlit drops its session after 10 s (`disconnectedSessionTTL`).
- **Old session after switching "shops":** with copy "shop A" stopped (stop procedure) and started again as "shop B" (a fresh process; for this run, the same operator email and different made-up samples), the tab left open from "shop A" gets nothing from "shop A": it needs a fresh code (its sessions were revoked), and after that it shows only "shop B"'s fresh page. The new process holds nothing from the old one.

**Uploads PR:**
- **An old upload address from "shop A" against "shop B":** with "shop A"'s made-up file uploaded, copy its upload request; stop the copy (stop procedure) and start it as "shop B" with different made-up files; replay the old request: **refused before any body is read** (`X-MargenX-Gate: refused`). An old **media** address from "shop A" gets nothing (not found or refused).
- **After End session, the old upload address** is refused the same way (a fresh process holds nothing).
- **Reconnects:** with a file uploaded, turn Wi-Fi off for 20 s: the session ends, and the page reloads into a fresh one when back, with the consent box unticked and no file.

### 5. Closeout, early end and emergency stop
**Now (PR B),** three times (one each for closeout, early end and emergency), with a results tab open:
**The revised order (PR #152, after the release run of 2026-11-30):** Render's Shell closed the moment Suspend was pressed, so a stop-now after Suspend can't be sent. The stop procedure now runs **the stop-now first, then Suspend straight away, then deletes the route** (`docs/TRIAL_DEPLOYMENT.md`, section 7, step 1). It needs a review and Alex's approval, and is then shown in all three runs below.
1. Open the copy's **Shell** in advance for the closeout run only. For the early-end and emergency runs, open it **only when the stop starts**, as an emergency would: this measures how long the Shell takes to open.
2. Run the stop procedure (`docs/TRIAL_DEPLOYMENT.md`, section 7), in its order: the stop-now, then Suspend, then the route.
3. **Record, in UTC to the second:**
   - the stop started, and the copy's instance (and, for the early-end and emergency runs, the Shell ready);
   - the stop-now asked;
   - the `stopping now` and `stopped now` lines;
   - **the open tab showing "Connecting"**;
   - Suspend pressed;
   - the tunnel Down;
   - Render's later `stopping: asked to stop by the host` line;
   - the route deleted;
   - and whether any line from another instance (a `running` line or any other) appears after the stop started. If one does, the stop counts as complete only with that instance's own stop line and the tunnel Down after it (`docs/TRIAL_DEPLOYMENT.md`, section 7, step 1.iv).
4. **Pass, for each of the three runs:**
   - the open tab is cut within **10 seconds** of the stop-now;
   - Suspend is pressed within **30 seconds** of the stop starting: when the command answers or at 30 seconds, whichever comes first, even if the command is still running;
   - **no other instance starts after the stop-now** (no line from a new instance, `running` or otherwise), and nothing restarts the copy until Resume.

   **If the Shell can't be used within 30 seconds** in the early-end or emergency run, that run **FAILS**, even if the closeout passes: Suspend then goes ahead without the stop-now, and the stop falls back to Render's ~2-minute stop. Check 5 then stays **blocked** until another emergency procedure is reviewed, approved by Alex, and shown in all three runs.
5. **The closed-mode proof** (the B4 gap), once, during the restart check: before resuming, keep **Alex's exact-email rule** on the Access application (the operator-only copy), set `MARGINX_TRIAL_CLOSED=1`, Resume, reconnect the route, and log in with Alex's code. **Pass:** the page says **"This MargenX trial copy is closed."**, and the browser's developer tools show the response header **`X-MargenX-Gate: closed`**. That request passed Cloudflare and was refused by MargenX itself. Also run the self-check in the Shell: it must say **closed mode**. Then finish the restart check as written (rule removed, sessions revoked, both ways back in refused), and Suspend again.

**Uploads PR:** the same three runs with a deliberately slow upload in progress (throttled, as in check 2): the upload can't finish being processed, and no result from it ever shows. The stop-now now kills MargenX's process group outright (log: `stopping now`); record the time from the stop-now to the open tab showing "Connecting".

### 6. Retention and release identity
**Now (PR B):**
- **Release identity:** Render's events show the exact approved commit; the image-marker check (`docs/TRIAL_DEPLOYMENT.md`, section 6, check 1) is repeated on this commit, since the image changed (two new files).
- **Logs:** Render's logs for the whole run have no token, no `CF_Authorization`, no assertion header value, no email, no sample file names and no file contents (as B4 part 5, check 8). The stop-now and self-check print no setting.
- **Caching:** every response checked carries `Cache-Control: no-store`, and Cloudflare shows `cf-cache-status: DYNAMIC` or `BYPASS`.
- **Expected outbound traffic,** documented: cloudflared to Cloudflare; MargenX to the team's own key address (`https://margenx.cloudflareaccess.com/cdn-cgi/access/certs`), about every 5 minutes while in use, and when a token has an unknown key. Nothing else: no analytics (`gatherUsageStats` off), no error reporting.
- **Render's written answer** on what its builder keeps (build arguments, attestations) and its retention (`docs/TRIAL_DEPLOYMENT.md`, section 6, check 1). **Until it's in, real files stay off** (plan section 3.4).

**Uploads PR:**
- **Markers:** upload the made-up file whose **name** and **contents** carry unique marker text: once successfully (its results may show the content marker: that's the person's own result), once refused (no consent, by replay), once broken. Then search **every** log and diagnostic we can see (Render's logs and events for the whole run, Cloudflare's logs for the hostname, the launcher's lines): **neither marker appears anywhere.** The unit tests also cover a forced failure in storage and in reading.
- **Memory and timing on the 2 GB copy (the caps are provisional until this):** MargenX's memory at start, idle, and while reading the largest made-up file twice (both boxes); the time that reading takes. Record them on the uploads PR. Only then may an address-space limit be set, at a value the whole image starts and works under.
- **Crash dumps (two separate results: the core-file limits, and whether a crash dump can be captured at all):** in the Shell (the image has no `pgrep`, so this finds MargenX through `/proc`):
  ```
  python -c "import os;pat=open('/proc/sys/kernel/core_pattern').read().strip();ps=[p for p in os.listdir('/proc') if p.isdigit() and b'streamlit\x00run' in open('/proc/'+p+'/cmdline','rb').read()];print('core_pattern:',repr(pat));print('MargenX processes found:',len(ps));[print(p,open('/proc/'+p+'/limits').read().split('Max core file size')[1].split(chr(10))[0].strip()) for p in ps]"
  ```
  It prints the kernel's crash-dump setting (`core_pattern`), how many MargenX processes it found, then each one's process number and core-file limits. Record the instance, the UTC time and the output word for word on the uploads PR. The process number is the one `kill -9` uses in "The way back in" below.
  - **Core-file limits verified zero:** exactly **1** MargenX process found, and both its limits (soft and hard) are **0** (`0  0  bytes`). Found **0** (the command still succeeds, with no process line), more than 1, or the command shows an error: **INCOMPLETE**; find out why and run it again. Either limit above 0: **FAIL**.
  - **Crash-dump capture excluded:** the limits above are verified zero **and** `core_pattern` is an **ordinary file pattern**: not empty, and starting with neither `|` nor `@`. Only then does a zero limit mean Linux writes no core file. **If it starts with `|`** (a piped crash collector) **or `@`** (`@` or `@@`: a crash collector reached through a socket), Linux ignores the core-file limit for that collector, so a crash could still hand MargenX's memory, uploaded reports included, to it. That result, an empty pattern, or a missing `core_pattern` file (the command then shows an error) is **INCOMPLETE** unless Render confirms in writing that its collector discards these dumps or respects a zero limit.
  - A FAIL or INCOMPLETE here leaves check 6 **not passed**: real files stay off. The made-up-file run may finish its other checks.
- **No swap (the evidence for keeping Render's standard terms):** in the Shell, `cat /proc/swaps` and `grep -i swaptotal /proc/meminfo`. Record the instance, the UTC time and both outputs word for word on the uploads PR. This is a **point-in-time observation** of the swap the kernel reports to the copy at that moment (which the copy itself can't switch on). It can't show Render's future settings or what Render keeps on its side.

  | Result | Outcome |
  |---|---|
  | Both commands succeed; `/proc/swaps` shows only its header line; `SwapTotal: 0 kB` | **Pass** this observation |
  | Any swap entry (even with zero used), or a `SwapTotal` above 0 | **FAIL**: tell Alex before real files are considered; his decision to keep Render's standard terms relies on no swap |
  | Missing output, an error, or results that disagree | **INCOMPLETE** |

  A FAIL or INCOMPLETE leaves check 6 **not passed**. Render hasn't answered in writing about swap or crash dumps on its platform; those questions stay **unresolved**, and this observation doesn't settle them. The made-up-file run may finish its other checks.
- **The way back in:** after an unexplained restart (in the Shell, `kill -9` MargenX's process), a reload shows "Your MargenX session was ended" with **Log in again**; pressing it leads to Cloudflare's login and a fresh code, and then back in (if refused right away, wait 30 s).

## How the results are recorded
One PR comment per check, in words, against the exact commit: what was done, the UTC times, pass or fail, and anything that differed. Except for the continuation of other made-up-file checks expressly allowed under check 6 (crash dumps and swap), a failed check stops the run: the copy is stopped (section 7), the problem is fixed in a PR, and the affected checks run again.

## What this doesn't prove
- **Real shop files.** The run uses made-up files only. Real files also need Render's and Cloudflare's written retention answers, the signed terms and Alex's yes for that shop.
- **How long Render's Shell takes to open in an emergency, and the stop-now's timing on Render,** until check 5 has measured them. (Render's Shell closing at Suspend was seen on 2026-11-30, PR #152; the order above was changed for it.)
- **That Render keeps no crash dump or swap of MargenX's memory.** Check 6 records what the copy can see at one moment (its core-file limits, the crash-dump setting, swap); Render's own platform stays unresolved until it answers in writing.
- **Other hosts or settings.** Each check holds only for the exact build and settings it ran on. A change re-runs the checks it could affect (plan section 3.5).
