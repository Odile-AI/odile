#!/usr/bin/env python3
"""Build the first-hour comp: one HTML per state, 28 states, two directions.

    /usr/bin/python3 docs/design/first-hour/build.py

Every state is a self-contained page: the Cormorant subset is copied from
`web/register.html` (the same bytes the live pages embed), and the page makes
no request. 390 and 1440 are the measured pair; 320 is checked for overflow.

Direction B ("the record") is the chosen comp: the account's machine record is
a `--card` panel beside the state at >=980, and the one filled control on each
screen is the next action. Direction A ("the letter") is the named alternative
and is built for the two anchor screens only (register empty, account ready):
no panel, the machine named in the lede, everything in one 560 px column.

Every state carries the two references it was checked against (`REFERENCES`,
`PAIRS`, ODL-1022) as `<meta name="reference">` in its own head, so the pair is
read in the comp and measured into `probe.json`, not argued in prose. A state
with no named pair is not ready, and this script refuses to write it.
"""
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
FONT_SOURCE = REPO / "web" / "register.html"


def font_faces() -> str:
    source = FONT_SOURCE.read_text()
    faces = re.findall(r"@font-face\{.*?\}", source, re.S)
    if len(faces) < 2:
        raise SystemExit("expected two @font-face blocks in web/register.html")
    return "\n".join(faces)


CSS = """
*{box-sizing:border-box}
:root{
  --display:"Cormorant Garamond","Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif;
  --text:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,"DejaVu Serif",serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;
  --paper:#eadfc4;--ink:#1c1813;--soft:#4a4136;--card:#f2e9d4;--panel:#ddd0ae;
  --line:rgba(28,24,19,.18);--edge:rgba(28,24,19,.55);--error:#6e2a2a;
  --ink-hover:#2a241c;--placeholder:#6b5f50;
}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);
  font:400 18px/1.6 var(--text);-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
::selection{background:var(--ink);color:var(--paper)}
main{max-width:720px;margin:0 auto;padding:32px 24px 64px}
main.report{max-width:760px}
main.account{max-width:760px}
.skip{position:absolute;left:-9999px;top:0}
.skip:focus-visible{left:24px;top:12px;z-index:10;display:inline-block;min-height:44px;padding:12px 16px;
  background:var(--ink);color:var(--paper);text-decoration:none;font:600 10px/1.2 var(--text);
  letter-spacing:.20em;text-transform:uppercase;outline:2px solid var(--ink);outline-offset:3px}
.top{margin:0 0 32px}
.brand{display:inline-block;padding:12px 0;margin:-12px 0;color:var(--ink);text-decoration:none;
  font-family:var(--display);font-size:1.5rem;font-weight:500;letter-spacing:-.03em;line-height:.88}
main.report .brand{font-size:2rem}
.brand:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
h1{margin:0 0 16px;font-size:clamp(2.5rem,5vw,4.1rem);line-height:1.02;letter-spacing:-.025em;
  font-weight:500;font-family:var(--display);max-width:18ch;overflow-wrap:anywhere;text-wrap:balance}
h2{margin:0 0 12px;font-size:1.34rem;line-height:1.2;letter-spacing:normal;font-weight:600;
  font-family:var(--display)}
p{margin:0 0 16px;max-width:66ch}
a{color:var(--ink);text-decoration:underline;text-decoration-color:var(--soft);
  text-decoration-thickness:1px;text-underline-offset:2px}
a:hover{text-decoration-thickness:2px}
a:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
.lede{color:var(--soft);max-width:60ch}
.note{margin:0 0 12px;font-size:16px;line-height:1.6;color:var(--soft);max-width:60ch}
.note a{display:inline-flex;align-items:center;min-height:44px}
.stack{max-width:560px}
.report-col{max-width:760px}
.state-block{max-width:560px}
.building .state-block,.ready .state-block{max-width:none}
.grid{display:block}
@media (min-width:980px){
  .grid{display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:48px;align-items:start}
  .grid .state-block{max-width:none}
}
.actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px 24px;margin:24px 0 0}
.actions form{margin:0}
button,.button{display:inline-flex;align-items:center;justify-content:center;min-height:44px;
  padding:15px 24px 14px 26px;background:var(--ink);color:var(--paper);border:1px solid var(--ink);
  border-radius:0;font:600 10px/1 var(--text);text-transform:uppercase;letter-spacing:.28em;
  text-decoration:none;cursor:pointer;width:340px}
button:hover,.button:hover{background:var(--ink-hover);border-color:var(--ink-hover);color:var(--paper)}
button:focus-visible,.button:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
button.secondary{border:1px solid var(--edge);background:transparent;color:var(--ink);width:auto}
button.secondary:hover{background:rgba(28,24,19,.05);border-color:var(--ink);color:var(--ink)}
.quiet{display:inline-flex;align-items:center;min-height:44px;border:0;background:transparent;
  padding:0;color:var(--ink);text-decoration:underline;text-decoration-thickness:1px;
  text-decoration-color:var(--edge);text-underline-offset:.22em;font:600 10px/1 var(--text);
  text-transform:uppercase;letter-spacing:.20em;cursor:pointer;width:auto}
.quiet:hover{text-decoration-color:var(--ink);text-decoration-thickness:1px}
.quiet:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
form{margin:24px 0 0}
.field{margin:0 0 16px}
label{display:block;margin:0 0 8px;font-weight:600;line-height:1.3}
.hint{margin:0 0 8px;font-size:16px;line-height:1.5;color:var(--soft);max-width:60ch}
input[type=email],input[type=password],input[type=text]{display:block;width:100%;min-width:0;
  border-radius:0;min-height:44px;background:transparent;border:0;border-bottom:1px solid var(--edge);
  font:400 16.8px/1.4 var(--text);color:var(--ink);padding:9px 2px 11px}
input::placeholder{color:var(--placeholder);font-style:italic;opacity:1}
input[type=email]:focus,input[type=password]:focus,input[type=text]:focus{
  outline:2px solid var(--ink);outline-offset:3px;border-bottom-color:var(--ink)}
input[aria-invalid=true]{border-bottom-color:var(--error)}
input:user-invalid{border-bottom-color:var(--error)}
input:user-valid{border-bottom-color:var(--ink)}
input[data-demo=invalid]{border-bottom-color:var(--error)}
input[data-demo=valid]{border-bottom-color:var(--ink)}
.err{margin:-8px 0 0;font:italic 400 .94rem/1.5 var(--text);color:var(--error);max-width:56ch}
.form-err{margin:0 0 16px}
.check{display:flex;align-items:flex-start;gap:12px;min-height:44px;padding:8px 0;margin:0 0 8px;
  font-size:16px;line-height:1.5;color:var(--soft);cursor:pointer;max-width:54ch;position:relative}
.check input{position:absolute;opacity:0;width:18px;height:18px;margin:0;cursor:pointer}
.check .box{flex:0 0 18px;width:18px;height:18px;margin-top:2px;border:1px solid var(--edge);
  background:var(--paper)}
.check input:checked + .box{border-color:var(--ink)}
.check input:checked + .box::after{content:"";display:block;width:10px;height:10px;margin:3px;
  background:var(--ink)}
.check:has(input:focus-visible){outline:2px solid var(--ink);outline-offset:3px}
.check-text{min-width:0}
.notice{margin:24px 0 0;padding-left:14px;border-left:2px solid var(--edge);font-size:16px;
  line-height:1.6;color:var(--soft);max-width:60ch}
.notice strong{color:var(--ink)}
.foot{display:flex;flex-wrap:wrap;gap:0 24px;margin:48px 0 0;padding-top:16px;
  border-top:1px solid var(--line);font-size:16px;color:var(--soft)}
.foot a{display:inline-flex;align-items:center;min-height:44px;color:var(--soft);
  text-decoration-color:var(--edge)}
.record{background:var(--card);padding:24px;margin:32px 0 0;min-width:0}
@media (min-width:980px){.record{margin:0}}
.record dl{margin:0}
.record .row{padding:12px 0;border-top:1px solid var(--line)}
.record .row:first-child{border-top:0;padding-top:0}
.record .row:last-child{padding-bottom:0}
.record dt{font-size:16px;line-height:1.5;color:var(--soft);margin:0 0 4px}
.record dd{margin:0;font-size:18px;line-height:1.5;color:var(--ink);overflow-wrap:anywhere}
.record .machine{font:400 12.5px/1.55 var(--mono);overflow-wrap:anywhere}
.machine-inline{font:400 12.5px/1.55 var(--mono);overflow-wrap:anywhere}
.record .report-link{display:inline-flex;align-items:center;min-height:44px;font:600 10px/1 var(--text);
  text-transform:uppercase;letter-spacing:.20em;text-decoration-thickness:1px;
  text-decoration-color:var(--edge);text-underline-offset:.22em}
.trial{font-size:16px;line-height:1.6;color:var(--soft);margin:0 0 16px}
.settings{margin:64px 0 0}
.settings section{max-width:560px;padding-top:32px;margin:0 0 32px;border-top:1px solid var(--line)}
.settings section:first-child{padding-top:32px}
.settings h2{margin-bottom:8px}
.settings form{margin:16px 0 0}
.settings .note{margin-bottom:8px}
.settings .next a{display:inline-flex;align-items:center;min-height:44px}

/* the report card: /verify and the recovery code */
.report-card{background:var(--panel);padding:24px;margin:24px 0 0;min-width:0}
.report-card p:last-child{margin-bottom:0}
.report-state{margin:0 0 8px;font:400 clamp(2rem,4.5vw,3.1rem)/1 var(--mono);
  letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.report-state.fail{color:var(--error)}
.gaps{list-style:none;margin:0;padding:0}
.gaps li{display:grid;grid-template-columns:2.2rem minmax(0,1fr);gap:0 12px;margin:0 0 24px;
  max-width:66ch}
.gaps .num{font-size:1.3rem;line-height:1.15;color:var(--error);font-weight:500;padding-top:2px}
.report-card .lede{max-width:56ch}
.report-table{width:100%;border-collapse:collapse;margin:16px 0 0}
.report-table th{text-align:left;vertical-align:top;padding:12px 16px 12px 0;width:34%;
  font:600 .78rem/1.4 var(--mono);letter-spacing:.12em;text-transform:uppercase;color:var(--soft)}
.report-table td{padding:12px 0;font:400 12.5px/1.55 var(--mono);overflow-wrap:anywhere;
  vertical-align:top}
.caption{margin:0 0 8px;font:600 10px/1 var(--text);text-transform:uppercase;letter-spacing:.24em;
  color:var(--error)}
pre{margin:0 0 16px;padding:16px;background:var(--panel);border:1px solid var(--line);
  overflow-x:auto;font:400 12.5px/1.55 var(--mono);color:var(--ink);min-width:0}
pre .prompt{color:var(--soft)}
pre:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
section{margin:48px 0 0;min-width:0}
section > h2{max-width:48ch}

/* first-visit: recovery code and file */
.code{margin:0 0 12px;padding:16px;background:var(--panel);border:1px solid var(--line);
  font:400 clamp(1.05rem,4.2vw,1.35rem)/1.5 var(--mono);letter-spacing:.06em;
  overflow-wrap:anywhere;-webkit-user-select:all;user-select:all}
.download{display:flex;align-items:center;justify-content:center;min-height:44px;padding:15px 24px 14px 26px;
  margin:0 0 8px;background:var(--ink);border:1px solid var(--ink);color:var(--paper);
  text-decoration:none;font:600 10px/1 var(--text);text-transform:uppercase;letter-spacing:.28em}
.download:hover{background:var(--ink-hover);border-color:var(--ink-hover)}
.download:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
/* D6-A (ODL-1018): the filled control is the next action. Before the saved
   tick that is the download; once the tick is set the exit takes the fill and
   the download yields it. Box, padding and focus ring stay put. */
body:has(#saved:checked) .download{background:transparent;color:var(--ink);border-color:var(--edge)}
body:has(#saved:checked) .download:hover{background:rgba(28,24,19,.05);border-color:var(--ink)}
body:has(#saved:checked) .download::selection{background:var(--ink);color:var(--paper)}
.label{display:block;margin:0 0 8px;font:600 10px/1 var(--text);text-transform:uppercase;
  letter-spacing:.24em;color:var(--error)}
.consent{display:flex;align-items:flex-start;gap:12px;min-height:44px;padding:8px 0;margin:16px 0 0;
  font-size:16px;line-height:1.5;color:var(--soft);max-width:54ch;position:relative;cursor:pointer}
.consent input{position:absolute;opacity:0;width:18px;height:18px;margin:0}
.consent .box{flex:0 0 18px;width:18px;height:18px;margin-top:2px;border:1px solid var(--edge);
  background:var(--paper)}
.consent input:checked + .box{border-color:var(--ink)}
.consent input:checked + .box::after{content:"";display:block;width:10px;height:10px;margin:3px;
  background:var(--ink)}
.consent:has(input:focus-visible){outline:2px solid var(--ink);outline-offset:3px}
/* D6-A (ODL-1018): the exit is one primary, visible and disabled until the
   saved tick. No JavaScript is allowed on the page, so the attribute cannot
   be flipped: two buttons share the one form and the tick swaps them. */
button[disabled]{opacity:.38;cursor:not-allowed}
.actions .gate-go{display:none}
.consent:has(input:checked) + .actions .gate-wait{display:none}
.consent:has(input:checked) + .actions .gate-go{display:inline-flex}
.actions-gate{margin-top:8px}

/* email, as the reader meets it */
main.mail{max-width:640px}
.mail-meta{margin:0 0 16px;font:400 12.5px/1.6 var(--mono);color:var(--soft)}
.mail-meta span{display:block}
.mail-meta b{font-weight:600;color:var(--ink)}
.mail h1{font:500 24px/1.1 var(--text);letter-spacing:-.02em;max-width:48ch;margin:0 0 16px}
.mail-rule{border:0;border-top:1px solid var(--line);margin:0 0 24px}
.mail-body{white-space:pre-wrap;overflow-wrap:anywhere;font:400 17px/1.55 var(--text);
  max-width:66ch;color:var(--ink)}
.mail-body a{color:var(--ink)}
.mail-foot{margin:24px 0 0;font:400 12.5px/1.5 var(--text);color:var(--soft);max-width:66ch}

@media (max-width:560px){
  main{padding:24px 18px 48px}
  h1{font-size:2.5rem}
  button,.button,.download{width:100%}
  /* The filled action sits in a form, and the form is the flex item: without
     this it shrinks to the button's min-content and "full width at ≤560"
     (BRAND.md §Component states) resolves against ~141 px, not the column. */
  .actions form{width:100%}
  .actions{gap:16px 0}
  .record{padding:16px}
  pre{font-size:12px}
  .settings{margin-top:48px}
}
@media (prefers-reduced-motion:reduce){
  *{transition:none!important;animation:none!important;scroll-behavior:auto!important}
}
"""


def shell(title: str, body: str, *, report: bool = False, account: bool = False,
          mail: bool = False) -> str:
    cls = "main"
    klass = ""
    if report:
        klass = " report"
    if account:
        klass = " account"
    if mail:
        klass = " mail"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="color-scheme" content="light">
<style>
{font_faces()}
{CSS}
</style>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<main id="main" class="{cls}{klass}">
<header class="top"><a class="brand" href="/">Odile</a></header>
{body}
</main>
</body>
</html>
"""


def foot(*links: tuple[str, str]) -> str:
    items = "".join(f'<a href="{href}">{label}</a>' for href, label in links)
    return f'<footer class="foot">{items}</footer>'


ODILE_FOOT = (("/", "odile.fyi"), ("/faq", "Questions"), ("/privacy", "Privacy"),
              ("/terms", "Terms"))


def record(machine: str | None, trial: str, report_href: str | None = None) -> str:
    rows = []
    if machine:
        rows.append(f'<div class="row"><dt>Machine</dt><dd class="machine">{machine}</dd></div>')
    rows.append(f'<div class="row"><dt>Trial ends</dt><dd>{trial}</dd></div>')
    if report_href:
        rows.append('<div class="row"><dt>Report</dt><dd>'
                    f'<a class="report-link" href="{report_href}">Check the report</a></dd></div>')
    return ('<section class="record" aria-label="Your machine"><dl>'
            + "".join(rows) + "</dl></section>")


def err(msg: str, field_id: str) -> str:
    return f'<p class="err" id="{field_id}-err" role="alert">{msg}</p>'


def form_err(msg: str) -> str:
    return f'<p class="err form-err" id="notice" role="alert">{msg}</p>'


TRIAL = "4 December 2026"
MACHINE = "ottilia.test.odile.fyi"
EMAIL = "you@example.com"


def register(state: str = "empty") -> str:
    code_err = email_err = pw_err = pw2_err = consent_err = ""
    code_attr = email_attr = pw_attr = pw2_attr = consent_attr = ""
    hint = '<p class="hint" id="password-hint">At least 16 characters.</p>'
    code_val = "ABCD-EF" if state not in ("empty", "focus", "invalid", "valid") else ""
    email_val = EMAIL if state not in ("empty", "focus") else ""
    if state == "invalid":
        email_val = "not-an-email"
        email_attr = ' data-demo="invalid"'
        pw_attr = ' value="short" data-demo="invalid"'
        hint = '<p class="hint" id="password-hint">At least 16 characters.</p>' 
    elif state == "valid":
        email_val = EMAIL
        email_attr = ' data-demo="valid"'
        pw_attr = ' value="a-long-enough-password" data-demo="valid"'
        pw2_attr = ' value="a-long-enough-password" data-demo="valid"'
        consent_attr = " checked"
    elif state == "focus":
        email_attr = " autofocus"
    if state == "error-code":
        code_err = err("That invitation code is not valid, or it has been used.", "code")
        code_attr = ' aria-invalid="true" aria-describedby="code-help code-err"'
    elif state == "error-email":
        email_err = err("That doesn't look like an email address.", "email")
        email_attr = ' aria-invalid="true" aria-describedby="email-err"'
    elif state == "error-password":
        pw_err = err("Use at least 16 characters.", "password")
        pw_attr = ' aria-invalid="true" aria-describedby="password-hint password-err"'
    elif state == "error-password2":
        pw2_err = err("The two passwords do not match.", "password2")
        pw2_attr = ' aria-invalid="true" aria-describedby="password2-err"'
    elif state == "error-consent":
        consent_err = err('Tick "I agree to the terms and the privacy policy." '
                          "before you create the account.", "consent")
        consent_attr = ' aria-invalid="true" aria-describedby="consent-err"'
    notice = ""
    if state == "refused-rate":
        notice = form_err("Too many registrations from here. Try again in ten minutes.")
    body = f"""<div class="stack">
<h1>Register an account</h1>
<form id="register" method="post" action="/register" novalidate>
{notice}
<label for="code">Invitation code</label>
<input id="code" name="code" type="text" value="{code_val}" maxlength="64" autocomplete="off"
 autocapitalize="characters" spellcheck="false" required{code_attr}>
{code_err}
<p class="hint" id="code-help">The code from your invitation.</p>
<label for="email">Email</label>
<input id="email" name="email" type="email" value="{email_val}" maxlength="254"
 autocomplete="email" inputmode="email" spellcheck="false" required{email_attr}>
{email_err}
<label for="password">Password</label>
{hint}
<input id="password" name="password" type="password" minlength="16" maxlength="1024"
 autocomplete="new-password" aria-describedby="password-hint" required{pw_attr}>
{pw_err}
<label for="password2">Repeat the password</label>
<input id="password2" name="password2" type="password" minlength="16" maxlength="1024"
 autocomplete="new-password" required{pw2_attr}>
{pw2_err}
<div class="check">
<input type="checkbox" name="consent" id="consent" value="yes" required{consent_attr}>
<span class="box" aria-hidden="true"></span>
<span class="check-text">
<label for="consent">I agree to the <a href="/terms">terms</a> and the
<a href="/privacy">privacy policy</a>.</label>
{consent_err}
</span>
</div>
<input type="hidden" name="hp" value="">
<button type="submit">Create account</button>
</form>
</div>
{foot(*ODILE_FOOT)}"""
    return shell("Register — Odile", body)


def register_done() -> str:
    body = f"""<div class="stack">
<h1>Check your email.</h1>
<p class="lede">Confirmation email sent to <strong>{EMAIL}</strong>.</p>
<p>Click the link within to confirm your email address.</p>
<p>After confirming, <a href="/signin">sign in here</a>.</p>
</div>
{foot(("/", "odile.fyi"), ("/faq", "Questions"), ("/privacy", "Privacy"))}"""
    return shell("Check your email — Odile", body)


def confirm(state: str) -> str:
    if state == "landing":
        # The GET spends the token; the first open lands on the account's
        # building state (or the machine's /login when it is already ready).
        return account("building")
    # The h1 is the answer (BRAND.md §Account and machine pages, “the h1 is
    # the state”): a second line would repeat it, and --error is for error
    # text, not for “already confirmed”. The dead links answer in words.
    if state == "used":
        h1 = "This email is already confirmed."
        inner = """<p class="note next"><a href="/signin">Sign in to your account</a></p>"""
    elif state == "used-ready":
        h1 = "This email is already confirmed."
        inner = """<p class="note next"><a href="/machine">Open your machine</a></p>"""
    elif state == "expired":
        h1 = "That confirmation link has expired."
        inner = """<p class="note next"><a href="/register">Register again</a></p>"""
    else:  # invalid, 404
        h1 = "That confirmation link is not valid."
        inner = """<p class="note next"><a href="/register">Register again</a></p>"""
    body = f"""<div class="stack">
<h1>{h1}</h1>
{inner}
</div>
{foot(("/", "odile.fyi"), ("/faq", "Questions"), ("/privacy", "Privacy"))}"""
    return shell(f"{h1.rstrip('.')} — Odile", body)


def account(state: str) -> str:
    settings = ""
    if state == "confirm":
        main = f"""<h1>Check your email.</h1>
<p class="lede">We emailed a link to confirm your email. The machine is ordered after you
confirm.</p>
<p class="note">Your email is <strong>{EMAIL}</strong>.</p>
<p class="note">You can close this page.</p>
<div class="actions"><form method="post" action="/account/resend">
<button class="secondary" type="submit">Send the email again</button></form></div>"""
        rec = record(MACHINE, TRIAL)
    elif state == "building":
        main = """<h1>Building.</h1>
<p class="lede">Your machine is being built. Its first boot prepares the encrypted disk, which is
the slow part.</p>
<p class="note">You can close this page. We email you when the machine is ready.</p>
<div class="actions"><form method="post" action="/account/resend">
<button class="secondary" type="submit">Send the email again</button></form></div>"""
        rec = record(MACHINE, TRIAL)
    elif state == "failed":
        main = """<h1>The machine could not be built.</h1>
<p class="lede">The build failed. Try again.</p>
<p class="note">If it fails twice, we are looking at it. Write to
<a href="mailto:help@odile.fyi">help@odile.fyi</a> if you have not heard from us.</p>
<div class="actions"><form method="post" action="/account/retry">
<button type="submit">Try again</button></form></div>
<p class="trial">Your trial ends on 4 December 2026.</p>"""
        rec = ""
    else:  # ready
        main = f"""<h1>Your machine is ready.</h1>
<p class="lede">Check the report before you sign in; it says PASS or FAIL.</p>
<div class="actions">
<a class="button" href="/machine">Open your machine</a>
<form method="post" action="/account/resend">
<button class="secondary" type="submit">Send the email again</button></form>
</div>
<p class="trial">Your Odile password opens your machine too.</p>"""
        settings = """<div class="settings">
<section aria-labelledby="account-password">
<h2 id="account-password">Change your password</h2>
<p class="note">This changes your account password. Your machine's sign-in is unchanged; change
it on the machine.</p>
<form method="post" action="/account/password" novalidate>
<label for="current">Current password</label>
<input id="current" name="current" type="password" minlength="16" maxlength="1024"
 autocomplete="current-password">
<label for="new">New password (at least 16 characters)</label>
<input id="new" name="password" type="password" minlength="16" maxlength="1024"
 autocomplete="new-password">
<label for="new2">Repeat the new password</label>
<input id="new2" name="password2" type="password" minlength="16" maxlength="1024"
 autocomplete="new-password">
<button class="secondary" type="submit">Change the password</button>
</form>
<p class="note next"><a href="/forgot">Forgot it? Reset it with your recovery code</a></p>
</section>
<section aria-labelledby="account-email">
<h2 id="account-email">Change your email</h2>
<p class="note">This changes the email on your account. Your machine, its sign-in and your
backup are unchanged.</p>
<form method="post" action="/account/email" novalidate>
<label for="new_email">New email</label>
<input id="new_email" name="new_email" type="email" maxlength="254" autocomplete="email"
 inputmode="email" spellcheck="false">
<label for="current_password">Current password</label>
<input id="current_password" name="current_password" type="password" minlength="16"
 maxlength="1024" autocomplete="current-password">
<button class="secondary" type="submit">Change the email</button>
</form>
</section>
<section aria-labelledby="account-delete">
<h2 id="account-delete">Delete your account</h2>
<p class="note">When your account is deleted, the encrypted backup is kept 30 days, then
deleted. Odile can delete it, not read it.</p>
<p class="note">The machine goes back to the recycle pool instead of being destroyed, and its
address and your NEAR AI key go with the account. This cannot be undone.</p>
<form method="post" action="/account/delete" novalidate>
<label for="delete_email">Type your account's email</label>
<input id="delete_email" name="delete_email" type="email" maxlength="254" autocomplete="email"
 inputmode="email" spellcheck="false">
<label for="delete_password">Your password</label>
<input id="delete_password" name="delete_password" type="password" minlength="16"
 maxlength="1024" autocomplete="current-password">
<button class="secondary" type="submit">Delete the account</button>
</form>
</section>
</div>"""
        rec = record(MACHINE, TRIAL, "/verify")
    body = f"""<div class="grid">
<div class="state-block">
{main}
</div>
{rec}
</div>
{settings}
{foot(("/", "odile.fyi"), ("/faq", "Questions"), ("/privacy", "Privacy"))}"""
    return shell("Account — Odile", body, account=True)


def account_404() -> str:
    body = f"""<div class="stack">
<h1>That page is not here.</h1>
<p class="lede">This account page belongs to one machine. The page you asked for belongs to another
account.</p>
<div class="actions"><a class="button" href="/account">Go to your account</a></div>
</div>
{foot(("/", "odile.fyi"), ("/faq", "Questions"), ("/privacy", "Privacy"))}"""
    return shell("That page is not here — Odile", body)


def signin(state: str = "empty") -> str:
    slot = form_err("That email and password do not match.") if state == "wrong" else ""
    attr = ' aria-invalid="true" aria-describedby="notice"' if state == "wrong" else ""
    body = f"""<div class="stack">
<h1>Open your account.</h1>
<p class="lede">Your account page holds your machine's address and its state.</p>
<form method="post" action="/signin" novalidate>
<label for="email">Email</label>
<input id="email" name="email" type="email" value="{EMAIL if state == 'wrong' else ''}"
 maxlength="254" autocomplete="email" inputmode="email" spellcheck="false">
<label for="password">Password</label>
<input id="password" name="password" type="password" minlength="16" autocomplete="current-password"{attr}>
{slot}
<button type="submit">Sign in</button>
</form>
<p class="note next"><a href="/forgot">Forgot your password?</a></p>
<p class="note next"><a href="/register">Register</a></p>
</div>
{foot(("/", "odile.fyi"), ("/faq", "Questions"), ("/privacy", "Privacy"))}"""
    return shell("Sign in — Odile", body)


def forgot(state: str) -> str:
    if state == "form":
        body = f"""<div class="stack">
<h1>Reset your account password</h1>
<p class="lede">Enter your email and your recovery code, then choose a new account password.
This changes your account password only; your machine's sign-in is reset on the machine with the
same code.</p>
<form id="forgot" method="post" action="/forgot" novalidate>
<label for="email">Email</label>
<input id="email" name="email" type="email" value="{EMAIL}" maxlength="254" autocomplete="email"
 inputmode="email" spellcheck="false">
<label for="code">Recovery code</label>
<input id="code" name="code" type="text" maxlength="128" autocomplete="one-time-code"
 spellcheck="false" autocapitalize="characters">
<label for="password">New password (at least 16 characters)</label>
<input id="password" name="password" type="password" minlength="16" maxlength="1024"
 autocomplete="new-password">
<label for="password2">Repeat it</label>
<input id="password2" name="password2" type="password" minlength="16" maxlength="1024"
 autocomplete="new-password">
<button type="submit">Set the password</button>
</form>
<p class="note">Your code is shown once, at your first sign-in. No code yet? It is shown
there.</p>
<p class="notice">Lost your code? There is no other way back: delete your account from your
account page (or ask us to), then register again. Your backup is the only way to bring the
files.</p>
</div>
{foot(ODILE_FOOT[0], ("/faq", "Questions"), ("/privacy", "Privacy"), ("/signin", "Sign in"))}"""
        return shell("Reset your account password — Odile", body)
    body = f"""<div class="stack">
<h1>Your account password is changed.</h1>
<div role="status">
<p class="lede">Your machine's sign-in did not change; reset it on the machine with the same
code.</p>
</div>
<p class="note next"><a href="/first-visit/reset">Reset the sign-in on your machine</a></p>
<p class="note next"><a href="/account">Go to your account</a></p>
</div>
{foot(("/", "odile.fyi"), ("/faq", "Questions"), ("/privacy", "Privacy"))}"""
    return shell("Your account password is changed — Odile", body)


def first_visit(state: str) -> str:
    if state == "signin":
        body = """<div class="stack">
<h1>Sign in</h1>
<form method="post" action="/first-visit">
<div class="field">
<label for="password">Password</label>
<p class="hint">The password you chose when you registered.</p>
<input type="password" id="password" name="password" autocomplete="current-password" required>
</div>
<button type="submit">Sign in</button>
</form>
<p class="note"><a href="/first-visit/reset">Forgot it? Use your recovery code.</a></p>
</div>"""
    elif state == "wrong":
        body = """<div class="stack">
<h1>Sign in</h1>
<form method="post" action="/first-visit">
<div class="field">
<label for="password">Password</label>
<p class="hint">The password you chose when you registered.</p>
<input type="password" id="password" name="password" autocomplete="current-password" required
 aria-invalid="true" aria-describedby="notice">
</div>
<p class="err form-err" id="notice" role="alert">That password does not match this machine's
sign-in.</p>
<button type="submit">Sign in</button>
</form>
<p class="note"><a href="/first-visit/reset">Forgot it? Use your recovery code.</a></p>
</div>"""
    else:  # the recovery code and file page
        body = """<div class="stack">
<h1>Save these two things</h1>
<section aria-labelledby="recovery recovery-file">
<p class="label" id="recovery">Your recovery code</p>
<p class="code" id="code">A7KA 3M9Q XR2V 8DTW</p>
<p class="label" id="recovery-file">Your recovery file</p>
<a class="download" href="/first-visit/recovery.txt">Download your recovery file</a>
<p class="note">A recovery code and a recovery file are the way back: the code resets your
sign-in, the file opens your backup. Your first visit gives you both; keep them off the machine.
While the machine is still running, the agent can replace the code and show you the new one.</p>
</section>
<label class="consent"><input type="checkbox" id="saved"><span class="box" aria-hidden="true"></span>
<span class="check-text" id="saved-label">I have saved the code and the file</span></label>
<div class="actions actions-gate">
<form method="get" action="/">
<button class="gate-wait" type="submit" disabled aria-disabled="true" aria-describedby="saved-label">Open your workspace</button>
<button class="gate-go" type="submit">Open your workspace</button>
</form>
</div>
</div>"""
    return shell("First visit — Odile", body, report=True)


HEX = "9f2bc74b1a5d3c7e0f2b4d6a8c1e3f5b7d9a0c2e4f6b8d1a3c5e7f9b0d2a4c6e8f1b3d5a7c9e0f2"


def verify(state: str) -> str:
    if state == "pass":
        status = "PASS"
        sentence = ("PASS means the machine booted the image whose fingerprint is the Measurement line "
                    "in the recovery kit attached to your ready email. "
                    "Check the report before you sign in; it says PASS or FAIL.")
        action = '<a class="quiet" href="/first-visit">Open the first-visit page</a>'
    else:
        status = "FAIL"
        sentence = ("Do not sign in. Write to help@odile.fyi with the measurement; the machine "
                    "is rebuilt before the first visit.")
        action = ('<a class="quiet" href="mailto:help@odile.fyi">'
                  "Write to help@odile.fyi</a>")
    klass = ' class="report-state fail"' if state == "fail" else ' class="report-state"'
    body = f"""<div class="report-col">
<h1>Verify</h1>
<p class="lede">No one at Odile can log in unless you grant it.</p>
<div class="report-card">
<p{klass}>{status}</p>
<p class="lede">{sentence}</p>
<table class="report-table">
<tbody>
<tr><th scope="row">measurement</th><td>{HEX}</td></tr>
<tr><th scope="row">fetched_at</th><td>2026-12-04T03:26:41Z</td></tr>
<tr><th scope="row">report format</th><td>SEV-SNP v1</td></tr>
<tr><th scope="row">raw JSON</th><td><a href="/attestation">/attestation</a></td></tr>
</tbody>
</table>
</div>
<div class="actions">{action}</div>
<section aria-labelledby="access">
<h2 id="access">The access report, from your machine</h2>
<p class="caption">read from your machine · 4 December 2026</p>
<pre><code>verify_and_unlock — access report
usable keys PASS 0 usable user keys; every authorized_keys line is the measured boot key
boot key PASS ssh-ed25519 SHA256:LLwDfYyE3VMc9T9o+XvydfNzrXxyzaQ2lysSxCSSEWA; public key only
seal PASS policy 0x30000; seal_id strict-bench-v1
sign-in hash PASS scrypt hash present in /home/odile/.hermes/.env
operator key PASS none (authorized_keys: 1 line, the measured throwaway)
support access PASS no grant</code></pre>
<p class="note">A root shell can change the machine rows.</p>
</section>
<section aria-labelledby="gaps">
<h2 id="gaps">The three gaps we state before anyone asks</h2>
<ol class="gaps">
<li><span class="num" aria-hidden="true">1</span><div><strong>The app layer is not hardware-measured yet.</strong> Measured boot covers firmware, kernel, initramfs and command line. Hermes, the installer and the skills are pinned by a signed manifest and a published hash, but the CPU does not measure them. The installer is signed, inspectable and audited at handoff for keys, passwords and keyslots; only a measured image can prove there is no hidden backdoor. The manifest records the machine as provisioned; anything you install afterwards is yours.</div></li>
<li><span class="num" aria-hidden="true">2</span><div><strong>The console passes through the host.</strong> Serial and VNC can be watched. Never type a secret there; the sign-in goes over TLS to the guest, after the report checks out.</div></li>
<li><span class="num" aria-hidden="true">3</span><div><strong>Odile keeps three powers.</strong> We can stop or delete the machine (availability, not confidentiality); we control DNS for your slug (pin the certificate fingerprint in your recovery file — the one your machine first served; a renewal changes it) and we can set a different boot image from the panel (detectable via the measurement — compare it to the Measurement line in the recovery kit attached to your ready email before you sign in). A changed image or firmware breaks the seal; the machine is rebuilt.</div></li>
</ol>
</section>
</div>"""
    return shell("Verify — Odile", body, report=True)


def email(kind: str) -> str:
    meta = {
        "invite": ("Savio, personally, in alpha.0", "Your Odile machine"),
        "confirm": ("Odile &lt;invite@mail.odile.fyi&gt;", "Confirm your email address"),
        "ready": ("Odile &lt;invite@mail.odile.fyi&gt;", "Your machine is waiting."),
    }[kind]
    text = {
        "invite": """Hello,

You asked for a computer that keeps working when you close the tab. A machine
is reserved for you in the private alpha.

Register here: https://test.odile.fyi/register

Your invitation code: ABCDEF

Use the email address this invitation reached. Your Odile password opens your
machine and your account page. No one at Odile holds a key to your machine.

Bring one real thing you would do by hand this week — a page of notes to turn
into a brief, a page to watch, a meeting to write up. After five short
questions, that is the first thing you will ask it for.

Nothing to install. No key to make, no terminal required. Nothing to pay:
Odile pays for the machine and the inference during the alpha.

When your machine is ready, we email you its address. If anything goes wrong,
reply to this email — there is no support desk in the alpha.

— Odile

Private alpha · Odile pays for the machine and the inference · no price""",
        "confirm": """Hello,

Open this link to confirm your email:

https://test.odile.fyi/confirm?t=9f2bc74b1a5d3c7e0f2b4d6a8c1e3f5b

If you did not register, ignore this message.

— Odile""",
        "ready": """URL https://ottilia.test.odile.fyi
Report https://ottilia.test.odile.fyi/verify
Measurement 9f2bc74b1a5d3c7e0f2b4d6a8c1e3f5b7d9a0c2e4f6b8d1a3c5e7f9b0d2a4c6e8f

PASS means the machine booted the image whose fingerprint is above. The page
shows the measurement too, if you want to compare.

Sign in: https://ottilia.test.odile.fyi/first-visit — the password you chose
when you registered.

Check the report before you sign in; it says PASS or FAIL. That password opens
your machine too.

Later, if you forget your sign-in:

https://ottilia.test.odile.fyi/first-visit/reset — your recovery code resets it.

The first-visit guide is at https://odile.fyi/ceremony

— Odile

Private alpha · Odile pays for the machine and the inference · no price""",
    }[kind]
    body = f"""<div class="mail-meta"><span><b>From</b> {meta[0]}</span>
<span><b>To</b> {EMAIL}</span>
<span><b>Subject</b> {meta[1]}</span></div>
<h1>{meta[1]}</h1>
<hr class="mail-rule">
<div class="mail-body">{text}</div>"""
    return shell(f"{meta[1]} — Odile", body, mail=True)


STATES = {
    "register-empty": lambda: register("empty"),
    "register-focus": lambda: register("focus"),
    "register-invalid": lambda: register("invalid"),
    "register-valid": lambda: register("valid"),
    "register-error-code": lambda: register("error-code"),
    "register-error-email": lambda: register("error-email"),
    "register-error-password": lambda: register("error-password"),
    "register-error-password2": lambda: register("error-password2"),
    "register-error-consent": lambda: register("error-consent"),
    "register-refused-rate": lambda: register("refused-rate"),
    "register-done": register_done,
    "confirm-landing": lambda: confirm("landing"),
    "confirm-used": lambda: confirm("used"),
    "confirm-used-ready": lambda: confirm("used-ready"),
    "confirm-expired": lambda: confirm("expired"),
    "confirm-invalid": lambda: confirm("invalid"),
    "account-confirm": lambda: account("confirm"),
    "account-building": lambda: account("building"),
    "account-failed": lambda: account("failed"),
    "account-ready": lambda: account("ready"),
    "account-404": account_404,
    "signin-empty": lambda: signin("empty"),
    "signin-wrong": lambda: signin("wrong"),
    "forgot-form": lambda: forgot("form"),
    "forgot-done": lambda: forgot("done"),
    "first-visit-signin": lambda: first_visit("signin"),
    "first-visit-wrong": lambda: first_visit("wrong"),
    "first-visit-recovery": lambda: first_visit("recovery"),
    "verify-pass": lambda: verify("pass"),
    "verify-fail": lambda: verify("fail"),
    "email-invite": lambda: email("invite"),
    "email-confirm": lambda: email("confirm"),
    "email-ready": lambda: email("ready"),
}


# The two references each state was checked against before build (ODL-1022).
# Keys are rows of the spec's §2 table — six registration flows, measured at
# 1440 and 390 on 4 December 2026 — and each value names the column that row
# supplied, so a pair cannot drift into taste. PostHog is the sixth row and no
# state borrows from it: its region decision before any value is the rejected
# pattern (spec §3).
REFERENCES = {
    "vercel": "Vercel /signup (4 Dec 2026) — one field step, one action, invalid on submit",
    "resend": "Resend /signup (4 Dec 2026) — the checklist as a hint under the field",
    "linear": "Linear /signup (4 Dec 2026) — the flow names the next step before it takes it",
    "basecamp": "Basecamp /signup (4 Dec 2026) — the product's own fact on the first screen",
    "fastmail": "Fastmail /signup (4 Dec 2026) — four fields, a hint under each",
}

# One pair per state, named. A surface with no pair is not ready.
PAIRS = {
    "register-empty": ("vercel", "resend"),
    "register-focus": ("vercel", "resend"),
    "register-invalid": ("vercel", "resend"),
    "register-valid": ("vercel", "resend"),
    "register-error-code": ("vercel", "resend"),
    "register-error-email": ("vercel", "resend"),
    "register-error-password": ("vercel", "resend"),
    "register-error-password2": ("vercel", "resend"),
    "register-error-consent": ("vercel", "resend"),
    "register-refused-rate": ("vercel", "resend"),
    "register-done": ("vercel", "linear"),
    "confirm-landing": ("basecamp", "resend"),
    "confirm-used": ("linear", "vercel"),
    "confirm-used-ready": ("linear", "vercel"),
    "confirm-expired": ("linear", "vercel"),
    "confirm-invalid": ("linear", "vercel"),
    "account-confirm": ("vercel", "linear"),
    "account-building": ("basecamp", "resend"),
    "account-failed": ("vercel", "basecamp"),
    "account-ready": ("vercel", "basecamp"),
    "account-404": ("vercel", "linear"),
    "signin-empty": ("vercel", "linear"),
    "signin-wrong": ("vercel", "linear"),
    "forgot-form": ("fastmail", "resend"),
    "forgot-done": ("linear", "vercel"),
    "first-visit-signin": ("vercel", "linear"),
    "first-visit-wrong": ("vercel", "linear"),
    "first-visit-recovery": ("resend", "vercel"),
    "verify-pass": ("vercel", "basecamp"),
    "verify-fail": ("vercel", "basecamp"),
    "email-invite": ("vercel", "linear"),
    "email-confirm": ("vercel", "linear"),
    "email-ready": ("vercel", "linear"),
}

META_ANCHOR = '<meta name="color-scheme" content="light">'


def named(html: str, name: str) -> str:
    """Write the state's two references into its own bytes; refuse a bare one."""
    pair = PAIRS.get(name)
    if not pair or len(pair) != 2 or any(k not in REFERENCES for k in pair):
        raise SystemExit(f"{name}: no named reference pair — the surface is not ready "
                         "(ODL-1022; docs/design/FIRST-HOUR-SPEC.md §2)")
    if META_ANCHOR not in html:
        raise SystemExit(f"{name}: the shell lost its color-scheme meta")
    tags = "".join(f'\n<meta name="reference" content="{REFERENCES[k]}">' for k in pair)
    return html.replace(META_ANCHOR, META_ANCHOR + tags, 1)


# Direction A: the named alternative — the letter, no record panel.
def alt_account_ready() -> str:
    body = f"""<div class="stack">
<h1>Your machine is ready.</h1>
<p class="lede">Your machine is <span class="machine-inline">{MACHINE}</span>. Check the report
before you sign in; it says PASS or FAIL.</p>
<div class="actions"><a class="button" href="/machine">Open your machine</a>
<form method="post" action="/account/resend">
<button class="secondary" type="submit">Send the email again</button></form></div>
<p class="trial">Your trial ends on {TRIAL}. Your Odile password opens your machine too.</p>
<section class="settings">
<section aria-labelledby="account-password">
<h2 id="account-password">Change your password</h2>
<p class="note">This changes your account password. Your machine's sign-in is unchanged; change
it on the machine.</p>
<form method="post" action="/account/password" novalidate>
<label for="current">Current password</label>
<input id="current" name="current" type="password" minlength="16" maxlength="1024"
 autocomplete="current-password">
<label for="new">New password (at least 16 characters)</label>
<input id="new" name="password" type="password" minlength="16" maxlength="1024"
 autocomplete="new-password">
<label for="new2">Repeat the new password</label>
<input id="new2" name="password2" type="password" minlength="16" maxlength="1024"
 autocomplete="new-password">
<button class="secondary" type="submit">Change the password</button>
</form>
</section>
</section>
</div>
{foot(("/", "odile.fyi"), ("/faq", "Questions"), ("/privacy", "Privacy"), ("/terms", "Terms"))}"""
    return shell("Account — Odile", body, account=True)


def alt_register_empty() -> str:
    return register("empty")


def main() -> None:
    (HERE / "states").mkdir(exist_ok=True)
    pages = {name: named(build(), name) for name, build in STATES.items()}
    for name, html in pages.items():
        (HERE / "states" / f"{name}.html").write_text(html)
    (HERE / "directions").mkdir(exist_ok=True)
    (HERE / "directions" / "a-register-empty.html").write_text(
        named(alt_register_empty(), "register-empty"))
    (HERE / "directions" / "a-account-ready.html").write_text(
        named(alt_account_ready(), "account-ready"))
    (HERE / "directions" / "b-register-empty.html").write_text(
        named(register("empty"), "register-empty"))
    (HERE / "directions" / "b-account-ready.html").write_text(
        named(account("ready"), "account-ready"))
    print(f"wrote {len(STATES)} states and 4 direction pages, each with its reference pair")


if __name__ == "__main__":
    main()
