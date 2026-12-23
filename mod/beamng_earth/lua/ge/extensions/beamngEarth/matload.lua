-- Materials made while the game runs, and the "already loaded" notes kept of them. The game puts every object that Lua
-- registers, and those of loadJsonMaterialsFile, in the group $instantGroup names: LevelLoadingGroup while a level
-- loads, MissionCleanup after (lua/ge/server/server.lua), and deletes both at the level's end; only what was made in the
-- main menu, or put in RootGroup by hand, stays (core/settings/graphic.lua, client/lighting/basic/init.lua). Its own
-- vehicle manager forgets its loaded materials at a level's end for that ("invalidate all materials"). So a note of ours
-- that a file is loaded is only good while the scene still has the objects: ask here.
local M = {}

-- Is every named object in the scene? names: a string or a list. (No scene to ask: true, the note counts.)
function M.there(names)
  local st = rawget(_G, 'scenetree')
  if not st or not st.findObject then return true end
  if type(names) == 'string' then return st.findObject(names) ~= nil end
  for _, name in pairs(names or {}) do
    if not st.findObject(name) then return false end
  end
  return true
end

return M
