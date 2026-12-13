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
  min-height:44px;padding:9px 2px 11px;border:1px solid var(--edge);border-radius:0;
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
  min-height:44px;padding:0 24px;background:var(--ink);color:var(--paper);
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
  padding:0 24px;background:var(--ink);border:1px solid var(--ink);color:var(--paper);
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
/* The answer and keep states the template serves beside the form: a note at
   the shipped 16 px soft, a textarea with the canonical boundary, the status
   rule (row 8 — static at 50 % under reduced motion), a stamp inside the h1,
   and the filled control as an anchor. */
.note{margin:0 0 12px;font-size:16px;line-height:1.6;color:var(--soft);max-width:60ch}
textarea{display:block;width:100%;min-width:0;min-height:176px;padding:12px 14px;
  background:var(--card);color:var(--ink);border:1px solid var(--edge);border-radius:0;
  resize:vertical;font:400 12.5px/1.55 var(--mono);overflow-wrap:anywhere}
textarea:focus{outline:2px solid var(--ink);outline-offset:3px;border-color:var(--ink)}
textarea[aria-invalid=true]{border-color:var(--error)}
.progress{position:relative;height:2px;margin:0 0 16px;max-width:60ch;background:var(--line);
  overflow:hidden}
.progress span{position:absolute;top:0;bottom:0;left:0;width:100%;background:var(--ink);
  transform-origin:left center;animation:progress 1.2s linear 1 forwards}
@keyframes progress{from{transform:scaleX(0)}to{transform:scaleX(1)}}
.stamp{display:block;margin-top:8px;font:400 .5em/1.35 var(--mono);overflow-wrap:anywhere}
a.primary{display:inline-flex;align-items:center;justify-content:center;min-height:44px;
  padding:0 24px;background:var(--ink);border:1px solid var(--ink);color:var(--paper);
  text-decoration:none;font:600 10px/1 var(--text);text-transform:uppercase;letter-spacing:.28em}
a.primary:hover{background:var(--ink-hover);border-color:var(--ink-hover)}
a.primary:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
@media (max-width:560px){
  main{padding:24px 18px 48px}
  .skip:focus-visible{left:18px}
  h1{font-size:2.5rem}
  button{width:100%}
}
@media (prefers-reduced-motion:reduce){
  *{transition:none!important;animation:none!important;scroll-behavior:auto!important}
  button[aria-busy=true]::after{animation:none;opacity:.5}
  .progress span{animation:none!important;transform:scaleX(.5)}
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
/* B's re-cut of the same five parts: the note at the interface size, the
   textarea on the --card fill, the 2 px status rule (static at 50 % under
   reduced motion), the stamp in the display face's foot, and the filled
   control as an anchor at B's 46 px. */
.note{margin:0 0 12px;font-size:14.5px;line-height:1.55;color:var(--soft);max-width:58ch}
textarea{display:block;width:100%;min-width:0;min-height:176px;padding:12px 13px;
  background:var(--card);color:var(--ink);border:1px solid var(--edge);border-radius:2px;
  resize:vertical;font:400 13px/1.55 var(--mono);overflow-wrap:anywhere}
textarea:focus{outline:2px solid var(--ink);outline-offset:3px;border-color:var(--ink)}
textarea[aria-invalid=true]{border-color:var(--error)}
.progress{position:relative;height:2px;margin:0 0 14px;max-width:58ch;background:var(--line);
  overflow:hidden}
.progress span{position:absolute;top:0;bottom:0;left:0;width:100%;background:var(--ink);
  transform-origin:left center;animation:progress 1.2s linear 1 forwards}
@keyframes progress{from{transform:scaleX(0)}to{transform:scaleX(1)}}
.stamp{display:block;margin-top:6px;font:400 .5em/1.3 var(--mono);overflow-wrap:anywhere}
a.primary{display:inline-flex;align-items:center;justify-content:center;min-height:46px;
  padding:14px 22px;background:var(--ink);border:1px solid var(--ink);border-radius:2px;
  color:var(--card);text-decoration:none;font:600 11px/1 var(--ui);text-transform:uppercase;
  letter-spacing:.14em}
a.primary:hover{background:var(--ink-hover);border-color:var(--ink-hover)}
a.primary:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
@media (max-width:560px){
  main{padding:22px 18px 48px}
  .skip:focus-visible{left:18px}
  button,a.download{width:100%}
}
@media (prefers-reduced-motion:reduce){
  *{transition:none!important;animation:none!important;scroll-behavior:auto!important}
  button[aria-busy=true]::after{animation:none;opacity:.5}
  .progress span{animation:none!important;transform:scaleX(.5)}
}
"""

CSS = {
    "a": CSS_A.replace("%(fonts)s", FONTS),
    "b": CSS_B,
}

# The pair each state was checked against (`docs/brand/REVIEW.md` §A pass names
# the pair; `docs/design/FIRST-HOUR-SPEC.md` §2 is the measurement).
PAIRS = {
    # /register — the form and its refusals (app.py ACCOUNT_TITLES["form"]).
    "register-empty": "Vercel · Resend",
    "register-focus": "Vercel · Resend",
    "register-typed": "Vercel · Resend",
    "register-form-invalid": "Vercel · Resend",
    "register-error-code": "Vercel · Resend",
    "register-error-email": "Vercel · Resend",
    "register-error-password": "Vercel · Resend",
    "register-error-password2": "Vercel · Resend",
    "register-error-consent": "Vercel · Resend",
    "register-refused-rate": "Vercel · Resend",
    # /register — the seven answers a mailed link can give (ACCOUNT_TITLES).
    "register-done": "Vercel · Linear",
    "register-confirm": "Resend · Linear",
    "register-used": "Resend · Linear",
    "register-used-ready": "Resend · Linear",
    "register-expired": "Resend · Linear",
    "register-invalid": "Resend · Linear",
    # /first-visit — every keep the embedded page serves.
    "first-visit-signin": "Vercel · Linear",
    "first-visit-wrong": "Vercel · Linear",
    "first-visit-form": "Vercel · Linear",
    "first-visit-reset": "Vercel · Linear",
    "first-visit-replace": "Vercel · Linear",
    "first-visit-recovery": "Resend · Vercel",
    "first-visit-replaced-done": "Resend · Vercel",
    "first-visit-recovery-done": "Resend · Vercel",
    "first-visit-reset-done": "Resend · Vercel",
    "first-visit-restore": "Fastmail · Resend",
    "first-visit-restoring": "Linear · Resend",
    "first-visit-restored": "Linear · Resend",
    "first-visit-recover": "Fastmail · Resend",
    "first-visit-signed-in": "Linear · Vercel",
    "first-visit-refused": "Linear · Vercel",
    "first-visit-refused-set": "Linear · Vercel",
    "first-visit-refused-unknown": "Linear · Vercel",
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
# The confirm route's burst sentence (`app.CONFIRM_RATE`): the one state in
# which the confirm page is reachable, because a GET spends the token.
CONFIRM_RATE = "Too many confirmations from here. Try again in ten minutes."
RECOVERY_CODE = "OSD7-QK4M-2HPX-8RTN"
RECOVERY_FILE = "odile-recovery-odl-69f886.txt"
OPEN_URL = "https://ada.odile.fyi/"
SNAPSHOT_ID = "8f3c2a91b0d4"
SNAPSHOT_TIME = "2026-12-12 18:40 UTC"
RECOVERY_NOTE = ("A recovery code and a recovery file are the way back: the code resets your\n"
                 "sign-in, the file opens your backup. Your first visit gives you both; keep them off the\n"
                 "machine. While the machine is still running, the agent can replace the code and show you\n"
                 "the new one.")
UNSPENT_NOTE = "Your recovery code is unchanged; using it does not spend it."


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
    typed = state in ("register-typed", "register-form-invalid", "register-error-email",
                      "register-error-password", "register-error-password2",
                      "register-error-consent", "register-refused-rate")
    code = "ABCDEF" if typed else ""
    email = "ada@odile" if state == "register-form-invalid" else (
        "ada@example.com" if typed else "")
    password_text = "correct horse battery staple" if typed else ""
    consent = state in ("register-typed", "register-refused-rate")
    notice = ""
    if state == "register-refused-rate":
        notice = '<p class="notice" id="notice" role="alert">%s</p>' % RATE_LIMIT

    def attrs(name):
        if state == "register-form-invalid" and name == "email":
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


REGISTER_ANSWERS = {
    # ACCOUNT_TITLES' keys -> the shipped answer block (`web/register.html`).
    # `confirm` is the burst state: a GET spends the token, so a live confirm
    # page is never rendered (app.py `_confirm_page`); the 429 is the one state
    # the block answers, with its way back to sign-in.
    "register-confirm": ("Confirm your email — Odile", "Confirm your email.",
                         CONFIRM_RATE,
                         '<p class="note next"><a href="/signin">Sign in to your account</a></p>'),
    "register-used": ("This email is already confirmed — Odile",
                      "This email is already confirmed.", None,
                      '<p class="note next"><a href="/signin">Sign in to your account</a></p>'),
    "register-used-ready": ("This email is already confirmed — Odile",
                            "This email is already confirmed.", None,
                            '<p class="note next"><a href="%s">Open your machine</a></p>' % OPEN_URL),
    "register-expired": ("That confirmation link has expired — Odile",
                         "That confirmation link has expired.", None,
                         '<p class="note next"><a href="/register">Register again</a></p>'),
    "register-invalid": ("That confirmation link is not valid — Odile",
                         "That confirmation link is not valid.", None,
                         '<p class="note next"><a href="/register">Register again</a></p>'),
}


def answer_body(h1, notice, next_html):
    """One confirm answer: the h1 is the state, one alert at most, one way on."""
    bits = ['<div class="stack">', "<h1>%s</h1>" % h1]
    if notice:
        bits.append('<p class="err form-err" id="notice" role="alert">%s</p>' % notice)
    bits.append(next_html)
    bits.append("</div>")
    return "\n".join(bits)


def textarea_field(name, label):
    """The paste field: the shipped textarea, on the canonical boundary."""
    return ('<div class="field"><label for="%s">%s</label>\n'
            '<textarea id="%s" name="%s" rows="8" spellcheck="false" autocomplete="off" '
            'required></textarea></div>' % (name, label, name, name))


def recovery_file_link():
    return ('<a class="download" href="#recovery-file" download="%s">'
            "Download your recovery file</a>" % RECOVERY_FILE)


def save_gate():
    """The saved-code tick and the gated exit (row 8's disabled-with-reason)."""
    return ("""<label class="consent"><input type="checkbox" id="saved"><span class="box" aria-hidden="true"></span>
<span class="check-text" id="saved-label">I have saved the code and the file</span></label>
<div class="act gate">
<button class="gate-wait" type="submit" disabled aria-disabled="true" aria-describedby="saved-label">Open your workspace</button>
<button class="gate-go" type="submit">Open your workspace</button>
</div>""")


def body_for(state):
    """Return (document title, main body, footer)."""
    if state in REGISTER_ANSWERS:
        title, h1, notice, nxt = REGISTER_ANSWERS[state]
        return (title, answer_body(h1, notice, nxt), PLAIN_FOOT)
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
    if state == "first-visit-form":
        return ("Choose your sign-in", """<div class="stack">
<h1>Choose your sign-in</h1>
<p class="lede">This is the first visit. Choose the password that opens your Odile workspace.</p>
<form method="post" action="/first-visit">
%s
%s
<div class="act"><button type="submit">Set it</button></div>
</form>
</div>""" % (field("password", "Password", kind="password",
                  hint="At least 16 characters.",
                  attrs=' autocomplete="new-password" minlength="16" required'),
             field("password2", "Confirm password", kind="password",
                   attrs=' autocomplete="new-password" minlength="16" required')),
                "")
    if state == "first-visit-reset":
        return ("Reset your sign-in", """<div class="stack">
<h1>Reset your machine's sign-in</h1>
<p class="lede">Enter the recovery code you saved at your first visit, then choose a new
sign-in. This changes the sign-in on this machine only. Your account password is reset at
your account site.</p>
<form method="post" action="/first-visit/reset">
%s
%s
%s
<div class="act"><button type="submit">Set the sign-in</button></div>
</form>
<p class="note">Your recovery code works at both places until you replace it; using it does
not spend it.</p>
</div>""" % (field("code", "Recovery code", attrs=' autocomplete="off" spellcheck="false" required'),
             field("password", "New sign-in", kind="password",
                   hint="At least 16 characters.",
                   attrs=' autocomplete="new-password" minlength="16" required'),
             field("password2", "Confirm password", kind="password",
                   attrs=' autocomplete="new-password" minlength="16" required')),
                "")
    if state == "first-visit-replace":
        return ("Replace your recovery code", """<div class="stack">
<h1>Replace your recovery code</h1>
<p class="lede">Enter this machine's password. A new recovery code is shown once and
replaces the one you have.</p>
<form method="post" action="/first-visit/replace">
%s
<div class="act"><button type="submit">Replace it</button></div>
</form>
</div>""" % field("password", "This machine's password", kind="password",
                  attrs=' autocomplete="current-password" required'),
                "")
    if state == "first-visit-recover":
        return ("Your recovery file", """<div class="stack">
<h1>Download your recovery file</h1>
<p class="lede">Enter the recovery code you saved at your first visit. This file holds your
backup password.</p>
<form method="post" action="/first-visit/recovery">
%s
<div class="act"><button type="submit">Show the download</button></div>
</form>
<p class="note">Your sign-in does not change. The code you use still works; using it does
not spend it.</p>
</div>""" % field("code", "Recovery code",
                  attrs=' autocomplete="off" spellcheck="false" required'),
                "")
    if state == "first-visit-restore":
        return ("Your machine is back", """<div class="stack">
<h1>Your machine is back.</h1>
<p class="lede">Paste the recovery file you saved at your first sign-in. It opens your
backup.</p>
<form method="post" action="/first-visit/restore">
%s
<div class="act"><button type="submit">Restore</button></div>
</form>
</div>""" % textarea_field("recovery", "Recovery file"), "")
    if state == "first-visit-restoring":
        return ("Restoring your data", """<div class="stack">
<h1>Restoring your data…</h1>
<p class="lede">The snapshot is coming back over the network. This page refreshes every five
seconds.</p>
<div class="progress" aria-hidden="true"><span></span></div>
</div>""", "")
    if state == "first-visit-restored":
        return ("Your data is back", """<div class="stack">
<h1>Your data is back.<span class="stamp"> Snapshot %s of %s.</span></h1>
<p class="lede">Your files, your agent's memory and its settings come back. The system and
its apps were rebuilt.</p>
<div class="act"><a class="primary" href="/first-visit">Sign in</a></div>
</div>""" % (SNAPSHOT_ID, SNAPSHOT_TIME), "")
    if state == "first-visit-signed-in":
        return ("You are signed in", """<div class="stack">
<h1>You are signed in.</h1>
<p class="lede">Your recovery code is unchanged; using it does not spend it.</p>
<div class="pair"><a class="quiet" href="/">Open your workspace</a><a class="quiet"
href="/first-visit/replace">Replace my recovery code</a></div>
</div>""", "")
    if state == "first-visit-recovery":
        return ("Save these two things", """<div class="stack">
<h1>Save these two things</h1>
<section class="section" aria-labelledby="recovery recovery-file">
<p class="label" id="recovery">Your recovery code</p>
<p class="code" id="code">%s</p>
<p class="label" id="recovery-file">Your recovery file</p>
%s
<p class="note">%s</p>
</section>
%s
</div>""" % (RECOVERY_CODE, recovery_file_link(), RECOVERY_NOTE, save_gate()), "")
    if state == "first-visit-replaced-done":
        return ("Your new recovery code", """<div class="stack">
<h1>Your new recovery code.</h1>
<p class="lede">The workspace is open; save the new code and the file now.</p>
<section class="section" aria-labelledby="recovery recovery-file">
<p class="label" id="recovery">Your recovery code</p>
<p class="code" id="code">%s</p>
<p>This is the only time the new code is shown. The code you had no longer works on this
machine.</p>
<p class="label" id="recovery-file">Your recovery file</p>
%s
<p class="note">%s</p>
<p class="note">Your recovery code works at both places until you replace it; using it does
not spend it.</p>
</section>
%s
</div>""" % (RECOVERY_CODE, recovery_file_link(), RECOVERY_NOTE, save_gate()), "")
    if state == "first-visit-reset-done":
        return ("Your sign-in is changed", """<div class="stack">
<h1>Your sign-in is changed.</h1>
<p class="lede">Every other signed-in browser on this machine has been signed out.</p>
<section class="section" aria-labelledby="recovery">
<p class="label" id="recovery">Your recovery file</p>
%s
<p class="note">%s</p>
</section>
<div class="pair"><a class="quiet" href="/">Open your workspace</a></div>
</div>""" % (recovery_file_link(), UNSPENT_NOTE), "")
    if state == "first-visit-recovery-done":
        return ("Your recovery file is ready", """<div class="stack">
<h1>Your recovery file is ready.</h1>
<p class="lede">Download it now, before you close this page.</p>
<section class="section" aria-labelledby="recovery">
<p class="label" id="recovery">Your recovery file</p>
%s
<p class="note">%s</p>
</section>
<div class="pair"><a class="quiet" href="/">Open your workspace</a></div>
</div>""" % (recovery_file_link(), UNSPENT_NOTE), "")
    if state == "first-visit-refused":
        return ("This link is closed", """<div class="stack">
<h1>This link is closed.</h1>
<p class="lede">The sign-in is already set, or the link is not valid.</p>
<div class="pair"><a class="primary" href="/">Open your workspace</a><a class="quiet"
href="/first-visit/reset">Reset with a recovery code</a></div>
</div>""", "")
    if state == "first-visit-refused-set":
        return ("This link is closed", """<div class="stack">
<h1>This link is closed.</h1>
<p class="lede">The sign-in is already set, or the link is not valid.</p>
<div class="pair"><a class="primary" href="/first-visit">Sign in</a></div>
</div>""", "")
    if state == "first-visit-refused-unknown":
        return ("This link is closed", """<div class="stack">
<h1>This link is closed.</h1>
<p class="lede">The link is not valid, and no sign-in has been set on this machine yet.</p>
<section class="section" aria-labelledby="what-next">
<p class="label" id="what-next">What next</p>
<p><a href="/first-visit">Open the first-visit page</a> to set this machine's sign-in.</p>
</section>
</div>""", "")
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
<p class="foot">The waitlist hears first. <a href="/faq">Questions</a>
<a href="/privacy">Privacy</a> <a href="/terms">Terms</a></p>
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
        ("padding:8px 2px 11px", "padding:9px 2px 11px"),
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


def page(direction, state, title, body, foot, head_extra=""):
    css = CSS[direction] + (LANDING_CSS[direction] if state == "landing-open" else "")
    refs = PAIRS[state]
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="robots" content="noindex">
%s<meta name="reference" content="%s">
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
""" % (head_extra + "\n" if head_extra else "", refs, title, css, body, foot)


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
    # `PASSWORD2_ATTRS` carries a digit, so the leftover strip is not [A-Z_].
    text = re.sub(r"\{\{[A-Z0-9_]+\}\}", "", text)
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
        text = re.sub(r"<!--([a-z-]+)-->[ \t]*\n(.*?)<!--/\1-->\n", keep, fv, flags=re.S)
        text = text.replace("<!--signin-error-->", slots.pop("SIGNIN_ERROR", ""))
        text = text.replace("<!--notice-->", slots.pop("NOTICE", ""))
        text = re.sub(r"<!--[a-z-]+-->", "", text)  # every empty error slot
        return fill(text, slots)

    brand = '<a class="brand" href="/">Odile</a>'
    answer_slots = {
        "register-confirm": {
            "TITLE": "Confirm your email — Odile",
            "CONFIRM_ERROR": '<p class="err form-err" id="notice" role="alert">%s</p>' % CONFIRM_RATE,
            "CONFIRM_NEXT": '<p class="note next"><a href="/signin">Sign in to your account</a></p>',
        },
        "register-used": {
            "TITLE": "This email is already confirmed — Odile", "CONFIRM_ERROR": "",
            "CONFIRM_NEXT": '<p class="note next"><a href="/signin">Sign in to your account</a></p>',
        },
        "register-used-ready": {
            "TITLE": "This email is already confirmed — Odile", "CONFIRM_ERROR": "",
            "CONFIRM_NEXT": '<p class="note next"><a href="%s">Open your machine</a></p>' % OPEN_URL,
        },
        "register-expired": {
            "TITLE": "That confirmation link has expired — Odile", "CONFIRM_ERROR": "",
            "CONFIRM_NEXT": '<p class="note next"><a href="/register">Register again</a></p>',
        },
        "register-invalid": {
            "TITLE": "That confirmation link is not valid — Odile", "CONFIRM_ERROR": "",
            "CONFIRM_NEXT": '<p class="note next"><a href="/register">Register again</a></p>',
        },
    }
    fv_pages = {
        "first-visit-form": ("form", {"TITLE": "Choose your sign-in — Odile"}),
        "first-visit-signin": ("signin", {"TITLE": "Sign in — Odile"}),
        "first-visit-wrong": ("signin", {
            "TITLE": "Sign in — Odile",
            "SIGNIN_ERROR": '<p class="err form-err" id="notice" role="alert">%s</p>' % SIGNIN_WRONG}),
        "first-visit-restore": ("restore", {"TITLE": "Your machine is back — Odile"}),
        "first-visit-restoring": ("restoring", {
            "TITLE": "Restoring your data — Odile",
            "REFRESH": '<meta http-equiv="refresh" content="5">'}),
        "first-visit-restored": ("restored", {
            "TITLE": "Your data is back — Odile", "ID": SNAPSHOT_ID, "TIME": SNAPSHOT_TIME}),
        "first-visit-signed-in": ("signed-in", {"TITLE": "You are signed in — Odile"}),
        "first-visit-recovery": ("done", {
            "TITLE": "Save these two things — Odile",
            "RECOVERY": RECOVERY_CODE, "RECOVERY_FILE": recovery_file_link()}),
        "first-visit-reset": ("reset", {"TITLE": "Reset your sign-in — Odile"}),
        "first-visit-reset-done": ("reset-done", {
            "TITLE": "Your sign-in is changed — Odile", "RECOVERY_FILE": recovery_file_link()}),
        "first-visit-recover": ("recover", {"TITLE": "Your recovery file — Odile"}),
        "first-visit-recovery-done": ("recovery-done", {
            "TITLE": "Your recovery file is ready — Odile", "RECOVERY_FILE": recovery_file_link()}),
        "first-visit-replace": ("replace", {"TITLE": "Replace your recovery code — Odile"}),
        "first-visit-replaced-done": ("replaced-done", {
            "TITLE": "Your new recovery code — Odile",
            "RECOVERY": RECOVERY_CODE, "RECOVERY_FILE": recovery_file_link()}),
        "first-visit-refused": ("refused", {"TITLE": "This link is closed — Odile"}),
        "first-visit-refused-set": ("refused-set", {"TITLE": "This link is closed — Odile"}),
        "first-visit-refused-unknown": ("refused-unknown", {"TITLE": "This link is closed — Odile"}),
    }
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
        "register-done": register_html("done", {
            "TITLE": "Check your email — Odile", "EMAIL": "ada@example.com",
            "CONFIRM_TTL": "24", "ROBOTS": "noindex"}),
        "landing-open": fill(keep_section(index, "form").replace(
            'url("/bg-ruysch.webp")', 'url("%s")' % PLATE), {
            "EMAIL": "", "INVALID": "", "AUTOFOCUS": ""}),
    }
    for name, slots in answer_slots.items():
        state = name.split("-", 1)[1]
        pages[name] = register_html(state, slots)
    for name, (section, slots) in fv_pages.items():
        pages[name] = fv_html(section, dict(slots, BRAND=brand))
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
            head_extra = ('<meta http-equiv="refresh" content="5">'
                          if state == "first-visit-restoring" else "")
            text = page(direction, state, title, body, foot, head_extra=head_extra)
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
    # A rename or a dropped state must not leave a file behind for `probe.py`
    # to measure: the directory is the state list.
    for direction in ("a", "b"):
        for path in (OUT / direction).glob("*.html"):
            if path.stem not in PAIRS:
                path.unlink()
                print("removed stale %s/%s.html" % (direction, path.stem))
    for path in (HERE / "before").glob("*.html"):
        if path.stem not in before:
            path.unlink()
            print("removed stale before/%s.html" % path.stem)
    for direction, state, size in rows:
        print("%s/%-24s %7d B" % (direction, state, size))
    for name, text in sorted(before.items()):
        print("before/%-21s %7d B" % (name, len(text.encode())))


if __name__ == "__main__":
    main()
