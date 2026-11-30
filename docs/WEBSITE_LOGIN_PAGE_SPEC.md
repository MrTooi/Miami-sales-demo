# margenx.org login page: copy and layout for Abrey (issue #131)

**Status: a spec, for Abrey to apply after Alex approves it.** Nothing here changes the live site. The website's source isn't in a repository Claude Code can reach (only `MrTooi/Miami-sales-demo` and an unrelated private repository; the `website/` folder in this repository's PR #16 is an old design, not the live site). So this is the exact text and layout, and Abrey makes the change on Netlify.

**Why:** today, margenx.org's **Log in** leads to `margenx.org/login`, a page that only says to email margenxtech@gmail.com. A shop that has been invited needs a real way in, with no password and no dead end. `docs/TRIAL_DEPLOYMENT.md`, section 10, lists this ("its Log in link set to the app's address with no password form") as needed before any shop is invited. The whole flow is in `docs/SHOP_ONBOARDING.md`.

## The main way in (what this page is for)
Alex's rule (2026-11-30) is that the shop gets one short approval note and then logs in from the website, every time. So this page is the centre of the trial:

1. margenx.org → **Log in** (top menu) → this page.
2. **Log in to MargenX** → `https://app.margenx.org/`, which shows Cloudflare's MargenX login page.
3. When Cloudflare asks, the shop types the email we approved, and Cloudflare emails them a one-time code.
4. They type the code and they're in their own copy of MargenX. There's no password. (If they logged in recently on that browser, Cloudflare may let them straight in without asking; it remembers a login for a while.)

Everything below serves that path: the button has to be there while a shop's trial is open, and the page must never leave anyone stuck.

## What stays the same
- The **Log in** link in the site's top menu keeps pointing to `/login`.
- The **Request a free trial** form and its Formspree set-up.
- The login page's header, footer, fonts, colours and `noindex` tag.

## The one switch: two versions of the card, one shown at a time
The page gets **two cards**. Exactly one is shown, chosen by the word `hidden`:
- **"No trial open" (the default, and the state today).** Shown whenever no shop's trial is open.
- **"Trial open".** Shown only while a shop's trial is open, from when Alex says "switch the Log in button on" until Alex says "switch it off".

Why a switch: between trials, `app.margenx.org` leads to no copy at all (it is handed from one shop's copy to the next), so a Log in button would lead to an error page. **The button is only a link. It lets nobody in.** Cloudflare Access and the one invited email do that, so a mistake with the switch can't let anyone into a copy. It would only show the wrong card.

## The exact HTML
Replace the page's `<main>…</main>` with this. It uses only classes the page already has (`card`, `sub`, `btn`, `alt`), and the page's existing CSS already hides anything marked `hidden`. No JavaScript is needed.

```html
<main>
  <!-- LOGIN SWITCH. Exactly one of the two cards below has the word "hidden".
       No trial open (default): "hidden" on the first card (login-open).
       Trial open (only when Alex says so): "hidden" on the second card (login-closed). -->

  <div class="card" id="login-open" hidden>
    <h1>Log in to MargenX</h1>
    <p class="sub">For shops on a MargenX free trial. Use the email address we approved, and we’ll email you a one-time code. There’s no password.</p>
    <a class="btn" href="https://app.margenx.org/">Log in to MargenX</a>
    <p class="alt">The code only goes to approved email addresses. Not approved yet? <a href="/#pilot">Request a free trial</a>.</p>
    <p class="alt">Trouble? Email <a href="mailto:margenxtech@gmail.com">margenxtech@gmail.com</a>.</p>
  </div>

  <div class="card" id="login-closed">
    <h1>MargenX app</h1>
    <p class="sub">The MargenX app is open to shops on a free 2-week trial, by invitation. When your trial starts, we email you a link to log in. There’s no password.</p>
    <a class="btn" href="/#pilot">Request a free trial</a>
    <p class="alt">Already approved and no Log in button here yet? Go to <a href="https://app.margenx.org/">app.margenx.org</a>.</p>
    <p class="alt">Trouble? Email <a href="mailto:margenxtech@gmail.com">margenxtech@gmail.com</a>.</p>
  </div>
</main>
```

**To switch the Log in button on:** move the word `hidden` from the first card (`id="login-open"`) to the second card (`id="login-closed"`), and publish.
**To switch it off:** move it back, and publish.

## What each card says, and why
| Line | Why |
|---|---|
| "Log in to MargenX" button → `https://app.margenx.org/` | The one address of the shop whose trial is open (`docs/SHOP_ONBOARDING.md`, "One address, one shop at a time"). Exactly this address, with nothing after the last `/`. |
| "Use the email address we approved, and we’ll email you a one-time code. There’s no password." | The one line on how login works. The code comes from Cloudflare, MargenX's login service. |
| "The code only goes to approved email addresses. Not approved yet? Request a free trial." | Cloudflare sends no code to an address that isn't approved, and doesn't say why. Without this line, a visitor who isn't approved would wait for a code that never comes. |
| "Already approved and no Log in button here yet? Go to app.margenx.org." (no-trial card) | If the switch lags behind an approval, the approved shop still gets in, with no dead end. Anyone else who follows it finds Cloudflare's login page, which sends no code to an address that isn't approved, or no page at all between trials. |
| "Trouble? Email margenxtech@gmail.com" | On both cards, so there's always a person to reach. |
| "There’s no password." on both | It answers the first question a shop asks, and the site never asks for login details (its Privacy Policy says so). |

## When to switch (from `docs/SHOP_ONBOARDING.md`)
- **On:** when Alex says so, right after the shop's email is added to the Access rule (step 5), and **before** the approval note goes out, because the note tells the shop to click Log in here.
- **Off:** when Alex (or the stop card) says the trial has ended and its copy is stopped (step 8).
- **Never** switch it on for a test or a demo. The operator-only test copy is for Alex only, who goes to the address directly.

## Checks after publishing (Abrey, on a phone and a computer)
1. With the switch **off**: `margenx.org/login` shows "MargenX app" and **Request a free trial**, which jumps to the form. No Log in button.
2. With the switch **on**, in a **fresh private window** (private or incognito, opened just for this, so no earlier login skips a screen): it shows "Log in to MargenX". The button opens `https://app.margenx.org/`, which shows Cloudflare's MargenX login page, asking for an email. (Don't type any email: just check the page appears.)
3. The top menu's **Log in** still goes to `/login`, and the trial form still sends.
4. On a phone, the card fits the screen with no sideways scrolling.

## For Alex to decide before the first invite
- **Approve this wording and the switch,** and confirm Abrey agrees to switch it at the start and end of each trial.
- **The Privacy Policy and the app's login.** The website's Privacy Policy covers the website and its form, and says a trial is covered by a separate agreement. `docs/TRIAL_DEPLOYMENT.md`, section 10, asks for the Privacy Policy to match the emailed-code login. A possible line, to be checked against the final trial terms and Render's and Cloudflare's written answers before use: "If you are on a free trial, you log in to the MargenX app with an emailed one-time code sent by Cloudflare, our login service; the trial terms explain what happens to your information there." **Not to be published until those are settled.**
