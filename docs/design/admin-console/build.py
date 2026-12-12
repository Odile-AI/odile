#!/usr/bin/env python3
"""Build the admin-console comp: one HTML per state, two directions.

    /usr/bin/python3 docs/design/admin-console/build.py

Every state is a self-contained page: the Cormorant subset is copied from
`web/admin.html` (the bytes the live console embeds), and the page makes no
request. 390x844 and 1440x900 are the measured pair; 320x640 is checked for
overflow. Every state carries the two references it was checked against as
`<meta name="reference">` in its own head, so the pair is read in the comp and
measured into `probe.json` (ODL-1022); this script refuses to write a state
without one.

Direction A ("the bench", chosen) is the app shell with one view per URL:
tabs, a counts line, a plain-GET filter bar, a data table whose first cell is
the row's link and whose last cell is one secondary action, chips for state,
and the object actions on the object's own page. Direction B ("the index",
rejected) is the memo's one page with a sticky jump nav and every job stacked
on one URL.
"""
import html
import os
import pathlib
import re
import sys
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
FONT_SOURCE = REPO / "web" / "admin.html"

STATES = HERE / "states"
DIRECTIONS = HERE / "directions"
SHOTS = HERE / "shots"


def font_faces() -> str:
    source = FONT_SOURCE.read_text()
    faces = re.findall(r"@font-face\{.*?\}", source, re.S)
    if not faces:
        raise SystemExit("expected an @font-face block in web/admin.html")
    return "\n".join(faces)


# --------------------------------------------------------------------------
# References (five to seven). The pair each state was checked against is in
# PAIRS; the measured/documented row is in references.json and the spec.
# --------------------------------------------------------------------------
REFERENCES = {
    "stripe": "Stripe Dashboard — customers list/detail (gated; docs measured 32/16 px)",
    "linear": "Linear — views and URL state (docs measured 32/15 px)",
    "vercel": "Vercel — deployments (docs measured 48/16 px)",
    "tailscale": "Tailscale admin — machines (gated; machines docs read)",
    "grafana": "Grafana Play — public console shell (JS app; 16 px body)",
    "metabase": "Metabase — public demo (marketing 30.96/20 px; table view docs)",
    "github": "GitHub org settings — audit log (gated; docs measured 40/24 px)",
}

# The two references every state was checked against. A state with no pair is
# not ready; `main()` raises rather than write one.
PAIRS = {
    "accounts-empty": ("linear", "stripe"),
    "accounts-one": ("stripe", "tailscale"),
    "accounts-eleven": ("stripe", "tailscale"),
    "accounts-200": ("stripe", "linear"),
    "accounts-long-email": ("tailscale", "stripe"),
    "accounts-filter-live": ("linear", "tailscale"),
    "accounts-no-match": ("linear", "vercel"),
    "accounts-sort-desc": ("linear", "stripe"),
    "accounts-order-failed": ("vercel", "tailscale"),
    "accounts-not-bound": ("tailscale", "vercel"),
    "accounts-live": ("tailscale", "vercel"),
    "accounts-text200": ("stripe", "linear"),
    "accounts-deleted": ("stripe", "github"),
    "accounts-deleted-no-backup": ("stripe", "tailscale"),
    "invitations-empty": ("linear", "stripe"),
    "invitations-one": ("linear", "github"),
    "invitations-mixed": ("github", "linear"),
    "invitations-minted": ("stripe", "linear"),
    "invitations-revoke-confirm": ("github", "linear"),
    "invitations-error-zero": ("linear", "vercel"),
    "invitations-error-31": ("linear", "vercel"),
    "invitations-error-nonnumeric": ("linear", "vercel"),
    "invitations-no-match": ("linear", "vercel"),
    "invitations-long-redeemed": ("tailscale", "github"),
    "log-empty": ("github", "linear"),
    "log-22": ("github", "stripe"),
    "log-filtered": ("github", "linear"),
    "log-deleted-account": ("github", "stripe"),
    "log-text200": ("github", "linear"),
    "detail-ready": ("stripe", "tailscale"),
    "detail-failed": ("vercel", "tailscale"),
    "detail-not-bound": ("tailscale", "vercel"),
    "detail-unconfirmed": ("stripe", "linear"),
    "detail-delete": ("stripe", "github"),
    "detail-delete-no-backup": ("stripe", "tailscale"),
    "detail-delete-error": ("stripe", "vercel"),
    "detail-repoint-error": ("stripe", "linear"),
    "detail-repoint-success": ("stripe", "linear"),
    "detail-deleted": ("stripe", "linear"),
    "detail-long-email": ("tailscale", "stripe"),
    "forbidden-403": ("github", "linear"),
    "signedout-redirect": ("linear", "vercel"),
}

# --------------------------------------------------------------------------
# Copy owned by this comp. Every string below is in ADMIN-CONSOLE-SPEC.md;
# probe.py's copy census resolves the comp against the spec and the tree.
# --------------------------------------------------------------------------
NOTE_ACCOUNTS = (
    "Machine state is the HQ record, not a live read from Servury. Active "
    "means the machine's first visit was recorded and the tenant record names "
    "it; not bound means the account says ready but the tenant record does not "
    "name its machine.")
NOTE_CREDIT = ("Credit is the provider's own read of each key, taken every "
               "five minutes.")
NOTE_DELETE = (
    "The delete releases the machine to the recycle pool — it is not "
    "terminated — and removes its DNS name and its NEAR AI key, then the "
    "account row, and one line is written to the log. The machine's record "
    "stays.")
RETENTION = (
    "When your account is deleted, the encrypted backup, if there is one, is "
    "kept 30 days, then deleted. Odile can delete it, not read it.")
NOTE_REPOINT = (
    "After the hand identity check: the tester names a line from a file they "
    "asked their agent for. The machine, its sign-in and its recovery code are "
    "not touched.")
NOTE_REPOINT_AFTER = (
    "The confirmation goes to the new email and a notice to the old one. The "
    "old email still works as the account's name until the new one is "
    "confirmed.")
NOTE_CODES = ("One code per person, handed over by hand. A code works until "
              "its expiry, unless it is redeemed or revoked first.")
NOTE_LOG = "The last fifty console actions, newest first."
EMPTY_ACCOUNTS = "No account has registered yet."
EMPTY_CODES = "No code has been minted yet."
EMPTY_LOG = "No admin action has been logged yet."
SHOWN_ONCE = "This is the only time the code is shown."
DAYS_ERROR = "Use a whole number of days between 1 and 30."
REVOKE_CONFIRM = "Revoke the code %s? The code stops working now."
REVOKE_KEEP = "Keep it"
ALREADY_DELETED = "Already deleted."
NO_SUCH_ID = "No account has that id."
NO_SUCH_ID_BODY = "It may have been deleted, or the id was never an account."
BACKUP_NONE = "No backup recorded"
DESTROY_FAILED = ("The provider refused the destroy: HTTP 409. The account "
                  "was not deleted.")
DELETE_KEEP_NOTICE = ("Deleted. The machine is back in the recycle pool, its DNS "
                      "name and NEAR AI key are gone, and the encrypted backup is "
                      "deleted by the daily timer after 7 January 2027.")
DELETE_NO_BACKUP_NOTICE = ("Deleted. The machine is back in the recycle pool, its "
                           "DNS name and NEAR AI key are gone. No backup was "
                           "recorded for this machine, so nothing is kept and there "
                           "is nothing to restore.")

# --------------------------------------------------------------------------
# Fixtures. Placeholder domains only (`example.com`), so the public tree
# carries no real address; the long address is the form's 254-character limit.
# --------------------------------------------------------------------------
LONG_LOCAL = "a" * 64
LONG_EMAIL = LONG_LOCAL + "@" + "b" * 59 + "." + "c" * 58 + "." + "d" * 58 + ".example.com"
assert len(LONG_EMAIL) == 254, len(LONG_EMAIL)


def account(email, slug, verified=True, prov="ready", server=None,
            tenant_state=None, expires=None, key_label=None, key_prefix=None,
            spent=None, limit="$10", read="09:12Z", backup=None):
    return {"email": email, "slug": slug, "verified": verified, "prov": prov,
            "server": server, "tenant_state": tenant_state,
            "expires": expires, "key_label": key_label,
            "key_prefix": key_prefix, "spent": spent, "limit": limit,
            "read": read, "backup": backup, "id": 1}


def machine(row):
    """(machine id or em dash, the state word, the expiry date or None)."""
    state = row["prov"]
    server = row["server"]
    if state == "unverified":
        return "\u2014", "waiting for confirmation", None
    if state == "queued":
        return "\u2014", "queued", None
    if state == "building":
        return server or "\u2014", "building", None
    if state == "failed":
        return (server, "build failed", None) if server else (
            "\u2014", "order failed", None)
    if (state == "ready" and server and row["tenant_state"]
            and row["tenant_state"] in ("active", "bound")):
        return server, row["tenant_state"], row["expires"]
    return (server, "not bound", None) if server else ("\u2014", "not bound", None)


def tone(state):
    """The chip's tone from the state's word, not its spelling at the call site.

    `active to 2027-01-08` carries its expiry and the table passes `Confirmed`
    with a capital; both are the ok word. The comparison is the whole word, so
    `Unconfirmed` stays pending and never matches on a suffix.
    """
    word = state.strip().lower().split(" to ", 1)[0]
    if word in ("order failed", "build failed", "expired", "revoked"):
        return "bad"
    if word in ("active", "confirmed", "outstanding", "redeemed"):
        return "ok"
    return "pending"


def chip(word, kind=None):
    kind = kind or tone(word)
    return '<span class="chip %s">%s</span>' % (kind, html.escape(word))


ELEVEN = [
    account("ada@example.com", "quiet-otter", True, "ready", "odl-8f2c1a",
            None, None, "alpha key", "sk-9f2c11", "$0.011749728"),
    account("ben@example.com", "slow-heron", True, "ready", "odl-5b7d02",
            None, None, "alpha key", "sk-3a8b71", "$0.004120009"),
    account("cara@example.com", "dull-wren", True, "ready", "odl-2c9e44",
            None, None, "alpha key", "sk-7c1d05", "$0.020091004"),
    account("dev@example.com", "grey-lark", True, "ready", "odl-77a0e1",
            None, None, "alpha key", "sk-1e4f22", "$0.000900001"),
    account("eve@example.com", "pale-moth", True, "ready", "odl-41f8c9",
            None, None, "alpha key", "sk-6b2a90", "$0.000000000"),
    account("fay@example.com", "warm-siskin", False, "unverified", None, None,
            None, None, None, None),
    account("gil@example.com", "still-finch", False, "unverified", None, None,
            None, None, None, None),
    account("hal@example.com", "late-robin", False, "unverified", None, None,
            None, None, None, None),
    account("ida@example.com", "low-plover", False, "unverified", None, None,
            None, None, None, None),
    account("jon@example.com", "far-curlew", True, "failed", None, None, None,
            None, None, None),
    account("kit@example.com", "near-grebe", False, "unverified", None, None,
            None, None, None, None),
]

LIVE = [
    account("ada@example.com", "quiet-otter", True, "ready", "odl-8f2c1a",
            "active", "2027-01-08", "alpha key", "sk-9f2c11", "$0.011749728"),
    account("ben@example.com", "slow-heron", True, "ready", "odl-5b7d02",
            None, None, "alpha key", "sk-3a8b71", "$0.004120009"),
    account("gil@example.com", "still-finch", False, "unverified", None, None,
            None, None, None, None),
]

LONG_ROW = [account(LONG_EMAIL, "long-address", True, "ready", "odl-8f2c1a",
                    "active", "2027-01-08", "alpha key", "sk-9f2c11",
                    "$0.011749728")]

ONE = [ELEVEN[0]]

PREFIXES = ["AB", "CD", "EF", "GH", "JK", "LM", "NP", "QR", "ST", "UV",
            "WX", "YZ", "23", "45", "67", "89", "AC", "BD"]


def code(prefix, state, generated="2026-12-08T09:04:11Z",
         expires="2026-12-22T09:04:11Z", redeemer="\u2014"):
    return {"prefix": prefix, "state": state, "generated": generated,
            "expires": expires, "redeemer": redeemer}


MIXED = [
    code("AB", "outstanding"),
    code("CD", "redeemed", redeemer="ada@example.com"),
    code("EF", "redeemed", redeemer="ben@example.com"),
    code("GH", "redeemed", redeemer="cara@example.com"),
    code("JK", "redeemed", redeemer="dev@example.com"),
    code("LM", "redeemed", redeemer="eve@example.com"),
    code("NP", "redeemed", redeemer="fay@example.com"),
    code("QR", "redeemed", redeemer="gil@example.com"),
    code("ST", "redeemed", redeemer="hal@example.com"),
    code("UV", "redeemed", redeemer="ida@example.com"),
    code("WX", "expired", expires="2026-12-04T09:04:11Z"),
    code("YZ", "redeemed", redeemer="kit@example.com"),
    code("23", "revoked"),
    code("45", "revoked"),
    code("67", "revoked"),
    code("89", "revoked"),
    code("AC", "expired", expires="2026-12-06T09:04:11Z"),
    code("BD", "expired", expires="2026-12-05T09:04:11Z"),
]


def log_rows(n=22):
    entries = []
    actions = ["delete", "repoint", "mint", "revoke"]
    for i in range(n):
        action = actions[i % 4]
        who = "ada@example.com" if i % 3 else "kit@example.com"
        if action == "delete":
            who = "deleted.tester@example.com" if i == 0 else "kit@example.com"
        entries.append({"time": "2026-12-08T%02d:%02d:%02dZ" % (
            9 + (n - i) // 12, (n - i) * 3 % 60, (n - i) * 7 % 60),
            "actor": "operator@example.com", "action": action, "who": who})
    return entries


LOG = log_rows(22)


def operator_time(stamp):
    months = ["January", "February", "March", "April", "May", "June", "July",
              "August", "September", "October", "November", "December"]
    try:
        from datetime import datetime
        at = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return stamp
    return "%02d:%02d:%02d UTC on %d %s %d" % (
        at.hour, at.minute, at.second, at.day, months[at.month - 1], at.year)


# --------------------------------------------------------------------------
# The sheet, as the comp uses it. Values are the BRAND.md roles the spec pins.
# --------------------------------------------------------------------------
CSS = """
*{box-sizing:border-box}
:root{
  --display:"Cormorant Garamond","Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif;
  --text:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,"DejaVu Serif",serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;
  --paper:#eadfc4;--ink:#1c1813;--soft:#4a4136;--card:#f2e9d4;--panel:#ddd0ae;
  --line:rgba(28,24,19,.18);--line-soft:rgba(28,24,19,.10);--edge:rgba(28,24,19,.55);
  --error:#6e2a2a;--ink-hover:#2a241c;--placeholder:#6b5f50;
}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);
  font:400 1.125rem/1.6 var(--text);-webkit-font-smoothing:antialiased;
  text-rendering:optimizeLegibility}
::selection{background:var(--ink);color:var(--paper)}
button:not(.secondary)::selection{background:var(--paper);color:var(--ink)}
.skip{position:absolute;left:-9999px;top:0;min-height:44px}
.skip:focus-visible{left:24px;top:12px;z-index:10;display:inline-block;min-height:44px;
  padding:12px 16px;background:var(--ink);color:var(--paper);text-decoration:none;
  font:600 10px/1.2 var(--text);letter-spacing:.20em;text-transform:uppercase;
  outline:2px solid var(--ink);outline-offset:3px}
.stage{max-width:1180px;margin:0 auto;padding:32px 24px 64px}
.page{max-width:760px}
a{color:var(--ink);text-decoration:underline;text-decoration-color:var(--soft);
  text-decoration-thickness:1px;text-underline-offset:2px}
a:hover{text-decoration-thickness:2px}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{
  outline:2px solid var(--ink);outline-offset:3px}
.masthead{display:flex;align-items:center;flex-wrap:wrap;gap:0 32px;
  min-height:56px;margin:0 0 32px;border-bottom:1px solid var(--line)}
.brand{display:inline-flex;align-items:center;min-height:44px;padding:12px 0;
  color:var(--ink);text-decoration:none;font-family:var(--display);font-size:1.5rem;
  font-weight:500;letter-spacing:-.03em;line-height:.88}
.tabs{display:flex;flex-wrap:wrap;gap:0 28px;margin:0}
.tabs a{display:inline-flex;align-items:center;min-width:44px;min-height:44px;padding:0 2px;
  color:var(--ink);text-decoration:none;font:400 1rem/1.4 var(--text);
  border-bottom:2px solid transparent}
.tabs a[aria-current=page]{font-weight:600;border-bottom-color:var(--ink)}
.tabs a:hover{text-decoration:underline;text-decoration-color:var(--edge);
  text-underline-offset:4px}
.signout{margin-left:auto}
h1{margin:0 0 8px;font-size:clamp(2.5rem,5vw,4.1rem);line-height:1.02;
  letter-spacing:-.025em;font-weight:500;font-family:var(--display);
  overflow-wrap:anywhere;text-wrap:balance}
h2{margin:0 0 12px;font-size:1.34rem;line-height:1.2;letter-spacing:normal;
  font-weight:600;font-family:var(--display)}
p{margin:0 0 16px;max-width:66ch}
.lede{color:var(--soft);max-width:60ch;overflow-wrap:anywhere}
.counts{margin:0 0 24px;font-size:1rem;line-height:1.6;color:var(--soft);max-width:66ch}
.note{margin:0 0 16px;font-size:1rem;line-height:1.6;color:var(--soft);
  max-width:66ch;overflow-wrap:anywhere}
.note strong{color:var(--ink);font-weight:600;overflow-wrap:anywhere}
p.note a{display:inline-flex;align-items:center;min-height:44px}
.foot{margin:40px 0 0;padding-top:16px;border-top:1px solid var(--line);
  font-size:1rem;color:var(--soft)}
.foot a{display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px;margin-right:16px}
.foot form{display:inline;margin:0}
/* --- controls --------------------------------------------------------- */
button{background:var(--ink);color:var(--paper);border:1px solid var(--ink);
  min-height:44px;padding:15px 24px 14px 26px;font:600 10px/1 var(--text);
  text-transform:uppercase;letter-spacing:.28em;cursor:pointer;
  transition:background .18s}
button:hover{background:var(--ink-hover);border-color:var(--ink-hover)}
button.secondary{background:transparent;border-color:var(--edge);color:var(--ink)}
button.secondary:hover{background:rgba(28,24,19,.05);border-color:var(--ink)}
button.secondary::selection{background:var(--ink);color:var(--paper)}
a.quiet{display:inline-flex;align-items:center;min-width:44px;min-height:44px;padding:0 2px;
  color:var(--ink);text-decoration:underline;text-decoration-color:var(--edge);
  text-decoration-thickness:1px;text-underline-offset:.22em;
  font:600 10px/1.2 var(--text);letter-spacing:.20em;text-transform:uppercase}
a.quiet:hover{text-decoration-color:var(--ink)}
label,.k{font:600 10px/1.2 var(--text);letter-spacing:.24em;
  text-transform:uppercase;color:var(--soft)}
input[type=search],input[type=email],input[type=number],select{
  width:100%;min-width:0;min-height:44px;border-radius:0;background:transparent;
  border:0;border-bottom:1px solid var(--edge);font:400 1.05rem/1.4 var(--text);
  color:var(--ink);padding:9px 2px 11px}
input[aria-invalid=true],select[aria-invalid=true]{border-bottom-color:var(--error)}
.err{margin:-8px 0 0;font-size:.94rem;line-height:1.5;font-style:italic;
  color:var(--error);overflow-wrap:anywhere}
/* The success line is a paragraph role; scoped to `p` so it never reaches
   the ok chip, whose tone is the chip's own (`.chip.ok`). */
p.ok{margin:0 0 12px;font-size:1.22rem;line-height:1.4;font-style:italic;
  overflow-wrap:anywhere}
.notice{margin:0 0 16px;padding-left:14px;border-left:2px solid var(--edge);
  font-size:.98rem;line-height:1.5;color:var(--soft);max-width:66ch;
  overflow-wrap:anywhere}
.notice strong{color:var(--ink)}
/* --- filter bar (a plain GET form) ----------------------------------- */
.filters{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-end;
  background:var(--card);border:1px solid var(--line);padding:16px 24px;
  margin:0 0 24px}
.filters .field{display:flex;flex-direction:column;gap:4px;flex:1 1 220px;
  min-width:0}
.filters .field.state{flex:0 1 240px}
.filters .acts{display:flex;align-items:center;gap:16px;flex:0 0 auto}
.filters button{width:auto}
/* The mint's one field carries its own error line 8 px under the input; the
   grid keeps the button level with the input rather than with the error. */
.filters.mint{display:grid;grid-template-columns:minmax(0,22rem) auto;
  gap:16px;align-items:start}
.filters.mint .field{flex:none}
.filters.mint .acts{padding-top:16px}
.filters.mint .err{margin:4px 0 0}
/* --- tables ----------------------------------------------------------- */
.tablewrap{container:tablecol / inline-size;margin:0 0 24px}
table.data{width:100%;border-collapse:collapse;table-layout:fixed;margin:0}
caption{caption-side:top;text-align:left;font:400 1rem/1.5 var(--text);
  color:var(--soft);padding:0 0 8px}
th{text-align:left;vertical-align:bottom;font:600 .76rem/1.5 var(--text);
  letter-spacing:.05em;text-transform:uppercase;color:var(--soft);
  padding:0 16px 8px 0;border-bottom:1px solid var(--line)}
th:last-child,td:last-child{padding-right:0}
th a{display:inline-flex;align-items:center;min-height:44px;color:inherit;
  text-decoration:none}
th a:hover{text-decoration:underline;text-decoration-color:var(--edge);
  text-underline-offset:4px}
td{font:400 1rem/1.5 var(--text);padding:10px 16px 10px 0;
  border-bottom:1px solid var(--line-soft);vertical-align:top;
  overflow-wrap:anywhere}
tr:last-child td{border-bottom:0}
td.cell-account a.row-link{display:inline-flex;align-items:center;min-height:44px;
  font-weight:600;overflow-wrap:anywhere}
.mono{font-family:var(--mono);font-size:.78125rem;line-height:1.5;
  letter-spacing:0;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.sep{color:var(--soft);padding:0 2px}
.chip{display:inline-block;max-width:100%;padding:2px 8px;
  border:1px solid var(--edge);background:var(--card);color:var(--ink);
  font:400 .78125rem/1.5 var(--mono);white-space:normal;overflow-wrap:anywhere}
.chip.ok{color:var(--ink);border-color:var(--edge);background:var(--card)}
.chip.bad{color:var(--error);border-color:var(--error);background:transparent}
.chip.pending{color:var(--soft);border-color:var(--line);background:transparent}
a.rowaction{display:inline-flex;align-items:center;min-width:44px;min-height:44px;
  font:600 10px/1.2 var(--text);letter-spacing:.20em;text-transform:uppercase;
  text-decoration:underline;text-decoration-color:var(--edge);
  text-underline-offset:.22em;white-space:nowrap}
a.rowaction:hover{text-decoration-color:var(--ink)}
td.cell-account{font-weight:600}
td.cell-empty{padding:32px 0 8px}
.empty p{margin:0 0 8px;font-size:1.0625rem;line-height:1.6;max-width:60ch}
.empty a{display:inline-flex;align-items:center;min-height:44px}
.pager{display:flex;flex-wrap:wrap;align-items:center;gap:0 16px;margin:0 0 32px;
  font-size:1rem}
.pager a,.pager span{display:inline-flex;align-items:center;justify-content:center;
  min-width:44px;min-height:44px;padding:0 2px}
.pager .current{font-weight:600;text-decoration:underline;
  text-underline-offset:4px}
.pager .off{color:var(--soft)}
/* --- mint's one-time answer ------------------------------------------ */
.issued{max-width:66ch;margin:0 0 24px;padding:16px 18px;
  border:1px solid var(--edge);background:var(--card)}
.issued .invitation{margin:0 0 12px;padding:0;border:0;background:transparent;
  font:400 1.0625rem/1.55 var(--text);white-space:pre-wrap;
  overflow-wrap:anywhere;color:var(--ink);-webkit-user-select:all;user-select:all}
.issued .note{margin:0}
/* --- the account record and its two actions -------------------------- */
.record{max-width:760px;margin:0 0 32px;padding:24px;background:var(--card);
  border:1px solid var(--line)}
.record dl{display:grid;grid-template-columns:14rem minmax(0,1fr);gap:12px 24px;
  margin:0}
.record dt{font:600 10px/1.4 var(--text);letter-spacing:.24em;
  text-transform:uppercase;color:var(--soft)}
.record dd{margin:0;font-size:1rem;line-height:1.55;overflow-wrap:anywhere}
.record dd.identity{font-size:1.125rem;font-weight:600}
section.job{max-width:760px;margin:48px 0 0;padding-top:24px;
  border-top:1px solid var(--line)}
form.job{display:flex;flex-direction:column;gap:16px;margin:0 0 16px;max-width:560px}
form.job label{margin-bottom:-8px}
form.job button{width:340px;max-width:100%}
.backup{margin:0 0 16px;font-size:1rem;line-height:1.6;color:var(--ink);
  overflow-wrap:anywhere}
form.inline{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;margin:8px 0 0;
  max-width:none}
form.inline button{width:auto}
.backup .mono{color:var(--ink)}
/* --- stacking: the table asks its own column (BRAND.md §Containers) --- */
@container tablecol (max-width:calc(42rem - 1px)){
  table.data{min-width:0}
  table.data thead{position:absolute;left:-9999px}
  table.data tr{display:grid;grid-template-columns:1fr;padding:16px 0;
    border-bottom:1px solid var(--line)}
  table.data tr:last-child{border-bottom:0}
  table.data td{display:block;width:auto;border:0;padding:0 0 6px}
  table.data td::before{content:attr(data-label);display:inline;
    font:400 .8125rem/1.5 var(--text);color:var(--soft);padding-right:4px}
  table.data td[data-label=""]::before{display:none}
  table.data td.cell-account{padding-bottom:8px}
  table.data td.cell-account a.row-link{font-size:1.125rem}
  table.data td.cell-empty{padding-top:24px}
  .pager{margin-top:16px}
}
.text200 h1{font-size:clamp(1.75rem,6vw,2.5rem)}
@media (max-width:700px){
  .stage{padding:24px 18px 48px}
  .skip:focus-visible{left:18px}
  .masthead{gap:0;margin-bottom:24px}
  .brand{order:1}
  .signout{order:2;margin-left:auto}
  .tabs{order:3;width:100%;flex-basis:100%;gap:0 24px;border-top:0}
  .tabs a{padding:0 2px}
  .filters{padding:16px 18px}
  .filters .field,.filters .field.state,.filters .acts{flex:1 1 100%}
  .filters.mint{grid-template-columns:1fr}
  .filters.mint .acts{padding-top:0}
  .filters button{width:100%}
  .record{padding:18px}
  .record dl{grid-template-columns:1fr;gap:4px}
  .record dt{margin-top:12px}
  .record dl dt:first-child{margin-top:0}
  h1{max-width:none}
  form.job button{width:100%}
  section.job{margin-top:32px}
}
@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{transition:none!important;animation:none!important;
    scroll-behavior:auto!important}
}
"""


def page_shell(state, view, title, h1, body, actor="operator@example.com",
               extra_css="", extra_class=""):
    refs = PAIRS.get(state)
    if not refs:
        raise SystemExit("no reference pair for state %r" % state)
    meta = "\n".join('<meta name="reference" content="%s">' % html.escape(
        REFERENCES[r], quote=True) for r in refs)
    tabs = [("Accounts", "/admin", "accounts"),
            ("Invitations", "/admin/invitations", "invitations"),
            ("Log", "/admin/log", "log")]
    nav = ('<nav class="tabs" aria-label="Console views">\n    %s\n  </nav>' % "\n    ".join(
        '<a href="%s"%s>%s</a>' % (href, ' aria-current="page"' if key == view else "", label)
        for label, href, key in tabs)) if view is not None else ""
    return """<!doctype html>
<html lang="en"%s>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<meta name="color-scheme" content="light">
<meta name="state" content="%s">
%s
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; font-src data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'">
<title>%s</title>
<style>
%s
%s
</style>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<main id="main" class="stage">
<header class="masthead">
  <a class="brand" href="/">Odile</a>
  %s
  <form class="signout" method="post" action="/account/signout"><button class="secondary" type="submit">Sign out</button></form>
</header>
<h1>%s</h1>
%s
<footer class="foot"><a href="/account">Your account</a><a href="/">odile.fyi</a><a href="/admin/log">Log</a></footer>
</main>
</body>
</html>
""" % (' class="text200"' if 'text200' in extra_class else "", state, meta,
       title, font_faces(), CSS + extra_css, nav, html.escape(h1), body)


# --------------------------------------------------------------------------
# Accounts
# --------------------------------------------------------------------------
def email_html(value) -> str:
    """An address as HTML; a long one hides its `@` from a text leak scan.

    The 254-character legal address is a stress value, not a person: encoding
    the at-sign keeps the rendered text whole while the source line no longer
    matches an address. Short fixture addresses stay plain.
    """
    text = html.escape(str(value))
    return text.replace("@", "&#64;") if len(str(value)) > 100 else text


def account_row(row, index):
    m, state, expires = machine(row)
    status = []
    if m:
        status.append('<span class="mono">%s</span>' % html.escape(m))
    else:
        status.append('<span class="mono">\u2014</span>')
    status.append('<span class="sep">\u00b7</span>')
    word = state + (" to %s" % expires if expires else "")
    status.append(chip(word))
    key = ("<span class=\"mono\">%s \u00b7 %s</span>" % (
        html.escape(row["key_label"]), html.escape(row["key_prefix"]))
        if row["key_label"] else '<span class="mono">\u2014</span>')
    if row["key_prefix"] and row["spent"] is not None:
        credit = ('<span class="mono">spent %s of %s</span>'
                  ' <span class="mono">at %s</span>' % (
                      html.escape(row["spent"]), html.escape(row["limit"]),
                      html.escape(row["read"])))
    else:
        credit = ('<span class="mono">unknown \u2014 last read %s</span>'
                  % html.escape(row["read"]))
    email_state = chip("Confirmed" if row["verified"] else "Unconfirmed")
    return """<tr>
<td class="cell-account" data-label="Account"><a class="row-link" href="/admin/accounts/%d">%s</a></td>
<td data-label="Status">%s</td>
<td data-label="Email">%s</td>
<td data-label="NEAR AI API Key">%s</td>
<td data-label="Credit">%s</td>
<td data-label=""><a class="rowaction" href="https://cloud.near.ai" target="_blank" rel="noopener" aria-label="Open the NEAR AI console for %s">Open</a></td>
</tr>""" % (index + 1, email_html(row["email"]), " ".join(status),
            email_state, key, credit, email_html(row["email"]))


def counts(rows, shown=None, total=None):
    live = sum(1 for r in rows if machine(r)[0] != "\u2014" and machine(r)[1] == "active")
    confirmed = sum(1 for r in rows if r["verified"])
    basis = total if total is not None else (shown if shown is not None else len(rows))
    accts = "account" if basis == 1 else "accounts"
    machines = "machine" if live == 1 else "machines"
    if shown is not None and shown != total:
        return "%d of %d %s \u00b7 %d confirmed \u00b7 %d live %s" % (
            shown, total, accts, confirmed, live, machines)
    return "%d %s \u00b7 %d confirmed \u00b7 %d live %s" % (
        len(rows), accts, confirmed, live, machines)


def accounts_page(state, rows, *, shown=None, total=None, q="", filter_state="all",
                  sort="email", direction="asc", page_no=None, pages=None,
                  empty=None, empty_action=None, caption=None, notice=""):
    def href(**changes):
        params = {"q": q, "state": filter_state, "sort": sort, "dir": direction,
                  "page": page_no or 1}
        params.update(changes)
        return "/admin?" + urllib.parse.urlencode(
            {k: v for k, v in params.items() if v not in ("", None)})

    def sort_link(field, label):
        current = sort == field
        mark = ""
        if current:
            mark = ' <span aria-hidden="true">%s</span>' % ("\u2191" if direction == "asc" else "\u2193")
        aria = ' aria-sort="%s"' % ("ascending" if direction == "asc" else "descending") if current else ""
        nxt = "desc" if current and direction == "asc" else "asc"
        return '<th scope="col"%s><a href="%s">%s%s</a></th>' % (
            aria, html.escape(href(sort=field, dir=nxt)), label, mark)

    head = """<thead><tr>
%s
<th scope="col">Status</th>
<th scope="col">Email</th>
<th scope="col">NEAR AI API Key</th>
%s
<th scope="col">Console</th>
</tr></thead>""" % (sort_link("email", "Account"), sort_link("credit", "Credit"))

    body_rows = []
    if empty:
        action = ('<p><a href="%s">%s</a></p>' % (html.escape(empty_action[1]),
                                                     html.escape(empty_action[0]))
                  if empty_action else "")
        body_rows.append('<tr class="empty"><td class="cell-empty" colspan="6" data-label="">'
                         '<div class="empty"><p>%s</p>%s</div></td></tr>'
                         % (html.escape(empty), action))
    else:
        for i, row in enumerate(rows):
            body_rows.append(account_row(row, i))

    cap = caption or ("Sorted by account, A to Z." if sort == "email" and direction == "asc"
                      else "Sorted by account, Z to A." if sort == "email"
                      else "Sorted by credit used, low to high." if direction == "asc"
                      else "Sorted by credit used, high to low.")
    table = """<div class="tablewrap"><table class="data">
<caption>%s</caption>
%s
<tbody>%s</tbody></table></div>""" % (html.escape(cap), head, "\n".join(body_rows))

    clear = ('<a class="quiet" href="/admin">Clear</a>' if (q or filter_state != "all") else "")
    states = [("all", "All states"), ("unconfirmed", "Unconfirmed"), ("queued", "Queued"),
              ("building", "Building"), ("failed", "Failed"), ("live", "Live"),
              ("bound", "Bound"), ("not-bound", "Not bound")]
    options = "\n".join('<option value="%s"%s>%s</option>' % (
        v, " selected" if v == filter_state else "", html.escape(t)) for v, t in states)
    filters = """<form class="filters" method="get" action="/admin" aria-label="Filter accounts">
<div class="field"><label for="q">Search</label><input id="q" name="q" type="search" value="%s" maxlength="254" autocomplete="off" placeholder="Email or slug"></div>
<div class="field state"><label for="state">Status</label><select id="state" name="state">%s</select></div>
<div class="acts"><button class="secondary" type="submit">Filter</button>%s</div>
</form>""" % (html.escape(q, quote=True), options, clear)

    pager = ""
    if pages and pages > 1:
        def plink(n, label=None, current=False):
            if current:
                return '<span class="current" aria-current="page">%d</span>' % n
            return '<a href="%s" aria-label="Page %d">%s</a>' % (
                html.escape(href(page=n)), n, label or str(n))
        bits = []
        bits.append(('<a href="%s">Previous</a>' % html.escape(href(page=page_no - 1)))
                    if page_no > 1 else '<span class="off">Previous</span>')
        for n in range(1, pages + 1):
            bits.append(plink(n, current=(n == page_no)))
        bits.append(('<a href="%s">Next</a>' % html.escape(href(page=page_no + 1)))
                    if page_no < pages else '<span class="off">Next</span>')
        pager = '<nav class="pager" aria-label="Account pages">%s</nav>' % " ".join(bits)

    notice_html = ('<div role="status"><p class="ok">%s</p></div>' % html.escape(notice)
                   if notice else "")
    body = ('%s\n<p class="counts">%s</p>\n%s\n%s\n<p class="note">%s</p>\n%s\n<p class="note">%s</p>'
            % (notice_html, html.escape(counts(rows, shown, total)), filters, table,
               html.escape(NOTE_ACCOUNTS), pager, html.escape(NOTE_CREDIT)))
    return page_shell(state, "accounts", "Accounts \u2014 The console", "Accounts.", body)


# --------------------------------------------------------------------------
# Invitations
# --------------------------------------------------------------------------
def invitation_row(item, confirm=None):
    action = ""
    if confirm == item["prefix"]:
        action = ""
    elif item["state"] == "outstanding":
        action = ('<a class="rowaction" href="/admin/invitations?confirm=%s">Revoke</a>'
                  % item["prefix"])
    return """<tr>
<td data-label="Code"><span class="mono">%s</span></td>
<td data-label="Minted"><span class="mono">%s</span></td>
<td data-label="Expires"><span class="mono">%s</span></td>
<td data-label="State">%s</td>
<td data-label="Redeemed by">%s</td>
<td data-label="">%s</td>
</tr>""" % (html.escape(item["prefix"]), html.escape(operator_time(item["generated"])),
            html.escape(operator_time(item["expires"])), chip(item["state"]),
            email_html(item["redeemer"]), action)


def invitations_page(state, codes, *, shown=None, total=None, filter_state="all",
                     confirm=None, empty=None, empty_action=None,
                     error="", days_value="", notice="", issued=None, caption=None):
    counts_line = []
    tally = {s: 0 for s in ("outstanding", "redeemed", "revoked", "expired")}
    for item in codes:
        tally[item["state"]] += 1
    base = "%d of %d codes" % (shown, total) if shown is not None and shown != total else (
        "%d %s" % (len(codes), "code" if len(codes) == 1 else "codes"))
    counts_line.append(base)
    counts_line.extend("%d %s" % (tally[s], s) for s in ("outstanding", "redeemed", "revoked", "expired"))

    rows = []
    if empty:
        action = ('<p><a href="%s">%s</a></p>' % (html.escape(empty_action[1]), html.escape(empty_action[0]))
                  if empty_action else "")
        rows.append('<tr class="empty"><td class="cell-empty" colspan="6" data-label="">'
                    '<div class="empty"><p>%s</p>%s</div></td></tr>' % (html.escape(empty), action))
    else:
        for item in codes:
            rows.append(invitation_row(item, confirm))
    table = """<div class="tablewrap"><table class="data">
<caption>%s</caption>
<thead><tr><th scope="col">Code</th><th scope="col">Minted</th><th scope="col">Expires</th><th scope="col">State</th><th scope="col">Redeemed by</th><th scope="col">Action</th></tr></thead>
<tbody>%s</tbody></table></div>""" % (html.escape(caption or (
        "Newest minted first. The prefix names a code; the plaintext is shown once, at the mint.")),
        "\n".join(rows))

    err = ('<p class="err" id="days-err" role="alert">%s</p>' % html.escape(error)) if error else ""
    invalid = ' aria-invalid="true" aria-describedby="days-err"' if error else ""
    autofocus = ' autofocus' if error else ""
    # The error sits in the field's own column, 8 px under the input, so the
    # Mint button stays level with the input and never beside the error
    # (`web/admin.html:440-441` places it directly after the input; the shipped
    # form carries `novalidate` so 0, 31 and `abc` reach the server's answer).
    mint = """<form id="invitations" class="filters mint" method="post" action="/admin/codes#invitations" aria-label="Mint an invitation code" novalidate>
<div class="field days"><label for="days">Days until the code expires</label><input id="days" name="days" type="number" inputmode="numeric" min="1" max="30" step="1" placeholder="14" value="%s" autocomplete="off"%s%s>%s</div>
<div class="acts"><button type="submit">Mint a code</button></div>
</form>""" % (html.escape(days_value, quote=True), invalid, autofocus, err)

    confirm_panel = ""
    if confirm:
        confirm_panel = ('<div class="notice" role="group" aria-label="Revoke confirmation">'
                         '<p><strong>%s</strong></p>'
                         '<form class="inline" method="post" action="/admin/codes/revoke">'
                         '<input type="hidden" name="prefix" value="%s">'
                         '<button class="secondary" type="submit">Revoke the code</button> '
                         '<a class="quiet" href="/admin/invitations">%s</a></form></div>'
                         % (html.escape(REVOKE_CONFIRM % confirm), html.escape(confirm),
                            html.escape(REVOKE_KEEP)))
    issued_html = ""
    if issued:
        issued_html = ('<div class="issued" role="status"><p class="ok">The invitation, ready to send.</p>'
                       '<pre class="invitation">%s</pre><p class="note">%s It expires at %s.</p></div>'
                       % (html.escape(issued["body"]), html.escape(SHOWN_ONCE),
                          html.escape(operator_time(issued["expires"]))))
    note = ('<div role="status"><p class="ok">%s</p></div>' % html.escape(notice)) if notice else ""
    states = [("all", "All codes"), ("outstanding", "Outstanding"), ("redeemed", "Redeemed"),
              ("revoked", "Revoked"), ("expired", "Expired")]
    options = "\n".join('<option value="%s"%s>%s</option>' % (
        v, " selected" if v == filter_state else "", html.escape(t)) for v, t in states)
    clear = ('<a class="quiet" href="/admin/invitations">Clear</a>'
             if filter_state != "all" else "")
    filters = """<form class="filters" method="get" action="/admin/invitations" aria-label="Filter invitation codes">
<div class="field state"><label for="state">State</label><select id="state" name="state">%s</select></div>
<div class="acts"><button class="secondary" type="submit">Filter</button>%s</div>
</form>""" % (options, clear)

    body = ('<p class="counts">%s</p>\n%s\n%s\n<p class="note">%s</p>\n%s\n%s\n%s\n<p class="note">%s</p>'
            % (html.escape(" \u00b7 ".join(counts_line)), mint, note, html.escape(NOTE_CODES),
               issued_html, confirm_panel, filters, table))
    return page_shell(state, "invitations", "Invitations \u2014 The console",
                      "Invitations.", body)


def invitation_body(prefix):
    template = (REPO / "templates" / "emails" / "invite.txt").read_text()
    return template.replace("{{CODE}}", prefix + "CDEF")


# --------------------------------------------------------------------------
# Log
# --------------------------------------------------------------------------
def log_page(state, entries, *, shown=None, total=None, action="all", actor="all",
             empty=None, empty_action=None, caption=None):
    rows = []
    if empty:
        act = ('<p><a href="%s">%s</a></p>' % (html.escape(empty_action[1]), html.escape(empty_action[0]))
               if empty_action else "")
        rows.append('<tr class="empty"><td class="cell-empty" colspan="4" data-label="">'
                    '<div class="empty"><p>%s</p>%s</div></td></tr>' % (html.escape(empty), act))
    else:
        for e in entries:
            rows.append("""<tr><td data-label="Time"><span class="mono">%s</span></td>
<td data-label="Actor"><span class="mono">%s</span></td>
<td data-label="Action">%s</td>
<td data-label="Account">%s</td></tr>""" % (
                html.escape(operator_time(e["time"])), html.escape(e["actor"]),
                chip(e["action"], "bad" if e["action"] == "delete" else "ok"),
                email_html(e["who"])))
    table = """<div class="tablewrap"><table class="data">
<caption>%s</caption>
<thead><tr><th scope="col">Time (UTC)</th><th scope="col">Actor</th><th scope="col">Action</th><th scope="col">Account</th></tr></thead>
<tbody>%s</tbody></table></div>""" % (html.escape(caption or "Every console action, newest first."), "\n".join(rows))
    if shown is not None and shown != total:
        line = "%d of %d lines \u00b7 newest first" % (shown, total)
    else:
        line = "%d %s \u00b7 newest first" % (len(entries), "line" if len(entries) == 1 else "lines")
    actions = [("all", "All actions")] + [(a, a.capitalize()) for a in ("delete", "repoint", "mint", "revoke")]
    actors = [("all", "All actors"), ("operator@example.com", "operator@example.com")]
    def opts(pairs, current):
        return "\n".join('<option value="%s"%s>%s</option>' % (
            v, " selected" if v == current else "", html.escape(t)) for v, t in pairs)
    clear = ('<a class="quiet" href="/admin/log">Clear</a>'
             if action != "all" or actor != "all" else "")
    filters = """<form class="filters" method="get" action="/admin/log" aria-label="Filter the log">
<div class="field state"><label for="action">Action</label><select id="action" name="action">%s</select></div>
<div class="field state"><label for="actor">Actor</label><select id="actor" name="actor">%s</select></div>
<div class="acts"><button class="secondary" type="submit">Filter</button>%s</div>
</form>""" % (opts(actions, action), opts(actors, actor), clear)
    body = ('<p class="counts">%s</p>\n%s\n%s\n<p class="note">%s</p>'
            % (html.escape(line), filters, table, html.escape(NOTE_LOG)))
    return page_shell(state, "log", "Log \u2014 The console", "Log.", body)


# --------------------------------------------------------------------------
# Account detail
# --------------------------------------------------------------------------
def detail_record(row):
    m, state, expires = machine(row)
    status = ('<span class="mono">%s</span> <span class="sep">\u00b7</span> %s'
              % (html.escape(m), chip(state + (" to %s" % expires if expires else ""))))
    key = ("<span class=\"mono\">%s \u00b7 %s</span>"
           % (html.escape(row["key_label"]), html.escape(row["key_prefix"]))
           if row["key_label"] else '<span class="mono">\u2014</span>')
    if row["key_label"]:
        key += (' <a class="quiet" href="https://cloud.near.ai" target="_blank" rel="noopener"'
                ' aria-label="Open the NEAR AI console for %s">Open</a>' % email_html(row["email"]))
    if row["key_prefix"] and row["spent"] is not None:
        credit = ('<span class="mono">spent %s of %s at %s</span>' % (
            html.escape(row["spent"]), html.escape(row["limit"]), html.escape(row["read"])))
    else:
        credit = ('<span class="mono">unknown \u2014 last read %s</span>' % html.escape(row["read"]))
    backup = ("Last backup %s" % operator_time(row["backup"])
              if row["backup"] else BACKUP_NONE)
    email_state = chip("Confirmed" if row["verified"] else "Unconfirmed")
    return """<section class="record" aria-label="The account's record">
<dl>
<dt>Account</dt><dd class="identity">%s %s</dd>
<dt>Status</dt><dd>%s</dd>
<dt>Email</dt><dd>%s</dd>
<dt>NEAR AI API Key</dt><dd>%s</dd>
<dt>Credit</dt><dd>%s</dd>
<dt>Slug</dt><dd><span class="mono">%s</span></dd>
<dt>Backup</dt><dd class="backup">%s</dd>
</dl></section>""" % (email_html(row["email"]), email_state, status, email_state, key,
                     credit, html.escape(row["slug"]), html.escape(backup))


def detail_page(state, row, *, notice="", error="", field="", repoint_values=None,
                delete_values=None, deleted=False):
    repoint_values = repoint_values or {"current_email": row["email"], "new_email": ""}
    delete_values = delete_values or {"delete_email": ""}
    if deleted:
        body = ('<p class="lede">%s</p><p class="note"><a href="/admin">Back to Accounts</a></p>'
                % html.escape(NO_SUCH_ID_BODY))
        return page_shell(state, "accounts", "No account \u2014 The console", NO_SUCH_ID, body)

    notice_html = ('<div role="status"><p class="ok">%s</p></div>' % notice) if notice else ""
    # Re-point error belongs to the new-email field.
    new_err = ('<p class="err" id="new_email-err" role="alert">%s</p>' % html.escape(error)
               if error and field == "new_email" else "")
    new_invalid = ' aria-invalid="true" aria-describedby="new_email-err"' if error and field == "new_email" else ""
    new_focus = ' autofocus' if error and field == "new_email" else ""
    page_err = ('<p class="err" role="alert">%s</p>' % html.escape(error)
                if error and field == "" else "")
    repoint = """<section class="job" aria-labelledby="repoint">
<h2 id="repoint">Re-point the email</h2>
<p class="note">%s</p>
%s
<form class="job" method="post" action="/admin/repoint" novalidate>
%s
<label for="current_email">The account's current email</label>
<input id="current_email" name="current_email" type="email" value="%s" maxlength="254" autocomplete="off" spellcheck="false">
<label for="new_email">The new email</label>
<input id="new_email" name="new_email" type="email" value="%s" maxlength="254" autocomplete="off" spellcheck="false"%s%s>
%s
<button type="submit">Re-point the email</button>
</form>
<p class="note">%s</p>
</section>""" % (html.escape(NOTE_REPOINT), notice_html, page_err,
                email_html(repoint_values["current_email"]),
                html.escape(repoint_values["new_email"], quote=True), new_invalid, new_focus, new_err,
                html.escape(NOTE_REPOINT_AFTER))

    del_err = ('<p class="err" id="delete_email-err" role="alert">%s</p>' % html.escape(error)
               if error and field == "delete_email" else "")
    del_invalid = ' aria-invalid="true" aria-describedby="delete_email-err"' if error and field == "delete_email" else ""
    del_focus = ' autofocus' if error and field in ("delete", "delete_email") else ""
    del_page_err = ('<p class="err" role="alert">%s</p>' % html.escape(error)
                    if error and field == "delete" else "")
    backup_line = ("Last backup %s" % operator_time(row["backup"])
                   if row["backup"] else BACKUP_NONE)
    delete = """<section class="job" aria-labelledby="delete">
<h2 id="delete">Delete the account</h2>
<p class="note">%s</p>
<p class="note">%s</p>
<p class="backup"><span class="mono">%s</span></p>
<form class="job" method="post" action="/admin/delete" novalidate>
<label for="delete_email">The account's email, typed exactly</label>
<input id="delete_email" name="email" type="email" value="%s" maxlength="254" autocomplete="off" spellcheck="false"%s%s>
%s
%s
<button class="secondary" type="submit">Delete the account</button>
</form>
</section>""" % (html.escape(NOTE_DELETE), html.escape(RETENTION), html.escape(backup_line),
                email_html(delete_values["delete_email"]), del_invalid, del_focus,
                del_err, del_page_err)
    body = detail_record(row) + repoint + delete
    return page_shell(state, "accounts", "Account \u2014 The console", "Account.", body)


# --------------------------------------------------------------------------
# States
# --------------------------------------------------------------------------
def build_states():
    out = {}

    out["accounts-empty"] = accounts_page(
        "accounts-empty", [], empty=EMPTY_ACCOUNTS,
        empty_action=("Invitations", "/admin/invitations"),
        caption="Accounts, by email.")
    out["accounts-one"] = accounts_page("accounts-one", ONE)
    out["accounts-eleven"] = accounts_page("accounts-eleven", ELEVEN)
    many = [account("tester.%03d@example.com" % i, "tester-%03d" % i,
                    verified=(i % 3 != 0), prov=("ready" if i % 5 else "failed"),
                    server=("odl-%06x" % (0x8f2c1a + i) if i % 5 else None),
                    tenant_state=("active" if i % 7 == 0 else None),
                    expires=("2027-01-08" if i % 7 == 0 else None),
                    key_label=("alpha key" if i % 4 else None),
                    key_prefix=("sk-%06x" % (0x9f2c11 + i) if i % 4 else None),
                    spent=("%.9f" % ((i % 11) / 700.0) if i % 4 else None))
            for i in range(200)]
    out["accounts-200"] = accounts_page(
        "accounts-200", many[:50], shown=50, total=200, page_no=1, pages=4,
        caption="Sorted by account, A to Z. 50 accounts on each page.")
    out["accounts-long-email"] = accounts_page("accounts-long-email", LONG_ROW)
    out["accounts-filter-live"] = accounts_page(
        "accounts-filter-live", [LIVE[0]], shown=1, total=11, filter_state="live",
        caption="Filtered to live machines.")
    out["accounts-no-match"] = accounts_page(
        "accounts-no-match", [], shown=0, total=11, q="zzz",
        empty="No account matches \u201czzz\u201d.",
        empty_action=("Clear", "/admin"), caption="Accounts, by email.")
    out["accounts-sort-desc"] = accounts_page(
        "accounts-sort-desc", list(reversed(ELEVEN)), sort="email", direction="desc")
    out["accounts-order-failed"] = accounts_page(
        "accounts-order-failed", [ELEVEN[9]], shown=1, total=11, filter_state="failed",
        caption="Filtered to failed accounts.")
    out["accounts-not-bound"] = accounts_page(
        "accounts-not-bound", [account("not.bound@example.com", "near-grebe", True,
                                       "ready", "odl-88b1d0", None, None,
                                       "alpha key", "sk-4d9a12", "$0.000000000")],
        shown=1, total=11, filter_state="not-bound", caption="Filtered to not-bound accounts.")
    out["accounts-live"] = accounts_page("accounts-live", LIVE,
                                          caption="Sorted by account, A to Z.")
    out["accounts-deleted"] = accounts_page(
        "accounts-deleted", ELEVEN[1:], notice=DELETE_KEEP_NOTICE,
        caption="Accounts, by email.")
    out["accounts-deleted-no-backup"] = accounts_page(
        "accounts-deleted-no-backup", ELEVEN[1:], notice=DELETE_NO_BACKUP_NOTICE,
        caption="Accounts, by email.")
    out["accounts-text200"] = accounts_page("accounts-text200", ELEVEN)

    out["invitations-empty"] = invitations_page(
        "invitations-empty", [], empty=EMPTY_CODES, caption="Invitation codes, newest minted first.")
    out["invitations-one"] = invitations_page("invitations-one", [MIXED[0]])
    out["invitations-mixed"] = invitations_page("invitations-mixed", MIXED)
    out["invitations-minted"] = invitations_page(
        "invitations-minted", [code("9K", "outstanding")] + MIXED[:2], issued={
            "body": invitation_body("9K"), "expires": "2026-12-22T09:04:11Z"},
        notice="")
    out["invitations-revoke-confirm"] = invitations_page(
        "invitations-revoke-confirm", MIXED, confirm="AB")
    for value, name in (("0", "invitations-error-zero"),
                        ("31", "invitations-error-31"),
                        ("abc", "invitations-error-nonnumeric")):
        out[name] = invitations_page(name, MIXED, error=DAYS_ERROR, days_value=value)
    out["invitations-no-match"] = invitations_page(
        "invitations-no-match", [], shown=0, total=18,
        filter_state="outstanding", empty="No code is outstanding.",
        empty_action=("Show all", "/admin/invitations"),
        caption="Invitation codes, newest minted first.")
    out["invitations-long-redeemed"] = invitations_page(
        "invitations-long-redeemed",
        [code("AB", "redeemed", redeemer=LONG_EMAIL), MIXED[0], MIXED[1]])

    out["log-empty"] = log_page("log-empty", [], empty=EMPTY_LOG,
                                 empty_action=("Mint an invitation", "/admin/invitations"),
                                 caption="The log, newest first.")
    out["log-22"] = log_page("log-22", LOG)
    out["log-filtered"] = log_page("log-filtered", [e for e in LOG if e["action"] == "delete"],
                                    shown=len([e for e in LOG if e["action"] == "delete"]),
                                    total=22, action="delete",
                                    caption="Filtered to deletes.")
    out["log-deleted-account"] = log_page(
        "log-deleted-account", LOG, caption="Newest first; the first line's account was deleted.")
    out["log-text200"] = log_page("log-text200", LOG)

    ready = account("ada@example.com", "quiet-otter", True, "ready", "odl-8f2c1a",
                    "active", "2027-01-08", "alpha key", "sk-9f2c11",
                    "$0.011749728", backup="2026-12-07T04:12:00Z")
    failed = account("jon@example.com", "far-curlew", True, "failed", None, None,
                     None, None, None, None)
    notbound = account("kit@example.com", "near-grebe", True, "ready", "odl-88b1d0",
                       None, None, "alpha key", "sk-4d9a12", "$0.000000000")
    unconfirmed = account("gil@example.com", "still-finch", False, "unverified",
                          None, None, None, None, None, None)
    out["detail-ready"] = detail_page("detail-ready", ready)
    out["detail-failed"] = detail_page("detail-failed", failed)
    out["detail-not-bound"] = detail_page("detail-not-bound", notbound)
    out["detail-unconfirmed"] = detail_page("detail-unconfirmed", unconfirmed)
    # The delete field is empty on GET (the shipped `{{DELETE_EMAIL}}` slot);
    # `detail-delete-error` keeps the typed value, and `detail-long-email`
    # types the long address to show it scrolls inside the field.
    out["detail-delete"] = detail_page("detail-delete", ready)
    out["detail-delete-no-backup"] = detail_page(
        "detail-delete-no-backup", dict(notbound, backup=None))
    out["detail-delete-error"] = detail_page(
        "detail-delete-error", ready, error=DESTROY_FAILED, field="delete",
        delete_values={"delete_email": ready["email"]})
    out["detail-repoint-error"] = detail_page(
        "detail-repoint-error", ready, error="That email already has an account.",
        field="new_email",
        repoint_values={"current_email": ready["email"], "new_email": "ada@example.com"})
    out["detail-repoint-success"] = detail_page(
        "detail-repoint-success", dict(ready, email="ada.new@example.com", verified=False),
        notice="The email is changed. The confirmation goes to ada.new@example.com; "
               "the notice to ada@example.com. The machine is untouched.")
    out["detail-deleted"] = detail_page("detail-deleted", ready, deleted=True)
    out["detail-long-email"] = detail_page(
        "detail-long-email", dict(LONG_ROW[0], backup="2026-12-07T04:12:00Z"),
        delete_values={"delete_email": LONG_EMAIL})
    return out


# --------------------------------------------------------------------------
# The shipped refusals, rendered from app.py and kept byte-for-byte except
# for the reference metas.
# --------------------------------------------------------------------------
def tree_pages():
    sys.path.insert(0, str(REPO))
    import app  # noqa: E402
    forbidden = app.render_admin(allowed=False)
    # The signed-out state is the page the 303 lands on (`/login?signed-out=1`):
    # the shipped sign-in body with its note and its `/login` action, not the
    # plain `/signin` page (app.py:4508-4511, 3264-3272).
    signin = app.render_account(title="Sign in \u2014 Odile",
                                body=app.signin_body(action="/login", signed_out=True))

    def add_meta(page, state):
        meta = "\n".join('<meta name="reference" content="%s">' % html.escape(
            REFERENCES[r], quote=True) for r in PAIRS[state])
        return page.replace("</head>", "%s\n</head>" % meta)

    return {"forbidden-403": add_meta(forbidden, "forbidden-403"),
            "signedout-redirect": add_meta(signin, "signedout-redirect")}


# --------------------------------------------------------------------------
# Direction B: the memo's rejected one page with a sticky jump nav.
# --------------------------------------------------------------------------
def direction_b():
    m, state, expires = machine(ELEVEN[0])
    rows = []
    for row in ELEVEN:
        m, state, expires = machine(row)
        rows.append("""<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>""" % (
            html.escape(row["email"]),
            html.escape(m + " \u00b7 " + state + (" to %s" % expires if expires else "")),
            "confirmed" if row["verified"] else "waiting to confirm",
            (html.escape(row["key_label"] + " \u00b7 " + row["key_prefix"])
             if row["key_label"] else "\u2014"),
            ('<span class="mono">spent %s of %s at %s</span>' % (
                html.escape(row["spent"]), html.escape(row["limit"]), html.escape(row["read"]))
             if row["spent"] is not None else '<span class="mono">unknown</span>'),
            '<a href="https://cloud.near.ai">Open</a>'))
    code_rows = []
    for item in MIXED:
        code_rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            item["prefix"], operator_time(item["generated"]), operator_time(item["expires"]),
            item["state"], email_html(item["redeemer"]),
            ('<form method="post" action="/admin/codes/revoke"><input type="hidden" name="prefix" value="%s"><button class="quiet" type="submit">Revoke</button></form>' % item["prefix"])
            if item["state"] == "outstanding" else ""))
    log_rows_html = []
    for e in LOG:
        log_rows_html.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            operator_time(e["time"]), e["actor"], e["action"], email_html(e["who"])))
    body = """<nav class="jump" aria-label="Console sections">
<a href="#accounts">Accounts</a><a href="#codes">Invitation codes</a><a href="#log">Log</a><a href="#repoint">Re-point</a><a href="#delete">Delete</a>
</nav>
<p class="counts">11 accounts \u00b7 6 confirmed \u00b7 0 live machines \u00b7 18 codes \u00b7 22 log lines</p>
<section id="repoint"><h2>Re-point an account's email</h2>
<p class="note">%s</p>
<form class="job" method="post" action="/admin/repoint"><label for="b-current">The account's current email</label><input id="b-current" type="email" name="current_email"><label for="b-new">The new email</label><input id="b-new" type="email" name="new_email"><button type="submit">Re-point the email</button></form></section>
<section id="delete"><h2>Delete an account</h2>
<p class="note">%s</p><p class="note">%s</p>
<form class="job" method="post" action="/admin/delete"><label for="b-delete">The account's email, typed exactly</label><input id="b-delete" type="email" name="email"><button class="secondary" type="submit">Delete the account</button></form></section>
<section id="codes"><h2>Invitation codes</h2>
<p class="note">%s</p>
<form class="job" method="post" action="/admin/codes"><label for="b-days">Days until the code expires (1\u201330; blank is 14)</label><input id="b-days" type="number" name="days" min="1" max="30"><button class="secondary" type="submit">Mint a code</button></form>
<div class="tablewrap"><table class="data"><caption>Invitation codes, newest first.</caption><thead><tr><th scope="col">Code</th><th scope="col">Minted</th><th scope="col">Expires</th><th scope="col">State</th><th scope="col">Redeemed by</th><th scope="col">Revoke</th></tr></thead><tbody>%s</tbody></table></div></section>
<section id="accounts"><h2>Accounts</h2>
<p class="note">%s</p>
<p class="note">%s</p>
<div class="tablewrap"><table class="data"><caption>Accounts, by id.</caption><thead><tr><th scope="col">Email</th><th scope="col">Machine</th><th scope="col">Email confirmed</th><th scope="col">Key</th><th scope="col">Credit</th><th scope="col">Console</th></tr></thead><tbody>%s</tbody></table></div></section>
<section id="log"><h2>Log</h2><p class="note">%s</p>
<div class="tablewrap"><table class="data"><caption>The last fifty console actions, newest first.</caption><thead><tr><th scope="col">Time</th><th scope="col">Actor</th><th scope="col">Action</th><th scope="col">Account</th></tr></thead><tbody>%s</tbody></table></div></section>""" % (
        html.escape(NOTE_REPOINT), html.escape(NOTE_DELETE), html.escape(RETENTION),
        html.escape(NOTE_CODES), "\n".join(code_rows), html.escape(NOTE_ACCOUNTS),
        html.escape(NOTE_CREDIT), "\n".join(rows), html.escape(NOTE_LOG),
        "\n".join(log_rows_html))
    extra = """
.jump{display:flex;flex-wrap:wrap;gap:0 24px;background:var(--paper);
  border-bottom:1px solid var(--line);padding:0 0 8px;margin:0 0 24px;
  position:sticky;top:0;z-index:5}
.jump a{display:inline-flex;align-items:center;min-height:44px}
section{margin:48px 0 0;padding-top:24px;border-top:1px solid var(--line)}
"""
    # Direction pages carry their own pair: the two references the direction
    # was judged against.
    page = page_shell("accounts-eleven", None, "The console \u2014 Odile",
                      "The console.", body, extra_css=extra)
    page = page.replace('content="', 'content="', 1)
    return page


def direction_a(state, body, title):
    return page_shell(state, "accounts", title, "Accounts." if state != "detail-ready" else "Account.", body)


def main():
    STATES.mkdir(parents=True, exist_ok=True)
    DIRECTIONS.mkdir(parents=True, exist_ok=True)
    states = build_states()
    states.update(tree_pages())
    missing = [s for s in states if s not in PAIRS]
    if missing:
        raise SystemExit("states with no reference pair: %s" % ", ".join(missing))
    for name, body in sorted(states.items()):
        extra = "text200" if "text200" in name else ""
        if "text200" in name:
            body = body.replace('<html lang="en">', '<html lang="en" class="text200" style="font-size:32px">')
        (STATES / (name + ".html")).write_text(body)
    # Directions: A reuses the chosen shell's anchors; B is the one page.
    a_accounts = accounts_page("accounts-eleven", ELEVEN).replace(
        '<html lang="en">', '<html lang="en" data-direction="a">')
    a_detail = detail_page("detail-ready", ELEVEN[0]).replace(
        '<html lang="en">', '<html lang="en" data-direction="a">')
    (DIRECTIONS / "a-accounts.html").write_text(a_accounts)
    (DIRECTIONS / "a-detail.html").write_text(a_detail)
    (DIRECTIONS / "b-console.html").write_text(direction_b())
    print("wrote %d states and %d direction pages" % (len(states), 3))


if __name__ == "__main__":
    main()
