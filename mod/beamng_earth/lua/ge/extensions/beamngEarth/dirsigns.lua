-- Direction signs before junctions (server dirsigns.py; the settings page's Direction signs, BNE_DIRSIGNS=on). A board's
-- face is a picture the server drew (the sign tile's "dirs_faces": the Material name its mesh uses -> the texture's VFS
-- path); the mesh itself (panel, back, posts) is in the tile's "dirs" shape. register makes the Materials before the
-- shape is made (as townsigns.lua / satmat.lua: a Lua-created Material with mapTo = the mesh's material name is what the
-- mesh shows), once for each name: a board seen again (another tile, a revisit) shares it.
--
-- The engine's frame cost grows with every Material made (satmat.lua): the server makes a board's name from what it shows
-- (identical boards share one) and at most dirsigns.MAX_FACES a tile. Nearly every board on a road is another one (its
-- distances), so a Material no tile has used for KEEP_S is deleted (unref, update; roads.lua calls them), and its picture
-- with it: they were all kept till 2026-12-23, so a long drive's memory and frame cost grew with its boards.
local M = {}

M.FIELDS = {                 -- the plain 1.0 Material, a mild gloss: a painted retroreflective board
  { 'diffuseColor', '1 1 1 1' },
  { 'specular', '0.35 0.35 0.35 1' },
  { 'specularPower', '16' },
  { 'pixelSpecular', '1' },
  { 'useAnisotropic', '1' },
}
M.FALLBACK_COLOR = '0.0 0.33 0.65 1'   -- picture missing: a plain blue board

local mats = {}              -- name -> { texture, seq, refs = tiles using it, at = when the last one went }
M.KEEP_S = 60                -- (longer than a dropped tile's objects wait for their deletion or hand-over)
M.CHECK_S = 0.5              -- one Material a check at most
M._now = function() return (os.clockhp or os.clock)() end
local nextCheck, nUnused = 0, 0
local order = 0
M.count = 0                  -- Materials made

-- Pure: does the table look like a tile's dirs_faces ({ name -> vfs path })?
function M.valid(faces)
  if type(faces) ~= 'table' then return false end
  for k, v in pairs(faces) do
    if type(k) ~= 'string' or type(v) ~= 'string' then return false end
  end
  return true
end

local function make(name, texture)
  require('beamngEarth/texdbg').log('dirsign', name, texture)
  local ok = FS and FS:fileExists(texture)
  if not ok then log('W', 'beamngEarth', 'direction sign picture missing: ' .. tostring(texture)) end
  local m = scenetree.findObject(name)
  if m then                                   -- left from an earlier session or extension reload: adopt it
    if ok then
      m:setField('colorMap', 0, texture)
      m:setField('diffuseColor', 0, M.FIELDS[1][2])
    end
    return
  end
  m = createObject('Material')
  m:setField('mapTo', 0, name)
  for _, f in ipairs(M.FIELDS) do m:setField(f[1], 0, f[2]) end
  if ok then m:setField('colorMap', 0, texture) else m:setField('diffuseColor', 0, M.FALLBACK_COLOR) end
  m.canSave = false
  m:registerObject(name)
  M.count = M.count + 1
end

-- The bare metal of the boards' backs and posts (the server's mesh material 0, dirsigns.METAL): one Material, made once
-- (in game 2026-11-02: "Unable to find material mapping to: bne_dir_metal", the back drew as IMPORT FAILED).
M.METAL = 'bne_dir_metal'
local function ensureMetal()
  if scenetree.findObject(M.METAL) then return end
  local m = createObject('Material')
  m:setField('mapTo', 0, M.METAL)
  m:setField('diffuseColor', 0, '0.55 0.57 0.58 1')
  m:setField('specular', 0, '0.5 0.5 0.5 1')
  m:setField('specularPower', 0, '24')
  m:setField('pixelSpecular', 0, '1')
  m.canSave = false
  m:registerObject(M.METAL)
end

-- The tile's boards' Materials. Returns how many names it took.
function M.register(faces)
  if not M.valid(faces) then return 0 end
  ensureMetal()
  local n = 0
  for name, texture in pairs(faces) do
    local got = mats[name]
    if got and not scenetree.findObject(name) then      -- (gone, with the level or deleted by another: made again)
      if got.refs == 0 then nUnused = nUnused - 1 end
      got = nil
    end
    if not got then
      order = order + 1
      mats[name] = { texture = texture, seq = order, refs = 0, at = M._now() }
      nUnused = nUnused + 1
      make(name, texture)
      n = n + 1
    elseif got.texture ~= texture then       -- a restarted server's session folder: the new file
      got.texture = texture
      make(name, texture)
    end
  end
  return n
end

-- A tile's boards (its dirs_faces, registered) are in use / no longer.
function M.ref(faces)
  if not M.valid(faces) then return end
  for name in pairs(faces) do
    local e = mats[name]
    if e then
      if e.refs == 0 then nUnused = nUnused - 1 end
      e.refs = e.refs + 1
    end
  end
end
local function unused(e)
  if e.refs > 0 then e.refs, e.at, nUnused = 0, M._now(), nUnused + 1 end
end
function M.unref(faces)
  if not M.valid(faces) then return end
  for name in pairs(faces) do
    local e = mats[name]
    if e and e.refs == 1 then unused(e) elseif e and e.refs > 1 then e.refs = e.refs - 1 end
  end
end
-- Every tile went at once (the level ended).
function M.unrefAll() for _, e in pairs(mats) do unused(e) end end

-- Each frame (roads.update): the Material unused the longest, once that is KEEP_S, deleted (as satmat.deleteNext).
-- Returns true when one was.
function M.update()
  if nUnused <= 0 then return false end
  local now = M._now()
  if now < nextCheck then return false end
  nextCheck = now + M.CHECK_S
  local name, at = nil, now - M.KEEP_S
  for n, e in pairs(mats) do
    if e.refs == 0 and e.at <= at then name, at = n, e.at end
  end
  if not name then return false end
  mats[name] = nil
  nUnused = nUnused - 1
  local m = scenetree.findObject(name)
  if m then m:delete() end
  return true
end

-- Forget the names (the Materials stay, adopted when seen again).
function M.reset()
  mats, nextCheck, nUnused = {}, 0, 0
  order = 0
end

-- The number of names registered.
function M.size()
  local n = 0
  for _ in pairs(mats) do n = n + 1 end
  return n
end

return M
