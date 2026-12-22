// node mod/tests/test_ui_lifecycle.mjs: the UI entry point's load/unload (ui-vue/mods/beamngEarth/index.js) when its
// files go away or a Lua reply never comes (#1302). The game's UI mod loader (ui-vue/src/services/uiMods/manager.js)
// awaits each mod's onUnload/onLoad, one mod after another, and runs again on every UiModsChanged (BeamMP mounting and
// unmounting mods during a join): a load stuck behind a missing reply held the next unload/load, and with them the whole
// UI, until the 30 s lifecycle timeout. A superseded operation now gives way at once, a missing file ends the load, and
// unloading imports nothing (its modules may be unmounted).
// On a busy PC a load takes longer than any deadline (2026-12-22): it is not ended or started again, only the loader
// stops waiting for it (cases 5, 7-11, 13, 14).
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { fileURLToPath } from "node:url"

const SRC = process.env.UI_INDEX_JS   // (another version of index.js to check, e.g. a release's)
  || fileURLToPath(new URL("../beamng_earth/ui/ui-vue/mods/beamngEarth/index.js", import.meta.url))
const only = process.env.ONLY ? new Set(process.env.ONLY.split(",").map(Number)) : null
const run = n => !only || only.has(n)
const TIMEOUT_MS = 30_000      // (when the loader stops waiting; the cases that wait for it use SHORT_MS)
const SHORT_MS = 400
const RESEND_MS = 100          // (a Lua call without an answer is sent again, shortened from 30 s)
const QUICK_MS = 5_000         // "at once": well under the timeout, and more than a busy PC's stalls (2.5 s seen)

// The entry point with its imports routed to the test: "@/bridge" -> a stub `lua`, import("./x") -> H.imp("./x")
const source = readFileSync(SRC, "utf8")
  .replace(/^import \{ lua \} from "@\/bridge"$/m, "const { lua } = globalThis.__H")
  .replace(/(LIFECYCLE_TIMEOUT_MS|RELEASE_MS) = 30_000/, "$1 = globalThis.__H.releaseMs")     // (the first: versions before 2026-12-22)
  .replace(/LUA_RESEND_MS = 30_000/, "LUA_RESEND_MS = globalThis.__H.resendMs")
  .replace(/\bimport\(/g, "globalThis.__H.imp(")
assert.ok(source.includes("globalThis.__H.imp(") && source.includes("= globalThis.__H.releaseMs"), "index.js rewritten for the test")
// (the pages' real button ids: the first one is also the old Mods-tab button's, which made-up ids here hid)
const STORE = readFileSync(fileURLToPath(new URL("../beamng_earth/ui/ui-vue/mods/beamngEarth/earthSettingsStore.js", import.meta.url)), "utf8")
const pageId = new Function(`return ${STORE.match(/^export const pageId = (.*)$/m)[1]}`)()
let copies = 0
async function evaluatedCopy() {      // a fresh evaluation, as the game's loader does on each reload
  copies += 1
  return import("data:text/javascript," + encodeURIComponent(source + `\n// copy ${copies}`))
}

const never = () => new Promise(() => {})
const ok = v => Promise.resolve(v)
const missing = path => Promise.reject(new Error(`404 /ui/ui-vue/mods/beamngEarth/${path.slice(2)}`))

// One scenario's world: window, the Lua bridge (each call recorded; replies chosen per function), the module files
function world({ replies = {}, files = {} } = {}) {
  const calls = []
  const imports = []
  const servers = { started: 0, stopped: 0 }
  const paste = { installed: 0, removed: 0 }
  const localization = { started: 0, stopped: 0, watched: 0, unwatched: 0 }
  const modules = {
    "./earthSettingsStore.js": () => ok({ settingsSchema: ["Graphics", "World", "Air traffic"].map(name => ({ name })), pageId,
                                          PAGE_ICONS: {}, pageLabel: page => page.name,
                                          startLocalization() { localization.started++; return () => localization.stopped++ },
                                          readyLocalization: () => ok(),
                                          watchLocale() { localization.watched++; return () => localization.unwatched++ } }),
    "./paste.js": () => ok({ installPaste() { paste.installed += 1 }, removePaste() { paste.removed += 1 } }),
    "./EarthMap.vue": () => ok({ default: {} }),
    "./EarthWelcome.vue": () => ok({ default: {} }),
    "./EarthSettings.vue": () => ok({ default: {} }),
    "./EarthMap3d.vue": () => ok({ default: {} }),
    "./earthServers.js": () => ok({ start() { servers.started += 1 }, stop() { servers.stopped += 1 } }),
    "./mainMenuTile.js": () => ok({ startTile() {}, stopTile() {} }),
    ...files,
  }
  const ext = name => new Proxy({}, { get: (_, fn) => (...args) => {
    calls.push(`${name}.${String(fn)}`)
    const r = replies[`${name}.${String(fn)}`]
    return r ? r(...args) : ok({ success: true })
  } })
  globalThis.window = {
    bngRoutes: { added: 0, removed: 0, add() { this.added += 1 }, remove() { this.removed += 1 } },
    bngApi: { engineLua(cmd) { calls.push(`engineLua ${cmd}`) } },
  }
  globalThis.__H = {
    lua: { extensions: new Proxy({}, { get: (_, name) => ext(String(name)) }) },
    imp: path => { imports.push(path); return (modules[path] || (() => missing(path)))() },
    resendMs: 30_000,
    releaseMs: TIMEOUT_MS,
  }
  return { calls, imports, servers, paste, localization }
}

async function timed(promise) {
  const t0 = Date.now()
  let error = null
  try { await promise } catch (e) { error = e }
  return { ms: Date.now() - t0, error }
}

// What the load says in the game's log while fn runs
async function logged(fn) {
  const out = { error: [], warn: [], info: [] }
  const kept = {}
  for (const k of Object.keys(out)) {
    kept[k] = console[k]
    console[k] = (...args) => out[k].push(args.map(a => a?.message ?? String(a)).join(" "))
  }
  try { await fn(out) } finally { Object.assign(console, kept) }
  return out
}
const wait = ms => new Promise(r => setTimeout(r, ms))
async function until(cond, ms, what) {
  const t0 = Date.now()
  while (!cond()) {
    assert.ok(Date.now() - t0 < ms, `${what}: not within ${ms} ms`)
    await wait(10)
  }
}
const PAGES = ["beamngEarthMap", "beamngEarthMap3d", "beamngEarthSettings", "beamngEarthWelcome"]
const names = routes => routes.map(r => r.name).sort()

// 1. normal load and unload: everything registered, then removed; unloading imports nothing
if (run(1)) {
  const w = world()
  const ui = await evaluatedCopy()
  const load = await timed(ui.onLoad())
  assert.equal(load.error, null)
  assert.ok(w.calls.includes("ui_pause_actions.registerModTab"), "pause tab registered")
  assert.ok(w.calls.includes("ui_router_routeManager.registerModRoutes"), "map routes registered")
  assert.equal(w.servers.started, 1)
  assert.equal(w.paste.installed, 1)
  const before = w.imports.length
  const unload = await timed(ui.onUnload())
  assert.equal(unload.error, null)
  assert.ok(w.calls.includes("ui_pause_actions.unregisterModTab"), "pause tab removed")
  assert.ok(w.calls.includes("ui_router_routeManager.unregisterModRoutes"), "map routes removed")
  assert.equal(w.servers.stopped, 1, "servers tab stopped")
  assert.equal(w.paste.removed, 1, "paste removed")
  assert.deepEqual(w.localization, { started: 1, stopped: 1, watched: 1, unwatched: 1 })
  assert.equal(w.imports.length, before, "unloading imports nothing (its files may be unmounted)")
}

// A newly evaluated copy can load before the game calls the previous copy's onUnload.
if (run(12)) {
  const w = world()
  const a = await evaluatedCopy()
  const b = await evaluatedCopy()
  await a.onLoad()
  await b.onLoad()
  await a.onUnload()
  assert.deepEqual(w.localization, { started: 2, stopped: 1, watched: 2, unwatched: 1 })
  await b.onUnload()
  assert.deepEqual(w.localization, { started: 2, stopped: 2, watched: 2, unwatched: 2 })
}

// 2. the loader's reload (UiModsChanged) while our load waits on a Lua reply that never comes: the unload of the same
// copy gives way at once instead of after the timeout, and the load ends without an error for the loader to log
if (run(2)) {
  const w = world({ replies: { "ui_pause_actions.registerModTab": never } })
  const ui = await evaluatedCopy()
  const loading = timed(ui.onLoad())
  await new Promise(r => setTimeout(r, 20))
  const unload = await timed(ui.onUnload())
  assert.ok(unload.ms < QUICK_MS, `unload behind a stuck load: ${unload.ms} ms (timeout ${TIMEOUT_MS} ms)`)
  assert.equal(unload.error, null)
  assert.ok(w.calls.includes("ui_pause_actions.unregisterModTab"), "the stuck load's registrations cleaned up")
  const load = await loading
  assert.ok(load.ms < QUICK_MS + 50, `the superseded load ended: ${load.ms} ms`)
  assert.equal(load.error, null, "a superseded load is not an error")
}

// 3. a stuck load of one evaluated copy and the next copy's load (the server's copy replacing the player's): the new
// load starts at once and finishes
if (run(3)) {
  let sent = []
  const stuck = { "ui_pause_actions.registerModTab": never, "ui_router_routeManager.registerModRoutes": (_source, routes) => {
    sent.push(names(routes))
    return ok({ success: true })
  } }
  let mapFile = never              // (the old copy: stuck on a file too, its other pages not registered yet)
  const w = world({ replies: stuck, files: { "./EarthMap.vue": () => mapFile() } })
  const a = await evaluatedCopy()
  const loadingA = timed(a.onLoad())
  await new Promise(r => setTimeout(r, 20))
  delete stuck["ui_pause_actions.registerModTab"]
  sent = []
  mapFile = () => ok({ default: {} })
  const b = await evaluatedCopy()
  const loadB = await timed(b.onLoad())
  assert.ok(loadB.ms < QUICK_MS, `the next copy's load behind a stuck one: ${loadB.ms} ms`)
  assert.equal(loadB.error, null)
  const loadA = await loadingA
  assert.equal(loadA.error, null)
  assert.ok(sent.length > 0 && sent.at(-1).length === PAGES.length, "the new copy registered every page")
  // the old copy's unload afterwards (the loader drops it): leaves the new copy's registrations alone
  const n = w.calls.length
  await a.onUnload()
  assert.equal(w.calls.length, n, "the replaced copy's unload removes nothing of the new copy's")
}

// 4. our files unmounted (BeamMP switched our copy off, the loader still lists it): the load ends at the first missing
// file, quickly and quietly, without registering pages whose files are gone; unloading needs no file
if (run(4)) {
  const w = world({ files: { "./earthSettingsStore.js": () => missing("./earthSettingsStore.js") } })
  const ui = await evaluatedCopy()
  const load = await timed(ui.onLoad())
  assert.ok(load.ms < QUICK_MS, `load with the files gone: ${load.ms} ms`)
  assert.equal(load.error, null, "files gone: no error for the loader to log")
  assert.ok(!w.calls.includes("ui_pause_actions.registerModTab"), "no pause tab whose pages are gone")
  assert.ok(!w.calls.includes("ui_router_routeManager.registerModRoutes"), "no routes whose pages are gone")
  assert.equal(w.servers.started, 0, "no servers tab")
  const before = w.imports.length
  const unload = await timed(ui.onUnload())
  assert.ok(unload.ms < QUICK_MS && unload.error === null, `unload: ${unload.ms} ms`)
  assert.equal(w.imports.length, before, "unloading imports nothing")
}

// 5. a Lua reply that never comes with nothing else queued: the loader stops waiting after the time, without an error;
// the pages are registered all the same, and the call left without an answer is named in the log once
if (run(5)) {
  const sent = []
  const w = world({ replies: { "ui_pause_actions.registerModTab": never,
                               "ui_router_routeManager.registerModRoutes": (_s, r) => { sent.push(names(r)); return ok({ success: true }) } } })
  Object.assign(globalThis.__H, { resendMs: RESEND_MS, releaseMs: SHORT_MS })
  const ui = await evaluatedCopy()
  const log = await logged(async out => {
    const load = await timed(ui.onLoad())
    assert.ok(load.ms >= SHORT_MS - 50 && load.ms < SHORT_MS + QUICK_MS, `the loader waits no longer: ${load.ms} ms`)
    assert.equal(load.error, null, "no error for the loader to log")
    assert.deepEqual(sent.at(-1), PAGES, "every page registered")
    assert.equal(w.servers.started, 1, "the rest of the load done")
    await until(() => out.error.length > 0, 20_000, "the unanswered call named")
  })
  assert.equal(w.calls.filter(c => c === "ui_pause_actions.registerModTab").length, 4, "sent four times, not for ever")
  assert.equal(log.error.length, 1)
  assert.match(log.error[0], /no answer.*pause menu tab/)
}

// 6. our files unmounted part way through the load (Codex review): what the load had registered so far (pause tab and
// buttons, paste listeners, routes, the page-exists flag) is rolled back before onLoad resolves
const rolledBack = (w, what) => {
  assert.ok(w.calls.includes("ui_pause_actions.unregisterModTab"), `${what}: pause tab removed`)
  assert.ok(w.calls.includes("ui_router_routeManager.unregisterModRoutes"), `${what}: routes removed`)
  assert.ok(w.calls.some(c => c.includes("setPageExists(false)")), `${what}: page-exists flag cleared`)
  assert.ok(globalThis.window.bngRoutes.removed >= 1, `${what}: UI routes removed`)
}
if (run(6)) {
  // after the pause tab: paste.js gone
  let w = world({ files: { "./paste.js": () => missing("./paste.js") } })
  let ui = await evaluatedCopy()
  let load = await timed(ui.onLoad())
  assert.ok(load.ms < QUICK_MS && load.error === null, `paste.js gone: ${load.ms} ms, ${load.error}`)
  assert.ok(w.calls.includes("ui_pause_actions.registerModButton"), "(the tab and buttons were registered first)")
  rolledBack(w, "paste.js gone")
  // after the routes: earthServers.js gone
  w = world({ files: { "./earthServers.js": () => missing("./earthServers.js") } })
  ui = await evaluatedCopy()
  load = await timed(ui.onLoad())
  assert.ok(load.ms < QUICK_MS && load.error === null, `earthServers.js gone: ${load.ms} ms, ${load.error}`)
  assert.ok(w.calls.includes("ui_router_routeManager.registerModRoutes"), "(the routes were registered first)")
  rolledBack(w, "earthServers.js gone")
  assert.equal(w.paste.removed, 1, "paste listeners removed")
  // the loader's unload afterwards: nothing left to remove, nothing imported
  const n = w.calls.length, before = w.imports.length
  const unload = await timed(ui.onUnload())
  assert.ok(unload.error === null && w.calls.length === n && w.imports.length === before, "unload afterwards: nothing more")
  // a rollback whose Lua replies never come still ends (no 30 s wait)
  w = world({ files: { "./earthServers.js": () => missing("./earthServers.js") },
              replies: { "ui_pause_actions.unregisterModTab": never } })
  ui = await evaluatedCopy()
  load = await timed(ui.onLoad())
  assert.ok(load.error === null && load.ms < TIMEOUT_MS, `rollback with a missing reply: ${load.ms} ms`)
}

// 7. a level load blocks the game for longer than the loader waits: every Lua answer comes late (beamng.1.log, 2026-12-22).
// The pages compile meanwhile, their registrations are sent, nothing is ended, started again or logged as an error.
if (run(7)) {
  let answer
  const unblocked = new Promise(r => { answer = r })
  const sent = []
  const late = () => unblocked.then(() => ({ success: true }))
  const w = world({ replies: {
    "ui_pause_actions.registerModTab": late, "ui_pause_actions.registerModButton": late, "ui_pause_actions.unregisterModButton": late,
    "ui_router_routeManager.registerModRoutes": (_s, r) => { sent.push(names(r)); return late() } } })
  globalThis.__H.releaseMs = SHORT_MS
  const ui = await evaluatedCopy()
  const log = await logged(async out => {
    const loading = timed(ui.onLoad())
    await until(() => sent.at(-1)?.length === PAGES.length, QUICK_MS, "routes sent while the game is blocked")
    assert.ok(w.calls.includes("ui_pause_actions.registerModButton"), "buttons sent while the game is blocked")
    assert.deepEqual(sent.at(-1), PAGES)
    const load = await loading
    assert.equal(load.error, null, "a slow start is not an error")
    answer()
    await until(() => out.info.some(l => /finished after/.test(l)), QUICK_MS, "the late finish in the log")
  })
  assert.deepEqual(log.error, [], "no error in the log")
  assert.equal(w.imports.filter(p => p === "./EarthMap.vue").length, 1, "not started again")
  assert.equal(w.servers.started, 1)
}

// 8. the pages take longer to compile than the loader waits (beamng.3.log: 30 s passed with the game running): each is
// usable as soon as it is compiled, and the last ones come without anything asking for them again
if (run(8)) {
  const sent = []
  let compiled
  const w = world({ replies: { "ui_router_routeManager.registerModRoutes": (_s, r) => { sent.push(names(r)); return ok({ success: true }) } },
                    files: { "./EarthMap.vue": () => new Promise(r => { compiled = () => r({ default: {} }) }) } })
  globalThis.__H.releaseMs = SHORT_MS
  const ui = await evaluatedCopy()
  const log = await logged(async () => {
    const load = await timed(ui.onLoad())
    assert.equal(load.error, null)
    assert.deepEqual(sent.at(-1), ["beamngEarthWelcome"], "the welcome page is there before the map is compiled")
    compiled()
    await until(() => w.servers.started === 1, QUICK_MS, "the rest of the load")
  })
  assert.deepEqual(sent.at(-1), PAGES, "every page registered in the end")
  assert.deepEqual(log.error, [])
  assert.equal(w.imports.filter(p => p === "./EarthMap.vue").length, 1)
  await ui.onUnload()
}

// 9. calls lost on the way (no answer, ever): sent again, and a resend carries the full list of pages, not the old one
if (run(9)) {
  const sent = []
  let tabs = 0
  world({ replies: {
    "ui_pause_actions.registerModTab": () => ++tabs === 1 ? never() : ok({ success: true }),
    "ui_router_routeManager.registerModRoutes": (_s, r) => { sent.push(names(r)); return sent.length <= 4 ? never() : ok({ success: true }) } } })
  globalThis.__H.resendMs = RESEND_MS
  const ui = await evaluatedCopy()
  const log = await logged(async () => {
    const load = await timed(ui.onLoad())
    assert.equal(load.error, null)
    assert.ok(load.ms >= RESEND_MS - 20 && load.ms < TIMEOUT_MS, `answered after the resend: ${load.ms} ms`)
  })
  assert.equal(tabs, 2)
  assert.ok(sent.length > 4 && sent.slice(4).every(r => r.length === PAGES.length), "resends carry every page")
  assert.deepEqual(log.error, [])
}

// 10. one import at a time: the game's module graph can deadlock on two loads whose imports form a cycle
if (run(10)) {
  let running = 0, most = 0
  const file = value => async () => { running++; most = Math.max(most, running); await wait(5); running--; return value }
  const w = world({ files: Object.fromEntries(["Map", "Welcome", "Settings", "Map3d"].map(n => [`./Earth${n}.vue`, file({ default: {} })])) })
  const ui = await evaluatedCopy()
  await ui.onLoad()
  assert.equal(most, 1)
  assert.equal(w.servers.started, 1)
}

// 11. a page that does not compile costs only itself
if (run(11)) {
  const sent = []
  world({ replies: { "ui_router_routeManager.registerModRoutes": (_s, r) => { sent.push(names(r)); return ok({ success: true }) } },
          files: { "./EarthMap3d.vue": () => Promise.reject(new Error("does not compile")) } })
  const ui = await evaluatedCopy()
  const log = await logged(async () => assert.equal((await timed(ui.onLoad())).error, null))
  assert.deepEqual(sent.at(-1), PAGES.filter(n => n !== "beamngEarthMap3d"))
  assert.equal(log.error.length, 1)
}

// 13. unloaded while still loading in the background (a BeamMP join): it stops there, and registers nothing afterwards
if (run(13)) {
  let compiled
  const w = world({ files: { "./EarthMap.vue": () => new Promise(r => { compiled = () => r({ default: {} }) }) } })
  globalThis.__H.releaseMs = SHORT_MS
  const ui = await evaluatedCopy()
  await logged(async () => { assert.equal((await timed(ui.onLoad())).error, null) })
  const unload = await timed(ui.onUnload())
  assert.ok(unload.ms < QUICK_MS && unload.error === null)
  const n = w.calls.length
  compiled()
  await wait(50)
  assert.equal(w.calls.length, n, "nothing registered after the unload")
  assert.equal(w.servers.started, 0)
}

// 14. unloading does not wait for a blocked game: the reload behind it starts at once
if (run(14)) {
  const w = world({ replies: { "ui_pause_actions.unregisterModTab": never, "ui_router_routeManager.unregisterModRoutes": never } })
  const ui = await evaluatedCopy()
  await ui.onLoad()
  const unload = await timed(ui.onUnload())
  assert.ok(unload.ms < QUICK_MS && unload.error === null, `unload with a blocked game: ${unload.ms} ms`)
  assert.ok(w.calls.includes("ui_router_routeManager.unregisterModRoutes"), "the removals are sent")
}

// 15. the game blocked for longer than the resend time, with the pause menu's rules (lua/ge/extensions/ui/pause/actions.lua:
// a button registered under another tab moves there): every page's button is there afterwards, wherever the block falls
// and whatever is sent twice, also when an older version's button is still in the shared Mods tab
if (run(15)) {
  for (const [storeMs, blockedMs] of [[10, 50], [50, 125], [80, 160], [10, 350]]) {
    const tabs = new Map([["mods", ["beamngEarth-settings"]]])
    const buttons = new Map([["beamngEarth-settings", "mods"]])
    const drop = id => { const t = buttons.get(id); buttons.delete(id); if (t) tabs.set(t, tabs.get(t).filter(b => b !== id)) }
    const game = {
      registerModTab: tab => { if (!tabs.has(tab.id)) tabs.set(tab.id, []) },
      registerModButton: b => { if (buttons.get(b.id) !== b.tabId) { drop(b.id); buttons.set(b.id, b.tabId); tabs.get(b.tabId).push(b.id) } },
      unregisterModButton: drop,
    }
    let blocked = true
    const queue = []
    const replies = Object.fromEntries(Object.entries(game).map(([name, act]) => [`ui_pause_actions.${name}`, (...args) =>
      new Promise(resolve => {
        const exec = () => { act(...args); resolve({ success: true }) }
        if (blocked) queue.push(exec); else exec()
      })]))
    const w = world({ replies })
    const store = await globalThis.__H.imp("./earthSettingsStore.js")
    const imp = globalThis.__H.imp
    globalThis.__H.imp = path => path === "./earthSettingsStore.js" ? wait(storeMs).then(() => store) : imp(path)
    globalThis.__H.resendMs = RESEND_MS
    const ui = await evaluatedCopy()
    const loading = timed(ui.onLoad())
    await wait(blockedMs)
    blocked = false
    while (queue.length) queue.shift()()
    assert.equal((await loading).error, null)
    await wait(RESEND_MS)
    assert.deepEqual(tabs.get("beamngEarth"), ["beamngEarth-settings", "beamngEarth-settings-world", "beamngEarth-settings-air-traffic"],
      `every page's button after a block of ${blockedMs} ms (store after ${storeMs} ms)`)
    assert.deepEqual(tabs.get("mods"), [], "the old button is gone from the Mods tab")
    assert.equal(w.servers.started, 1)
  }
}

// 16. the game refuses a list of routes: it keeps the last list it took (runtimeRouteRegistry.lua), so the UI must have
// exactly those pages too, or the map key navigates to a "not found" page
if (run(16)) {
  const router = (accepts, before = []) => {
    const state = { game: before, ui: [] }
    const w = world({ replies: {
      "ui_router_routeManager.registerModRoutes": (_s, r) => {
        const taken = accepts(names(r))
        if (taken) state.game = names(r)
        return wait(5).then(() => taken ? { success: true } : { success: false, errors: ["refused"] })
      },
      "ui_router_routeManager.unregisterModRoutes": () => { state.game = []; return ok({ success: true }) },
    } })
    window.bngRoutes.add = entries => { state.ui = names(entries[0].routes) }
    window.bngRoutes.remove = () => { state.ui = [] }
    return Object.assign(state, { w })
  }
  const load = async () => {
    const ui = await evaluatedCopy()
    const log = await logged(async () => { assert.equal((await timed(ui.onLoad())).error, null); await wait(30) })
    assert.ok(log.error.some(l => /routes not registered/.test(l)), "named in the log")
    return ui
  }
  // a later page refused: the earlier ones stay on both sides
  let s = router(list => !list.includes("beamngEarthSettings"))
  let ui = await load()
  assert.deepEqual(s.game, ["beamngEarthMap", "beamngEarthWelcome"])
  assert.deepEqual(s.ui, s.game, "the UI has the pages the game has")
  await ui.onUnload()
  assert.deepEqual([s.ui, s.game], [[], []])
  // the first one refused, while the game still has the replaced copy's routes: none on either side
  s = router(() => false, [...PAGES])
  await load()
  assert.deepEqual([s.ui, s.game], [[], []], "nothing left the UI does not have")
  // the UI refuses a page: it is not sent to the game, the others are
  s = router(() => true)
  window.bngRoutes.add = entries => {
    s.ui = []
    if (names(entries[0].routes).includes("beamngEarthSettings")) throw new Error("bad route")
    s.ui = names(entries[0].routes)
  }
  ui = await evaluatedCopy()
  await logged(async () => { await ui.onLoad(); await wait(30) })
  assert.deepEqual(s.ui, PAGES.filter(n => n !== "beamngEarthSettings"))
  assert.deepEqual(s.game, s.ui, "a page the UI refused is not registered with the game")
}

console.log("test_ui_lifecycle: ok")
