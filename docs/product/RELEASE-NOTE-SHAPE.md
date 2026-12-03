# Release note shape — four parts, measured against Linear

**Status:** v1 · 3 December 2026 · Product lead
**Source:** Linear changelog — <https://linear.app/changelog> (HTTP 200, read
2026-12-03). Three entries: *Bring your own key (BYOK)*, 2026-11-12,
<https://linear.app/changelog/2026-11-12-bring-your-own-key>; *Mobile Diffs*,
2026-11-05, <https://linear.app/changelog/2026-11-04-mobile-diffs>; *Coding
sessions on mobile*, 2026-07-30,
<https://linear.app/changelog/2026-07-30-coding-sessions-on-mobile>.
**Applies to:** `release/release.json`'s `notes` field, the signed sentence a
machine and its owner receive with a cut. The file is signed; this page is the
copy to carry into the next cut, not an edit to a shipped one.

## 1. What the three entries do

| Entry | Opening sentence | Second paragraph | Where the reader checks it |
|---|---|---|---|
| BYOK (2026-11-12) | “You can now bring your own key to Linear’s cloud coding agent and use your existing provider credits and negotiated rates.” | The split, in the reader's verbs: “Your provider bills model usage directly, while sandbox runtime uses Linear AI credits. You’ll need an API key, not a ChatGPT or Claude subscription.” | `Settings → AI → coding sessions`; “Available on all current plans.” |
| Mobile Diffs (2026-11-05) | “Diffs, Linear’s fast and focused review experience, is now available for iOS and Android.” | Six verbs the reader performs on the phone (“Understand changes with Guided Reviews”, “Start on mobile, continue on desktop”, …), each a day-one action, not a module. | “Try it from the Reviews tab in your Linear mobile app”; one blog link. |
| Coding sessions on mobile (2026-07-30) | “Your coding session doesn’t have to stop when you leave your desk.” | The path: “Open any diff and switch to the Changes tab… tap the relevant line to add it to your message”; plus the new list under `My Issues → Assigned`. | The two app-store links; the named tab and list. |

The mechanism, named once:

1. **The opening sentence is the reader's, not the builder's.** It names the
   moment (“when you leave your desk”) and the capability (“bring your own
   key”), in second person. No card id, no file name, no commit.
2. **The second paragraph is before/after in verbs.** What the reader had to do
   or could not do, then what they do now. BYOK states the billing split because
   that is the reader's question; mobile coding states the tap path because that
   is the reader's hand.
3. **One proof is a place, not a claim.** A settings path, a tab, an app-store
   link, a plan name — something the reader can reach in a minute and see for
   themselves. None of the three entries proves itself with a diff.
4. **Internals live below the fold.** The long *Fixes* and *Improvements* lists
   sit under the entry, separate from the headline; the headline never carries
   an internal identifier. The reader can stop after the first paragraph and
   still know whether the release concerns them.

## 2. Odile's note today

`release/release.json` (release `2026.11.28-3`) carries one 1,350-character
paragraph. It opens:

> ODL-938's follow-up (t_b4bcfe7c): a rebuilt machine can finish its paste.

That second clause is the customer sentence — but it is the *second* clause,
after two internal card ids. The rest of the paragraph is the builder's account:
`/etc/odile/first-visit.json`, `install-stack.sh`, `odile-restore.service`,
`ProtectHome=read-only`, `restic`, `lchown /home`, `installer_sha256`. It ends
with the manifest diff against `2026.11.28-1`. Measured by
`docs/ops/evidence/2026-12-03-product-lead/note_shape_check.py`: **4 card/task
ids, 11 path, file and code names — 15 internal tokens in all — 1,350
characters, 6 sentences, and no path or visible state a reader can check.** The
note is accurate and complete
for a builder; it is not legible to the person who receives the machine.

## 3. The rewrite (copy for the next cut)

<!-- release-note:after -->
**A rebuilt machine can finish its paste.** On a rebuilt machine, the first
visit could ask for a password instead of your recovery file, and the restore
could stop with an error after copying every file. Both are fixed in this
release.

- At the first visit, the page now asks for your recovery file, not a new
  password.
- After you paste it, the restore runs to the end: the page no longer ends with
  “The restore did not finish” while your files are already on the machine.
- Nothing else changed: the same skills, pages and programs as 2026.11.28-1;
  only the installer differs.

To check: on 2026.11.28-3, rebuild a machine, paste your recovery file at the
first visit, and wait for the restore. The page should finish without that
error. The two image-path fixes are in the full notes below.
<!-- /release-note:after -->

The rewrite keeps every fact of the shipped note. It moves the customer
sentence to the front, turns the two defects into before/after, gives one
checkable end state, and leaves the file names and directive names to the full
notes.

## 4. The rule

A release note has four lines, in this order: **the moment and the capability**
in the reader's sentence; **before/after** in the reader's verbs; **one proof**
the reader can reach; **internals below**. A note that fails any of the four is
a changelog entry for builders, not a release note for users.
