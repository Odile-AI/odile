/* Odile Mobile — the runtime brand overlay (ODL-1028).
 *
 * Copy to the plugin as dashboard/odile-mobile.css and link it AFTER
 * style.css (the installer's brand patch set owns both the file and the link).
 * It is keyed to the pinned plugin 2e462f6 (v0.4.3) class names, measured on
 * that tree; the comp it implements is comp.css in this directory.
 *
 * The tokens are BRAND.md's own: paper and ink, one second ink (oxblood) used
 * only as a rule or a numeral, no accent, no pure white, no gradient, no glass,
 * no shadow. Dark mode is not a second theme: every :root[data-theme] resolves
 * to paper, and the plugin's theme switch is hidden (BRAND.md §Palette,
 * "Dark mode is not in alpha.0").
 *
 * Markup the Builder adds (see MOBILE.md §What the Builder copies):
 *   - a drawer head: <div class="drawer-head"><p class="wordmark" id="drawer-title">Odile</p>
 *     <button class="iconbtn" aria-label="Close chats">×</button></div>
 *   - a drawer foot: "Desktop version" → /?view=desktop, "Install Odile on your
 *     phone" → install sheet, the notification bell (kept from the plugin);
 *   - the install and notifications sheets (.odile-sheet, MOBILE.md §Copy).
 * Everything else is a restyle of the shipped DOM, not a redesign.
 */

@font-face {
  font-family: "Cormorant Garamond";
  font-style: normal;
  font-weight: 300 700;
  font-display: swap;
  src: url("data:font/woff2;base64,__FONT__") format("woff2");
}

:root,
:root[data-theme="light"],
:root[data-theme="dark"] {
  color-scheme: light;

  --paper: #EADFC4;
  --paper-light: #F6EFDF;
  --card: #F2E9D4;
  --panel: #DDD0AE;
  --ink: #1C1813;
  --ink-hover: #2A241C;
  --soft: #4A4136;
  --oxblood: #6E2A2A;
  --edge: rgba(28, 24, 19, .55);
  --line: rgba(28, 24, 19, .18);
  --line-soft: rgba(28, 24, 19, .10);
  --placeholder: #5D5244;

  --term: #17130F;
  --term-edge: #2A241D;
  --term-ink: #EFE7D8;
  --term-dim: #A79C8B;
  --term-line: rgba(239, 231, 216, .16);
  --term-command: #FFF8EA;
  --term-ok: #D8CBB5;
  --term-prompt: #8F8677;

  /* The plugin's own names, remapped to the sheet. */
  --bg: var(--paper);
  --fg: var(--ink);
  --muted: var(--soft);
  --surface: var(--card);
  --user-bg: var(--ink);
  --user-fg: var(--paper);
  --assistant-bg: var(--card);
  --assistant-fg: var(--ink);
  --accent: var(--ink);
  --danger: #6E2A2A;
  --code-bg: var(--term);
  --radius: 2px;
  --line-strong: var(--edge);
  --zebra: transparent;
  --panel: var(--card);
  --hl-kw: var(--term-command);
  --hl-str: var(--term-ok);
  --hl-num: var(--term-dim);
  --hl-fn: var(--term-ink);
  --hl-type: var(--term-ok);
  --hl-attr: var(--term-dim);
  --hl-com: var(--term-prompt);
  --hl-del: var(--term-ink);
  --hl-add-bg: transparent;
  --hl-del-bg: transparent;
  --scrim: rgba(28, 24, 19, .45);
  --raised: var(--paper-light);
  --sb-thumb: #C5BBA4;
  --sb-thumb-hover: #A79C8B;
  --user-gradient: var(--ink);
  --user-shadow: none;
  --glass-bg: var(--paper);
  --elev-shadow: none;
  --elev-shadow-hover: none;
  --ease-out: cubic-bezier(.2, 0, 0, 1);
  --ease-exit: cubic-bezier(.2, 0, 0, 1);
  --ease-spring: cubic-bezier(.2, 0, 0, 1);

  --odile-serif: "Cormorant Garamond", "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif;
  --odile-sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --odile-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  --target: 44px;
}

html,
body {
  background: var(--paper);
  color: var(--ink);
  font-family: var(--odile-sans);
  font-size: 16px;
  line-height: 1.6;
}

::selection { background: var(--ink); color: var(--paper); }

/* ---------- header: a paper bar, one hairline ---------- */

.topbar {
  background: var(--paper);
  border-bottom: 1px solid var(--line);
  padding-top: calc(env(safe-area-inset-top) + 6px);
  padding-bottom: 6px;
  padding-left: max(calc(env(safe-area-inset-left) + 56px), calc((100% - var(--col)) / 2));
  padding-right: max(calc(env(safe-area-inset-right) + 56px), calc((100% - var(--col)) / 2));
  justify-content: flex-start;
}
.topbar::before { display: none; }

/* The identity becomes one row: the comp's 44 px Inbox button around a
   36 px medallion, the agent's name in the display face, the status as a
   small-caps label. */
.identity,
.identity.centred {
  display: grid;
  grid-template-columns: 44px minmax(0, 1fr);
  grid-template-rows: auto auto;
  column-gap: 8px;
  align-items: center;
  justify-items: start;
  transform: none !important;
  pointer-events: auto;
  min-width: 0;
}
.identity .identity-btn {
  grid-row: 1 / span 2;
  grid-column: 1;
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  display: grid;
  place-items: center;
  padding: 0;
}
.identity .avatar,
.identity.centred .avatar {
  width: 36px;
  height: 36px;
  border: 1px solid var(--line);
  box-shadow: none;
  transform: none !important;
  animation: none;
  border-radius: 50%;
}
.identity .name,
.identity.centred .name {
  grid-column: 2;
  grid-row: 1;
  margin: 0;
  padding: 0;
  font-family: var(--odile-serif);
  font-size: 24px;
  font-weight: 500;
  line-height: 1.05;
  letter-spacing: -.01em;
  color: var(--ink);
  background: none;
  border: 0;
  box-shadow: none;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  text-wrap: nowrap;
  transform: none !important;
}
.identity .name .name-home { color: var(--soft); }
.identity .status {
  grid-column: 2;
  grid-row: 2;
  margin: 2px 0 0;
  font-family: var(--odile-sans);
  font-size: 11px;
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: .16em;
  text-transform: uppercase;
  color: var(--soft);
  text-align: left;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.identity .caption { display: none; }

/* ---------- the round controls: 44 px, paper, one hairline ---------- */

.fab,
.fab.fab-menu,
.fab.fab-tray {
  width: 44px;
  height: 44px;
  border-radius: 2px;
  background: var(--paper);
  border: 1px solid transparent;
  box-shadow: none;
  color: var(--ink);
  -webkit-backdrop-filter: none;
  backdrop-filter: none;
}
.fab { top: calc(env(safe-area-inset-top) + 6px); right: calc(env(safe-area-inset-right) + 6px); }
.fab.fab-menu { left: calc(env(safe-area-inset-left) + 6px); right: auto; }
.fab.fab-tray { top: calc(env(safe-area-inset-top) + 58px + var(--slot) * 52px); }
.fab svg { width: 20px; height: 20px; stroke-width: 1; }
.fab:hover { border-color: var(--line); }
.fab:active { transform: none; }
.fab:focus-visible { outline: 2px solid var(--ink); outline-offset: 3px; }
.fab-count {
  background: var(--ink);
  color: var(--paper);
  border-radius: 999px;
  font-size: 11px;
  box-shadow: none;
}

/* ---------- the log and the messages ---------- */

.log {
  padding-top: calc(env(safe-area-inset-top) + 68px);
  gap: 12px;
}
.msg.user .bubble {
  background: var(--ink);
  color: var(--paper);
  border-radius: 12px 12px 2px 12px;
  padding: 12px 14px;
  box-shadow: none;
  font-size: 16px;
  line-height: 1.6;
}
.msg.assistant .bubble {
  color: var(--ink);
  font-size: 16px;
  line-height: 1.6;
  padding: 0;
}
.msg.user + .msg.assistant,
.msg.assistant + .msg.user { margin-top: 12px; }
.msg-time {
  font-family: var(--odile-sans);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: .14em;
  text-transform: uppercase;
  color: var(--soft);
}
.msg-actions { min-height: 44px; gap: 2px; }
.msg-act {
  width: 44px;
  height: 44px;
  border-radius: 2px;
  color: var(--soft);
}
.msg-act:hover, .msg-act:focus-visible {
  background: var(--paper-light);
  color: var(--ink);
  outline: 2px solid var(--ink);
  outline-offset: -2px;
}
.msg-act:active { transform: none; }

/* Code: the one dark surface, a terminal, scrolling inside itself. */
.bubble pre,
.card pre {
  background: var(--term);
  color: var(--term-ink);
  border: 1px solid var(--term-edge);
  border-radius: 2px;
  font-family: var(--odile-mono);
  font-size: 13px;
  line-height: 1.55;
}
.bubble code {
  background: var(--paper-light);
  color: var(--ink);
  border-radius: 2px;
  font-size: 13px;
}
.bubble pre code { background: none; color: inherit; }
.bubble .code-block {
  border: 1px solid var(--term-edge);
  border-radius: 2px;
  background: var(--term);
  overflow: hidden;
}
.bubble .code-head {
  border-bottom: 1px solid var(--term-line);
  color: var(--term-dim);
  font-family: var(--odile-mono);
}
.bubble .code-copy {
  width: 44px;
  height: 44px;
  border-radius: 0;
  color: var(--term-dim);
}
.bubble .code-copy:hover, .bubble .code-copy:focus-visible {
  color: var(--term-ink);
  background: transparent;
  outline: 2px solid var(--term-ink);
  outline-offset: -2px;
}

/* Tables scroll in their own wrapper, on paper. */
.bubble .table-wrap {
  border: 1px solid var(--line);
  border-radius: 2px;
  background: transparent;
  box-shadow: none;
}
.bubble table { font-size: 14px; line-height: 1.5; font-variant-numeric: tabular-nums; }
.bubble th,
.bubble td { padding: 8px 10px; border-bottom: 1px solid var(--line-soft); }
.bubble th { border-bottom-color: var(--line); font-size: 11px; font-weight: 600; letter-spacing: .14em; text-transform: uppercase; color: var(--soft); }
.bubble tbody tr:nth-child(even) > * { background: transparent; }
.bubble a { color: var(--ink); text-decoration: underline; text-decoration-color: var(--edge); text-underline-offset: .2em; }
.bubble blockquote { border-left: 2px solid var(--oxblood); padding-left: 12px; color: var(--soft); }
.bubble mark { background: var(--paper-light); color: var(--ink); }
.bubble kbd { border: 1px solid var(--line); border-radius: 2px; background: var(--paper-light); }

/* The empty chat: the product's one sentence, in the display face, ink. */
.empty-state,
.empty-state.centred {
  font-family: var(--odile-serif);
  font-size: 24px;
  font-weight: 500;
  letter-spacing: -.01em;
  line-height: 1.3;
  color: var(--ink);
  background: none;
  -webkit-background-clip: border-box;
  background-clip: border-box;
  -webkit-text-fill-color: var(--ink);
}
@media (min-width: 600px) { .empty-state { font-size: 32px; } }

/* ---------- composer: a paper field, one primary action ---------- */

.composer {
  background: var(--paper);
  border-top: 1px solid var(--line);
  padding-top: 8px;
  padding-bottom: calc(env(safe-area-inset-bottom) + 8px);
}
.composer::before { display: none; }
.composer .row {
  flex-wrap: nowrap;
  row-gap: 4px;
  padding: 4px;
  background: var(--paper-light);
  border: 1px solid var(--line);
  border-radius: 2px;
}
.composer .row:focus-within { outline: 2px solid var(--ink); outline-offset: 3px; }
.composer textarea, .composer textarea:focus {
  flex: 1 1 8rem;
  min-height: 44px;
  max-height: 132px;
  padding: 10px 12px;
  background: transparent;
  border: 0;
  border-radius: 0;
  color: var(--ink);
  font-family: var(--odile-sans);
  font-size: 16px;
  line-height: 1.5;
  outline: none;
  -webkit-mask-image: none;
  mask-image: none;
}
.composer textarea::placeholder { color: var(--placeholder); opacity: 1; }
.composer .icon-btn,
.composer .send {
  width: 44px;
  height: 44px;
  border-radius: 2px;
}
.composer .icon-btn { border: 1px solid transparent; color: var(--ink); }
.composer .icon-btn:hover:not(:disabled), .composer .icon-btn.open { background: var(--paper); border-color: var(--line); }
.composer .send {
  border: 1px solid var(--ink);
  background: var(--ink);
  color: var(--paper);
  font-family: var(--odile-sans);
  font-size: 18px;
}
.composer .send:hover { background: var(--ink-hover); border-color: var(--ink-hover); }
.composer .icon-btn:focus-visible,
.composer .send:focus-visible { outline: 2px solid var(--ink); outline-offset: 3px; }
.composer .tray .item { border: 1px solid var(--line); border-radius: 2px; box-shadow: none; background: var(--paper-light); }
.composer .tray .x { background: var(--ink); color: var(--paper); border-radius: 2px; }
.attach-menu {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 2px;
  box-shadow: none;
  -webkit-backdrop-filter: none;
  backdrop-filter: none;
}
.menu-item { border-radius: 2px; color: var(--ink); }
.menu-item:hover, .menu-item:active { background: var(--paper-light); }
.menu-icon { background: var(--paper-light); color: var(--ink); border: 1px solid var(--line); border-radius: 2px; box-shadow: none; }
.attach-menu .menu-icon svg, .menu-item .menu-icon svg { stroke-width: 1; }

/* ---------- drawer: card column, one hairline, no shadow ---------- */

.scrim { background: var(--scrim); }
.scrim:not(.row-menu-scrim):not(.msg-menu-scrim):not(.sched-menu-scrim) {
  -webkit-backdrop-filter: none;
  backdrop-filter: none;
}
.drawer {
  width: min(86vw, 320px);
  background: var(--card);
  border-right: 1px solid var(--line);
  box-shadow: none;
}
.drawer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 12px 12px 16px;
  border-bottom: 1px solid var(--line);
}
.drawer-head .wordmark {
  margin: 0;
  font-family: var(--odile-serif);
  font-size: 24px;
  font-weight: 500;
  line-height: .88;
  letter-spacing: -.03em;
  color: var(--ink);
}
.drawer-head .iconbtn,
.drawer .iconbtn {
  width: 44px;
  height: 44px;
  display: inline-grid;
  place-items: center;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 2px;
  background: transparent;
  color: var(--ink);
  font-family: var(--odile-sans);
  font-size: 20px;
}
.drawer .iconbtn:hover { border-color: var(--line); }
.drawer .iconbtn:focus-visible { outline: 2px solid var(--ink); outline-offset: 3px; }
.drawer-new { border-radius: 0; font-family: var(--odile-sans); font-size: 16px; min-height: 52px; }
.drawer-new:hover { background: var(--paper-light); }
.chat-row { border-radius: 0; }
/* The comp's `.row` is 52 px (MOBILE.md §6, probe.json
   states.drawer.widths.*.targets), for the home row, Scheduled, New chat and
   every session. The shipped drawer is 44 (home), 32 (Scheduled and the
   sessions) and 44 (New chat/Search); all of them are interactive controls,
   so every one is under the comp and the 44 px floor (review round 2). */
.drawer .chat-row,
.drawer .home-row-wrap .chat-row,
.drawer .chat-row-wrap:not(.home-row-wrap) .chat-row,
.drawer .chat-row.drawer-inbox {
  min-height: 52px;
  padding-top: 8px;
  padding-bottom: 8px;
}
.chat-row:hover, .chat-row:focus-visible { background: var(--paper-light); }
.chat-row.active, .chat-row[aria-current] { background: var(--paper-light); box-shadow: inset 2px 0 0 var(--oxblood); }
.chat-title { font-family: var(--odile-sans); font-size: 16px; }
.chat-meta, .chat-stamp { font-size: 11px; letter-spacing: .14em; text-transform: uppercase; color: var(--soft); }
/* The comp's foot is a block of full-width rows (Desktop version, Install
   Odile on your phone) with the bell at the right of a `foot-row`; the
   shipped foot is one flex row, which squeezed the links to two lines. */
.drawer-foot {
  display: block;
  border-top: 1px solid var(--line);
  padding: 8px 8px calc(env(safe-area-inset-bottom) + 8px);
}
.drawer .foot-actions { display: flex; justify-content: flex-end; padding: 4px 4px 0; }
.theme-switch { display: none; }
.restart-btn { display: none !important; }
.odile-foot-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  min-height: 44px;
  padding: 0 12px;
  border: 0;
  border-radius: 2px;
  background: transparent;
  color: var(--ink);
  font-family: var(--odile-sans);
  font-size: 16px;
  text-align: left;
  text-decoration: none;
}
.odile-foot-link:hover { background: var(--paper-light); }
.odile-foot-link:focus-visible { outline: 2px solid var(--ink); outline-offset: -2px; }
.odile-foot-link .arrow { color: var(--soft); }
/* The comp's bell is an `.iconbtn`: 44 × 44, paper, one hairline on hover.
   The shipped pill is 40 × 30, under the 44 px floor (review round 2). */
.drawer .push-btn {
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  border: 1px solid transparent;
  border-radius: 2px;
  background: transparent;
  box-shadow: none;
  color: var(--soft);
}
.drawer .push-btn:hover { border-color: var(--line); color: var(--ink); }
.drawer .push-btn svg { width: 20px; height: 20px; }
.push-btn[aria-pressed="true"] { color: var(--ink); }
.push-btn:focus-visible { outline: 2px solid var(--ink); outline-offset: 3px; }

/* ---------- sheets (install, notifications) ---------- */

.odile-sheet {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 70;
  max-height: 88svh;
  overflow-y: auto;
  background: var(--paper);
  border-top: 1px solid var(--line);
  border-radius: 12px 12px 0 0;
  padding: 24px 16px calc(env(safe-area-inset-bottom) + 24px);
}
.odile-sheet h2 {
  margin: 0;
  font-family: var(--odile-serif);
  font-size: 21.44px;
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: -.01em;
  color: var(--ink);
}
.odile-sheet .body { margin-top: 12px; font-size: 16px; line-height: 1.6; color: var(--soft); }
.odile-sheet .note { margin-top: 12px; font-size: 16px; line-height: 1.6; color: var(--ink); }
.odile-sheet .steps { margin: 16px 0 0; padding: 0; list-style: none; counter-reset: step; }
.odile-sheet .steps li {
  position: relative;
  padding: 8px 0 8px 32px;
  border-top: 1px solid var(--line-soft);
  font-size: 16px;
  line-height: 1.6;
  color: var(--ink);
}
.odile-sheet .steps li::before {
  counter-increment: step;
  content: counter(step);
  position: absolute;
  left: 0;
  top: 8px;
  width: 24px;
  font-family: var(--odile-serif);
  font-size: 18px;
  line-height: 1.4;
  color: var(--oxblood);
  text-align: right;
}
.odile-sheet .button {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  min-height: 48px;
  margin-top: 24px;
  padding: 0 16px;
  border: 1px solid var(--ink);
  border-radius: 2px;
  background: var(--ink);
  color: var(--paper);
  font-family: var(--odile-sans);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: .28em;
  text-transform: uppercase;
  text-decoration: none;
}
.odile-sheet .button:hover { background: var(--ink-hover); border-color: var(--ink-hover); }
.odile-sheet .button:focus-visible { outline: 2px solid var(--ink); outline-offset: 3px; }
.odile-sheet .quiet {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  min-height: 44px;
  margin-top: 8px;
  border: 0;
  background: transparent;
  color: var(--soft);
  font-family: var(--odile-sans);
  font-size: 16px;
  text-decoration: underline;
  text-decoration-color: var(--edge);
  text-underline-offset: .22em;
}
.odile-sheet .quiet:hover { color: var(--ink); text-decoration-color: var(--ink); }
.odile-sheet .quiet:focus-visible { outline: 2px solid var(--ink); outline-offset: 3px; }

/* Panels, menus, confirmation cards: paper, one hairline, square. */
.card, .row-menu, .search-results, .todo-list, .sched-list, .inbox-list {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 2px;
  box-shadow: none;
}
.card h2 { font-family: var(--odile-serif); font-weight: 600; font-size: 21.44px; }
.btn, .prompt-btn { border-radius: 2px; }
.toast { background: var(--ink); color: var(--paper); border-radius: 2px; box-shadow: none; }

/* ---------- motion, focus, reduced motion ---------- */

*:focus-visible { outline: 2px solid var(--ink); outline-offset: 3px; }
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { transition: none !important; animation: none !important; scroll-behavior: auto !important; }
}
@media (forced-colors: active) {
  *:focus-visible { outline: 2px solid Highlight; outline-offset: 3px; }
}
