// The Add-ons page's texts from Lua (addons.lua) and the server (addons.py, earthd.py), which are English there, in the
// player's language: known texts by their catalog key, as mapMessages.js does for the maps. Anything else (an add-on's
// own text, an unexpected error) is shown as it came. mod/tests/test_addon_messages.mjs checks each is still said.
import { messageText, t } from "./i18n.js"

const texts = new Map([
  // what is being done (addon_status, addons.lua setStatus)
  ["Asking GitHub...", "addons.status.asking"],
  ["Downloading...", "addons.status.downloading"],
  ["Downloaded and checked: installing...", "addons.status.checked"],
  ["Starting...", "addons.status.starting"],
  ["Stopping...", "addons.status.stopping"],
  ["Removing...", "addons.status.removing"],
  ["Saving...", "addons.status.saving"],
  ["Turning on...", "addons.status.turningOn"],
  ["Turning off...", "addons.status.turningOff"],
  ["Reading it on GitHub...", "addons.status.readingRepo"],
  ["Added to your list.", "addons.status.addedToList"],
  ["Installed. Press Start to run it.", "addons.status.installedProgram"],
  ["Saved.", "addons.status.saved"],
  ["Saved; restarted with them.", "addons.status.savedRestarted"],
  ["Running.", "addons.status.running"],
  ["Stopped.", "addons.status.stopped"],
  ["Removed.", "addons.status.removed"],
  ["Starts with BeamNG.Earth.", "addons.status.autostartOn"],
  ["Starts only when you press Start.", "addons.status.autostartOff"],
  // refusals and errors
  ["The BeamNG.Earth app was disconnected before this finished: try it again.", "common.interrupted"],
  ["No answer from the server", "settings.serverTimeout"],
  ["mod not loaded", "settings.modUnavailableLower"],
  ["BeamNG.Earth is not loaded", "common.modUnavailable"],
  ["the BeamNG.Earth app is not connected", "addons.error.appDisconnected"],
  ["not in the list", "addons.error.notInList"],
  ["no such add-on", "addons.error.notInList"],
  ["this add-on is not installed from here", "addons.error.notFromHere"],
  ["this add-on is not installed from here: see its page", "addons.error.notFromHere"],
  ["this program is not installed from here yet: see its page", "addons.error.notFromHere"],
  ["not while a BeamMP server is joined: leave it first", "addons.error.leaveServer"],
  ["not while a BeamMP server is joined (it turns mods off): leave the server first", "addons.error.leaveServer"],
  ["needs your agreement first", "addons.error.needAgreement"],
  ["the add-on's notice was not agreed to", "addons.error.needAgreement"],
  ["not an installed add-on", "addons.error.notInstalled"],
  ["not installed", "addons.error.notInstalled"],
  ["paste a GitHub repository", "addons.error.pasteRepo"],
  ["paste a GitHub repository: owner/name or its github.com link", "addons.error.pasteRepo"],
  ["only add-ons you added can be removed from the list", "addons.error.onlyAdded"],
  ["remove it first", "addons.error.removeFirst"],
  ["could not add it", "addons.error.couldNotAdd"],
  ["the downloaded file is gone", "addons.error.fileGone"],
  ["the mod manager did not take the new file", "addons.error.modManager"],
  ["the mod manager did not change it", "addons.error.modManager"],
  ["refused by the mod", "addons.error.modManager"],
  ["could not replace the old file", "addons.error.modsFolder"],
  ["could not move the file into place", "addons.error.modsFolder"],
  ["the file could not be removed", "addons.error.modsFolder"],
  ["the game does not know this mod yet", "addons.error.unknownMod"],
  ["the game's mod manager stayed busy", "addons.error.managerBusy"],
  ["a BeamMP server was joined", "addons.error.serverJoined"],
  ["already downloading", "addons.error.downloading"],
  ["no release with the add-on's file was found", "addons.error.noFile"],
  ["the file is too large", "addons.error.tooLarge"],
  ["already up to date", "addons.error.upToDate"],
  ["the file did not match its checksum (deleted)", "addons.error.checksum"],
  ["it has no release with files to install (only repositories with GitHub releases work)", "addons.error.noReleaseFiles"],
])
// [text with parts, key, the parts' names]
const patterns = [
  [/^needs BeamNG\.Earth (\S+) or newer$/, "addons.error.needsEarth", ["version"]],
  [/^GitHub did not answer \((.*)\)$/s, "addons.error.githubNoAnswer", ["detail"]],
  [/^the download failed \((.*)\)$/s, "addons.error.downloadFailed", ["detail"]],
  [/^not a Python file: (.+)$/, "addons.error.notPython", ["file"]],
  [/^(.+): not a valid value$/, "addons.error.invalidValue", ["option"]],
  [/^could not read (\S+) on GitHub \((.*)\)$/s, "addons.error.repoUnreadable", ["repo", "detail"]],
  [/^no repository (\S+) on GitHub$/, "addons.error.noRepo", ["repo"]],
  [/^could not read its releases \((.*)\)$/s, "addons.error.releasesUnreadable", ["detail"]],
]
export const knownTexts = [...texts.keys()]

export function addonMessage(value) {
  if (typeof value !== "string") return messageText(value)
  const key = texts.get(value)
  if (key) return t(key)
  if (/^no add-on '[^']*' in the list$/.test(value)) return t("addons.error.notInList")
  const reason = /^Could not finish: (.+)$/s.exec(value)
  if (reason) return t("addons.error.couldNotFinish", { reason: addonMessage(reason[1]) })
  for (const [pattern, name, parts] of patterns) {
    const m = pattern.exec(value)
    if (m) return t(name, Object.fromEntries(parts.map((p, i) => [p, m[i + 1]])))
  }
  return value
}

// A status { state, text, messages?, done, total }: messages ({ key, params } each, addons.lua) when the text is made of
// several sentences, else its text; a download's percentage after it.
export function statusText(st) {
  if (!st) return ""
  const list = Array.isArray(st.messages) ? st.messages.filter(m => m && typeof m.key === "string") : []
  const text = list.length ? list.map(m => t(m.key, m.params)).join(" ") : addonMessage(st.text || "")
  return st.state === "progress" && st.total > 0 ? `${text} ${Math.floor((100 * st.done) / st.total)} %` : text
}
