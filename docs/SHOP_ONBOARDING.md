# Shop on-boarding: from a trial request to the end of the trial (operator checklist, issue #131)

**Status: a plan on paper.** This document switches nothing on, invites nobody, and changes no code, setting or website. It describes the path a shop takes through the free 2-week trial, **request → approve → invite → log in → end of trial**, and what Alex does at each step. It is **invite-only**. It is **not** open self-sign-up, which would be a later project with its own decision (D-009, item 6, lists "a public sign-up" as not allowed without one).

**Today, no shop can start a trial.** Steps 1 and 2 below (reply, meeting) can happen now. Steps 3 to 8 wait until **every** item in "What has to be true first" is true.

The detailed steps already exist, so this checklist points to them instead of copying them:
- `docs/TRIAL_DEPLOYMENT.md`: how a copy is built, started and stopped (sections 2, 4, 5, 7 and 8). It is on `main`. The newer version on the PR #147 and PR #152 branches adds the stop-now (section 7, step 1.ii), with the same section numbers.
- `docs/TRIAL_OPERATOR_CHECKLIST.md`: Alex's one-shop checklist (sections A to E) and Abrey's stop card.
- `docs/TRIAL_SHOP_GUIDE.md`: the one-page guide the shop gets.
- `docs/TRIAL_TERMS_DRAFT.md`: the trial terms the shop accepts.
- `docs/TRIAL_RELEASE_CHECKS.md`: the release checks.

**The last four are drafts on the PR #147 and PR #152 branches. They are not on `main` yet.** Until they are merged, read them on those branches.

---

## What a shop experiences
1. On margenx.org they click **Request a free trial** and fill in the short form.
2. Within one working day, Alex replies and suggests a short meeting.
3. At the meeting they run one QuickBooks report on their own computer while Alex watches (the fit check). If it fits, they get the trial terms to read and accept.
4. When everything is ready, they get a plain email from Alex: "Your trial is open. Log in with your email, and we'll email you a one-time code."
5. They click **Log in** on margenx.org (or the link in the email) and reach their own copy of MargenX. There's no password.
6. Two days before the end, they get a reminder. At the end, or sooner if they ask, their copy is turned off. It is free, so there is nothing to cancel.

**What "approve within a day" can mean, honestly:** the reply comes within a day. The approval cannot. It needs the meeting, the signed terms and Alex's yes for that shop (step 3).

## What has to be true first (none of these is true today, 2026-11-30)
A shop is invited only when **all** of these are true. Until then, every reply and every page says so, and nothing suggests a trial can start sooner.
- **The release run has passed in full** on PR #152's exact head (`docs/TRIAL_RELEASE_CHECKS.md`), uploads included. Tonight's run on `693778e` has passed setup and check 1 only.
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
- **The Log in button and the invite link both point to `https://app.margenx.org/`.** At any moment, that address leads to the one shop whose trial is open, or to nothing.
- **Between trials, the address is handed over.** At the end of a trial, the stop procedure deletes the address from the old copy's tunnel (`docs/TRIAL_DEPLOYMENT.md`, section 7, step 1.iii). The next shop's copy gets it on its own new tunnel (section 4.5). The operator-only test copy also uses `app.margenx.org`, so it stays suspended with no address while a shop's trial runs.
- **Other shops wait.** With one trial at a time, each about 2 weeks plus setup, other shops go on a waiting list. After three trials in a row, a fourth needs a new decision (D-009, item 2).
- **If overlapping trials are ever allowed** (a new decision), each shop running at the same time needs its own address under margenx.org, its own Render service, tunnel and Access application, and its own settings. The address should never contain the shop's name, because addresses are public. The website's single Log in button would then not work for everyone, and the invite email's link would become the way in.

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
- **"List every running trial copy."** Claude looks in Render for services named `margenx-trial-…` that aren't Suspended, and in Cloudflare for tunnels named `margenx-trial-…`, whether each is Healthy or Down, and whether it still has a public hostname. It reports in the chat only, never on GitHub.
- **"Shut down <shop>"** (the shop's name or email). Claude finds `margenx-trial-<shop-slug>`, tells Alex the exact service, tunnel and policy it found, and asks Alex to confirm it's the right copy. Then it follows `docs/TRIAL_DEPLOYMENT.md`, section 7, in order, saying each step before doing it: Suspend first, the stop-now, delete the hostname, remove the email, revoke sessions, and the check. It stops and asks if anything looks different from the doc.

**What Claude needs from Alex:** to be **signed in to Render and Cloudflare** in the browser Claude uses (the browser pane in the Claude app, or Chrome with the Claude extension). Alex signs in personally, including the two-step code. Claude never types a password or a code, and never asks for an API key or token.

**What Claude never does,** even if asked: add an email to an Access rule, press Resume, Restart or Deploy on an ended copy (except Resume inside section 7's own check), or write a shop's name or email on GitHub.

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
4. [ ] **Otherwise, send the first reply** (template 1 below), within one working day. It offers the meeting, and it promises no start date unless you have one.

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
5. [ ] **Today, set two reminders in your own calendar.** **A trial never ends by itself.** Nothing switches a copy off on its end date (D-009 rules out an automatic deadline), and Claude isn't always on, so it can't watch the date for you.
   - **Reminder 1, two days before the end:** "Send the reminder email to [shop]" (step 7, template 3).
   - **Reminder 2, on the last day, at the end time:** "Turn off [shop]'s copy" (step 8, which follows `docs/TRIAL_DEPLOYMENT.md`, section 7). It takes about 10 minutes to stop the copy, and about 20 more for the check that proves it's off (the release run sheet allows about 30 minutes for each full stop). Nothing the shop uploaded is kept: MargenX reads files in memory only and clears them when a session ends or the copy stops, as the trial terms say. That promise is shown true by the release run and the providers' written answers, which come before any trial.
   - Give Abrey the end time too, as the backup.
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

## Step 5. Open the trial and send the invite
In this order:
1. [ ] **Record privately:** the end date and time (Miami), that Alex is responsible, that Abrey is the backup, the approved commit (`docs/TRIAL_OPERATOR_CHECKLIST.md`, item 6).
2. [ ] **Add the single allow rule (policy)**, **named `margenx-trial-<shop-slug>`**, with the shop person's exact email and nothing else: `docs/TRIAL_DEPLOYMENT.md`, section 4.3 ("When added") and section 5, item 6. Never "Everyone", never "Bypass".
3. [ ] **Ask Abrey to switch the website's Log in button on** (`docs/WEBSITE_LOGIN_PAGE_SPEC.md`). The button is only a link. It lets nobody in: Cloudflare Access and the one invited email do that.
4. [ ] **Send the invite** (template 2), with the one-page guide (`docs/TRIAL_SHOP_GUIDE.md`, its blanks filled in) attached.
5. [ ] Check that both calendar reminders from step 3 are set, with the right dates.

## Step 6. First-login help
Most first logins go: click Log in, type the email, get a code from Cloudflare, type the code, and MargenX opens. When a shop says it didn't work:

| What they say | What to do |
|---|---|
| "The code never came." | Ask them to check spam, and to check they typed **exactly** the email you invited. Cloudflare sends no code at all to any other address, and it doesn't say why. Then ask them to wait a minute and try again. If it still fails, check the Access rule holds that exact email (Cloudflare → Zero Trust → Access → Applications → the app → the policy `margenx-trial-<shop-slug>`). Never add a second email. |
| "It says Log in again." | Normal right after a logout or a restart. Ask them to wait half a minute and press it again (`docs/TRIAL_SHOP_GUIDE.md`, section 5). |
| "It says Not allowed." after pressing Log out | Ask them to press Log out again. If it keeps happening, ask them to close the browser, and check Render's log. |
| "The page can't be reached" or "a Cloudflare error page". | The copy may have stopped. Look at Render's log. If it says `stopped: ... waiting for the host's stop`, the copy is down and won't come back by itself: follow `docs/TRIAL_OPERATOR_CHECKLIST.md`, section D (treat it as an early end, then tell the shop). |
| "My bookkeeper (or partner) wants to log in too." | Not possible in this trial. One named person per shop (D-009, item 6). |
| "I'll just email you the report." | Please don't. Ask them to describe the problem instead. You never ask for a financial file. |
| They emailed a financial file anyway. | Don't open or forward it. Reply that we can't accept files by email and help them without it. Ask Alex how to delete it (see the decisions below). |

During the trial, nothing changes on the copy. If something must change, stop it first (`docs/TRIAL_OPERATOR_CHECKLIST.md`, section D).

## Step 7. Two days before the end
1. [ ] Send the reminder (template 3).
2. [ ] Confirm Abrey still has the end time, and can open Render's Shell.
3. [ ] If the shop wants to go over the results together, hold that meeting **before** the end. After the end, their results are gone.

## Step 8. The end of the trial (on the end date, or sooner if they ask)
The trial is free, so there's nothing to cancel and nothing to charge. Ending means turning their copy off.
- **If the shop asks to stop early,** act on it as soon as you read it. An early end uses the same stop as the planned one (D-009, item 3).
- **If Alex can't do it,** Abrey uses the stop card (`docs/TRIAL_OPERATOR_CHECKLIST.md`, the last section).

1. [ ] **Stop the copy**, in the exact order of `docs/TRIAL_OPERATOR_CHECKLIST.md`, section E, which follows `docs/TRIAL_DEPLOYMENT.md`, section 7: Suspend first, then the stop-now, then delete the public hostname, then remove the email from the Access rule, revoke its sessions, and verify the cutoff with the restart check. **Removing the email alone never ends a trial** (section 7, last line).
2. [ ] **The stop is complete** only when section 7, step 1.iv, is seen (tunnel Down, the `stopped now` or `stopping` log line, Render Suspended, routes empty).
3. [ ] **Ask Abrey to switch the website's Log in button off.**
4. [ ] **Send the "trial ended" email** (template 4), only after the stop is complete.
5. [ ] **Nothing brings it back.** Never press Resume, Restart or Deploy on an ended trial's copy, except for the restart check (`docs/TRIAL_DEPLOYMENT.md`, section 8).
6. [ ] Record privately what was done and when. On #131, write only "shop A's trial ended", with no name or figures.
7. [ ] **The next shop** starts again at step 3, and only now: trials never overlap.

---

## Optional: a blank shop tracker
Alex and Abrey keep track of shops themselves. If a table helps, copy this one somewhere **private** (not this repository, which is public) and fill it in there. **Never fill it in here.** If a Claude session needs the facts, paste the row it needs into the chat.

| Shop name | Contact (name, email) | Requested | Approved | Copy name / address | Trial ends (Miami) | Reminders set (yes/no) | Status (requested / approved / live / ended) | Ended on |
|---|---|---|---|---|---|---|---|---|
| | | | | `margenx-trial-…` / `app.margenx.org` | | | | |

---

## Email templates
These go to shop owners, so they read as plain business letters (Alex's style: one signer with a title, no lists, short paragraphs). Fill in every `[blank]`. Send them from margenxtech@gmail.com. **Never put a shop's name, email or dates in GitHub.**

Template 1 is an extra, for step 1. Templates 2, 3 and 4 are the invite, the reminder and the end.

### Template 1. First reply to a trial request (step 1)
**Subject:** Your request for a MargenX free trial

> Dear [first name],
>
> Thank you for requesting a free trial of MargenX for [business name].
>
> Before a trial starts, we meet for about [30] minutes at your shop. During the meeting you open QuickBooks Online on your own computer and run one report while I watch, so that we can confirm MargenX can read your records. We do not copy, photograph or keep anything from your screen. If it is a good fit, I will send you the trial terms to read, and then set up your own private copy of MargenX.
>
> We run one trial at a time, so I will confirm your start date once we have met. [If you know it: The next trial can start around [date].]
>
> Could you reply with two or three times that suit you next week, and the work email address you would like to use to log in?
>
> Sincerely,
>
> [Alex's full name]
> Co-Founder, MargenX
> margenxtech@gmail.com

### Template 2. The invite (step 5)
**Subject:** Your MargenX free trial is open

> Dear [first name],
>
> Your free two-week trial of MargenX is now open. It runs until [end date] at [end time], Miami time.
>
> To log in, go to https://app.margenx.org, or click Log in on margenx.org. Enter [invited email address], which is the only address that can open your copy. Our login service, Cloudflare, will then email you a one-time code. Type in the code and MargenX opens. There is no password. If the code does not arrive within a few minutes, please check your spam folder.
>
> I have attached a one-page guide that explains how to export your report from QuickBooks Online and add it to MargenX. Please do not send us financial files by email. If anything is unclear, reply to this email and describe the problem, and I will help you without the file.
>
> The trial is free and we have not asked for any payment details, so there is nothing to cancel. At the end of the trial we turn off your copy of MargenX. If you would like to stop sooner, reply to this email and I will turn it off and let you know when it is done.
>
> If you would like to go over your results together, please suggest a time before [end date].
>
> Sincerely,
>
> [Alex's full name]
> Co-Founder, MargenX
> margenxtech@gmail.com

### Template 3. Reminder, two days before the end (step 7)
**Subject:** Your MargenX trial ends on [end date]

> Dear [first name],
>
> This is a reminder that your free MargenX trial ends on [end date] at [end time], Miami time. At that time we turn off your copy of MargenX, and any page you have open will lose its connection.
>
> If there are results you want to keep, please save them on your own computer before then. If you would like to go over them together, reply with a time before the trial ends.
>
> There is no charge and nothing to cancel. You do not need to do anything for the trial to end.
>
> Sincerely,
>
> [Alex's full name]
> Co-Founder, MargenX
> margenxtech@gmail.com

### Template 4. Trial ended (step 8, after the stop is complete)
**Subject:** Your MargenX trial has ended

> Dear [first name],
>
> Your free MargenX trial ended on [end date] at [end time], Miami time [or, for an early end: Your free MargenX trial has ended, as you asked], and your copy of MargenX is now turned off. Your email address can no longer log in to it. There is no charge and nothing for you to cancel.
>
> Thank you for trying MargenX. If you have a few minutes, I would be grateful for a short reply telling me what was useful and what was confusing.
>
> If you would like to hear from us when MargenX is available beyond the trial, please reply and let me know.
>
> Sincerely,
>
> [Alex's full name]
> Co-Founder, MargenX
> margenxtech@gmail.com

**What the templates leave out on purpose:** prices, results, savings, a paid plan, or any promise about how the shop's file is handled beyond what the accepted trial terms say. Those terms (and the guide) carry the data promises, and they are used only once the release run and the providers' written answers have shown them true.

---

## Decisions Alex needs to make
1. **Who approves and invites.** The task asked for "Alex or Abrey approves". D-009, item 6, allows invitations by anyone but Alex only with a new decision. This checklist keeps it to **Alex only**. Abrey forwards requests and backs up the stop.
2. **What the one-day promise means.** This checklist promises a **reply** within one working day, not approval, because approval needs the meeting, the signed terms and every item in "What has to be true first".
3. **One shop at a time, three in a row.** That's D-009. It means a waiting list, and one Log in address. Allowing overlapping trials, or more than three, would be a new decision, and would need a separate address and copy for each shop running at the same time.
4. **The fit-check meeting: in person only, or a video screen-share too?** D-008 says Alex checks the export "on their screen" at a meeting. A video call adds another service that may record the screen. Template 1 says "at your shop" until Alex decides.
5. **A financial file emailed to us anyway.** It needs a rule: who deletes it, from where (inbox and trash), and how that is recorded. This checklist only says not to open or forward it.
6. **The naming rule's one exception.** Alex asked for the Render service, tunnel, Access application, policy and hostname all to follow `margenx-trial-<shop-slug>`. This checklist names the service, the tunnel and the policy that way, but keeps **one Access application and one address (`app.margenx.org`) for every shop**. A new application per shop would change a tested setting, and a per-shop address would be public and would break the single Log in button. Confirm, or ask for a different rule.
7. **The website login page** (`docs/WEBSITE_LOGIN_PAGE_SPEC.md`). Approve the wording, the on/off switch, and Abrey switching it at the start and end of each trial. Also decide whether the website's Privacy Policy needs a line about the app's emailed-code login before the first invite (`docs/TRIAL_DEPLOYMENT.md`, section 10).
