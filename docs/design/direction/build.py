#!/usr/bin/env python3
"""Build the two directions for the language call (ODL-1052).

    /usr/bin/python3 docs/design/direction/build.py

Writes `states/a/<state>.html`, `states/b/<state>.html` and `before/<state>.html`.

- **A — paper, corrected.** The shipped language, unchanged: `--paper`,
  Cormorant Garamond, the Ruysch, the one-frame landing. What changes is the
  component and the twelve convention rows (`BRAND.md` §Brand review): the
  field gets a boundary on all four sides, the error keeps its slot under its
  own field, the action keeps one fill, and every target is 44 px.
- **B — the same quiet, re-cut.** The palette, the type pair and the art
  treatment are proposed and measured: a cool bone paper, graphite ink and a
  slate second ink; the display face is the platform serif at 600 and the
  interface face is the platform sans; the painting is one engraved band, not
  a framed object. B inherits every convention A fixes.

`before/` is today's shipped surface — `web/register.html`, `web/first-visit.html`
and `web/index.html` — with the slots filled and the section markers resolved,
so the before/after pair compares the shipped bytes with each direction, not a
re-drawing of them.

Nothing here is a production page: this directory is a comp. The two directions
are not built until ODL-1053 answers.
"""
import base64
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
OUT = HERE / "states"

# The one embedded face the shipped pages carry, read out of `web/register.html`
# rather than copied, so the comp renders the bytes the product renders.
_SHIPPED_REGISTER = (REPO / "web" / "register.html").read_text()
FONTS = "\n".join(m.group(0) for m in re.finditer(r"@font-face\{[^}]+\}", _SHIPPED_REGISTER))
PLATE = "data:image/webp;base64," + base64.b64encode(
    (REPO / "web" / "bg-ruysch.webp").read_bytes()).decode()

# --------------------------------------------------------------------------
# Direction A — the shipped tokens, one component changed.
# --------------------------------------------------------------------------
CSS_A = """
%(fonts)s
*{box-sizing:border-box}
:root{--display:"Cormorant Garamond","Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif;
  --text:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,"DejaVu Serif",serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;
  --paper:#eadfc4;--ink:#1c1813;--soft:#4a4136;--card:#f2e9d4;--panel:#ddd0ae;
  --line:rgba(28,24,19,.18);--edge:rgba(28,24,19,.55);--error:#6e2a2a;
  --ink-hover:#2a241c;--placeholder:#5d5244;--backdrop-base:#0b0806}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);
  font:400 18px/1.6 var(--text);-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
::selection{background:#1c1813;color:#eadfc4}
button::selection,.button::selection,a.download::selection{background:var(--paper);color:var(--ink)}
main{max-width:720px;margin:0 auto;padding:32px 24px 64px}
.skip{position:absolute;left:-9999px;top:0}
.skip:focus-visible{left:24px;top:12px;z-index:10;display:inline-block;min-height:44px;padding:12px 16px;
  background:var(--ink);color:var(--paper);text-decoration:none;font:600 10px/1.2 var(--text);
  letter-spacing:.20em;text-transform:uppercase;outline:2px solid var(--ink);outline-offset:3px}
.top{margin:0 0 32px}
.brand{display:inline-block;padding:12px 0;margin:-12px 0;color:var(--ink);text-decoration:none;
  font-family:var(--display);font-size:1.5rem;font-weight:500;letter-spacing:-.03em;line-height:.88}
.brand:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
h1{margin:0 0 16px;font:500 clamp(2.5rem,5vw,4.1rem)/1.02 var(--display);letter-spacing:-.025em;
  max-width:18ch;overflow-wrap:anywhere;text-wrap:balance}
h2{margin:0 0 12px;font:600 1.34rem/1.2 var(--display)}
p{margin:0 0 16px;max-width:66ch;overflow-wrap:anywhere}
a{color:inherit;text-decoration:underline;text-decoration-color:var(--soft);
  text-decoration-thickness:1px;text-underline-offset:2px}
a:hover{text-decoration-thickness:2px}
a:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
.lede{color:var(--soft);max-width:60ch}
.note a{display:inline-flex;align-items:center;min-height:44px}
.hint{margin:0 0 8px;font-size:16px;line-height:1.5;color:var(--soft);max-width:60ch}
.stack{max-width:560px}
form{margin:24px 0 0}
.field{margin:0 0 16px}
label{display:block;margin:0 0 8px;font-weight:600;line-height:1.3}
/* Convention row 1: the boundary is drawn on all four sides, --edge on --paper. */
input[type=email],input[type=password],input[type=text]{display:block;width:100%;min-width:0;
  min-height:44px;padding:11px 12px 12px;border:1px solid var(--edge);border-radius:0;
  background:var(--paper);color:var(--ink);font:400 16.8px/1.4 var(--text)}
input::placeholder{color:var(--placeholder);font-style:italic;opacity:1}
input:focus{outline:2px solid var(--ink);outline-offset:3px;border-color:var(--ink)}
input[aria-invalid=true],input[data-invalid]{border-color:var(--error)}
input:user-invalid{border-color:var(--error)}
input:user-valid,input[data-valid]{border-color:var(--ink)}
/* Convention row 3: the message is the field's own, 8 px under it. */
.err{margin:8px 0 0;font:italic 400 .94rem/1.5 var(--text);color:var(--error);max-width:56ch}
.form-err{margin:0 0 16px}
.check{display:flex;align-items:flex-start;gap:12px;min-height:44px;padding:8px 0;margin:0 0 8px;
  font-size:16px;line-height:1.5;color:var(--soft);max-width:54ch;position:relative}
.check input{position:absolute;opacity:0;width:18px;height:18px;margin:0;cursor:pointer}
.check .box{flex:0 0 18px;width:18px;height:18px;margin-top:3px;border:1px solid var(--edge);
  background:var(--paper)}
.check input:checked + .box{border-color:var(--ink)}
.check input:checked + .box::after{content:"";display:block;width:10px;height:10px;margin:3px;
  background:var(--ink)}
.check:has(input:focus-visible){outline:2px solid var(--ink);outline-offset:3px}
.check-text{min-width:0}
.check-text label{margin:0;font-weight:400;line-height:1.5}
.notice{margin:0 0 16px;padding-left:14px;border-left:2px solid var(--error);font-size:16px;
  line-height:1.6;color:var(--soft);max-width:60ch}
/* Convention row 4: one fill per screen. Row 8: the busy rule travels once. */
button{position:relative;display:inline-flex;align-items:center;justify-content:center;overflow:hidden;
  min-height:44px;padding:15px 24px 14px 26px;background:var(--ink);color:var(--paper);
  border:1px solid var(--ink);border-radius:0;font:600 10px/1 var(--text);text-transform:uppercase;
  letter-spacing:.28em;text-decoration:none;cursor:pointer;width:340px}
button:hover{background:var(--ink-hover);border-color:var(--ink-hover)}
button:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
button[aria-busy=true]{cursor:progress}
button[aria-busy=true]::after{content:"";position:absolute;left:0;right:0;bottom:0;height:2px;
  background:var(--paper);animation:travel 1.2s linear infinite}
button[disabled]{opacity:.38;cursor:not-allowed}
@keyframes travel{from{transform:translateX(-100%)}to{transform:translateX(100%)}}
.act{margin:24px 0 0}
/* The recovery download is the filled control on that state (BRAND.md
   §Account and machine pages); the exit is drawn and disabled until the tick. */
a.download{display:inline-flex;align-items:center;justify-content:center;min-height:44px;
  padding:15px 24px 14px 26px;background:var(--ink);border:1px solid var(--ink);color:var(--paper);
  text-decoration:none;font:600 10px/1 var(--text);text-transform:uppercase;letter-spacing:.28em}
a.download:hover{background:var(--ink-hover);border-color:var(--ink-hover)}
a.download:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
.gate-go{display:none}
body:has(#saved:checked) .gate-wait{display:none}
body:has(#saved:checked) .gate-go{display:inline-flex}
.pair{display:flex;flex-wrap:wrap;align-items:center;gap:16px 24px;margin:24px 0 0}
.quiet{display:inline-flex;align-items:center;min-height:44px;font:600 10px/1 var(--text);
  text-transform:uppercase;letter-spacing:.20em;text-decoration-thickness:1px;
  text-decoration-color:var(--edge);text-underline-offset:.22em}
.foot{display:flex;flex-wrap:wrap;align-items:center;gap:0 24px;margin:48px 0 0;padding-top:16px;
  border-top:1px solid var(--line);font-size:16px;color:var(--soft)}
.foot{max-width:none}
.foot a{display:inline-flex;align-items:center;justify-content:center;min-width:44px;
  min-height:44px;color:var(--soft);text-decoration-color:var(--edge)}
.label{display:block;margin:0 0 8px;font:600 10px/1 var(--text);text-transform:uppercase;
  letter-spacing:.24em;color:var(--error)}
.code{margin:0 0 12px;padding:16px;background:var(--panel);border:1px solid var(--line);
  font:400 clamp(1.05rem,4.2vw,1.35rem)/1.5 var(--mono);letter-spacing:.06em;
  overflow-wrap:anywhere;-webkit-user-select:all;user-select:all}
.consent{display:flex;align-items:flex-start;gap:12px;min-height:44px;padding:8px 0;margin:16px 0 0;
  font-size:16px;line-height:1.5;color:var(--soft);max-width:54ch;position:relative;cursor:pointer}
.consent input{position:absolute;opacity:0;width:18px;height:18px;margin:0}
.consent .box{flex:0 0 18px;width:18px;height:18px;margin-top:3px;border:1px solid var(--edge);
  background:var(--paper)}
.consent input:checked + .box{border-color:var(--ink)}
.consent input:checked + .box::after{content:"";display:block;width:10px;height:10px;margin:3px;
  background:var(--ink)}
.consent:has(input:focus-visible){outline:2px solid var(--ink);outline-offset:3px}
.section{margin:32px 0 0}
.gate{margin:8px 0 0}
@media (max-width:560px){
  main{padding:24px 18px 48px}
  .skip:focus-visible{left:18px}
  h1{font-size:2.5rem}
  button{width:100%}
}
@media (prefers-reduced-motion:reduce){
  *{transition:none!important;animation:none!important;scroll-behavior:auto!important}
  button[aria-busy=true]::after{animation:none;opacity:.5}
}
"""

# --------------------------------------------------------------------------
# Direction B — the language re-cut: cool bone, graphite, slate; serif display
# at 600 and the platform sans for the interface; the plate as one band.
# --------------------------------------------------------------------------
CSS_B = """
*{box-sizing:border-box}
:root{--display:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,"DejaVu Serif",serif;
  --ui:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,"DejaVu Sans",system-ui,sans-serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;
  --paper:#eceee9;--ink:#171a19;--soft:#4a4f4b;--card:#f7f6f1;--panel:#dcdad0;
  --line:rgba(23,26,25,.16);--edge:rgba(23,26,25,.60);--rule:#2c3a3e;--error:#7a2e2e;
  --ink-hover:#242a28;--placeholder:#5f6560}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);
  font:400 17px/1.55 var(--ui);-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
::selection{background:#171a19;color:#eceee9}
button::selection,a.download::selection{background:#eceee9;color:#171a19}
main{max-width:760px;margin:0 auto;padding:28px 28px 64px}
.skip{position:absolute;left:-9999px;top:0}
.skip:focus-visible{left:28px;top:12px;z-index:10;display:inline-block;min-height:44px;padding:12px 16px;
  background:var(--ink);color:var(--paper);text-decoration:none;font:600 11px/1.2 var(--ui);
  letter-spacing:.14em;text-transform:uppercase;outline:2px solid var(--ink);outline-offset:3px}
.top{margin:0 0 24px;padding-bottom:16px;border-bottom:1px solid var(--rule)}
.brand{display:inline-block;padding:12px 0;margin:-12px 0;color:var(--ink);text-decoration:none;
  font-family:var(--display);font-size:1.5rem;font-weight:600;letter-spacing:-.02em;line-height:1}
.brand:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
h1{margin:0 0 12px;font:600 clamp(2.05rem,3.4vw,2.9rem)/1.06 var(--display);letter-spacing:-.015em;
  max-width:20ch;overflow-wrap:anywhere;text-wrap:balance}
h2{margin:0 0 12px;font:600 1.25rem/1.2 var(--display);letter-spacing:-.01em}
p{margin:0 0 14px;max-width:62ch;overflow-wrap:anywhere}
a{color:inherit;text-decoration:underline;text-decoration-color:var(--soft);
  text-decoration-thickness:1px;text-underline-offset:3px}
a:hover{text-decoration-color:var(--ink)}
a:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
.lede{color:var(--soft);max-width:58ch}
.note a{display:inline-flex;align-items:center;min-height:44px}
.hint{margin:0 0 8px;font-size:14.5px;line-height:1.5;color:var(--soft);max-width:58ch}
.stack{max-width:560px}
form{margin:22px 0 0}
.field{margin:0 0 14px}
label{display:block;margin:0 0 6px;font:600 14.5px/1.3 var(--ui)}
/* Convention row 1: the boundary is drawn on all four sides, --edge on the
   field's own --card fill; the fill is one step lighter than the paper. */
input[type=email],input[type=password],input[type=text]{display:block;width:100%;min-width:0;
  min-height:46px;padding:12px 13px;border:1px solid var(--edge);border-radius:2px;
  background:var(--card);color:var(--ink);font:400 16.5px/1.4 var(--ui)}
input::placeholder{color:var(--placeholder);opacity:1}
input:focus{outline:2px solid var(--ink);outline-offset:3px;border-color:var(--ink)}
input[aria-invalid=true],input[data-invalid]{border-color:var(--error)}
input:user-invalid{border-color:var(--error)}
input:user-valid,input[data-valid]{border-color:var(--ink)}
/* Convention row 3: the message is the field's own, 8 px under it. */
.err{margin:8px 0 0;font:400 14px/1.45 var(--ui);color:var(--error);max-width:54ch}
.form-err{margin:0 0 14px}
.check{display:flex;align-items:flex-start;gap:12px;min-height:44px;padding:8px 0;margin:0 0 8px;
  font-size:15px;line-height:1.5;color:var(--soft);max-width:54ch;position:relative}
.check input{position:absolute;opacity:0;width:18px;height:18px;margin:0;cursor:pointer}
.check .box{flex:0 0 18px;width:18px;height:18px;margin-top:2px;border:1px solid var(--edge);
  border-radius:2px;background:var(--card)}
.check input:checked + .box{border-color:var(--ink);background:var(--ink)}
.check input:checked + .box::after{content:"";display:block;width:8px;height:8px;margin:4px;
  background:var(--card)}
.check:has(input:focus-visible){outline:2px solid var(--ink);outline-offset:3px}
.check-text{min-width:0}
.check-text label{margin:0;font-weight:400;line-height:1.5}
.notice{margin:0 0 14px;padding:10px 14px;border-left:2px solid var(--error);background:var(--card);
  font-size:15px;line-height:1.5;color:var(--soft);max-width:60ch}
/* Convention row 4: one fill per screen. Row 8: the busy rule travels once. */
button,a.download{position:relative;display:inline-flex;align-items:center;justify-content:center;
  overflow:hidden;min-height:46px;padding:14px 22px;background:var(--ink);color:var(--card);
  border:1px solid var(--ink);border-radius:2px;font:600 11px/1 var(--ui);text-transform:uppercase;
  letter-spacing:.14em;text-decoration:none;cursor:pointer;width:320px}
button:hover,a.download:hover{background:var(--ink-hover);border-color:var(--ink-hover)}
button:focus-visible,a.download:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
button[aria-busy=true]{cursor:progress}
button[aria-busy=true]::after{content:"";position:absolute;left:0;right:0;bottom:0;height:2px;
  background:var(--card);animation:travel 1.2s linear infinite}
button[disabled]{opacity:.38;cursor:not-allowed}
@keyframes travel{from{transform:translateX(-100%)}to{transform:translateX(100%)}}
.act{margin:22px 0 0}
.gate-go{display:none}
body:has(#saved:checked) .gate-wait{display:none}
body:has(#saved:checked) .gate-go{display:inline-flex}
.pair{display:flex;flex-wrap:wrap;align-items:center;gap:14px 20px;margin:22px 0 0}
.quiet{display:inline-flex;align-items:center;min-height:44px;font:600 11px/1 var(--ui);
  text-transform:uppercase;letter-spacing:.14em;text-decoration-thickness:1px;
  text-decoration-color:var(--edge);text-underline-offset:.22em}
.foot{display:flex;flex-wrap:wrap;align-items:center;gap:0 20px;margin:44px 0 0;padding-top:16px;
  border-top:1px solid var(--rule);font-size:14.5px;color:var(--soft)}
.foot{max-width:none}
.foot a{display:inline-flex;align-items:center;justify-content:center;min-width:44px;
  min-height:44px;color:var(--soft)}
.label{display:block;margin:0 0 6px;font:600 11px/1 var(--ui);text-transform:uppercase;
  letter-spacing:.16em;color:var(--rule)}
.code{margin:0 0 12px;padding:16px 18px;background:var(--card);border:1px solid var(--edge);
  border-radius:2px;font:400 clamp(1.05rem,4.2vw,1.3rem)/1.5 var(--mono);letter-spacing:.05em;
  overflow-wrap:anywhere;-webkit-user-select:all;user-select:all}
.consent{display:flex;align-items:flex-start;gap:12px;min-height:44px;padding:8px 0;margin:14px 0 0;
  font-size:15px;line-height:1.5;color:var(--soft);max-width:54ch;position:relative;cursor:pointer}
.consent input{position:absolute;opacity:0;width:18px;height:18px;margin:0}
.consent .box{flex:0 0 18px;width:18px;height:18px;margin-top:2px;border:1px solid var(--edge);
  border-radius:2px;background:var(--card)}
.consent input:checked + .box{border-color:var(--ink);background:var(--ink)}
.consent input:checked + .box::after{content:"";display:block;width:8px;height:8px;margin:4px;
  background:var(--card)}
.consent:has(input:focus-visible){outline:2px solid var(--ink);outline-offset:3px}
.section{margin:28px 0 0}
.gate{margin:8px 0 0}
@media (max-width:560px){
  main{padding:22px 18px 48px}
  .skip:focus-visible{left:18px}
  button,a.download{width:100%}
}
@media (prefers-reduced-motion:reduce){
  *{transition:none!important;animation:none!important;scroll-behavior:auto!important}
  button[aria-busy=true]::after{animation:none;opacity:.5}
}
"""

CSS = {
    "a": CSS_A.replace("%(fonts)s", FONTS),
    "b": CSS_B,
}

# The pair each state was checked against (`docs/brand/REVIEW.md` §A pass names
# the pair; `docs/design/FIRST-HOUR-SPEC.md` §2 is the measurement).
PAIRS = {
    "register-empty": "Vercel · Resend",
    "register-focus": "Vercel · Resend",
    "register-typed": "Vercel · Resend",
    "register-invalid": "Vercel · Resend",
    "register-error-code": "Vercel · Resend",
    "register-error-email": "Vercel · Resend",
    "register-error-password": "Vercel · Resend",
    "register-error-password2": "Vercel · Resend",
    "register-error-consent": "Vercel · Resend",
    "register-refused-rate": "Vercel · Resend",
    "register-done": "Vercel · Linear",
    "first-visit-signin": "Vercel · Linear",
    "first-visit-wrong": "Vercel · Linear",
    "first-visit-recovery": "Resend · Vercel",
    "landing-open": "Fastmail · Linear",
}

# app.py's own refusal sentences, quoted so the comp and the server agree.
INVITATION_INVALID = "That invitation code is not valid, or it has been used."
EMAIL_INVALID = "That doesn't look like an email address."
PASSWORD_SHORT = "Use at least 16 characters."
PASSWORD_MISMATCH = "The two passwords do not match."
CONSENT_MISSING = 'Tick "I agree to the terms and the privacy policy." before you create the account.'
RATE_LIMIT = "Too many registrations from here. Try again in ten minutes."
SIGNIN_WRONG = "That password does not match this machine's sign-in."
RECOVERY_CODE = "OSD7-QK4M-2HPX-8RTN"
RECOVERY_FILE = "odile-recovery-odl-69f886.txt"


def field(name, label, *, kind="text", value="", hint=None, err=None, attrs="", cls=""):
    aid = name
    described = []
    if hint:
        described.append(aid + "-help")
    if err:
        described.append(aid + "-err")
    if described:
        joined = " ".join(described)
        attrs += ' aria-describedby="%s"' % joined
    if err:
        attrs += ' aria-invalid="true"'
    bits = ['<div class="field">', '<label for="%s">%s</label>' % (aid, label)]
    if hint:
        bits.append('<p class="hint" id="%s-help">%s</p>' % (aid, hint))
    bits.append('<input id="%s" name="%s" type="%s"%s%s%s%s>'
                % (aid, name, kind, ' value="%s"' % value if value else "",
                   ' aria-invalid="true"' if err else "", attrs,
                   ' class="%s"' % cls if cls else ""))
    if err:
        bits.append('<p class="err" id="%s-err" role="alert">%s</p>' % (aid, err))
    bits.append("</div>")
    return "\n".join(bits)


def register_form(state):
    err = {
        "register-error-code": ("code", INVITATION_INVALID),
        "register-error-email": ("email", EMAIL_INVALID),
        "register-error-password": ("password", PASSWORD_SHORT),
        "register-error-password2": ("password2", PASSWORD_MISMATCH),
        "register-error-consent": ("consent", CONSENT_MISSING),
    }.get(state)
    typed = state in ("register-typed", "register-invalid", "register-error-email",
                      "register-error-password", "register-error-password2",
                      "register-error-consent", "register-refused-rate")
    code = "ABCDEF" if typed else ""
    email = "ada@odile" if state == "register-invalid" else (
        "ada@example.com" if typed else "")
    password_text = "correct horse battery staple" if typed else ""
    consent = state in ("register-typed", "register-refused-rate")
    notice = ""
    if state == "register-refused-rate":
        notice = '<p class="notice" id="notice" role="alert">%s</p>' % RATE_LIMIT

    def attrs(name):
        if state == "register-invalid" and name == "email":
            return ' data-invalid="true"'
        if state == "register-typed":
            return ' data-valid="true"'
        return ""

    focus = ' autofocus' if state == "register-focus" else ""
    consent_checked = " checked" if consent else ""
    consent_err = ('<p class="err" id="consent-err" role="alert">%s</p>' % CONSENT_MISSING) if err and err[0] == "consent" else ""
    return """<div class="stack">
<h1>Register an account</h1>
<form id="register" method="post" action="/register" novalidate>
%s
%s
%s
%s
%s
<div class="check">
<input type="checkbox" name="consent" id="consent" value="yes" required%s%s>
<span class="box" aria-hidden="true"></span>
<span class="check-text">
<label for="consent">I agree to the <a href="/terms">terms</a> and the <a href="/privacy">privacy policy</a>.</label>
%s
</span>
</div>
<input type="hidden" name="hp" value="">
<div class="act"><button type="submit">Create account</button></div>
</form>
</div>""" % (
        notice,
        field("code", "Invitation code", value=code,
              hint="The code from your invitation.",
              err=err[1] if err and err[0] == "code" else None,
              attrs=' maxlength="64" autocomplete="off" spellcheck="false" required' + attrs("code") + focus),
        field("email", "Email", kind="email", value=email,
              err=err[1] if err and err[0] == "email" else None,
              attrs=' maxlength="254" autocomplete="email" spellcheck="false" required' + attrs("email")),
        field("password", "Password", kind="password", value=password_text,
              hint="At least 16 characters.",
              err=err[1] if err and err[0] == "password" else None,
              attrs=' minlength="16" autocomplete="new-password" required' + attrs("password")),
        field("password2", "Confirm password", kind="password", value=password_text,
              err=err[1] if err and err[0] == "password2" else None,
              attrs=' minlength="16" autocomplete="new-password" required' + attrs("password2")),
        ' aria-invalid="true"' if err and err[0] == "consent" else "",
        consent_checked,
        consent_err,
    )


REGISTER_FOOT = ('<p class="foot"><a href="/">odile.fyi</a><a href="/faq">Questions</a>'
                 '<a href="/privacy">Privacy</a><a href="/terms">Terms</a></p>')
PLAIN_FOOT = ('<p class="foot"><a href="/">odile.fyi</a><a href="/faq">Questions</a>'
              '<a href="/privacy">Privacy</a></p>')


def body_for(state):
    """Return (document title, main body, footer)."""
    if state.startswith("register-") and state != "register-done":
        return ("Register an account", register_form(state), REGISTER_FOOT)
    if state == "register-done":
        return ("Check your email.",
                """<div class="stack">
<h1>Check your email.</h1>
<p class="lede">Confirmation email sent to <strong>ada@example.com</strong>.</p>
<p>Follow the link within 24 hours to confirm your email address.</p>
<p>After confirming, <a href="/signin">sign in here</a>.</p>
</div>""", PLAIN_FOOT)
    if state == "first-visit-signin":
        return ("Sign in", """<div class="stack">
<h1>Sign in</h1>
<form method="post" action="/first-visit">
%s
<div class="act"><button type="submit">Sign in</button></div>
</form>
<p class="note"><a href="/first-visit/reset">Forgot it? Use your recovery code.</a></p>
</div>""" % field("password", "Password", kind="password",
                 hint="The password you chose when you registered.",
                 attrs=' autocomplete="current-password" required'),
                "")
    if state == "first-visit-wrong":
        return ("Sign in", """<div class="stack">
<h1>Sign in</h1>
<form method="post" action="/first-visit">
%s
<p class="notice" id="notice" role="alert">%s</p>
<div class="act"><button type="submit">Sign in</button></div>
</form>
<p class="note"><a href="/first-visit/reset">Forgot it? Use your recovery code.</a></p>
</div>""" % (field("password", "Password", kind="password",
                  hint="The password you chose when you registered.",
                  attrs=' autocomplete="current-password" required'), SIGNIN_WRONG),
                "")
    if state == "first-visit-recovery":
        return ("Save these two things", """<div class="stack">
<h1>Save these two things</h1>
<section class="section" aria-labelledby="recovery recovery-file">
<p class="label" id="recovery">Your recovery code</p>
<p class="code" id="code">%s</p>
<p class="label" id="recovery-file">Your recovery file</p>
<a class="download" href="#recovery-file" download="%s">Download your recovery file</a>
<p class="note">A recovery code and a recovery file are the way back: the code resets your
sign-in, the file opens your backup. Your first visit gives you both; keep them off the
machine. While the machine is still running, the agent can replace the code and show you
the new one.</p>
</section>
<label class="consent"><input type="checkbox" id="saved"><span class="box" aria-hidden="true"></span>
<span class="check-text" id="saved-label">I have saved the code and the file</span></label>
<div class="act gate">
<button class="gate-wait" type="submit" disabled aria-disabled="true" aria-describedby="saved-label">Open your workspace</button>
<button class="gate-go" type="submit">Open your workspace</button>
</div>
</div>""" % (RECOVERY_CODE, RECOVERY_FILE), "")
    raise SystemExit("no body for %r" % state)


def landing_body():
    return """<main class="landing">
<div class="plate" role="img" aria-label="Rachel Ruysch, Still-Life with Flowers, c. 1717."></div>
<h1>Your own computer, with an agent inside it.</h1>
<p class="lede">Your own machine, sealed; an agent that works while you are away. No one at
Odile holds the disk key.</p>
<form id="join" method="post" action="/waitlist">
<label class="vh" for="email">Email address</label>
<input id="email" name="email" type="email" required maxlength="254" autocomplete="email"
       inputmode="email" spellcheck="false" placeholder="you@example.com">
<div class="pair"><button type="submit">Join waitlist</button>
<a class="quiet" href="https://demo.odile.fyi/login">Live demo</a>
<a class="quiet" href="/verify">Check the machine</a></div>
</form>
<p class="foot">The waitlist hears first. <a href="/faq">Questions</a> &middot;
<a href="/privacy">Privacy</a> &middot; <a href="/terms">Terms</a></p>
</main>"""


LANDING_CSS = {
    "a": """
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
""",
    "b": """
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
main.landing{max-width:760px;padding-top:34px}
main.landing form{display:flex;flex-wrap:wrap;align-items:center;gap:14px 16px}
main.landing input{flex:1 1 300px}
main.landing button{width:auto;min-width:200px}
@media (max-width:820px){
  main.landing form{display:block}
  main.landing input{width:100%;margin:0 0 14px}
  main.landing .pair{display:block;margin-top:14px}
  main.landing button{width:100%}
  main.landing .pair .quiet{margin-right:20px}
}
/* The art: one engraved band, hairline above and below, no mat, no frame. */
.plate{margin:24px 0 30px;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule);
  background:url(PLATE) center 58%/cover no-repeat;height:220px}
@media (max-width:820px){.plate{height:150px;background-position:center 62%}}
""".replace("PLATE", PLATE),
}


def landing_a():
    """A keeps the shipped landing and changes one component: the field.

    The language is the argument of direction A, so its landing is the shipped
    bytes — painting, veil, 80 px mark, lede, judge links — with the field's
    boundary closed on all four sides (convention row 1). Nothing else moves;
    the diff against `before/landing-open.html` is four declarations.
    """
    text = fill(keep_section((REPO / "web" / "index.html").read_text(), "form"),
                {"EMAIL": "", "INVALID": "", "AUTOFOCUS": ""})
    swaps = [
        ('url("/bg-ruysch.webp")', 'url("%s")' % PLATE),
        ("border:0;border-bottom:1px solid var(--edge);", "border:1px solid var(--edge);"),
        ("padding:8px 2px 11px", "padding:11px 12px 12px"),
        ("input[type=email]:focus{outline:0;border-bottom-color:var(--ink)}",
         "input[type=email]:focus{border-color:var(--ink)}"),
        ("input[type=email][aria-invalid=true]{border-bottom-color:#6e2a2a}",
         "input[type=email][aria-invalid=true]{border-color:#6e2a2a}"),
    ]
    for old, new in swaps:
        assert old in text, old
        text = text.replace(old, new)
    text = text.replace('<meta name="viewport"',
                        '<meta name="reference" content="Fastmail · Linear">\n<meta name="viewport"', 1)
    text = text.replace('<style>', '<!-- Direction A: the shipped landing, convention row 1 applied to the field. -->\n<style>', 1)
    return text


def page(direction, state, title, body, foot):
    css = CSS[direction] + (LANDING_CSS[direction] if state == "landing-open" else "")
    refs = PAIRS[state]
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="robots" content="noindex">
<meta name="reference" content="%s">
<title>%s</title>
<style>%s</style>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<main id="main">
<header class="top"><a class="brand" href="/">Odile</a></header>
%s
%s
</main>
</body>
</html>
""" % (refs, title, css, body, foot)


# --------------------------------------------------------------------------
# before/ — today's shipped surfaces, slots filled, sections resolved.
# --------------------------------------------------------------------------
def keep_section(text, wanted):
    """Resolve the shipped template's `<!--name-->…<!--/name-->` section markers.

    `web/index.html` carries both its done state and its form; a comp renders
    one. A raw copy renders both, which is what the Opus defect pass caught in
    the first cut of this pack: the landing frame showed "You're on the list"
    above an empty signup form.
    """
    def keep(match):
        return match.group(2) if match.group(1) == wanted else ""
    text = re.sub(r"<!--([a-z-]+)-->\n(.*?)<!--/\1-->\n", keep, text, flags=re.S)
    return re.sub(r"<!--/?[a-z-]+-->\n?", "", text)


def fill(text, values):
    for key, value in values.items():
        text = text.replace("{{%s}}" % key, value)
    text = re.sub(r"\{\{[A-Z_]+\}\}", "", text)
    return text


def before_pages():
    out = HERE / "before"
    out.mkdir(parents=True, exist_ok=True)
    register = (REPO / "web" / "register.html").read_text()
    fv = (REPO / "web" / "first-visit.html").read_text()
    index = (REPO / "web" / "index.html").read_text()

    def register_html(section, slots):
        text = register
        # keep the wanted block only, then drop every marker comment
        def keep(match):
            return match.group(2) if match.group(1) == section else ""
        text = re.sub(r"<!--([a-z-]+)-->\n(.*?)<!--/\1-->\n", keep, text, flags=re.S)
        return fill(text, slots)

    def fv_html(section, slots):
        def keep(match):
            return match.group(2) if match.group(1) == section else ""
        text = re.sub(r"<!--([a-z-]+)-->\n(.*?)<!--/\1-->\n", keep, fv, flags=re.S)
        text = text.replace("<!--signin-error-->", slots.pop("SIGNIN_ERROR", ""))
        text = text.replace("<!--notice-->", slots.pop("NOTICE", ""))
        text = text.replace("<!--password-error-->", "")
        text = re.sub(r"<!--/[a-z-]+-->", "", text)
        return fill(text, slots)

    pages = {
        "register-empty": register_html("form", {
            "TITLE": "Register an account", "ROBOTS": "noindex", "FORM_ERROR": "",
            "CODE": "", "CODE_INVALID": "", "CODE_ERROR": "", "EMAIL": "",
            "EMAIL_INVALID": "", "EMAIL_ERROR": "", "PASSWORD_INVALID": "",
            "PASSWORD_ERROR": "", "PASSWORD2_INVALID": "", "PASSWORD2_ERROR": "",
            "CONSENT_INVALID": "", "CONSENT_CHECKED": "", "CONSENT_ERROR": "",
        }),
        "register-error-email": register_html("form", {
            "TITLE": "Register an account", "ROBOTS": "noindex", "FORM_ERROR": "",
            "CODE": "ABCDEF", "CODE_INVALID": "", "CODE_ERROR": "",
            "EMAIL": "ada@odile", "EMAIL_INVALID": ' aria-invalid="true"',
            "EMAIL_ERROR": '<p class="err" id="email-err" role="alert">%s</p>' % EMAIL_INVALID,
            "PASSWORD_INVALID": "", "PASSWORD_ERROR": "", "PASSWORD2_INVALID": "",
            "PASSWORD2_ERROR": "", "CONSENT_INVALID": "", "CONSENT_CHECKED": "",
            "CONSENT_ERROR": "",
        }),
        "first-visit-signin": fv_html("signin", {"TITLE": "Sign in",
            "BRAND": '<a class="brand" href="/">Odile</a>'}),
        "first-visit-recovery": fv_html("done", {
            "TITLE": "Save these two things", "BRAND": '<a class="brand" href="/">Odile</a>',
            "RECOVERY": RECOVERY_CODE,
            "RECOVERY_FILE": '<a class="download" href="#recovery-file" download="%s">'
                             'Download your recovery file</a>' % RECOVERY_FILE,
        }),
        "landing-open": fill(keep_section(index, "form").replace(
            'url("/bg-ruysch.webp")', 'url("%s")' % PLATE), {
            "EMAIL": "", "INVALID": "", "AUTOFOCUS": ""}),
    }
    for name, text in pages.items():
        (out / (name + ".html")).write_text(text)
    return pages


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for direction in ("a", "b"):
        target = OUT / direction
        target.mkdir(parents=True, exist_ok=True)
        for state in [s for s in PAIRS if s != "landing-open"]:
            title, body, foot = body_for(state)
            text = page(direction, state, title, body, foot)
            (target / (state + ".html")).write_text(text)
            rows.append((direction, state, len(text.encode())))
        if direction == "a":
            landing = landing_a()
        else:
            landing = page(direction, "landing-open",
                           "Odile — your own computer, with an agent inside it.",
                           landing_body(), "")
        (target / "landing-open.html").write_text(landing)
        rows.append((direction, "landing-open", len(landing.encode())))
    before = before_pages()
    for direction, state, size in rows:
        print("%s/%-24s %7d B" % (direction, state, size))
    for name, text in sorted(before.items()):
        print("before/%-21s %7d B" % (name, len(text.encode())))


if __name__ == "__main__":
    main()
