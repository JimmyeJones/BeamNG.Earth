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
  const body = cut(vue, "function padSelect()", "// X and Y: as the menus get them") + cut(vue, "function onEscape()", "// The bars:")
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

// ---- the server gone while the cache is cleared or a folder chosen: said at once, not after minutes
{
  const src = read(MOD + "earthSettingsStore.js")
  const body = cut(src, "  const gone = ", "  if (airPending.value")
  const run = (status, o = {}) => {
    const env = { t: k => k, mapMessage: x => x, status: ref(status), cacheBusy: ref(true), cacheResult: ref(""), cacheSession: 1, cacheSentAt: now,
      cacheClearsAt: 0, pathBusy: ref("cache"), pathSession: 1, pathSentAt: now, pathPick: ref(true), pathMsg: ref({}),
      pathText: ref({}), pathAnswers: 0, ...o }
    new Function(...Object.keys(env), "state", body)(...Object.values(env), { status })
    return env
  }
  let e = run({ connection: "connected", session: 1, cache: { clears: 0 } })
  assert.ok(e.cacheBusy.value && e.pathBusy.value, "the same server: waited for")
  for (const st of [{ connection: "disconnected", session: 1 }, { connection: "connected", session: 2 }]) {
    e = run(st)
    assert.equal(e.cacheBusy.value, false, "Clear cache: over")
    assert.equal(e.cacheResult.value, "common.interrupted")
    assert.equal(e.pathBusy.value, "", "Change...: over")
    assert.equal(e.pathMsg.value.cache.text, "common.interrupted")
  }
}

// ---- "Remove from my list" refused: the add-on's page stays, with the reason
{
  const code = cut(read(MOD + "earthAddonsStore.js"), "export function forget(", "export function manage(").replace(/^export /gm, "")
  const did = []
  let res
  const forget = new Function("call", "luaStr", "answer", "back", code + "\nreturn forget")((s, cb) => cb(res), JSON.stringify,
    (id, r) => did.push(r.error || "ok"), () => did.push("back"))
  res = { ok: false, error: "remove it first" }; forget({ id: "a" })
  assert.deepEqual(did, ["remove it first"], "refused: the page stays")
  did.length = 0; res = { ok: true }; forget({ id: "a" })
  assert.deepEqual(did, ["ok", "back"])
}

// ---- a map tile whose file is gone: asked for again, three times, afresh once it loaded
{
  const code = cut(read(MOD + "EarthMap.vue"), "const TILE_RETRIES", "onUnmounted(() => { for (const id of tileTimers")
  const timers = [], ready = ref({ map: new Set(["5/1/2", "5/1/3"]) })
  let asked = 0
  const tl = new Function("readyTiles", "readySet", "scheduleAsk", "tileLoads", "tileErrors", "setTimeout",
    code + "\nreturn { onTileLoad, onTileError }")(ready, l => ready.value[l] || new Set(), () => { asked++ }, ref(0), ref(0),
    (f, ms) => timers.push({ f, ms }))
  const img = { style: {} }, tile = { layer: "map", z: 5, x: 1, y: 2 }
  tl.onTileError({ target: img }, tile); tl.onTileError({ target: img }, tile)
  assert.equal(timers.length, 1, "one wait a tile")
  timers.shift().f()
  assert.deepEqual([...ready.value.map], ["5/1/3"], "its file is no longer taken as there")
  assert.equal(asked, 1, "the server is asked again")
  const waits = []
  for (let i = 0; i < 4; i++) {
    ready.value = { map: new Set(["5/1/2"]) }
    tl.onTileError({ target: img }, tile)
    const w = timers.shift(); if (w) { waits.push(w.ms); w.f() }
  }
  assert.deepEqual(waits, [4000, 8000], "then it stays grey: not asked for ever")
  tl.onTileLoad({ target: img }, tile)
  assert.equal(img.style.visibility, "", "loaded: shown")
  tl.onTileError({ target: img }, tile)
  assert.equal(timers.length, 1, "and counted afresh")
}

// ---- the 3D map: Esc closes the open menu, box, list or search before the map
{
  const code = cut(read(MOD + "EarthMap3d.vue"), "const boxOpen = ", "function to2d()")
  const did = [], sent = []
  const env = { ctx: ref(1), target: ref(1), panel: ref("places"), query: ref("x"), results: ref([1]), searchMsg: ref("m"),
    computed: f => ({ get value() { return f() } }), watch: (_c, f) => { env.told = f }, engineLua: s => sent.push(s),
    closeCtx: () => { env.ctx.value = null; did.push("ctx") }, setTarget: v => { env.target.value = v; did.push("target") }, back: () => did.push("map") }
  const m = new Function(...Object.keys(env), code + "\nreturn { onEscape, boxOpen }")(...Object.values(env))
  m.onEscape(); m.onEscape(); m.onEscape()
  assert.equal(env.panel.value, "")
  assert.ok(m.boxOpen.value, "the search still open")
  m.onEscape()
  assert.equal(env.query.value + env.results.value.length, "0")
  assert.ok(!m.boxOpen.value)
  m.onEscape()
  assert.deepEqual(did, ["ctx", "target", "map"])
  env.told(true)
  assert.match(sent[0], /setBox\(true\)/, "the game's own back is told")
  assert.match(read(MOD + "EarthMap3d.vue"), /@keydown\.esc\.stop="onEscape"/)
}

// ---- the 2D map: the game's own back is told whether something is open (settings.lua mapBox)
{
  const vue = read(MOD + "EarthMap.vue")
  const code = cut(vue, "const boxOpen = ", "function onEscape()")
  const sent = [], names = ["playersPanel", "ctx", "selecting", "areaAsk", "layersPanel", "target", "searching", "query", "categoriesOpen"]
  const env = { ...Object.fromEntries(names.map(n => [n, ref(null)])), results: ref([]), embedded: false,
    computed: f => ({ get value() { return f() } }), watch: (_c, f) => { env.told = f }, engineLua: s => sent.push(s) }
  const box = new Function(...Object.keys(env), code + "\nreturn boxOpen")(...Object.values(env))
  assert.equal(box.value, false)
  for (const n of names) {
    env[n].value = 1
    assert.equal(box.value, true, n)
    env[n].value = null
  }
  env.told(true)
  assert.match(sent[0], /mapBox\(true\)/)
  assert.match(cut(vue, "onUnmounted(() => {\n  clearInterval(pollTimer)", "})"), /keepView/)
}

// ---- a text put after another one keeps its space: the template compiler drops a space at the start of an element
// ("1 h 30 minto next stop")
for (const file of ["EarthMap.vue", "EarthMap3d.vue", "EarthAddons.vue", "EarthSettingsBody.vue", "EarthSettingsSide.vue"]) {
  const html = read(MOD + file).split("<script setup>")[0]
  for (const [all] of html.matchAll(/<(?:span|template)\b[^>]*[^/>]> +\{\{[^}]*/g)) {
    if (!all.includes("detectedPick")) assert.fail(`${file}: ${all}`)       // (after a line break: its own space)
  }
}

// ---- the settings page's memory, cache and gravity lines: from the numbers, in the page's language
{
  const code = cut(read(MOD + "earthSettingsStore.js"), "function bytes(", "export function infoValue(").replace(/^export /gm, "")
  const en = JSON.parse(read(MOD + "locales/en.json"))
  const t = (k, p) => { assert.ok(en[k], k); return en[k].replace(/\{(\w+)\}/g, (_, n) => p[n]) }
  const { memoryText, cacheText, gravityText } = new Function("t", "number", code + "\nreturn { memoryText, cacheText, gravityText }")(
    t, (n, d) => (d === undefined ? String(n) : n.toFixed(d)))
  assert.equal(memoryText(undefined), "no information from the server")
  assert.equal(memoryText({ usedMB: 2048, limitMB: 8192, effMB: 8192, setting: 0, processes: 6 }), "2.0 GB of 8.0 GB (Auto), 6 processes")
  const m = memoryText({ usedMB: 2048, limitMB: 8192, effMB: 6144, setting: 8, processes: 6, tooLow: true, restart: true })
  assert.match(m, /^2\.0 GB of 8\.0 GB, 6 .*Lowered to 6\.0 GB.*Too low.*Restart/)
  const c = { usedBytes: 1.23e9, capBytes: 20e9, files: 7, ready: true, managed: true }
  assert.equal(cacheText(c), "1.2 GB of 20 GB, 7 files")
  assert.equal(cacheText({ ...c, usedBytes: 45e6, capBytes: 0 }), "45 MB, 7 files (no limit)")
  assert.match(cacheText({ ...c, pinnedBytes: 1e9 }), /1\.0 GB in saved areas/)
  assert.match(cacheText({ ...c, ready: false }), /counting/)
  assert.match(cacheText({ ...c, managed: false }), /newer version/)
  assert.equal(gravityText({ off: true, default: 9.81 }), "off (level default 9.81000 m/s²)")
  assert.equal(gravityText({ value: 9.79812, source: "egm2008" }), "9.79812 m/s², EGM2008 (server)")
  assert.match(gravityText({ source: "latitude" }), /^not set yet, normal by latitude/)
  assert.equal(gravityText(undefined), "-")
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
