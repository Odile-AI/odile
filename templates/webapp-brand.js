/* Odile Webapp brand — the names and the credit a skin cannot reach (ODL-240).
 *
 * The Webapp is Hermes's desktop UI. A Hermes skin (skins/odile.yaml) themes
 * the palette, the custom CSS and the agent name for the CLI/TUI, but v0.23.0
 * still hard-codes four user-visible strings in the bundle:
 *
 *   <title>                 "Hermes", and "<screen> · Hermes" once a session opens
 *   p.wordmark              "HERMES AGENT" on the empty chat
 *   composer placeholder    "Give Hermes a task", from a rotating prompt list
 *   About > Version         the vendor hero "Hermes" (kept: it is the credit)
 *
 * and the About panel carries no "Powered by Hermes" line at all. This script
 * is installed by the installer into the same-origin bundle and linked from
 * the shell — no bundle fork, one same-origin request.
 *
 * It also sets the first-visit appearance to the Odile skin. The desktop
 * resolves a stored skin name against the gateway's skin registry only after
 * `gateway.ready` seeds it, so a fresh browser (no localStorage) would
 * otherwise paint the bundle's default until the user picked a skin by hand.
 * The write happens only when the browser has no saved appearance at all; a
 * later choice by the owner wins and is never overwritten. Until the registry
 * arrives, an !important stylesheet holds Odile's paper and ink over the
 * bundle's blue, then removes itself when the real theme is written.
 *
 * Two false status surfaces the browser bridge leaves over the first screen
 * are hidden by text: the one-second "Software rendering active" toast and the
 * permanent "Waking up …" card (the SPA asks for /api/webapp/socket-ticket,
 * which 404s in v0.23.0). Only those nodes are hidden; the notifications
 * region and real errors are untouched.
 *
 * The vendor's active skin can carry `typography.fontUrl`, and the theme code
 * injects a stylesheet link for it at runtime. BRAND.md §Typography: no font
 * host is ever contacted. Removing the link after insertion is too late (the
 * request has started), so the insertion itself is intercepted: a link marked
 * `data-hermes-theme-font` loses its href before it reaches <head>.
 *
 * Installed by installer/odile_install.py (ensure_webapp_brand); the tag is
 * parse-blocking so the font guard and the first-visit keys run before the
 * vendor's module graph. A Webapp rebuild drops the tag; the next installer
 * run puts it back.
 *
 * Two workspace defaults ride the same tag (ODL-1020), because they must be
 * true before the bundle's first paint: a browser with nothing saved opens in
 * Simple (once, behind a local marker, so a later Advanced survives a reload)
 * and the empty chat's vendor copy is replaced by one Odile sentence, set in
 * the sheet's chat-prose role (16 px / 1.6 / no tracking, ink) rather than
 * the vendor's 14 px muted label (3.69:1). The sentence is held, not written
 * once: the app's own New session re-texts the same paragraph in place, so
 * every scan compares the text and restores the sentence, and the observer
 * treats a text change inside the intro as a scan trigger. The demo host is
 * the exception: its own chrome writes that empty state and keeps the 32 px
 * wordmark, so the intro rewrite stands down there and only the tenant gets
 * Odile's one sentence.
 */
;(() => {
  'use strict'

  const NAME = 'Odile'
  const THEME_KEY = 'hermes-desktop-theme-v2'
  const PROFILE_THEMES_KEY = 'hermes-desktop-profile-themes-v1'
  const POWERED_BY = 'Powered by Hermes'
  const NEEDLE = 'Software rendering active'
  const WAKING = 'Waking up'
  const REGION = '[aria-label="Notifications"]'
  const WORDMARK = 'p.wordmark'
  const PLACEHOLDER_ATTRS = ['data-placeholder', 'placeholder']
  const PLACEHOLDER = PLACEHOLDER_ATTRS.map((attr) => '[' + attr + ']').join(', ')
  const THEME_FONT = 'link[data-hermes-theme-font]'
  const TITLE_SUFFIXES = [' · Hermes Agent', ' · Hermes']
  const EARLY_STYLE = 'odile-early-paint'
  // ODL-1020: the two workspace defaults a fresh browser should carry. The
  // interface-mode key is the bundle's own (`store/interface-mode.ts`); the
  // marker is ours and deliberately NOT under `hermes.desktop.*`, because
  // those keys sync to the machine store and a synced marker would tell a
  // second browser it had already seeded.
  const MODE_KEY = 'hermes.desktop.interfaceMode.v1'
  const MODE_DEFAULT = 'simple'
  const MODE_MARKER = 'odile-webapp-interface-mode-seeded'
  const INTRO = '[data-slot="aui_intro"]'
  const INTRO_WORDMARK = INTRO + ' p.wordmark'
  const INTRO_BODY = INTRO + ' > div > p:not(.wordmark)'
  const INTRO_SENTENCE = 'Ask a question. Give me a task. For example, what annoyed you the most yesterday?'
  const INTRO_STYLE = 'odile-intro-copy'
  // The demo host runs its own chrome beside this script; that chrome owns the
  // demo's empty state (its lede and the 32 px wordmark, BRAND.md §Name and
  // mark), so the tenant copy below must not run there. Same literal as the
  // chrome's DEMO_HOST, so the two agree on which host is the demo.
  const DEMO_HOST = 'demo.odile.fyi'
  const IS_DEMO_HOST = location.hostname === DEMO_HOST
  // MOBILE.md §9.7: the desktop's quiet handoff to the phone surface. The
  // phone answers at /?view=mobile; the link is an anchor, never a button and
  // never a redirect. One instance, mounted by width (see addPhoneHandoff).
  const HANDOFF_ID = 'odile-phone-handoff'
  const HANDOFF_CLASS = 'odile-phone-handoff'
  const HANDOFF_TEXT = 'Odile on your phone'
  const HANDOFF_ARROW = '→'
  const HANDOFF_HREF = '/?view=mobile'
  const HANDOFF_HEADER = 'header'
  const HANDOFF_ASIDE_FOOT = 'aside > div:last-child'
  const HANDOFF_WIDE = '(min-width: 1024px)'
  let themeFontGuard = false

  // True when this browser already holds an appearance: a global theme key or
  // a per-profile one. On a first visit both are absent and the Odile skin is
  // the default (see chooseDefaultSkin).
  function hasSavedAppearance() {
    try {
      if (localStorage.getItem(THEME_KEY)) {
        return true
      }
      const profiles = JSON.parse(localStorage.getItem(PROFILE_THEMES_KEY) || '{}')
      return Boolean(profiles && typeof profiles === 'object' && Object.keys(profiles).length)
    } catch (_) {
      // Storage unavailable (private mode / quota): treat it as a first visit.
      // The early guard only paints Odile's own palette, so it is harmless.
      return false
    }
  }

  // First visit: pick Odile, but never overwrite an appearance the owner has
  // already chosen (globally or per profile).
  function chooseDefaultSkin() {
    if (hasSavedAppearance()) {
      return
    }
    try {
      localStorage.setItem(THEME_KEY, 'odile')
      // The shell's pre-paint script reads these before the bundle runs; a
      // first visit should open on paper (BRAND.md §Palette --paper #EADFC4,
      // not the retired v0 paper), not a white frame that turns paper a
      // second later. applyTheme() keeps both keys fresh after this.
      localStorage.setItem('hermes-boot-background', '#EADFC4')
      localStorage.setItem('hermes-boot-color-scheme', 'light')
    } catch (_) {
      // Storage unavailable (private mode / quota): the gateway still offers
      // the skin in Appearance; nothing else depends on the key.
    }
  }

  // First visit: open Simple. The bundle encodes Advanced as the key's
  // absence, so "no value" cannot tell a browser that was never asked from one
  // whose owner chose Advanced. The marker makes the seed once per browser:
  // after this first write, switching to Advanced removes the key and the
  // marker keeps this script from putting it back on the next reload.
  function chooseDefaultMode() {
    try {
      if (localStorage.getItem(MODE_MARKER)) {
        return
      }
      localStorage.setItem(MODE_MARKER, '1')
      if (!localStorage.getItem(MODE_KEY)) {
        localStorage.setItem(MODE_KEY, MODE_DEFAULT)
      }
    } catch (_) {
      // Storage unavailable (private mode / quota): the bundle opens Advanced
      // and the Appearance picker still offers Simple; nothing else depends
      // on the key.
    }
  }

  // The empty chat's copy is the vendor's: a wordmark line and a rotating
  // sentence from `intro-copy.jsonl`. Odile's empty chat carries one sentence,
  // so the intro is hidden from its first paint (below), the wordmark line is
  // hidden, and the body paragraph is the sentence. On the demo host this
  // stands down: the demo chrome writes its own lede and the sheet keeps the
  // 32 px wordmark there, so the demo's empty state is left exactly as it was.
  function guardIntroCopy() {
    if (IS_DEMO_HOST) {
      return
    }
    if (!document.head) {
      return
    }
    const style = document.createElement('style')
    style.id = INTRO_STYLE
    style.textContent = INTRO + '{visibility:hidden !important}'
    document.head.appendChild(style)
    // A bundle that never renders the intro must not leave the empty chat
    // hidden: the sheet only ever covers the intro node.
    setTimeout(() => {
      const intro = document.querySelector(INTRO)
      if (!intro || intro.getAttribute('data-odile-intro') === '1') {
        style.remove()
      }
    }, 15000)
  }

  // True when the node is (or sits inside) the empty chat's intro. The app's
  // New session does not remount the intro: it re-texts the same paragraph, so
  // a text node change inside it has to be as visible to the observer as an
  // element insertion is.
  function insideIntro(node) {
    const host = node && (node.nodeType === 1 ? node : node.parentElement)
    return Boolean(host && typeof host.closest === 'function' && host.closest(INTRO))
  }

  function rewriteIntro() {
    if (IS_DEMO_HOST) {
      return
    }
    const intro = document.querySelector(INTRO)
    if (!intro) {
      return
    }
    const body = intro.querySelector(INTRO_BODY)
    if (!body) {
      return
    }
    // The app's New session re-texts this same marked paragraph in place, so
    // the mark outlives the sentence it certified: compare the text, not the
    // mark, and re-apply the role and the wordmark hide on every rewrite.
    for (const wordmark of intro.querySelectorAll(INTRO_WORDMARK)) {
      wordmark.style.setProperty('display', 'none', 'important')
    }
    if (body.textContent !== INTRO_SENTENCE) {
      body.textContent = INTRO_SENTENCE
      // The sheet's chat-prose role (BRAND.md §Typography: 16 px, --ink,
      // 1.6 leading, 0 tracking). The vendor paints this node as a 14 px
      // muted label (--ink at 54 %, 3.50:1 on --paper) with `tracking-tight`
      // (-0.4 px); the empty line is the invitation, so it takes the prose
      // role at full ink on paper (13.33:1). Inline !important because the
      // vendor's utility classes set all four properties.
      body.style.setProperty('font-size', '16px', 'important')
      body.style.setProperty('line-height', '1.6', 'important')
      body.style.setProperty('letter-spacing', 'normal', 'important')
      body.style.setProperty('color', '#1C1813', 'important')
      body.setAttribute('data-odile-intro', '1')
    }
    intro.setAttribute('data-odile-intro', '1')
    const style = document.getElementById(INTRO_STYLE)
    if (style) {
      style.remove()
    }
  }


  // First paint: until `gateway.ready` resolves a skin name against the
  // gateway registry, the bundle paints its own palette — a blue accent on the
  // sidebar labels and the connection state, about two seconds on a first
  // visit. Hold the settled values in an !important stylesheet so the first
  // frame is already Odile, then drop the sheet as soon as applyTheme() writes
  // its own inline `--theme-primary`. After that the owner's choice wins.
  function guardFirstPaint() {
    if (hasSavedAppearance()) {
      return
    }
    const root = document.documentElement
    if (!root || !document.head) {
      return
    }
    const style = document.createElement('style')
    style.id = EARLY_STYLE
    style.textContent =
      ':root{' +
      '--theme-primary:#1C1813 !important;' +
      '--theme-foreground:#1C1813 !important;' +
      '--theme-background-seed:#EADFC4 !important;' +
      '--theme-midground:#1C1813 !important}'
    document.head.appendChild(style)
    let observer = null
    let timer = 0
    const release = () => {
      // The bundle's own boot writes #0053fd before any skin resolves; that is
      // not a theme. Wait for the resolved value applyTheme() writes.
      const value = root.style.getPropertyValue('--theme-primary').trim()
      if (!value || value.toLowerCase() === '#0053fd') {
        return
      }
      style.remove()
      if (observer) {
        observer.disconnect()
      }
      clearTimeout(timer)
    }
    observer = new MutationObserver(release)
    observer.observe(root, { attributes: true, attributeFilter: ['style'] })
    // A skin that never resolves must not pin the palette forever.
    timer = setTimeout(() => {
      style.remove()
      observer.disconnect()
    }, 20000)
    release()
  }

  function isThemeFont(node) {
    return Boolean(node && node.nodeType === 1 && node.matches && node.matches(THEME_FONT))
  }

  function stripThemeFont(link) {
    link.removeAttribute('href')
    link.setAttribute('rel', 'alternate')
  }

  function stripThemeFonts() {
    for (const link of document.querySelectorAll(THEME_FONT)) {
      stripThemeFont(link)
      link.remove()
    }
  }

  function guardThemeFonts() {
    if (themeFontGuard || !document.head) {
      return
    }
    themeFontGuard = true
    const head = document.head
    const wrap = (name) => {
      const original = head[name]
      if (typeof original !== 'function') {
        return
      }
      head[name] = function (...nodes) {
        for (const node of nodes) {
          if (isThemeFont(node)) {
            stripThemeFont(node)
          }
        }
        return original.apply(this, nodes)
      }
    }
    for (const name of ['appendChild', 'insertBefore', 'replaceChild', 'append', 'prepend', 'replaceChildren']) {
      wrap(name)
    }
  }

  function hideNotice(region) {
    for (const card of region.children) {
      if (card.textContent && card.textContent.includes(NEEDLE)) {
        card.style.display = 'none'
      }
    }
  }

  function hideWaking() {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    let node
    while ((node = walker.nextNode())) {
      if (!node.nodeValue || !node.nodeValue.includes(WAKING)) {
        continue
      }
      const card = node.parentElement
      if (card && card.tagName === 'DIV' && card.classList.contains('font-mono')) {
        card.style.display = 'none'
      }
    }
  }

  function renameWordmark() {
    for (const wordmark of document.querySelectorAll(WORDMARK)) {
      if ((wordmark.textContent || '').trim() !== NAME) {
        wordmark.textContent = NAME
      }
      if (wordmark.getAttribute('aria-label') !== NAME) {
        wordmark.setAttribute('aria-label', NAME)
      }
    }
  }

  // The new-session composer rotates its prompt from a list that includes
  // "Give Hermes a task". The prompt lives in an attribute and is painted by
  // the bundle's `:empty::before`; a skin cannot reach either, so any value
  // that still names the vendor agent is renamed in place. The bundle may
  // rewrite the attribute when the composer remounts, which is why the
  // observer also watches these two attributes.
  function renamePlaceholders() {
    for (const node of document.querySelectorAll(PLACEHOLDER)) {
      for (const attr of PLACEHOLDER_ATTRS) {
        const value = node.getAttribute(attr)
        if (value && value.includes('Hermes')) {
          node.setAttribute(attr, value.split('Hermes').join(NAME))
        }
      }
    }
  }

  function renameTitle() {
    const current = document.title
    if (!current || current === NAME) {
      return
    }
    let next = current
    if (current === 'Hermes' || current === 'Hermes Agent') {
      next = NAME
    } else {
      for (const suffix of TITLE_SUFFIXES) {
        if (current.endsWith(suffix)) {
          next = current.slice(0, -suffix.length) + ' · ' + NAME
          break
        }
      }
    }
    if (next !== current) {
      document.title = next
    }
  }

  // About > Version & updates: after "Version <x.y.z>", add the credit line
  // BRAND.md asks for. The vendor hero "Hermes" stays: About is where the
  // open-source core is named.
  function addPoweredBy() {
    const hero = Array.from(document.querySelectorAll('h2')).find(
      (h) =>
        (h.textContent || '').trim() === 'Hermes' &&
        h.nextElementSibling &&
        /^Version\b/.test((h.nextElementSibling.textContent || '').trim())
    )
    if (!hero) {
      return
    }
    const host = hero.parentElement
    if (!host || host.querySelector('.odile-powered-by')) {
      return
    }
    const line = document.createElement('p')
    line.className = 'odile-powered-by'
    line.textContent = POWERED_BY
    hero.nextElementSibling.insertAdjacentElement('afterend', line)
  }

  // MOBILE.md §9.7: one quiet way from the desktop surface to the phone one.
  // The mount is chosen by width: at <=1023 the link appends to the fixed
  // `header` (the vendor header has no stable account selector across builds,
  // so its end is the only dependable slot); at >=1024 it goes into the
  // sidebar's footer column, just above the account row (the footer's last
  // child). A single element, moved between mounts on resize, so the two
  // widths never show it twice. The /m/ surface is the phone itself: it
  // returns before any DOM write there. A plain anchor: no cookie, no
  // click handler, no navigation this script performs.
  function addPhoneHandoff() {
    const path = location.pathname || ''
    if (path === '/m' || path.indexOf('/m/') === 0) {
      return
    }
    const wide =
      (typeof window.matchMedia === 'function' &&
        window.matchMedia(HANDOFF_WIDE).matches) ||
      window.innerWidth >= 1024
    const mount = document.querySelector(wide ? HANDOFF_ASIDE_FOOT : HANDOFF_HEADER)
    if (!mount) {
      return
    }
    let link = document.getElementById(HANDOFF_ID)
    if (!link) {
      link = document.createElement('a')
      link.id = HANDOFF_ID
      link.className = HANDOFF_CLASS
      link.setAttribute('href', HANDOFF_HREF)
      link.textContent = HANDOFF_TEXT
      link.appendChild(document.createTextNode(' '))
      const arrow = document.createElement('span')
      arrow.setAttribute('aria-hidden', 'true')
      arrow.textContent = HANDOFF_ARROW
      link.appendChild(arrow)
      // A quiet link, never a filled button: the 44 px target, 16 px ink and
      // nothing else. Inline because the vendor's anchor rules differ between
      // builds and this node may not be in the sheet.
      link.style.setProperty('min-height', '44px')
      link.style.setProperty('min-width', '44px')
      link.style.setProperty('display', 'inline-flex')
      link.style.setProperty('align-items', 'center')
      link.style.setProperty('font-size', '16px')
      link.style.setProperty('color', '#1C1813')
      link.style.setProperty('background', 'none')
      link.style.setProperty('border', 'none')
    }
    const kids = mount.children
    const at = Array.prototype.indexOf.call(kids, link)
    if (wide) {
      const last = kids[kids.length - 1] || null
      // Already directly above the account row? Then writing again would only
      // feed the observer its own mutation; stay still.
      if (link !== last && (at < 0 || at !== kids.length - 2)) {
        mount.insertBefore(link, last)
      }
    } else if (link.parentNode !== mount) {
      mount.appendChild(link)
    }
  }

  function scan() {
    const region = document.querySelector(REGION)
    if (region) {
      hideNotice(region)
    }
    hideWaking()
    rewriteIntro()
    renameWordmark()
    renamePlaceholders()
    renameTitle()
    addPoweredBy()
    addPhoneHandoff()
  }

  function touchesChrome(node) {
    if (!node || node.nodeType !== 1) {
      return false
    }
    if (typeof node.closest === 'function' && (node.closest(REGION) || node.closest(WORDMARK) || node.closest(INTRO))) {
      return true
    }
    if (
      typeof node.matches === 'function' &&
      (node.matches(REGION) || node.matches(WORDMARK) || node.matches(PLACEHOLDER) || node.matches(INTRO))
    ) {
      return true
    }
    // A re-rendered header or sidebar takes the handoff with it; treat either
    // as chrome so the observer's scan mounts the link again (one instance).
    if (
      typeof node.matches === 'function' &&
      (node.matches(HANDOFF_HEADER) || node.matches('aside'))
    ) {
      return true
    }
    if (node.textContent && (node.textContent.includes(WAKING) || node.textContent.includes('Version'))) {
      return true
    }
    return (
      typeof node.querySelector === 'function' &&
      Boolean(node.querySelector(REGION) || node.querySelector(WORDMARK) ||
              node.querySelector(PLACEHOLDER) || node.querySelector(INTRO) ||
              node.querySelector(HANDOFF_HEADER) || node.querySelector(HANDOFF_ASIDE_FOOT))
    )
  }

  function watchHead() {
    new MutationObserver(() => {
      renameTitle()
      stripThemeFonts()
    }).observe(document.head, {
      childList: true,
      subtree: true,
      characterData: true,
    })
  }

  function start() {
    scan()
    stripThemeFonts()
    // The handoff's mount is width-dependent; a resize must move the single
    // link, not leave it in the header at 1024 or add a second one.
    if (typeof window.addEventListener === 'function') {
      window.addEventListener('resize', addPhoneHandoff)
    }
    const observer = new MutationObserver((records) => {
      for (const record of records) {
        if (record.type === 'attributes') {
          // The composer rewrote its prompt; rename it before it paints.
          if (record.attributeName && PLACEHOLDER_ATTRS.includes(record.attributeName)) {
            renamePlaceholders()
          }
          continue
        }
        if (record.type === 'characterData') {
          const parent = record.target.parentElement
          // The wordmark's text and the empty chat's re-texted paragraph
          // (the app's New session writes vendor copy back into the same
          // node) are both text-node writes on a surface this script owns.
          if (parent && (parent.closest(WORDMARK) || insideIntro(parent))) {
            scan()
            return
          }
          continue
        }
        for (const node of record.addedNodes) {
          if (touchesChrome(node) || insideIntro(node)) {
            scan()
            return
          }
        }
      }
    })
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: PLACEHOLDER_ATTRS,
    })
  }

  guardFirstPaint()
  guardIntroCopy()
  chooseDefaultSkin()
  chooseDefaultMode()
  guardThemeFonts()
  watchHead()

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start, { once: true })
  } else {
    start()
  }
})()
