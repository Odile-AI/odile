#!/usr/bin/python3
"""The console's views: routes, query contracts, empty states, the long address.

ODL-1034. The six A6/A7 behaviours the redesign must preserve are pinned in
`tests/test_admin.py` (the gate, the columns, delete's one `keep30` rule, the
append-only log) and `tests/test_invitations.py` (mint, revoke, expiry,
redemption). This file pins the behaviour the card adds, one test per promise:

* a route test per view: 200 for the admin, 403 for a signed-in non-admin, a
  303 to `/login` for a visitor with no session — on all four paths;
* every view is `noindex`, carries only first-party script (none at this cut)
  and makes no third-party request, and each view marks its own tab with
  `aria-current="page"`;
* `/admin` filters by email or slug (trimmed, case-insensitive), filters by the
  bucket the Status cell paints, sorts by email or used credit, and pages at
  fifty — with every link carrying the parameters it does not change;
* `/admin/invitations` filters by `code_state()` and pages newest minted first;
* `/admin/log` filters by action and actor, newest first, fifty to a page;
* every empty and no-match answer is the spec's one sentence and one action;
* a 254-character address wraps inside its own cell at 390 px (the sheet's
  rule and the stacked-record labels), and the page has no nowrap address.

    /usr/bin/python3 -m unittest tests.test_admin_views -v
"""
import re
import sqlite3
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent
for entry in (str(ROOT), str(TESTS)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import app  # noqa: E402
from test_admin import (  # noqa: E402
    ADMIN, SIGN_IN, TRIAL_END, TRIAL_START, AdminBase, form, request)
from test_web_pages import script_rule_problems  # noqa: E402

LONG_LOCAL = "a" * 64
LONG_EMAIL = (LONG_LOCAL + "@" + "b" * 59 + "." + "c" * 58 + "."
              + "d" * 58 + ".example.com")
assert len(LONG_EMAIL) == 254, len(LONG_EMAIL)

VIEWS = ("/admin", "/admin/invitations", "/admin/log")


def visible(markup: str) -> str:
    """The page's text without its head, its sheet or its tags: what is read."""
    text = re.sub(r"<head>.*?</head>", "", markup, flags=re.S)
    text = re.sub(r"<style>.*?</style>", "", text, flags=re.S)
    return __import__("html").unescape(re.sub(r"<[^>]+>", "", text))


def cells(markup: str, label: str) -> list[str]:
    """One data cell per row, by the stacked label it carries."""
    return re.findall(r'<td[^>]*data-label="%s"[^>]*>(.*?)</td>'
                      % re.escape(label), markup, re.S)


def row_count(markup: str) -> int:
    """The data rows the table renders (the empty row is not one)."""
    found = re.search(r"<tbody>(.*?)</tbody>", markup, re.S)
    assert found is not None, "the view has no table body"
    return len([row for row in re.findall(r"<tr[^>]*>", found.group(1))
                if 'class="empty"' not in row])


class BulkSeed:
    """One connection, many accounts: the paging fixtures."""

    @classmethod
    def seed_accounts(cls, count: int, *, prefix: str = "bulk") -> list[int]:
        password = app.hash_password(SIGN_IN)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        ids = []
        connection = sqlite3.connect(cls.db, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            for index in range(count):
                address = "%s%03d@example.com" % (prefix, index)
                slug = "odl-" + address.replace("@", "-").replace(".", "-")
                connection.execute(
                    "INSERT INTO tenants (slug, email, ssh_public_key, state, plan,"
                    " ipv4, server_id, release, created_at)"
                    " VALUES (?, ?, ?, 'invited', 'alpha', '203.0.113.41', ?,"
                    " '2026.11.1', ?)",
                    (slug, address, app.throwaway_boot_key(),
                     "srv-%04d" % index, stamp))
                cursor = connection.execute(
                    "INSERT INTO accounts (slug, email, password_hash,"
                    " confirm_token_hash, confirm_expires_at, email_verified_at,"
                    " trial_started_at, trial_ends_at, provision_state, server_id,"
                    " ipv4, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?, '203.0.113.41', ?)",
                    (slug, address, password, app.hash_token(address),
                     "2026-11-21T09:00:00Z", TRIAL_START, TRIAL_START, TRIAL_END,
                     "srv-%04d" % index, stamp))
                ids.append(int(cursor.lastrowid))
            connection.commit()
        finally:
            connection.close()
        return ids


# ---------------------------------------------------------------------------
# one route test per view


class ConsoleRouteTests(AdminBase):
    """Every `/admin*` GET answers 200, 403 or a 303 to the sign-in page."""

    def get(self, path: str, cookie: str | None = None):
        status, headers, body = request(
            self.port, "GET", path,
            cookie=self.admin_cookie if cookie is None else cookie)
        return status, headers, body.decode("utf-8", "replace")

    def test_every_view_answers_the_admin(self):
        target = self.email()
        account = self.seed_account(target)
        for path in VIEWS + ("/admin/accounts/%d" % int(account["id"]),):
            with self.subTest(path=path):
                status, _headers, text = self.get(path)
                self.assertEqual(status, 200, text[:300])
                self.assertIn("<h1>", text)

    def test_every_view_refuses_a_signed_in_non_admin(self):
        other = "viewer-%s" % self.email()
        self.seed_account(other)
        cookie = self.sign_in(other)
        account = self.seed_account(self.email())
        for path in VIEWS + ("/admin/accounts/%d" % int(account["id"]),
                             "/admin/accounts/999999"):
            with self.subTest(path=path):
                status, _headers, text = self.get(path, cookie=cookie)
                self.assertEqual(status, 403, text[:300])
                self.assertIn("<h1>Not here.</h1>", text)

    def test_every_view_sends_a_signed_out_visitor_to_the_sign_in_page(self):
        for path in VIEWS + ("/admin/accounts/1",):
            with self.subTest(path=path):
                status, headers, _text = self.get(path, cookie="")
                self.assertEqual(status, 303)
                self.assertEqual(headers.get("Location"), "/login")

    def test_a_non_admin_cannot_tell_a_real_id_from_an_unknown_one(self):
        """The gate runs before the id is read, so the detail is no oracle."""
        other = "oracle-%s" % self.email()
        self.seed_account(other)
        cookie = self.sign_in(other)
        real = self.seed_account(self.email())
        bodies = []
        for path in ("/admin/accounts/%d" % int(real["id"]),
                     "/admin/accounts/999999"):
            status, _headers, text = self.get(path, cookie=cookie)
            self.assertEqual(status, 403)
            bodies.append(text)
        self.assertEqual(bodies[0], bodies[1],
                         "the refusal differs by whether the id exists")

    def test_every_view_is_noindex_and_carries_first_party_script_only(self):
        for path in VIEWS + ("/admin/accounts/1",):
            with self.subTest(path=path):
                _status, _headers, text = self.get(path)
                self.assertIn('<meta name="robots" content="noindex">', text)
                self.assertEqual(script_rule_problems(text), [])
                self.assertIsNone(re.search(
                    r'<(?:link|img)\b[^>]*\b(?:href|src)="https?://', text))
                self.assertNotRegex(text, r"cloud\.near\.ai[^\"']*[?&]")

    def test_each_view_marks_its_own_tab_and_no_other(self):
        account = self.seed_account(self.email())
        for path, label, href in (
                ("/admin", "Accounts", "/admin"),
                ("/admin/invitations", "Invitations", "/admin/invitations"),
                ("/admin/log", "Log", "/admin/log"),
                ("/admin/accounts/%d" % int(account["id"]), "Accounts", "/admin")):
            with self.subTest(path=path):
                _status, _headers, text = self.get(path)
                self.assertEqual(text.count('aria-current="page"'), 1,
                                 "one tab only is current")
                self.assertIn('<a href="%s" aria-current="page">%s</a>'
                              % (href, label), text)
                self.assertIn('<nav class="tabs" aria-label="Console views">', text)

    def test_a_list_view_answers_a_get_and_posts_only_its_own_action(self):
        """The URL is the view: the filter is a GET, and the only POSTs are forms."""
        expected = {"/admin": ["/account/signout"],
                    "/admin/log": ["/account/signout"],
                    "/admin/invitations": ["/account/signout", "/admin/codes"]}
        for path, posts in expected.items():
            with self.subTest(path=path):
                _status, _headers, text = self.get(path)
                actions = re.findall(r'<form[^>]*method="post"[^>]*action="([^"]+)"',
                                     text)
                self.assertEqual(sorted(actions), sorted(posts))
                self.assertIn('method="get"', text, "the filter is a GET form")
                for action in actions:
                    # A fragment in a form action kills the error state's
                    # `autofocus`: the browser scrolls to the anchor instead of
                    # focusing the invalid field (Brand gate round 3, finding 6).
                    self.assertNotIn("#", action,
                                     "a POST target carries a fragment: %s" % action)


# ---------------------------------------------------------------------------
# the Accounts view's query contract


class AccountsQueryTests(AdminBase):
    """Search, state, sort and paging — all by GET, all in the URL."""

    def setUp(self) -> None:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.usage = {
            "fresh": True, "fetched_at": stamp, "last_read": stamp[11:16] + "Z",
            "org": None,
            "keys": {
                "sk-ada****": {"prefix": "sk-ada****", "spent_nano": 3_000_000_000,
                               "spend_limit_nano": 10_000_000_000},
                "sk-ben****": {"prefix": "sk-ben****", "spent_nano": 1_000_000_000,
                               "spend_limit_nano": 10_000_000_000},
            },
        }
        self.ada = self.seed_account("ada@example.com", key_label="alpha key",
                                     key_prefix="sk-ada****",
                                     tenant_state="active",
                                     tenant_expires_at=TRIAL_END)
        self.ben = self.seed_account("ben@example.com", key_label="alpha key",
                                     key_prefix="sk-ben****")
        self.write_usage([
            self.key_entry(self.ada["slug"], spent=3_000_000_000,
                           prefix="sk-ada****"),
            self.key_entry(self.ben["slug"], spent=1_000_000_000,
                           prefix="sk-ben****"),
        ])
        self.cara = self.seed_account("cara@example.com", verified=False,
                                      provision_state="unverified",
                                      tenant_state=None, machine=False)
        self.dee = self.seed_account("dee@example.com", provision_state="failed",
                                     machine=False, tenant_state=None)
        self.eve = self.seed_account("eve@example.com")

    def page(self, query: str = "") -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin" + query, cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def accounts(self, text: str) -> list[str]:
        return [visible(cell) for cell in cells(text, "Account")]

    def test_search_is_trimmed_and_case_insensitive_on_the_email(self):
        text = self.page("?q=%20ADA%20")
        self.assertEqual(self.accounts(text), ["ada@example.com"])
        self.assertRegex(visible(text), r"1 of \d+ accounts \u00b7 1 confirmed")

    def test_search_matches_the_slug_as_well_as_the_email(self):
        slug = self.slug_for("ben@example.com")
        text = self.page("?q=%s" % slug)
        self.assertEqual(self.accounts(text), ["ben@example.com"])

    def test_a_search_with_no_match_names_the_query_and_offers_clear(self):
        text = self.page("?q=zzz")
        self.assertIn("No account matches \u201czzz\u201d.", visible(text))
        self.assertIn('<a href="/admin">Clear</a>', text)
        self.assertEqual(row_count(text), 0)

    def test_the_state_filter_uses_the_bucket_the_status_cell_paints(self):
        for state, word in (("live", "active"), ("unconfirmed",
                                                 "waiting for confirmation"),
                            ("failed", "order failed")):
            with self.subTest(state=state):
                text = self.page("?state=%s" % state)
                rendered = [visible(cell) for cell in cells(text, "Status")]
                self.assertEqual(len(rendered), 1, rendered)
                self.assertIn(word, rendered[0])
                self.assertRegex(visible(text),
                                 r"1 of \d+ accounts \u00b7 \d+ confirmed")

    def test_a_state_filter_with_no_rows_says_so_and_offers_show_all(self):
        text = self.page("?state=building")
        self.assertIn("No account is building.", visible(text))
        self.assertIn('<a href="/admin">Show all</a>', text)

    def test_sort_by_email_reverses_and_says_which_way(self):
        ascending = self.accounts(self.page())
        self.assertEqual(ascending, sorted(ascending))
        descending = self.accounts(self.page("?sort=email&dir=desc"))
        self.assertEqual(descending, list(reversed(ascending)))
        text = self.page("?sort=email&dir=desc")
        self.assertIn('aria-sort="descending"', text)
        self.assertIn('\u2193', text)
        self.assertIn("Sorted by account, Z to A.", visible(text))

    def test_sort_by_credit_uses_the_provider_read_and_keeps_no_key_last(self):
        descending = self.accounts(self.page("?sort=credit&dir=desc"))
        self.assertEqual(descending[:2], ["ada@example.com", "ben@example.com"])
        self.assertIn("cara@example.com", descending[2:])
        ascending = self.accounts(self.page("?sort=credit&dir=asc"))
        self.assertEqual(ascending[:2], ["ben@example.com", "ada@example.com"])
        # Both directions keep the rows the read cannot name at the end.
        for order in (descending, ascending):
            self.assertNotIn("cara@example.com", order[:2])
            self.assertNotIn("dee@example.com", order[:2])

    def test_a_sort_link_carries_the_filter_it_does_not_change(self):
        text = self.page("?state=live&sort=email&dir=asc")
        self.assertIn('href="/admin?state=live&amp;sort=email&amp;dir=desc&amp;page=1"',
                      text)
        self.assertIn('href="/admin?state=live&amp;sort=credit&amp;dir=asc&amp;page=1"',
                      text)

    def test_the_counts_line_reconciles_the_rows_the_page_renders(self):
        """The unfiltered line counts every row; the filtered one counts this page."""
        text = visible(self.page())
        total = int(re.search(r"(\d+) accounts \u00b7 (\d+) confirmed"
                              r" \u00b7 (\d+) live", text).group(1))
        self.assertEqual(total, len(self.accounts(self.page())))
        filtered = visible(self.page("?state=live"))
        self.assertRegex(filtered, r"1 of %d accounts \u00b7 1 confirmed"
                                   r" \u00b7 1 live machine" % total)

    def test_the_legend_and_the_credit_note_are_the_shipped_sentences(self):
        text = visible(self.page())
        self.assertIn(app.NOTE_ACCOUNTS, text)
        self.assertIn(app.KEYS_USAGE_SOURCE, text)


class AccountsEmptySentenceTests(AdminBase):
    """A bucket with no rows says a written sentence, not its control's label.

    Brand gate round 3 found `No account is failed.` and `No account is not
    bound.` were assembled from the select's option label. These two buckets
    have their own sentences (spec §4.8); the buckets whose generated sentence
    reads correctly keep it.
    """

    def setUp(self) -> None:
        # One ordinary account: `ready` with an `invited` tenant row, so it is
        # in the `bound` bucket and neither of the two below has a row.
        self.seed_account("only@example.com")

    def page(self, query: str = "") -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin" + query, cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def test_the_failed_and_not_bound_buckets_read_as_sentences(self):
        for state, sentence, wrong in (
                ("failed", "No account has a failed order.",
                 "No account is failed."),
                ("not-bound", "No account is waiting for its machine.",
                 "No account is not bound.")):
            with self.subTest(state=state):
                text = self.page("?state=%s" % state)
                self.assertEqual(row_count(text), 0, visible(text))
                self.assertIn(sentence, visible(text))
                self.assertNotIn(wrong, visible(text))
                self.assertIn('<a href="/admin">Show all</a>', text)

    def test_the_buckets_whose_generated_sentence_reads_keep_it(self):
        for state, sentence in (("building", "No account is building."),
                                ("queued", "No account is queued."),
                                ("live", "No account is live.")):
            with self.subTest(state=state):
                self.assertIn(sentence, visible(self.page("?state=%s" % state)))


class AccountsPagingTests(AdminBase, BulkSeed):
    """Fifty to a page, older/newer links, and a page past the end answers last."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.bulk_ids = cls.seed_accounts(52)

    def page(self, query: str = "") -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin" + query, cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def test_the_first_page_carries_fifty_rows_and_the_pager(self):
        text = self.page("?q=bulk")
        self.assertEqual(row_count(text), 50)
        self.assertRegex(visible(text), r"50 of 53 accounts \u00b7 50 confirmed")
        self.assertIn('<nav class="pager" aria-label="Account pages">', text)
        self.assertIn('<span class="current" aria-current="page">1</span>', text)
        self.assertIn('<span class="off">Previous</span>', text)

    def test_the_second_page_carries_the_rest_and_links_back(self):
        text = self.page("?q=bulk&page=2")
        self.assertEqual(row_count(text), 2)
        self.assertIn('href="/admin?q=bulk&amp;state=all&amp;sort=email'
                      '&amp;dir=asc&amp;page=1"', text)
        self.assertIn('<span class="off">Next</span>', text)

    def test_a_page_past_the_last_answers_the_last_page(self):
        text = self.page("?q=bulk&page=99")
        self.assertEqual(row_count(text), 2)
        self.assertIn('<span class="current" aria-current="page">2</span>', text)

    def test_the_pager_keeps_the_query_it_was_filtered_by(self):
        text = self.page("?q=bulk&state=all&sort=email&dir=asc")
        self.assertRegex(visible(text), r"50 of 53 accounts")
        self.assertIn('href="/admin?q=bulk&amp;state=all&amp;sort=email'
                      '&amp;dir=asc&amp;page=2"', text)


# ---------------------------------------------------------------------------
# the Invitations view


class InvitationsQueryTests(AdminBase):
    """`code_state()` filters the list; the pager counts by mint order."""

    def mint(self, days: str = "14"):
        status, headers, body = request(
            self.port, "POST", "/admin/codes", form(days=days),
            cookie=self.admin_cookie)
        return status, headers, body.decode("utf-8")

    def codes(self, count: int, *, start: int = 0) -> None:
        """`count` outstanding codes, minted yesterday and expiring in a fortnight.

        One clock read, not a date: the pair this helper shipped with
        (`2026-12-0%d` / `2026-12-2%d`) put the expiries on 20-28 December
        2026, and the grep that found the state fixture's bomb cannot see them
        because the day is a `%d` format, never two literal digits.
        """
        now = datetime.now(timezone.utc)
        generated = app.iso_stamp(now - timedelta(days=1))
        expires = app.iso_stamp(now + timedelta(days=app.INVITATION_DAYS))
        connection = self.connect()
        try:
            for index in range(count):
                plain = "%s%s%04d" % (app.INVITATION_ALPHABET[(start + index) % 32],
                                      app.INVITATION_ALPHABET[
                                          ((start + index) // 32) % 32],
                                      start + index)
                connection.execute(
                    "INSERT INTO invitation_codes (code_hash, code_prefix,"
                    " generated_at, expires_at, days, created_by, detail)"
                    " VALUES (?, ?, ?, ?, 14, ?, '{}')",
                    (app.hash_invitation_code(plain), plain[:2],
                     generated, expires, ADMIN))
            connection.commit()
        finally:
            connection.close()

    def page(self, query: str = "") -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin/invitations" + query,
            cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def test_an_outstanding_row_links_to_its_confirm_panel(self):
        _status, _headers, text = self.mint()
        match = re.search(r'<pre class="invitation">.*?([A-Z0-9]{6}).*?</pre>',
                          text, re.S)
        self.assertIsNotNone(match, "the mint answer carries no code block")
        prefix = app.normalise_invitation_code(match.group(1))[:2]
        listing = self.page()
        self.assertIn('<a class="rowaction" href="/admin/invitations?confirm=%s">'
                      'Revoke</a>' % prefix, listing)
        panel = self.page("?confirm=%s" % prefix)
        self.assertIn("Revoke the code %s? The code stops working now." % prefix,
                      visible(panel))
        self.assertIn('<form class="inline" method="post"'
                      ' action="/admin/codes/revoke">', panel)
        self.assertIn('name="prefix" value="%s"' % prefix, panel)
        self.assertIn('<a class="quiet" href="/admin/invitations">Keep it</a>', panel)
        # The row's own control is empty while the panel is open.
        self.assertNotIn('href="/admin/invitations?confirm=%s">Revoke</a>' % prefix,
                         panel)

    def test_a_refused_mint_focuses_its_field_and_posts_without_a_fragment(self):
        """The field error's `autofocus` only works if no fragment wins.

        Brand gate round 3: the mint's 422 carried `autofocus`, but the form
        posted to `/admin/codes#invitations`, so the browser scrolled to the
        anchor and left focus on the body.
        """
        status, _headers, text = self.mint("0")
        self.assertEqual(status, 422, text[:300])
        self.assertIn('id="days-err"', text)
        self.assertRegex(text, r'<input id="days"[^>]* autofocus>')
        self.assertIn('action="/admin/codes"', text)
        self.assertNotIn("#invitations", text)

    def test_a_redeemed_code_carries_no_revoke_control(self):
        plain, _digest, prefix = app.new_invitation_code()
        account_id = int(self.seed_account("redeemer@example.com")["id"])
        connection = self.connect()
        try:
            connection.execute(
                "INSERT INTO invitation_codes (code_hash, code_prefix,"
                " generated_at, expires_at, days, created_by, detail,"
                " redeemed_by_account_id, redeemed_at)"
                " VALUES (?, ?, '2026-12-01T09:00:00Z', '2027-12-15T09:00:00Z',"
                " 14, ?, '{}', ?, '2026-12-02T10:00:00Z')",
                (app.hash_invitation_code(plain), prefix, ADMIN, account_id))
            connection.commit()
        finally:
            connection.close()
        text = self.page()
        row = next(line for line in re.findall(r"<tr>.*?</tr>", text, re.S)
                   if ">%s</span>" % prefix in line)
        self.assertNotIn("confirm=", row)
        self.assertIn("redeemer@example.com", visible(row))

class InvitationsStatesTests(AdminBase):
    """One code in each state `code_state()` decides, filtered one at a time.

    The fixture reads the wall clock **once** (`cls.clock()` into `cls.now`) and
    derives every expiry-sensitive row from that one instant: `AB` expires
    `WINDOW_DAYS` after it, `GH` that long before. A dated literal here is a
    bomb — `expires_at = 2026-12-15T09:00:00Z` (ODL-1034) red this class at
    09:00Z that day, `outstanding` returning 0 rows and `expired` 2 — so the
    values are the fixture's own clock, never a calendar date.
    """

    WINDOW_DAYS = 30

    @classmethod
    def clock(cls) -> datetime:
        """The fixture's only wall-clock read; the pin counts the reads."""
        cls.clock_reads += 1
        return datetime.now(timezone.utc)

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.clock_reads = 0
        cls.now = cls.clock()
        live = (app.iso_stamp(cls.now - timedelta(days=cls.WINDOW_DAYS)),
                app.iso_stamp(cls.now + timedelta(days=cls.WINDOW_DAYS)))
        stale = (app.iso_stamp(cls.now - timedelta(days=2 * cls.WINDOW_DAYS)),
                 app.iso_stamp(cls.now - timedelta(days=cls.WINDOW_DAYS)))
        moment = app.iso_stamp(cls.now - timedelta(days=1))
        connection = sqlite3.connect(cls.db, timeout=10)
        try:
            for index, (prefix, columns, values) in enumerate((
                    ("AB", "generated_at, expires_at", live),
                    ("CD", "generated_at, expires_at, revoked_at, revoked_by",
                     live + (moment, ADMIN)),
                    ("EF", "generated_at, expires_at, redeemed_at",
                     live + (moment,)),
                    ("GH", "generated_at, expires_at", stale))):
                placeholders = ", ".join("?" for _ in values)
                connection.execute(
                    "INSERT INTO invitation_codes (code_hash, code_prefix,"
                    " days, created_by, detail, %s) VALUES (?, ?, 14, ?, '{}', %s)"
                    % (columns, placeholders),
                    (app.hash_invitation_code(prefix + "0000"), prefix, ADMIN)
                    + values)
            connection.commit()
        finally:
            connection.close()

    def page(self, query: str = "") -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin/invitations" + query,
            cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def seeded_rows(self) -> dict[str, dict]:
        """The fixture's rows by prefix, read the way `code_state` sees them."""
        connection = self.connect()
        try:
            return {str(row["code_prefix"]): dict(row) for row in
                    connection.execute("SELECT * FROM invitation_codes")}
        finally:
            connection.close()

    def test_the_state_fixture_is_its_own_clock_not_a_calendar_date(self):
        """The pin: a dated literal in this fixture reds here.

        The four states are only right while each expiry sits the right side of
        the clock `code_state()` reads, so `AB` must expire `WINDOW_DAYS` after
        the fixture's one read and `GH` that long before it, and that read must
        be this run's clock. A reintroduced calendar date — the `2026-12-15`
        literal this class shipped with — satisfies none of the three on any day
        but one, and reds on every other.
        """
        self.assertEqual(self.clock_reads, 1,
                         "the fixture reads the wall clock exactly once")
        rows = self.seeded_rows()
        self.assertEqual(
            rows["AB"]["expires_at"],
            app.iso_stamp(self.now + timedelta(days=self.WINDOW_DAYS)))
        self.assertEqual(
            rows["GH"]["expires_at"],
            app.iso_stamp(self.now - timedelta(days=self.WINDOW_DAYS)))
        self.assertLessEqual(
            abs((datetime.now(timezone.utc) - self.now).total_seconds()), 300,
            "the fixture's clock read is not this run's clock")

    def test_the_state_filter_is_the_four_states_code_state_decides(self):
        for state, prefix, tone in (("outstanding", "AB", "ok"),
                                    ("revoked", "CD", "bad"),
                                    ("redeemed", "EF", "ok"),
                                    ("expired", "GH", "bad")):
            with self.subTest(state=state):
                text = self.page("?state=%s" % state)
                self.assertEqual(row_count(text), 1, visible(text))
                self.assertIn(">%s</span>" % prefix, text)
                self.assertIn('class="chip %s">%s' % (tone, state), text)
                self.assertIn("1 of 4 codes", visible(text))


class InvitationsNoMatchTests(AdminBase):
    """A store with one expired code: the outstanding filter answers nothing."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        connection = sqlite3.connect(cls.db, timeout=10)
        try:
            connection.execute(
                "INSERT INTO invitation_codes (code_hash, code_prefix,"
                " generated_at, expires_at, days, created_by, detail)"
                " VALUES (?, 'AB', '2026-10-01T09:00:00Z',"
                " '2026-11-01T09:00:00Z', 14, ?, '{}')",
                (app.hash_invitation_code("AB0000"), ADMIN))
            connection.commit()
        finally:
            connection.close()

    def test_the_filter_with_no_rows_answers_the_no_match_sentence(self):
        status, _headers, body = request(
            self.port, "GET", "/admin/invitations?state=outstanding",
            cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertEqual(row_count(text), 0)
        self.assertIn("No code is outstanding.", visible(text))
        self.assertIn('<a href="/admin/invitations">Show all</a>', text)
        self.assertIn('<a class="quiet" href="/admin/invitations">Clear</a>', text)
        self.assertIn("0 of 1 codes", visible(text))


class InvitationsEmptyTests(AdminBase):
    """A store with no codes answers the spec's one sentence."""

    def test_the_empty_answer_is_the_spec_sentence(self):
        status, _headers, body = request(
            self.port, "GET", "/admin/invitations", cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertEqual(text.count("No code has been minted yet."), 1)
        self.assertIn("0 codes \u00b7 0 outstanding \u00b7 0 redeemed"
                      " \u00b7 0 revoked \u00b7 0 expired", visible(text))


class InvitationsPagingTests(AdminBase, BulkSeed):
    """Fifty codes to a page, newest minted first.

    The 52 rows are minted yesterday and expire `INVITATION_DAYS` later, from
    one clock read: the dated pair this fixture shipped with (`2026-12-01` /
    `2026-12-15`) turned every chip to `expired` at 09:00Z on 15 December 2026.
    """

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        now = datetime.now(timezone.utc)
        generated = app.iso_stamp(now - timedelta(days=1))
        expires = app.iso_stamp(now + timedelta(days=app.INVITATION_DAYS))
        connection = sqlite3.connect(cls.db, timeout=10)
        try:
            for index in range(52):
                plain = "%s%s%04d" % (app.INVITATION_ALPHABET[index % 32],
                                      app.INVITATION_ALPHABET[(index // 32) % 32],
                                      index)
                connection.execute(
                    "INSERT INTO invitation_codes (code_hash, code_prefix,"
                    " generated_at, expires_at, days, created_by, detail)"
                    " VALUES (?, ?, ?, ?, 14, ?, '{}')",
                    (app.hash_invitation_code(plain), plain[:2], generated,
                     expires, ADMIN))
            connection.commit()
        finally:
            connection.close()

    def page(self, query: str = "") -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin/invitations" + query,
            cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def test_the_first_page_is_fifty_newest_first(self):
        text = self.page()
        self.assertEqual(row_count(text), 50)
        self.assertIn("50 of 52 codes", visible(text))
        self.assertIn('<nav class="pager" aria-label="Invitation pages">', text)

    def test_the_second_page_carries_the_two_oldest(self):
        text = self.page("?page=2")
        self.assertEqual(row_count(text), 2)
        oldest = "%s%s" % (app.INVITATION_ALPHABET[0],
                           app.INVITATION_ALPHABET[0])
        second = "%s%s" % (app.INVITATION_ALPHABET[1],
                           app.INVITATION_ALPHABET[0])
        self.assertIn(">%s</span>" % oldest, text)
        self.assertIn(">%s</span>" % second, text)


# ---------------------------------------------------------------------------
# the Log view


class LogQueryTests(AdminBase):
    """Action and actor filters, newest first — three lines, one class."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        connection = sqlite3.connect(cls.db, timeout=10)
        try:
            for index, (actor, action) in enumerate((
                    (ADMIN, "repoint"), (ADMIN, "repoint"),
                    ("someone@example.com", "delete"))):
                connection.execute(
                    "INSERT INTO admin_log (actor, action, detail, created_at)"
                    " VALUES (?, ?, json_object('email', ?), ?)",
                    (actor, action, "log%03d@example.com" % index,
                     "2026-12-0%dT09:%02d:00Z" % (index + 1, index * 7)))
            connection.commit()
        finally:
            connection.close()

    def page(self, query: str = "") -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin/log" + query, cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def test_the_log_is_newest_first_and_carries_the_four_columns(self):
        text = self.page()
        self.assertEqual(row_count(text), 3)
        self.assertLess(visible(text).index("log002@example.com"),
                        visible(text).index("log000@example.com"))
        for header in ("Time (UTC)", "Actor", "Action", "Account"):
            self.assertIn('<th scope="col">%s</th>' % header, text)

    def test_the_action_filter_is_the_store_string(self):
        text = self.page("?action=delete")
        self.assertEqual(row_count(text), 1)
        self.assertIn("1 of 3 lines \u00b7 newest first", visible(text))
        self.assertIn('class="chip bad">delete', text)
        none = self.page("?action=mint")
        self.assertIn("No line is a mint.", visible(none))

    def test_the_actor_filter_is_the_store_string(self):
        text = self.page("?actor=someone%40example.com")
        self.assertEqual(row_count(text), 1)
        self.assertIn("someone@example.com", visible(text))
        self.assertIn("1 of 3 lines", visible(text))

    def test_a_filtered_log_caption_names_the_filter(self):
        """The caption says what the log was filtered to (comp `log-filtered`)."""
        self.assertIn("Filtered to deletes.", visible(self.page("?action=delete")))
        self.assertIn("Filtered to lines by someone@example.com.",
                      visible(self.page("?actor=someone%40example.com")))
        both = self.page("?action=delete&actor=someone%40example.com")
        self.assertIn("Filtered to deletes by someone@example.com.", visible(both))
        self.assertIn("Every console action, newest first.", visible(self.page()))

    def test_an_action_chip_is_ok_unless_the_action_deletes(self):
        """A mint, a re-point and a revoke are completed; only a delete is bad."""
        text = self.page()
        self.assertIn('class="chip ok">repoint', text)
        self.assertIn('class="chip bad">delete', text)
        for action in ("mint", "repoint", "revoke"):
            self.assertEqual(app.chip_tone(action), "ok", action)
        self.assertEqual(app.chip_tone("delete"), "bad")

    def test_a_filter_link_carries_the_other_filter(self):
        text = self.page("?action=delete")
        self.assertIn('<option value="delete" selected>Delete</option>', text)
        self.assertIn('<option value="someone@example.com">'
                      'someone@example.com</option>', text)


class LogPagingTests(AdminBase):
    """Fifty-one lines: the first page is fifty, the counts line says so."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        connection = sqlite3.connect(cls.db, timeout=10)
        try:
            for index in range(51):
                connection.execute(
                    "INSERT INTO admin_log (actor, action, detail, created_at)"
                    " VALUES (?, 'mint', json_object('prefix', ?), ?)",
                    ("actor%02d@example.com" % index, "P%05d" % index,
                     "2026-12-01T09:%02d:00Z" % (index % 60)))
            connection.commit()
        finally:
            connection.close()

    def page(self, query: str = "") -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin/log" + query, cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def test_the_counts_line_reconciles_the_page_it_renders(self):
        text = self.page()
        self.assertEqual(row_count(text), 50)
        self.assertIn("50 of 51 lines \u00b7 newest first", visible(text))
        self.assertIn('<nav class="pager" aria-label="Log pages">', text)
        second = self.page("?page=2")
        self.assertEqual(row_count(second), 1)
        self.assertIn("1 of 51 lines \u00b7 newest first", visible(second))


class LogEmptyTests(AdminBase):
    """No line yet: the empty sentence and the next thing to do."""

    def test_the_empty_log_names_the_next_thing_to_do(self):
        status, _headers, body = request(
            self.port, "GET", "/admin/log", cookie=self.admin_cookie)
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertIn("No admin action has been logged yet.", visible(text))
        self.assertIn('<a href="/admin/invitations">Mint an invitation</a>', text)
        self.assertIn("0 lines \u00b7 newest first", visible(text))


# ---------------------------------------------------------------------------
# the account detail


class DetailTests(AdminBase):
    """The object's page: its record, its two actions, its 404."""

    def detail(self, account_id: int, query: str = "") -> str:
        status, _headers, body = request(
            self.port, "GET", "/admin/accounts/%d%s" % (int(account_id), query),
            cookie=self.admin_cookie)
        self.assertEqual(status, 200, body[:300])
        return body.decode("utf-8")

    def test_the_record_carries_the_six_data_and_the_backup_line(self):
        account = self.seed_account(self.email(), key_label="alpha key",
                                    key_prefix="sk-9f2c****",
                                    tenant_state="active",
                                    tenant_expires_at=TRIAL_END)
        text = self.detail(int(account["id"]))
        self.assertIn("<h1>Account.</h1>", text)
        labels = re.findall(r"<dt>(.*?)</dt>", text)
        self.assertEqual(labels, ["Account", "Status", "Email", "NEAR AI API Key",
                                  "Credit", "Slug", "Backup"])
        self.assertIn(account["slug"], visible(text))
        self.assertIn(app.BACKUP_RETENTION_SENTENCE, visible(text))
        self.assertIn("No backup recorded", visible(text))
        self.assertIn("active to", visible(text))

    def test_the_delete_field_is_empty_on_get_and_the_id_is_hidden(self):
        account = self.seed_account(self.email())
        text = self.detail(int(account["id"]))
        self.assertIn('<input id="delete_email" name="email" type="email"'
                      ' value=""', text)
        self.assertIn('<input type="hidden" name="account_id" value="%d">'
                      % int(account["id"]), text)
        self.assertNotIn('name="backup_choice"', text)
        self.assertNotIn('type="radio"', text)

    def test_the_repoint_form_is_prefilled_with_the_current_address(self):
        address = self.email()
        account = self.seed_account(address)
        text = self.detail(int(account["id"]))
        self.assertIn('id="current_email" name="current_email" type="email"'
                      ' value="%s"' % address, text)
        self.assertIn('id="new_email" name="new_email" type="email" value=""', text)

    def test_an_unknown_id_is_the_missing_page(self):
        status, _headers, body = request(
            self.port, "GET", "/admin/accounts/999999", cookie=self.admin_cookie)
        self.assertEqual(status, 404)
        text = body.decode("utf-8")
        self.assertIn("<h1>No account has that id.</h1>", text)
        self.assertIn("It may have been deleted, or the id was never an account.",
                      visible(text))
        self.assertEqual(text.count('<a href="/admin">Back to Accounts</a>'), 1,
                         "the 404 needs exactly one way back")

    def test_a_repointed_visit_renders_the_sentence_the_action_wrote(self):
        old = self.email()
        new = "new-%s" % old
        account = self.seed_account(old)
        connection = self.connect()
        try:
            connection.execute(
                "INSERT INTO admin_log (account_id, actor, action, previous_email,"
                " new_email, detail, created_at) VALUES (?, ?, 'repoint', ?, ?,"
                " json_object('email', ?), '2026-12-08T09:00:00Z')",
                (int(account["id"]), ADMIN, old, new, new))
            connection.commit()
        finally:
            connection.close()
        text = self.detail(int(account["id"]), "?repointed=1")
        self.assertIn("The email is changed. The confirmation goes to %s; the"
                      " notice to %s. The machine is untouched." % (new, old),
                      visible(text))


# ---------------------------------------------------------------------------
# the long address, at 390


class LongAddressTests(AdminBase):
    """A 254-character address wraps inside its own slot; nothing forces width."""

    def test_the_accounts_row_wraps_the_address_and_keeps_its_label(self):
        row = {"id": 7, "email": LONG_EMAIL, "slug": "long-address",
               "email_verified_at": TRIAL_START, "provision_state": "ready",
               "key_label": None, "key_prefix": None, "server_id": None,
               "tenant_state": None, "tenant_expires_at": None,
               "tenant_server_id": None}
        body = app.accounts_view([row], ConsoleFixture.usage(), ConsoleFixture.query())
        document = app.render_admin(allowed=True, body=body, view="accounts",
                                    title=app.ADMIN_TITLES["accounts"])
        self.assertIn('<td class="cell-account" data-label="Account">', document)
        self.assertIn(LONG_EMAIL, visible(document))
        sheet = Sheet.of(document)
        for rule in (r"td\{[^}]*overflow-wrap:anywhere\}",
                     r"td\.cell-account a\.row-link\{[^}]*overflow-wrap:anywhere\}",
                     r"\.record dd\{[^}]*overflow-wrap:anywhere\}"):
            self.assertRegex(sheet, rule,
                             "the sheet does not wrap an address inside its slot")
        # The stacked record labels come from the cell, so the long address
        # still says which field it is at 390 and at 200 % text.
        self.assertIn('td::before{content:attr(data-label)', sheet)
        self.assertRegex(sheet, r"@container tablecol \(max-width:calc\(42rem - 1px\)\)")
        self.assertNotRegex(document, r'white-space:nowrap[^>]*>' + re.escape(LONG_EMAIL))

    def test_the_detail_identity_wraps_and_the_typed_field_scrolls(self):
        row = {"id": 7, "email": LONG_EMAIL, "slug": "long-address",
               "email_verified_at": TRIAL_START, "provision_state": "ready",
               "key_label": None, "key_prefix": None, "server_id": None,
               "tenant_state": None, "tenant_expires_at": None,
               "tenant_server_id": None}
        body = app.detail_view(row, ConsoleFixture.usage(), {},
                               values={"delete_email": LONG_EMAIL})
        document = app.render_admin(allowed=True, body=body, view="accounts",
                                    title=app.ADMIN_TITLES["detail"])
        self.assertIn('<dd class="identity">', document)
        self.assertIn('value="%s"' % LONG_EMAIL, document)
        sheet = Sheet.of(document)
        self.assertRegex(sheet, r"\.record dd\.identity\{[^}]*\}")
        self.assertRegex(sheet, r"\.record dd\{[^}]*overflow-wrap:anywhere\}")


class ConsoleFixture:
    """The two shapes the view functions take, in one place."""

    @staticmethod
    def usage() -> dict:
        return {"fresh": False, "fetched_at": None, "last_read": None,
                "org": None, "keys": {}}

    @staticmethod
    def query() -> dict:
        return {"q": "", "state": "all", "sort": "email", "dir": "asc", "page": 1}


class Sheet:
    """The page's own rules, comments stripped."""

    @staticmethod
    def of(document: str) -> str:
        found = re.search(r"<style>(.*?)</style>", document, re.S)
        assert found is not None, "the console page carries no <style>"
        return re.sub(r"/\*.*?\*/", "", found.group(1), flags=re.S).replace(
            "\n", "")


class SheetTitleAndPlaceholderTests(unittest.TestCase):
    """Brand gate round 3: the held 200 % title and the placeholder contrast.

    The 200 % title was a `.text200 h1` rule no served page could match (the
    console sets no `text200` class), so a 32 px root painted 80 px and split
    `Invitations.` inside the word at 320. The placeholder had no rule at all,
    so the browser's grey measured 3.48:1 on paper.

    ODL-1056 moved the placeholder rule out of the page with the rest of the
    private field rule: the sheet declares it once for every page, so the page
    carries none and the console reads the sheet's.
    """

    def sheet(self) -> str:
        document = app.render_admin(
            allowed=True, view="accounts",
            body=app.accounts_view([], ConsoleFixture.usage(),
                                   ConsoleFixture.query()))
        return Sheet.of(document)

    def test_the_200_percent_title_is_held_and_no_rule_is_dead(self):
        sheet = self.sheet()
        self.assertIn("@media (max-width:560px){h1{font-size:clamp(40px,"
                      "2.2rem,56px)}}", sheet)
        self.assertNotIn("text200", sheet,
                         "a rule no served page can match is dead weight")

    def test_the_placeholder_rule_is_the_sheet_s(self):
        sheet = self.sheet()
        self.assertNotIn("::placeholder", sheet)
        stylesheet = re.sub(
            r"\s+", " ", (ROOT / "web" / "odile.css").read_text(encoding="utf-8"))
        self.assertIn("input::placeholder,textarea::placeholder{", stylesheet)
        self.assertIn("color:var(--placeholder-on-paper)", stylesheet)
        self.assertIn("opacity:1", stylesheet)


class FilterBandLabelRoleTests(unittest.TestCase):
    """BRAND.md §Component states, *Filter bar*: a 10 px caps label above each
    44 px control. ODL-1056's first cut let the sheet's plain label role paint
    both filter bands, which made the band's labels the loudest small text above
    the table (the Designer's round-1 Must). The band's labels carry the sheet's
    `.label--caps`; a form in the page column keeps the 18 px label role
    (COMPONENTS-SPEC §6.3).
    """

    def bodies(self) -> dict[str, str]:
        query = ConsoleFixture.query()
        return {
            "/admin": app.accounts_view([], ConsoleFixture.usage(), query),
            "/admin/invitations": app.invitations_view([], query),
            "/admin/log": app.log_view(
                [], 0, 0, {"action": "all", "actor": "all", "page": 1},
                actions=[], actors=[]),
        }

    def test_every_filter_band_label_is_the_sheet_caps_role(self):
        expected = {"/admin": 2, "/admin/invitations": 1, "/admin/log": 2}
        for path, body in self.bodies().items():
            bands = re.findall(r'<form class="filters(?! mint)"[^>]*>.*?</form>',
                               body, re.S)
            self.assertEqual(len(bands), 1, "%s: one filter band" % path)
            labels = re.findall(r"<label[^>]*>", bands[0])
            self.assertEqual(len(labels), expected[path], path)
            for label in labels:
                self.assertIn('class="label--caps"', label,
                              "%s: the band's label is the caps role: %s"
                              % (path, label))

    def test_a_form_in_the_page_keeps_the_plain_label_role(self):
        body = self.bodies()["/admin/invitations"]
        self.assertIn('<label for="days">Days until the code expires</label>',
                      body)
        stylesheet = re.sub(
            r"\s+", " ", (ROOT / "web" / "odile.css").read_text(encoding="utf-8"))
        self.assertIn(".label--caps{font:600 10px/1 var(--text);"
                      "letter-spacing:.24em;", stylesheet)


if __name__ == "__main__":
    unittest.main()
