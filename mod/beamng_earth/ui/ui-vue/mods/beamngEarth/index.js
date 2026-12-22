import { lua } from "@/bridge"

// BeamNG.Earth: a tab of its own in the Pause Menu (the user, 2026-10-28: "its own tab in the pause menu like where
// BeamMP puts it ... and have each page listed in the menu on the side"): ui_pause_actions.registerModTab, then one
// side button per settings page (EarthSettingsPage.vue with that page; EarthSettingsSide.vue as the tab's second card).
// The same pages as a full page of their own (EarthSettings.vue, a route: the main menu). Lua side:
// lua/ge/extensions/beamngEarth/settings.lua.
//
// The world map (EarthMap.vue): a full-screen route of its own ("beamngEarthMap", opened by the
// map key (M, the pause menu Map, or a bound key) through beamngEarth_settings.toggleMap). No pause-menu button of its own
// (the user, 2026-10-16: "move the map out of the mods tab"; the stock Map entry opens it). The route follows ui/ui-vue/mods/README.md "Standalone routes"; any failure
// there is logged and leaves the settings tab alone.
const TAB_ID = "beamngEarth"
const MOD_ROOT = "/ui/ui-vue/mods/beamngEarth"
const MAP_SOURCE = "beamngEarth.routes"
// The mod loader may overlap async load/unload calls, including calls from different evaluated copies. Finish each
// operation before starting the next, and let only the latest loaded copy unregister our shared UI sources.
const LIFECYCLE = Symbol.for("beamngEarth.uiLifecycle")
// A load has no deadline: on a busy PC compiling the pages alone can take longer than any fixed time, and a level load
// holds every Lua reply for as long as it blocks the game's frames (2026-12-22: 89 s). A load still running after
// RELEASE_MS lets the game's mod loader go on (it awaits each mod in turn) and finishes on its own; it used to be ended
// there with an error, and started again from the beginning if a late reply came. Stuck for STUCK_MS: one error saying on what.
const RELEASE_MS = 30_000
const STUCK_MS = 300_000
// A Lua call without an answer is sent again after this long, then twice as long each time, LUA_SENDS times in all
// (registering the same thing twice only replaces it)
const LUA_RESEND_MS = 30_000
const LUA_SENDS = 4
const owner = {}
let serversTab = null
let pasteSupport = null
let menuTile = null
let stopLocalization = null
let stopLocaleLabels = null
// A newer request makes the running operation's wait pointless (#1302): the game's UI mod loader runs again on every
// UiModsChanged (BeamMP mounting/unmounting mods during a join) and awaits each mod's onUnload/onLoad in turn, so a load
// stuck on a Lua reply or import that never comes held the next unload/load, and the whole UI, until the timeout.
// A load no longer wanted (unloaded, or replaced by another load) and a running unload (another copy's: ours does not
// wait) give way at once and end quietly; the newer request redoes what is needed.
function supersede(lifecycle) {
  const running = lifecycle.running
  if (running && (running.label === "unload" || lifecycle.desired !== running.request)) {
    running.stop(new Error(`BeamNG.Earth: UI ${running.label} superseded`), true)
  }
}
// Our files gone (BeamMP unmounted this copy while the loader still lists it): a module request answered 404
function missingFile(e) {
  return /\b404\b/.test(String(e?.message ?? e))
}
function enqueue(label, operation) {
  const lifecycle = window[LIFECYCLE] ||= { queue: Promise.resolve(), owner: null }
  const request = { owner }
  if (label === "load") lifecycle.desired = request
  else if (lifecycle.desired?.owner === owner) lifecycle.desired = null
  supersede(lifecycle)
  let release
  const released = new Promise(resolve => { release = resolve })
  const result = lifecycle.queue.then(async () => {
    // superseded while queued: nothing to load
    if (label === "load" && lifecycle.desired !== request) return
    let expire
    const expired = new Promise((_, reject) => { expire = reject })
    const run = { active: true, expired, quiet: false, error: null, waitingFor: "", answers: [] }
    run.stop = (error, quiet) => {
      if (!run.active) return
      run.active = false
      run.error = error
      run.quiet = quiet
      expire(error)
    }
    const entry = { label, request, stop: run.stop }
    lifecycle.running = entry
    const started = Date.now()
    let slow = false
    const releaseTimer = setTimeout(() => {
      slow = true
      console.info(`BeamNG.Earth: UI ${label} still running after ${RELEASE_MS / 1000} s (waiting for ${run.waitingFor}); it goes on in the background`)
      release()
    }, RELEASE_MS)
    const stuckTimer = setTimeout(() =>
      console.error(`BeamNG.Earth: UI ${label} not finished after ${STUCK_MS / 1000} s, waiting for ${run.waitingFor}`), STUCK_MS)
    try {
      await Promise.race([operation(lifecycle, run), expired])
      if (slow) console.info(`BeamNG.Earth: UI ${label} finished after ${Math.round((Date.now() - started) / 1000)} s`)
    } catch (e) {
      if (!run.quiet) {
        if (slow) console.error(`BeamNG.Earth: UI ${label} failed`, e)     // (the loader no longer waits: nobody else logs it)
        throw e
      }
      if (run.gone) {
        console.warn(`BeamNG.Earth: UI ${label} ended: ${run.gone}`)
        // what this load registered before the missing file is rolled back now (its pages cannot open)
        if (label === "load" && lifecycle.owner === owner) {
          lifecycle.owner = null
          unloadUi()
        }
      }
    } finally {
      run.active = false
      clearTimeout(releaseTimer)
      clearTimeout(stuckTimer)
      if (lifecycle.running === entry) lifecycle.running = null
    }
  })
  lifecycle.queue = result.catch(() => {}) // a failed operation must not block later loads/cleanup
  return Promise.race([result, released])
}
function check(run) {
  if (!run.active) throw run.error
}
// Waits for an import. One at a time: the game's module graph (ui-vue/runtime/core/graph.js) can deadlock when two
// loads run at once and their imports form a cycle.
async function step(run, what, action) {
  check(run)
  run.waitingFor = what
  const pending = Promise.resolve(action())
  pending.catch(e => {
    // a file of ours is gone: the rest would fail the same way (or register pages that cannot open); end quietly
    if (missingFile(e) && run.active) {
      run.gone = String(e?.message ?? e)
      run.stop(new Error(`BeamNG.Earth: UI files not mounted (${run.gone})`), true)
    }
  })
  const result = await Promise.race([pending, run.expired])
  // Superseding does not cancel an import. Its late result must not resume stale UI work.
  check(run)
  return result
}
// Sends a Lua call now and returns its answer, which the load waits for only at its end (answered): the game runs the
// calls in the order sent, so nothing here needs an earlier answer, and a blocked game no longer holds up the imports.
// send() is called again for a resend, so it must send the state of that moment. Never rejects (undefined: no answer).
function ask(run, what, send) {
  check(run)
  const answer = new Promise(resolve => {
    let timer = null
    let sends = 0
    const finish = value => { clearTimeout(timer); resolve(value) }
    const attempt = () => {
      if (!run.active) return finish()
      if (sends === LUA_SENDS) {
        console.error(`BeamNG.Earth: no answer from the game to ${what}`)
        return finish()
      }
      sends += 1
      timer = setTimeout(attempt, LUA_RESEND_MS * 2 ** (sends - 1))
      const failed = e => {
        console.error(`BeamNG.Earth: ${what} failed`, e)
        finish()
      }
      try { Promise.resolve(send()).then(finish, failed) } catch (e) { failed(e) }
    }
    run.expired.catch(() => finish())
    attempt()
  })
  run.answers.push({ what, answer })
  return answer
}
async function answered(run) {
  for (const { what, answer } of run.answers) await step(run, `the game's answer to ${what}`, () => answer)
}
// The pages with a route of their own, in the order they load: each is registered as soon as it is compiled, the welcome
// (due when the level starts) and the map before the rest. (imported here, not at the top: a page that fails to compile
// must not cost the settings button or the other pages)
const PAGES = [
  {
    // the one-time welcome (settings.lua shows it once per WELCOME_VERSION in our level)
    file: "EarthWelcome.vue", load: () => import("./EarthWelcome.vue"),
    path: "/beamng-earth-welcome", name: "beamngEarthWelcome", backTarget: "play",
    title: ["welcome.welcomeToBeamNGEarth", "Welcome to BeamNG.Earth"],
  },
  {
    file: "EarthMap.vue", load: () => import("./EarthMap.vue"),
    path: "/beamng-earth-map", name: "beamngEarthMap", backTarget: "play",
    title: ["map.beamNGEarthMap", "BeamNG.Earth map"],
  },
  {
    // the full settings page (the user, 2026-10-28: "a whole separate page like how BeamMP's settings page is"):
    // the main menu's way in (beamngEarth_settings.openSettings); in a level the pause menu's tab has the same pages
    file: "EarthSettings.vue", load: () => import("./EarthSettings.vue"),
    path: "/beamng-earth-settings", name: "beamngEarthSettings", backTarget: "menu",
    title: ["menu.settingsRoute", "BeamNG.Earth settings"],
  },
  {
    // the 3D map screen (map3d.lua: transparent over the game, the orbit camera behind it)
    file: "EarthMap3d.vue", load: () => import("./EarthMap3d.vue"),
    path: "/beamng-earth-map3d", name: "beamngEarthMap3d", backTarget: "play",
    title: ["menu.map3dRoute", "BeamNG.Earth 3D map"],
  },
]

function toLuaRoutes(records) {
  return records.map(record => ({ name: record.name, path: record.path, meta: record.meta }))
}

// The pause menu's BeamNG.Earth tab: the tab first (its buttons need it), then a side button per settings page
async function registerPauseTab(run) {
  try {
    const store = await step(run, "earthSettingsStore.js", () => import("./earthSettingsStore.js"))
    stopLocalization?.()
    stopLocalization = store.startLocalization()
    await step(run, "the language files", store.readyLocalization)
    ask(run, "the pause menu tab", () => lua.extensions.ui_pause_actions.registerModTab({
      id: TAB_ID,
      label: "BeamNG.Earth",
      icon: "globe",
      card2ComponentName: `${MOD_ROOT}/EarthSettingsSide.vue`,
    }))
    function pageButton(page, i) {
      return {
        id: store.pageId(page.name, i),
        tabId: TAB_ID,
        label: store.pageLabel(page),
        icon: store.PAGE_ICONS[page.name] || "cogOutline",
        componentName: `${MOD_ROOT}/EarthSettingsPage.vue`,
        props: { page: page.name },
      }
    }
    const labels = new Map()
    for (const [i, page] of store.settingsSchema.entries()) {
      ask(run, `the pause menu button ${page.name}`, () => {
        const button = pageButton(page, i)
        labels.set(button.id, button.label)
        return lua.extensions.ui_pause_actions.registerModButton(button)
      })
    }
    function refreshLabels() {
      for (const [i, page] of store.settingsSchema.entries()) {
        const button = pageButton(page, i)
        if (labels.get(button.id) === button.label) continue
        labels.set(button.id, button.label)
        lua.extensions.ui_pause_actions.registerModButton(button).catch(error =>
          console.warn("BeamNG.Earth: could not update pause button label", error))
      }
      menuTile?.refreshTileLanguage?.()
      serversTab?.refreshLanguage?.()
    }
    stopLocaleLabels?.()
    stopLocaleLabels = store.watchLocale(refreshLabels)
    return store.translateUI
  } catch (e) {
    if (!run.active) throw e
    console.error("BeamNG.Earth: pause menu tab failed", e)
  }
}

async function registerPages(run, translate = (_key, fallback) => fallback) {
  check(run)
  if (!window.bngRoutes || !lua.extensions.ui_router_routeManager) return
  const routes = []
  let taken = []          // the last list the game accepted: a refused one leaves it as it was
  let refused = false
  const showInUi = list => window.bngRoutes.add([{ path: MAP_SOURCE, routes: list }])
  // Every answer, also a late one to a call sent twice. After a refusal the UI has exactly the game's pages: a route only
  // the game knows would open a "not found" page.
  function answer(list, result) {
    if (!run.active) return
    if (!result || result.success) taken = list
    else if (!refused) {
      refused = true
      console.error("BeamNG.Earth: page routes not registered", result.errors)
    }
    if (!refused) return
    routes.splice(0, routes.length, ...taken)
    if (taken.length) return showInUi(taken)
    window.bngRoutes.remove([MAP_SOURCE])
    // (the game may still have the routes of the copy this one replaces)
    return lua.extensions.ui_router_routeManager.unregisterModRoutes(MAP_SOURCE, { fallbackRoute: "play" })
  }
  for (const page of PAGES) {
    try {
      const component = (await step(run, page.file, page.load)).default
      if (refused) return
      const title = translate(...page.title)
      routes.push({ path: page.path, name: page.name, component,
        // ("—": the language files are not read yet)
        meta: { luaRoute: { title: title && title !== "—" ? title : page.title[1], backTarget: page.backTarget } } })
      // both sides replace what this source had: the list so far, the Vue side first
      try { showInUi([...routes]) } catch (e) {
        // a page the UI does not take is not the game's either; the others back (add() drops them before it fails)
        routes.pop()
        showInUi([...routes])
        throw e
      }
      ask(run, `the routes up to ${page.name}`, () => {
        const list = [...routes]
        return Promise.resolve(lua.extensions.ui_router_routeManager.registerModRoutes(MAP_SOURCE, toLuaRoutes(list)))
          .then(result => answer(list, result))
      })
    } catch (e) {
      if (!run.active) throw e
      console.error(`BeamNG.Earth: page ${page.file} failed`, e)
    }
  }
}

async function loadUi(run) {
  // (an older version's button in the shared Mods tab has the first page's id: registering that page moves it to our tab.
  // Never removed here: a removal sent again after a slow start ran after the registration and took the page away)
  const translate = await registerPauseTab(run)
  check(run)
  // Ctrl+V in the mod's text boxes, through the engine's clipboard (paste.js: the game's browser has none of its own)
  try {
    const paste = await step(run, "paste.js", () => import("./paste.js"))
    paste.installPaste()
    pasteSupport = paste           // (removed through this at unload: no import then, our files may be gone)
  } catch (e) { if (!run.active) throw e; console.error("BeamNG.Earth: paste support failed", e) }
  // tell the mod the page exists: its imgui window becomes a compact HUD (settings.lua)
  if (window.bngApi && window.bngApi.engineLua) {
    window.bngApi.engineLua("if beamngEarth_settings then beamngEarth_settings.setPageExists(true) end")
  }
  // an older version's map button, if this UI session still has one
  ask(run, "the old map button's removal", () => lua.extensions.ui_pause_actions.unregisterModButton("beamngEarth-map"))
  await registerPages(run, translate)
  // the BeamNG.Earth servers tab in BeamMP's server browser (earthServers.js); its failure costs nothing else
  try {
    serversTab = await step(run, "earthServers.js", () => import("./earthServers.js"))
    serversTab.start()
  } catch (e) {
    if (!run.active) throw e
    console.error("BeamNG.Earth: servers tab failed", e)
  }
  // BeamNG.Earth's tile in Quick-Start's place on the main menu (mainMenuTile.js); its failure costs nothing else
  try {
    menuTile = await step(run, "mainMenuTile.js", () => import("./mainMenuTile.js"))
    menuTile.startTile(undefined, translate)
  } catch (e) {
    if (!run.active) throw e
    console.error("BeamNG.Earth: main menu tile failed", e)
  }
  await answered(run)
}

function stopLocalizationWatchers() {
  stopLocaleLabels?.()
  stopLocalization?.()
  stopLocaleLabels = stopLocalization = null
}

function unloadUi() {
  stopLocalizationWatchers()
  try { serversTab?.stop() } catch (e) { /* never started */ }
  serversTab = null
  try { menuTile?.stopTile() } catch (e) { /* never started */ }
  menuTile = null
  try { pasteSupport?.removePaste() } catch (e) { /* never installed */ }
  pasteSupport = null
  // The Lua removals are sent, their answers not awaited: a busy game would hold up the reload that follows, and that
  // load's registrations are sent, so run, after these.
  try {
    if (window.bngRoutes) window.bngRoutes.remove([MAP_SOURCE])
  } catch (e) { console.error("BeamNG.Earth: map unload failed", e) }
  if (window.bngApi && window.bngApi.engineLua) {
    window.bngApi.engineLua("if beamngEarth_settings then beamngEarth_settings.setPageExists(false) end")
  }
  const removed = (what, send) => {
    const failed = e => console.error(`BeamNG.Earth: ${what} unload failed`, e)
    try { Promise.resolve(send()).catch(failed) } catch (e) { failed(e) }
  }
  removed("pause menu", () => lua.extensions.ui_pause_actions.unregisterModTab(TAB_ID))
  if (lua.extensions.ui_router_routeManager) {
    removed("map", () => lua.extensions.ui_router_routeManager.unregisterModRoutes(MAP_SOURCE, { fallbackRoute: "play" }))
  }
}

export function onLoad() {
  return enqueue("load", async (lifecycle, run) => {
    // Retire the old browser before any awaited setup: a replacement that is slow or fails must not leave it alive.
    const previousBrowser = window[Symbol.for("beamngEarth.servers")]
    if (typeof previousBrowser === "function") previousBrowser()
    lifecycle.stopLocalizationWatchers?.()
    lifecycle.stopLocalizationWatchers = stopLocalizationWatchers
    lifecycle.owner = owner
    await loadUi(run)
  })
}

export function onUnload() {
  return enqueue("unload", async lifecycle => {
    if (lifecycle.owner !== owner) return
    lifecycle.owner = null
    lifecycle.stopLocalizationWatchers = null
    unloadUi()
  })
}
