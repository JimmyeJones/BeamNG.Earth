// node mod/tests/test_ui_presses.mjs  (buttons pressed twice, a dialog's controller buttons, errors in the player's
// language: the real functions of the pages, cut out of their files and run with stubs)
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"

const read = p => readFileSync(new URL("../beamng_earth/ui/" + p, import.meta.url), "utf8").replace(/\r\n/g, "\n")
const MOD = "ui-vue/mods/beamngEarth/"
const cut = (src, from, to) => {
  const a = src.indexOf(from), b = src.indexOf(to, a)
  assert.ok(a >= 0 && b > a, `found: ${from}`)
  return src.slice(a, b)
}
const ref = value => ({ value })
const realNow = Date.now
let now = 1e6
Date.now = () => now

// ---- the map: the pre-cache box open, over a picked area (selecting) or along the GPS route (not selecting)
{
  const vue = read(MOD + "EarthMap.vue")
  const body = cut(vue, "function padSelect()", "// X and Y: as the menus get them") + cut(vue, "function onEscape()", "function measure()")
  const make = o => {
    const did = []
    const say = name => (...a) => { did.push(name) }
    const v = { selecting: ref(false), areaAsk: ref(null), ctx: ref(null), padMode: ref(true), busy: ref(false),
      state: ref({ gps: { lat: 1, lon: 2, name: "Home" } }), view: ref({ lat: 3, lon: 4 }), boxStart: ref(null), boxEnd: ref(null),
      playersPanel: ref(false), layersPanel: ref(false), target: ref(null), results: ref([]), searching: ref(false),
      query: ref(""), categoriesOpen: ref(false), embedded: false, buttonFocused: () => false,
      askArea: say("askArea"), clearGps: say("clearGps"), setGps: say("setGps"), confirmArea: say("confirmArea"),
      teleportNow: say("teleport"), setAutodrive: say("autodrive"), closePlayers: say("closePlayers"), closeCtx: say("closeCtx"),
      cancelSelect: say("cancelSelect"), clearSearch: say("clearSearch"), close: say("close"), ...o }
    const f = new Function(...Object.keys(v), body + "\nreturn { padSelect, padTeleport, padAutodrive, onEscape }")(...Object.values(v))
    return press => { did.length = 0; f[press](); return did.join() }
  }
  for (const selecting of [true, false]) {
    const press = make({ selecting: ref(selecting), areaAsk: ref({ route: !selecting }) })
    const what = selecting ? "an area's box" : "the route's box"
    assert.equal(press("padTeleport"), "confirmArea", `${what}: X downloads, no teleport`)
    assert.equal(press("padSelect"), "", `${what}: A leaves the GPS alone`)
    assert.equal(press("padAutodrive"), "", `${what}: Y starts no drive`)
    assert.equal(press("onEscape"), "cancelSelect", `${what}: Esc closes the box, not the map`)
  }
  assert.match(cut(vue, 'mapEvents.on("UINavigation"', "})\n"), /\(selecting\.value \|\| areaAsk\.value\) && \(name === "back"/, "B closes the box")
  let press = make({})
  assert.equal(press("padTeleport"), "teleport", "no box: X teleports")
  assert.equal(press("padSelect"), "clearGps", "no box: A clears the GPS")
  assert.equal(press("padAutodrive"), "autodrive", "no box: Y drives")
  assert.equal(press("onEscape"), "close", "no box: Esc closes the map")
  press = make({ ctx: ref({ x: 1, y: 1 }) })
  assert.equal(press("onEscape"), "closeCtx", "the right-click menu: Esc closes it alone")
  press = make({ selecting: ref(true) })
  assert.equal(press("padTeleport") + press("padAutodrive"), "", "picking corners: X and Y do nothing")
}

// ---- the settings page: "Restart world server" and "Change..." pressed twice
{
  const src = read(MOD + "earthSettingsStore.js")
  const strip = s => s.replace(/^export /gm, "")
  const messages = { "server not connected": "TRANSLATED" }
  const calls = []
  const env = { restart: ref({ busy: false }), restartSent: ref(""), engineLua: (s, cb) => calls.push(cb), t: k => k, refresh() {},
    mapMessage: m => messages[m] || m, pathMsg: ref({}), pathBusy: ref(""), pathPick: ref(false), status: ref({ paths: { answers: 0 } }) }
  const code = strip(cut(src, "const RESTART_ASK_MS", "// the connection banner's state line")) + "let pathAnswers = 0, pathSentAt = 0\n" +
    strip(cut(src, "export function sendPath(", "export function usePath("))
  const s = new Function(...Object.keys(env), code + "\nreturn { restartServer, sendPath }")(...Object.values(env))
  s.restartServer(); s.restartServer()
  assert.equal(calls.length, 1, "a double press asks for one restart")
  calls.shift()({ ok: true })
  now += 500; s.restartServer()
  assert.equal(calls.length, 0, "not again before the page shows the restart")
  env.restart.value = { busy: true }; now += 60000; s.restartServer()
  assert.equal(calls.length, 0, "nor while it is under way")
  assert.equal(env.restartSent.value, "", "no refusal left on the page")
  env.restart.value = { busy: false }; s.restartServer()
  calls.shift()({ ok: false, error: "no" })
  assert.equal(env.restartSent.value, "no", "a refusal is said")
  s.restartServer()
  assert.equal(calls.length, 1, "and can be tried again at once")
  calls.length = 0
  s.sendPath({ what: "cache" }, true); s.sendPath({ what: "cache" }, true)
  assert.equal(calls.length, 1, "a double press opens one window")
  assert.equal(env.pathBusy.value, "cache")
  calls.shift()({ ok: false, error: "server not connected" })
  assert.equal(env.pathBusy.value, "", "refused: the buttons are back")
  assert.equal(env.pathMsg.value.cache.text, "TRANSLATED", "in the player's language")
}

// ---- the update's "Download page": through the server, as every GitHub link (the game's openWebBrowser refuses them)
{
  const opened = []
  const code = cut(read(MOD + "earthSettingsStore.js"), "export function openLink(", "export function fmt(").replace(/^export /gm, "")
  const url = "https://github.com/TecnaGamer/BeamNG.Earth/releases"
  new Function("engineLua", "update", code + "\nreturn openUpdate")(s => opened.push(s), ref({ url }))()
  assert.equal(opened.length, 1)
  assert.match(opened[0], /beamngEarth_core\.openPage\("https:\/\/github/)
}

// ---- the messages the pages map to catalog texts
{
  const src = read(MOD + "mapMessages.js")
  const en = JSON.parse(read(MOD + "locales/en.json"))
  for (const [, text, key] of src.matchAll(/\["([^"]+)", "([^"]+)"\]/g)) assert.ok(en[key], `${text}: ${key} is in the catalog`)
  for (const text of ["mod not loaded", "server not connected", "the world server is not connected"]) assert.ok(src.includes(`["${text}"`), text)
}

// ---- the 3D map: its height in the player's unit
{
  const vue = read(MOD + "EarthMap3d.vue")
  const code = cut(vue, "const height = computed(", "function poll()")
  const height = (up, ms) => new Function("computed", "st", "ms", "number", "t", code + "\nreturn height")(
    f => f(), ref({ dist: up, pitch: Math.PI / 2 }), ref(ms), (n, d) => Number(n).toFixed(d || 0), (k, p) => p.distance)
  assert.equal(height(5000, { metric: true }), "5.0 km")
  assert.equal(height(400, { gps: { metric: true } }), "400 m")
  assert.equal(height(1609.344 * 2, { metric: false }), "2.0 mi")
  assert.equal(height(100, {}), "328 ft")
  assert.ok(!vue.includes('`Saved "'), "Saved: from the catalog")
}

// ---- the main menu's tile: a double click starts the level once
{
  const sent = [], timers = [], saved = globalThis.setTimeout
  globalThis.window = { bngApi: { engineLua: (s, cb) => sent.push({ s, cb }) }, vueRouter: { currentRoute: { value: { name: "menu" } }, push() {} } }
  const start = new Function("api", "START_LUA", "isMenuRoute", "window", "setTimeout",
    cut(read(MOD + "mainMenuTile.js"), "const STATE_LUA", "// the copy of the stock tile") + "\nreturn start")(
    () => window.bngApi, "START", r => r.name === "menu", window, f => timers.push(f))
  start(); now += 200; start()
  assert.equal(sent.filter(c => c.s === "START").length, 1, "one start")
  timers.shift()()
  sent.pop().cb("")
  start()
  assert.equal(sent.filter(c => c.s === "START").length, 2, "the game answered, still on the menu: it can be tried again")
  globalThis.setTimeout = saved
}

// ---- the altitude app: a lost answer does not stop it
{
  let directive, asked = 0, tick
  const angular = { module: () => ({ directive: (_n, d) => { directive = d[d.length - 1]() } }) }
  new Function("angular", "bngApi", "setInterval", "clearInterval", read("modules/apps/BeamNGEarthAltitude/app.js"))(
    angular, { engineLua: () => { asked++ } }, f => { tick = f; return 1 }, () => {})
  directive.link({ $on() {}, $evalAsync(f) { f() } })
  now += 250; tick()
  assert.equal(asked, 1, "one question at a time")
  now += 6000; tick()
  assert.equal(asked, 2, "asked again when no answer came")
}
Date.now = realNow
console.log("test_ui_presses: ok")
