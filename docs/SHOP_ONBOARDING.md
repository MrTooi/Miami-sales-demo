# Shop on-boarding: from a trial request to the end of the trial (operator checklist, issue #131)

**Status: a plan on paper.** This document switches nothing on, invites nobody, and changes no code, setting or website. It describes the path a shop takes through the free 2-week trial, **request → approve → invite → log in → end of trial**, and what Alex does at each step. It is **invite-only**. It is **not** open self-sign-up, which would be a later project with its own decision (D-009, item 6, lists "a public sign-up" as not allowed without one).

**Today, no shop can start a trial.** Steps 1 and 2 below (reply, meeting) can happen now. Steps 3 to 8 wait until **every** item in "What has to be true first" is true.

**Merge order: this checklist (PR #153) merges after PR #147 and PR #152.** It points to four docs that exist only on those branches, and to the revised stop order on PR #152. Until then, read every linked doc on **PR #152's branch** (`margenx/trial-uploads`, last checked at `775bc02`, 2026-12-01). That branch includes all of PR #147, and it has the stop order Alex approved on 2026-11-30. PR #147's own branch and `main` still show the old order (Suspend first).

The detailed steps already exist, so this checklist points to them instead of copying them:
- `docs/TRIAL_DEPLOYMENT.md`: how a copy is built, started and stopped (sections 2, 4, 5, 7 and 8). **Use PR #152's version:** its section 7 has the revised stop order. The older copy on `main` has the same section numbers, but the old order.
- `docs/TRIAL_OPERATOR_CHECKLIST.md`: Alex's one-shop checklist (sections A to E) and Abrey's stop card.
- `docs/TRIAL_SHOP_GUIDE.md`: the one-page guide the shop gets.
- `docs/TRIAL_TERMS_DRAFT.md`: the trial terms the shop accepts.
- `docs/TRIAL_RELEASE_CHECKS.md`: the release checks.

**The last four exist only on the PR #147 and PR #152 branches, not on `main` yet.** Read them on PR #152's branch, as above.

---

## What a shop experiences
Alex's rule (2026-11-30): **the shop shouldn't get many emails.** The way in is the website's **Log in** button, and we send **one** short approval note.

1. On margenx.org they click **Request a free trial** and fill in the short form.
2. Alex gets in touch (a call, or the optional first reply) to set up a short meeting. At the meeting they run one QuickBooks report on their own computer while Alex watches (the fit check). If it fits, they get the trial terms to read and accept.
3. When their copy is ready, they get **one short approval note**: "You're approved. Click Log in on margenx.org and use this email; you'll get a one-time code." It also gives the trial's dates (from today until the end date) and attaches the one-page guide.
4. **The main way in, every time:** margenx.org → **Log in** → **Log in to MargenX** (this opens app.margenx.org). When Cloudflare asks, they type their email, and Cloudflare emails them a one-time code to type in. Then they're in their own copy of MargenX. If they logged in recently on that browser, Cloudflare may let them straight in without asking (it remembers a login for a while). There's no password and nothing to remember.
5. At the end date, or sooner if they ask, their copy is turned off. It's free, so there's nothing to cancel. **No reminder or "trial ended" email is sent:** the approval note already gave the end date.

**What "approve within a day" can mean, honestly:** a reply can come within a day. The approval cannot. It needs the meeting, the signed terms and Alex's yes for that shop (step 3).

## What has to be true first (none of these is true today, 2026-11-30)
A shop is invited only when **all** of these are true. Until then, every reply and every page says so, and nothing suggests a trial can start sooner.
- **The release run has passed in full** (`docs/TRIAL_RELEASE_CHECKS.md`), uploads included, on the image commit Alex approved for it (`693778e`). Later docs-only commits, like `b785b65`, don't change the image. As of 2026-11-30 it has passed setup and check 1 only. **Check 5 still needs its three hosted stop runs**, using the revised stop order.
- **PR #147 and PR #152 are merged** with Alex's "yes, merge it" on each. A shop's copy runs a commit on `main` that Alex approved for that copy (`docs/TRIAL_DEPLOYMENT.md`, section 0, "The approved commit").
- **Render and Cloudflare have answered in writing** about what they keep (plan section 3.4).
- **The trial terms are final.** Alex has approved the text in writing (a lawyer's review is recommended), the blanks are filled in, and that shop's named person has accepted them.
- **The fit check passed** for that shop (step 2).
- **Alex has said yes for that shop,** recorded on #131 as "shop A", "shop B", never by name (D-008).
- **The margenx.org login page** is changed as in `docs/WEBSITE_LOGIN_PAGE_SPEC.md`, so Log in leads somewhere real.
- **No other shop's trial is running** (see the next section).
- **Abrey is set up as the backup** for the stop, with two-step login and the stop card (`docs/TRIAL_OPERATOR_CHECKLIST.md`, section A).

## One address, one shop at a time
**Answer: shops cannot share `app.margenx.org` at the same moment. They use it one after another.** Each shop gets its own copy of MargenX, and while that shop's trial runs, `app.margenx.org` belongs to that copy alone.

Why:
- **One copy has one invited person.** The setting `MARGINX_TRIAL_INVITED_EMAIL` holds exactly one email, and MargenX refuses everyone else even if Cloudflare let them through (`docs/TRIAL_DEPLOYMENT.md`, section 2).
- **One copy answers on one exact address.** The setting `MARGINX_TRIAL_HOST` is that address, and MargenX refuses any other (section 2).
- **One address leads to one tunnel.** The address `app.margenx.org` is a "public hostname" on exactly one Cloudflare tunnel, and that tunnel belongs to one copy (section 4.5). Two copies can't both have it.
- **The rules say the same.** D-009, item 2: "one shop's copy at a time", "up to three trials in a row, never overlapping". Overlapping trials need a new decision (D-009, item 6).

What this means:
- **The Log in button points to `https://app.margenx.org/`**, and the approval note sends the shop to that button. At any moment, that address leads to the one shop whose trial is open, or to nothing.
- **Between trials, the address is handed over.** At the end of a trial, the stop procedure deletes the address from the old copy's tunnel (`docs/TRIAL_DEPLOYMENT.md`, section 7, step 1.iii). The next shop's copy gets it on its own new tunnel (section 4.5). The operator-only test copy also uses `app.margenx.org`, so it stays suspended with no address while a shop's trial runs.
- **Other shops wait.** With one trial at a time, each about 2 weeks plus setup, other shops go on a waiting list. After three trials in a row, a fourth needs a new decision (D-009, item 2).
- **If overlapping trials are ever allowed** (a new decision), each shop running at the same time needs its own address under margenx.org, its own Render service, tunnel and Access application, and its own settings. The address should never contain the shop's name, because addresses are public. The website's single Log in button would then not work for everyone, and each approval note would have to carry that shop's own address.

## Names: one pattern per shop
So that anyone, Claude included, can find a shop's copy from just the shop's name or email, every piece of that shop's copy is named the same way: **`margenx-trial-<shop-slug>`**.

**The shop slug:** the business name in lowercase, with spaces turned into hyphens, only letters, numbers and hyphens, and no "LLC" or "Inc". For example, a made-up "Example Print Co." becomes `example-print-co`. If two shops would get the same slug, add `-2`. The slug `operator` is taken: the operator-only test copy uses `margenx-trial-operator`.

| Piece | Where | Name |
|---|---|---|
| The Render service | Render | `margenx-trial-<shop-slug>` |
| The tunnel | Cloudflare → Networks → Tunnels | `margenx-trial-<shop-slug>` |
| The allow rule (policy) | Cloudflare → Zero Trust → Access → the app's policies | `margenx-trial-<shop-slug>`, holding **only that shop person's exact email** |
| The Access application | Cloudflare → Zero Trust → Access → Applications | **Not per shop.** It stays the one application for `app.margenx.org` that the release run tested (its AUD tag is one of the copy's settings, `MARGINX_TRIAL_AUDIENCE`, and a new one would differ from the tested baseline) |
| The address (hostname) | the tunnel's public hostname | **Not per shop.** Always `app.margenx.org` (see "One address, one shop at a time"). An address is public, so anyone can look it up, and it must never show which shops are trying MargenX |

**Finding a copy:**
- **From the shop's name:** work out the slug, then look for `margenx-trial-<shop-slug>` in Render and in Cloudflare's tunnels.
- **From the email:** in Cloudflare, the policy that holds that email has the shop's slug in its name. In Render, the copy's `MARGINX_TRIAL_INVITED_EMAIL` setting holds it too.

**The slug is private.** It appears only inside Render and Cloudflare (Alex's own accounts) and in Alex and Abrey's own notes. It never appears on GitHub, where the shop is "shop A".

## Asking Claude to check or stop a copy
Claude isn't always on, and it only knows what's written down or what it can see. In a Claude Code session, Alex can ask:
- **"List every running trial copy."** Claude lists **every** Render service named `margenx-trial-…`, Suspended ones included, because "Suspended" in Render isn't the same as stopped: a copy keeps running for about 2 minutes after Suspend (`docs/TRIAL_DEPLOYMENT.md`, section 5). For each one, it gives Render's displayed status, and then whether a stop is **verified**. That needs all four, seen now:
  - Render shows the service **Suspended** right now;
  - the **latest instance's own stop line**, as `docs/TRIAL_DEPLOYMENT.md`, section 7, step 1.iv, defines it, from after the most recent Resume, deploy or restart in Render's events. That is either its `stopped now` (from the stop-now, which comes just before Suspend) or its `stopping: asked to stop by …` (after Suspend). A line from an earlier instance or an earlier start proves nothing;
  - its Cloudflare tunnel shows **Down**, with 0 connections, right now, and seen after that stop line;
  - the tunnel has no public hostname (the routes are empty), right now. A tunnel already deleted at the end of a trial (step 8) counts as Down with no routes.

  A copy without all four is reported as **possibly still running**. That includes a copy in the middle of section 7's restart check, which is running on purpose. Claude reports in the chat only, never on GitHub.
- **"Shut down <shop>"** (the shop's name or email). Claude finds `margenx-trial-<shop-slug>`, tells Alex the exact service, tunnel and policy it found, and asks Alex to confirm it's the right copy. Then it follows `docs/TRIAL_DEPLOYMENT.md`, section 7, in order, saying each step before doing it: the stop-now in Render's Shell first, then Suspend within section 7's 30-second deadline, delete the hostname, remove the email, revoke sessions, and the check. It stops and asks if anything looks different from the doc.

**What Claude needs from Alex:** to be **signed in to Render and Cloudflare** in the browser Claude uses (the browser pane in the Claude app, or Chrome with the Claude extension). Alex signs in personally, including the two-step code. Claude never types a password or a code, and never asks for an API key or token.

**What Claude never does,** even if asked: add an email to an Access rule, press Resume, Restart or Deploy on an ended copy (except Resume inside section 7's own check), or write a shop's name or email on GitHub.

**The one step in the check that stays with Alex.** In section 7, step 4.v, if the copy doesn't come back in closed mode after Resume (no `closed` line, or the self-check doesn't say closed mode), the doc says to Suspend at once and then do a **Manual Deploy of the approved commit**. Claude presses Suspend, because that's a stop, and leaves the route disconnected. Then it **stops and asks Alex**. The pinned Manual Deploy is Alex's to do. Claude doesn't deploy.

## Who does what
- **Alex** approves, invites and ends every trial, and sends every email to the shop. D-009, item 6, allows "invitations by anyone but Alex" only with a new decision.
- **Abrey** switches the Log in button on the website on and off when Alex asks (`docs/WEBSITE_LOGIN_PAGE_SPEC.md`), is the backup for the stop (using the stop card), and may forward trial requests to Alex. Abrey never adds anyone to the Access rule and never presses Resume, Restart or Deploy.
- **Private records** stay off GitHub, because the repository is public: the shop's name and slug, the person's name and email, phone numbers, dates and times, and fit-check results. On GitHub, the shop is only "shop A", "shop B".

---

## Step 1. A request arrives (reply within one working day)
**Where requests land today** (checked on the public site, 2026-11-30): the **Request a free trial** form on margenx.org is not a Netlify form and not a mailto link. It sends its answers to **Formspree**, a form service, which emails each request to the inbox set on the Formspree account that owns the form. The email's subject starts "MargenX free trial request:" and then the business name. The visitor then sees "We got your request and will reach out soon to set up a short call with Alex." If sending fails, the visitor is asked to try again or to email margenxtech@gmail.com.
- **Check once, with Abrey (who built the site):** which inbox gets the Formspree emails, and who can see them in Formspree's dashboard.

**What the form gives you:** the person's name, the business name, an email **or** a phone number, the software they use (optional), and their agreement to be contacted.

1. [ ] Keep the request private (not on GitHub). Give the shop its next letter ("shop C") only if it reaches step 3.
2. [ ] **If they left only a phone number,** call them, and ask for the work email they'd use for the trial.
3. [ ] **If they don't use QuickBooks Online,** say so honestly. Today MargenX reads QuickBooks Online reports only (D-008, "the supported profile"). Offer to stay in touch, and don't book the meeting.
4. [ ] **Otherwise, get in touch within one working day** to set up the meeting: a call, or, if you prefer email, the optional first reply (template 1). Promise no start date unless you have one.

## Step 2. The meeting: the fit check
This can happen before everything else is ready. It decides whether MargenX can read this shop's records at all.
1. [ ] Follow `docs/TRIAL_OPERATOR_CHECKLIST.md`, section A, "The fit check passed", and D-008, item 2. The owner exports the report **on their own computer**, and you look at it **on their screen**. Nothing is copied, photographed or written down. Record only "fit" or "not fit", privately.
2. [ ] Tell them that many figures may show **Needs a check**, even when they follow every step (`docs/TRIAL_OPERATOR_CHECKLIST.md`, section A).
3. [ ] Confirm the **one named person** and their **exact work email**. Only that one email will be able to log in. A second person can't be added (D-009, item 6).
4. [ ] If it fits: send them the final trial terms to read and accept (`docs/TRIAL_TERMS_DRAFT.md`, once Alex has approved the final text). If it doesn't fit, tell them plainly and thank them. A shop that doesn't fit isn't invited (D-008).

## Step 3. Approve (Alex's yes)
1. [ ] Every item in "What has to be true first" is true, and every box in `docs/TRIAL_OPERATOR_CHECKLIST.md`, section A, is ticked.
2. [ ] The shop's named person has accepted the terms.
3. [ ] **Alex's yes for this shop**, recorded on #131 as "shop A" (no name).
4. [ ] Agree the trial dates with the shop: the start day, and the end date and time in Miami time (14 days, as in the terms, section 1).
5. [ ] **Today, set a reminder in your own calendar.** **A trial never ends by itself.** Nothing switches a copy off on its end date (D-009 rules out an automatic deadline), and Claude isn't always on, so it can't watch the date for you.
   - **The reminder, on the last day, at the end time:** "Turn off [shop]'s copy" (step 8, which follows `docs/TRIAL_DEPLOYMENT.md`, section 7). **Set aside about 30 minutes of your own time.** That's a planning allowance from the release run sheet, not a measured time: no full stop has been timed on a hosted copy yet. Two things here are different. **Your work time** is the clicks and the check that proves the copy is off. **How fast an open tab is cut** after you start is a separate number, and it must pass release check 5 (`docs/TRIAL_RELEASE_CHECKS.md`) before any trial. Nothing the shop uploaded is kept: MargenX reads files in memory only and clears them when a session ends or the copy stops, as the trial terms say. That promise is shown true by the release run and the providers' written answers, which come before any trial.
   - Optional: a second reminder the day before, to check that Abrey (the backup) is free at the end time. This one is for you, not an email to the shop.
   - Give Abrey the end time too.
6. [ ] Choose the shop's short name for its copy (see "Names: one pattern per shop").

## Step 4. Set up that shop's copy, with the shop still blocked
The shop can't get in during this step. The invite comes last (D-009, item 2).
1. [ ] **The address is free.** The previous trial's copy (or the operator-only test copy) is suspended, and its tunnel has no public hostname (`docs/TRIAL_DEPLOYMENT.md`, section 7, step 1.iv).
2. [ ] **Start it: `docs/TRIAL_OPERATOR_CHECKLIST.md`, section B, items 1 and 2.** Behind them:
   - the settings: `docs/TRIAL_DEPLOYMENT.md`, section 2, with `MARGINX_TRIAL_INVITED_EMAIL` set to the shop person's exact email and `MARGINX_TRIAL_HOST` set to `app.margenx.org`;
   - a new tunnel for this copy, **named `margenx-trial-<shop-slug>`**, with the one public hostname `app.margenx.org` and Protect with Access: section 4.5;
   - the Access application **with no allow rule yet**: section 4.3;
   - the Render service, **named `margenx-trial-<shop-slug>`**, built from the approved commit, in the order given: section 5, items 1 to 5 (**not item 6 yet**).
3. [ ] **Verify it while the shop is still blocked**: `docs/TRIAL_OPERATOR_CHECKLIST.md`, section B, items 3 to 5 (the same build and settings as the release run, the self-check, an uninvited email gets no code, the stop works, and it comes back blocked after a restart).

## Step 5. Open the trial and send the approval note
In this order:
1. [ ] **Record privately:** the end date and time (Miami), that Alex is responsible, that Abrey is the backup, the approved commit (`docs/TRIAL_OPERATOR_CHECKLIST.md`, item 6).
2. [ ] **Add the single allow rule (policy)**, **named `margenx-trial-<shop-slug>`**, with the shop person's exact email and nothing else: `docs/TRIAL_DEPLOYMENT.md`, section 4.3 ("When added") and section 5, item 6. Never "Everyone", never "Bypass".
3. [ ] **Ask Abrey to switch the website's Log in button on** (`docs/WEBSITE_LOGIN_PAGE_SPEC.md`). The button is only a link. It lets nobody in: Cloudflare Access and the one invited email do that.
4. [ ] **Check the main way in yourself, in a fresh private window** (a private or incognito window opened just for this, so no earlier login lets you skip a screen): margenx.org → **Log in** → **Log in to MargenX**. Cloudflare's MargenX login page, asking for an email, should appear. Don't type any email; just check the page appears. The approval note sends the shop down this exact path, so it has to work before the note goes out.
5. [ ] **Send the one approval note** (template 2), with the one-page guide (`docs/TRIAL_SHOP_GUIDE.md`, its blanks filled in) attached. It's the only email the shop gets from us during the trial. It must give the trial's dates (from today until the end date and time): D-009, item 2, and the operator checklist (item 8) require telling the shop its trial dates and sending the guide.
6. [ ] Check that the end-of-trial calendar reminder from step 3 is set, with the right date and time.

## Step 6. First-login help
The main way in is: margenx.org → **Log in** → **Log in to MargenX** → (if Cloudflare asks) type the email → get a code from Cloudflare → type the code → MargenX opens. When a shop says it didn't work, walk them through that same path:

| What they say | What to do |
|---|---|
| "The code never came." | Ask them to check spam, and to check they typed **exactly** the email you invited. Cloudflare sends no code at all to any other address, and it doesn't say why. Then ask them to wait a minute and try again. If it still fails, check the Access rule holds that exact email (Cloudflare → Zero Trust → Access → Applications → the app → the policy `margenx-trial-<shop-slug>`). Never add a second email. |
| "It says Log in again." | Normal right after a logout or a restart. Ask them to wait half a minute and press it again (`docs/TRIAL_SHOP_GUIDE.md`, section 5). |
| "It says Not allowed." after pressing Log out | Ask them to press Log out again. If it keeps happening, ask them to close the browser, and check Render's log. |
| "There's no Log in to MargenX button on the login page." | The website switch is off. Ask Abrey to switch it on (`docs/WEBSITE_LOGIN_PAGE_SPEC.md`). Meanwhile the shop can go straight to app.margenx.org. |
| "The page can't be reached" or "a Cloudflare error page". | The copy may have stopped. Look at Render's log. If it says `stopped: ... waiting for the host's stop`, the copy is down and won't come back by itself: follow `docs/TRIAL_OPERATOR_CHECKLIST.md`, section D (treat it as an early end, then tell the shop). |
| "I'm in, but there are no numbers." | That's expected. The trial shows no example shops. Before they agree, they see the trial note and the consent card. After **I agree**, the page says "Add your QuickBooks reports above to see where your money is made." Point them to the guide, section 3: export the report, then put it in the box that names it. |
| "It says MargenX may already be open in another tab." | Only one MargenX tab works at a time. Ask them to close that tab and use the other one, or press **End session** there. If no other tab is open, wait a moment or reload the page. |
| "My bookkeeper (or partner) wants to log in too." | Not possible in this trial. One named person per shop (D-009, item 6). |
| "I'll just email you the report." | Please don't. Ask them to describe the problem instead. You never ask for a financial file. |
| They emailed a financial file anyway. | See "If a shop emails us a financial file" below. |

During the trial, nothing changes on the copy. If something must change, stop it first (`docs/TRIAL_OPERATOR_CHECKLIST.md`, section D).

### If a shop emails us a financial file
**Alex owns this** (Abrey: tell Alex, and do the same steps in your own inbox if it reached you).
1. **Don't open it, download it or forward it.** Not even to check what it is.
2. **Delete the message from the inbox, then delete that same message from Trash** so it's gone from the mailbox, not just moved.
3. **If it was already forwarded** to anyone (Abrey, another address):
   - **our own copy first:** forwarding keeps a copy, with the attachment, in **our Sent mail**. Delete that forwarded message from Sent, then from Trash. Do the same for any other copy you know of in our mailbox (a reply that kept the attachment, or a draft);
   - **their copy:** ask each person it went to to do steps 1 and 2 and tell you when it's done. You can only take their word for it.
4. **Only when every copy you know of in our mailbox is gone** (inbox, Sent and Trash), reply to the shop without the file: "We received a file by email. We did not open it, and we have deleted it from our mailbox. Please don't send files by email; tell us what you need and we'll help without it." Then help them.
5. **Record privately** the date and that it was deleted, with no file name and nothing from it. Nothing goes on GitHub.

**Don't promise more than you can check.** You can say it's deleted from **our** mailbox. You can't check, so don't promise, anything about copies elsewhere: the shop's own sent mail, the email provider's own backups, or Formspree. (The trial form takes no files, but anything typed into it stays in Formspree's records.)

## Step 7. Before the end (no email to the shop)
1. [ ] Confirm Abrey still has the end time, and has the current stop card (PR #152's version: the stop-now first, then Suspend).
2. [ ] If the shop asked to go over the results together, hold that meeting **before** the end. After the end, their results are gone.

## Step 8. The end of the trial (on the end date, or sooner if they ask)
The trial is free, so there's nothing to cancel and nothing to charge. Ending means turning their copy off.
- **If the shop asks to stop early,** act on it as soon as you read it. An early end uses the same stop as the planned one (D-009, item 3).
- **If Alex can't do it,** Abrey uses the stop card (`docs/TRIAL_OPERATOR_CHECKLIST.md`, the last section).

**The stop order changed on 2026-11-30.** In the release run, Render's Shell closed the moment Suspend was pressed, so the stop-now couldn't run after it. The order is now: the stop-now first, then Suspend when the command answers or 30 seconds after you start, whichever comes first, then delete the route, then check the stop with the latest instance's own evidence. It's in `docs/TRIAL_DEPLOYMENT.md`, section 7, and `docs/TRIAL_OPERATOR_CHECKLIST.md`, section E and the stop card, on PR #152's branch. Alex approved it on PR #152 (comment of 2026-11-30, 18:38 UTC), after its manual review passed. **Hosted proof is still pending:** check 5's three stop runs on Render (`docs/TRIAL_RELEASE_CHECKS.md`) must pass before any shop's trial.

1. [ ] **Stop the copy**, in the exact order of `docs/TRIAL_OPERATOR_CHECKLIST.md`, section E, which follows `docs/TRIAL_DEPLOYMENT.md`, section 7 (PR #152's versions): the stop-now first, then Suspend within 30 seconds, then delete the public hostname, then remove the email from the Access rule, revoke its sessions, and verify the cutoff with the restart check. **Removing the email alone never ends a trial** (section 7, last line).
2. [ ] **The stop is complete** only when section 7, step 1.iv, is seen **from the latest instance**: its own `stopped now` or `stopping` log line, then the tunnel Down, Render Suspended and the routes empty.
3. [ ] **Ask Abrey to switch the website's Log in button off.**
4. [ ] **No "trial ended" email** for a trial that ends on its date. The approval note already gave the date. **Two exceptions** come from the trial terms, not from habit:
   - if **we** end a trial early, we must tell the shop (terms, section 7: either side ends it "by telling the other"), in a one-line note sent after the stop is complete;
   - if the shop asked to stop early, a one-line reply to their own email, once the stop is complete, confirms it's done.

   A suspected data problem is different again: it follows the terms' incident notice (section 8), not this checklist.
5. [ ] **Nothing brings it back.** Never press Resume, Restart or Deploy on an ended trial's copy, except for the restart check (`docs/TRIAL_DEPLOYMENT.md`, section 8).
6. [ ] **Delete the copy's tunnel**, then record privately what was done and when (`docs/TRIAL_OPERATOR_CHECKLIST.md`, item 8). On #131, write only "shop A's trial ended", with no name or figures.
7. [ ] **The next shop** starts again at step 3, and only now: trials never overlap.

---

## Optional: a blank shop tracker
Alex and Abrey keep track of shops themselves. If a table helps, copy this one somewhere **private** (not this repository, which is public) and fill it in there. **Never fill it in here.** If a Claude session needs the facts, paste the row it needs into the chat.

| Shop name | Contact (name, email) | Requested | Approved | Copy name / address | Trial ends (Miami) | End reminder set (yes/no) | Status (requested / approved / live / ended) | Ended on |
|---|---|---|---|---|---|---|---|---|
| | | | | `margenx-trial-…` / `app.margenx.org` | | | | |

---

## Email templates
**Only one email is part of every trial: the approval note (template 2).** Template 1 is optional, if you'd rather write than call. There's no reminder email and no "trial ended" email (Alex, 2026-11-30); step 8 lists the two cases where the terms still need a one-line note.

They go to shop owners, so they read as plain business letters (Alex's style: one signer with a title, no lists, short paragraphs). Fill in every `[blank]`. Send them from margenxtech@gmail.com. **Never put a shop's name, email or dates in GitHub.**

### Template 1 (optional). First reply to a trial request (step 1)
**Subject:** Your request for a MargenX free trial

> Dear [first name],
>
> Thank you for requesting a free trial of MargenX for [business name].
>
> Before a trial starts, we meet for about [30] minutes at your shop. During the meeting you open QuickBooks Online on your own computer and run one report while I watch, so that we can confirm MargenX can read your records. We do not copy, photograph or keep anything from your screen. If it is a good fit, I will send you the trial terms to read.
>
> Could you reply with two or three times that suit you, and the work email address you would like to use to log in?
>
> Sincerely,
>
> [Alex's full name]
> Co-Founder, MargenX
> margenxtech@gmail.com

### Template 2. The approval note (step 5, the only email in every trial)
Send it only after step 5, items 1 to 4: the allow rule is in, the website's Log in button is on, and you've checked the path yourself.

**Subject:** You're approved for a MargenX free trial

> Dear [first name],
>
> You're approved. To start, click Log in on margenx.org and, when asked, enter [invited email address]. Cloudflare, our login service, will then email you a one-time code. Type it in and you are in. There is no password. If the code does not arrive within a few minutes, please check your spam folder.
>
> Your trial runs from today until [end date] at [end time], Miami time, when we turn off your copy of MargenX. It is free, so there is nothing to cancel. The attached one-page guide shows how to add your QuickBooks report. Please never email us a financial file. If you need help or would like to stop early, just reply to this email.
>
> Sincerely,
>
> [Alex's full name]
> Co-Founder, MargenX
> margenxtech@gmail.com

**What the templates leave out on purpose:** prices, results, savings, a paid plan, or any promise about how the shop's file is handled beyond what the accepted trial terms say. Those terms (and the guide) carry the data promises, and they are used only once the release run and the providers' written answers have shown them true.

---

## Decisions Alex needs to make
1. **Fewer emails (decided by Alex, 2026-11-30, applied here).** The shop gets one approval note. The way in is the website's Log in button, and there's no reminder or "trial ended" email. The terms still need a one-line note if we end a trial early (step 8). Confirm the approval note's wording (template 2).
2. **Who approves and invites.** The task asked for "Alex or Abrey approves". D-009, item 6, allows invitations by anyone but Alex only with a new decision. This checklist keeps it to **Alex only**. Abrey forwards requests and backs up the stop.
3. **What the one-day promise means.** This checklist promises a **reply** within one working day, not approval, because approval needs the meeting, the signed terms and every item in "What has to be true first".
4. **One shop at a time, three in a row.** That's D-009. It means a waiting list, and one Log in address. Allowing overlapping trials, or more than three, would be a new decision, and would need a separate address and copy for each shop running at the same time.
5. **The fit-check meeting: in person only, or a video screen-share too?** D-008 says Alex checks the export "on their screen" at a meeting. A video call adds another service that may record the screen. Template 1 says "at your shop" until Alex decides.
6. **A financial file emailed to us anyway.** Alex owns it. The handling is in step 6 ("If a shop emails us a financial file"): don't open or forward it, delete it from the inbox and then from Trash, delete any forwarded copy from our Sent mail and Trash, ask anyone it was forwarded to to do the same, reply without the file, and record it privately. It promises nothing about copies we can't check (the sender's side, the email provider's backups, Formspree). Confirm this before the first invite.
7. **The naming rule's one exception.** Alex asked for the Render service, tunnel, Access application, policy and hostname all to follow `margenx-trial-<shop-slug>`. This checklist names the service, the tunnel and the policy that way, but keeps **one Access application and one address (`app.margenx.org`) for every shop**. A new application per shop would change a tested setting, and a per-shop address would be public and would break the single Log in button. Confirm, or ask for a different rule.
8. **The website login page** (`docs/WEBSITE_LOGIN_PAGE_SPEC.md`). Approve the wording, the on/off switch, and Abrey switching it at the start and end of each trial. Also decide whether the website's Privacy Policy needs a line about the app's emailed-code login before the first invite (`docs/TRIAL_DEPLOYMENT.md`, section 10).
