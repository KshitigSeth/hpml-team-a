#!/usr/bin/env python3
"""List every unit a BAR game version defines, by running its unit files in Lua.

Input is a checkout of beyond-all-reason/Beyond-All-Reason at one commit. Output
is a JSON manifest: unit name -> defining file and build options.
`unit_registry.py` turns a manifest plus one match's mod options into that
match's unitDefID table. Needs a `lua`/`luajit` binary or the `lupa` package;
everything downstream of the manifest is standard library only.

Some unit files build several units in a loop, so file names are not unit
names. That is why this executes the files instead of pattern-matching them.
"""

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile

LUA = r"""
local function dummy()
  return setmetatable({}, {
    __index = function() return dummy() end, __call = function() return dummy() end,
    __concat = function() return "" end, __add = function() return 0 end,
    __sub = function() return 0 end, __mul = function() return 0 end,
    __div = function() return 0 end, __unm = function() return 0 end,
    __lt = function() return false end, __le = function() return false end })
end
local function deepcopy(t)
  if type(t) ~= 'table' then return t end
  local r = {}
  for k, v in pairs(t) do r[k] = deepcopy(v) end
  return r
end
local base = {}
for k, v in pairs(_G) do base[k] = v end
base.table = deepcopy(table); base.table.copy = deepcopy
local function run(path, name)
  local h = assert(io.open(path, 'rb')); local src = h:read('*a'); h:close()
  local env = setmetatable({}, { __index = function(_, k)
    local v = base[k]; if v ~= nil then return v end; return dummy() end })
  local f, err
  if setfenv then f, err = loadstring(src, name); if f then setfenv(f, env) end
  else f, err = load(src, name, 't', env) end
  if not f then return nil, err end
  local ok, res = pcall(f)
  if not ok then return nil, res end
  if type(res) ~= 'table' then return nil, 'file did not return a table' end
  local lines = {}
  for k, v in pairs(res) do
    if type(k) == 'string' and type(v) == 'table' then
      local opts, b = {}, v.buildoptions or v.buildOptions
      if type(b) == 'table' then
        for _, o in pairs(b) do if type(o) == 'string' then opts[#opts + 1] = o end end
      end
      table.sort(opts)
      local obj = v.objectname or v.objectName
      lines[#lines + 1] = table.concat({ 'U', name, k, type(obj) == 'string' and obj or '', table.concat(opts, ',') }, '\t')
    end
  end
  return lines
end
function dump_units(root, listing)
  local out = {}
  for rel in listing:gmatch('[^\n]+') do
    local lines, err = run(root .. '/' .. rel, rel)
    if lines then for _, l in ipairs(lines) do out[#out + 1] = l end
    else out[#out + 1] = 'E\t' .. rel .. '\t' .. tostring(err):gsub('%s+', ' ') end
  end
  return table.concat(out, '\n')
end
"""


def sha256(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def run_lua(root, files):
    listing = "\n".join(files)
    binary = next((b for b in ("luajit", "lua5.1", "lua") if shutil.which(b)), None)
    if binary:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            (tmp / "list.txt").write_text(listing)
            (tmp / "run.lua").write_text(
                LUA + "\nlocal h=assert(io.open(arg[2]));local l=h:read('*a');h:close()\nio.write(dump_units(arg[1],l))\n"
            )
            done = subprocess.run([binary, str(tmp / "run.lua"), str(root), str(tmp / "list.txt")],
                                  capture_output=True, text=True, check=True)
            return done.stdout, binary
    try:
        from lupa.lua51 import LuaRuntime
    except ImportError:
        from lupa import LuaRuntime
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(LUA)
    return lua.globals().dump_units(str(root), listing), "lupa"


def build(root, game_version):
    root = pathlib.Path(root)
    files = sorted(p.relative_to(root).as_posix() for p in (root / "units").rglob("*.lua"))
    text, interpreter = run_lua(root, files)
    units, errors = {}, []
    for line in text.splitlines():
        kind, rel, *rest = line.split("\t")
        if kind == "E":
            errors.append({"file": rel, "error": rest[0]})
            continue
        name, _model, options = rest
        name = name.lower()
        if name in units:
            errors.append({"file": rel, "error": "duplicate unit name " + name})
        units[name] = {
            # The engine's virtual file system lower-cases paths, and the game's
            # loader filters on those lower-case paths.
            "file": rel.lower(),
            "buildoptions": sorted(o.lower() for o in options.split(",") if o),
        }
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return {
        "game_version": game_version,
        "commit": commit,
        "interpreter": interpreter,
        "loader_sha256": sha256(root / "gamedata/unitdefs.lua"),
        "post_sha256": sha256(root / "gamedata/unitdefs_post.lua"),
        "unit_files": len(files),
        "unit_count": len(units),
        "errors": errors,
        "units": dict(sorted(units.items())),
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", type=pathlib.Path, help="Game repository checkout at the version's commit")
    ap.add_argument("--game-version", required=True, help="For example test-31368-8379d65")
    ap.add_argument("--out", type=pathlib.Path, required=True)
    args = ap.parse_args()
    manifest = build(args.source, args.game_version)
    assert manifest["commit"].startswith(args.game_version.rsplit("-", 1)[-1]), "checkout is not at this version's commit"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in manifest.items() if k != "units"}, indent=1))
