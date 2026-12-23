// node mod/tests/test_addon_messages.mjs  (the Add-ons page in the player's language: addonMessages.js)
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"

const file = p => readFileSync(new URL("../../" + p, import.meta.url), "utf8").replace(/\r\n/g, "\n")
const MOD = "mod/beamng_earth/ui/ui-vue/mods/beamngEarth/", LUA = "mod/beamng_earth/lua/ge/extensions/beamngEarth/"
const en = JSON.parse(file(MOD + "locales/en.json")), de = JSON.parse(file(MOD + "locales/de-DE.json"))
let catalog = de
const t = (key, params) => {
  assert.equal(typeof en[key], "string", `${key} is in the catalog`)
  return catalog[key].replace(/\{(\w+)\}/g, (_, n) => { assert.ok(n in (params || {}), `${key}: ${n}`); return String(params[n]) })
}
const src = file(MOD + "addonMessages.js").replace(/^import .*$/gm, "").replace(/^export /gm, "")
const { addonMessage, statusText, knownTexts } = new Function("t", "messageText", src +
  "\nreturn { addonMessage, statusText, knownTexts }")(t, v => (typeof v === "function" ? v() : v || ""))

// every text it knows is still said by Lua or the server, word for word (else it shows in English again), and has a key
const joined = s => s.replace(/\\'/g, "'").replace(/(["'])\s*(?:\.\.\s*)?\n?\s*(?:\.\.\s*)?\1/g, "")
const sources = joined([LUA + "addons.lua", LUA + "settings.lua", "server/addons.py", "server/addonrun.py", "server/earthd.py"]
  .map(file).join("\n"))
const missing = knownTexts.filter(s => !sources.includes(s))
assert.deepEqual(missing, [], "every known text is still in the sources")
for (const s of knownTexts) assert.notEqual(addonMessage(s), undefined, s)

// texts with parts, and the same again inside "Could not finish"
assert.equal(addonMessage("needs BeamNG.Earth 1.12 or newer"), "braucht BeamNG.Earth 1.12 oder neuer")
assert.equal(addonMessage("Could not finish: the downloaded file is gone"), "Konnte nicht abgeschlossen werden: die heruntergeladene Datei ist nicht mehr da")
assert.equal(addonMessage("Speed: not a valid value"), "Speed: kein gültiger Wert")
assert.equal(addonMessage("could not read a/b on GitHub (HTTP 500)"), "a/b konnte auf GitHub nicht gelesen werden (HTTP 500)")
assert.equal(addonMessage("no add-on 'x' in the list"), "nicht in der Liste")
assert.equal(addonMessage("something nobody expected"), "something nobody expected", "an unknown text as it came")
assert.equal(addonMessage(""), "")

// a status: one text, a download with its percentage, several sentences (addons.lua DONE)
assert.equal(statusText({ state: "progress", text: "Downloading...", done: 1, total: 3 }), "Wird heruntergeladen … 33 %")
const done = { state: "done", text: "Updated to b2. The UI reloads in a moment so its apps update.",
  messages: [{ key: "addons.done.updated", params: { version: "b2" } }, { key: "addons.done.uiReload" }] }
assert.match(statusText(done), /^Auf b2 aktualisiert\. Die Benutzeroberfläche/)
catalog = en
assert.equal(statusText(done), done.text, "English: the same as Lua's own text")
assert.equal(statusText(null), "")

// addons.lua's sentences: each key in the catalog, its English text the same
const lua = file(LUA + "addons.lua")
const said = [...lua.matchAll(/say\(out,[\s\S]*?'(addons\.[\w.]+)'/g)].map(m => m[1])
assert.equal(said.length, 9, "the sentences of a finished job")
for (const key of said) assert.ok(en[key], key)

// the page: no English sentence left in its template
const vue = file(MOD + "EarthAddons.vue"), page = vue.slice(0, vue.indexOf("<script"))
const words = page.replace(/<!--[\s\S]*?-->/g, "").replace(/\{\{[\s\S]*?\}\}/g, "").replace(/<(?:[^>"]|"[^"]*")*>/g, "").replace(/&\w+;/g, "")
assert.deepEqual(words.match(/[A-Za-z]{3,}[^\n]*/g) || [], [], "all of the page's text comes from the catalog")
console.log("test_addon_messages: ok")
