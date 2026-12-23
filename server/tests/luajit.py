"""LuaJIT for the tests that check the mod's own Lua: the luajit program where there is one, else lupa's LuaJIT 2.1 in a
process of its own (tools/run_lua_tests.py's: neither Windows nor CI has the program, and every one of these tests was
skipped there). CMD: the start of its command line, None where there is neither. Run as a program it takes what the tests
use of luajit's arguments: a script and its own, -e code, - (the script on stdin), -bl file (parse only)."""
import importlib.util
import os
import shutil
import sys


def _command():
    exe = shutil.which("luajit")
    if exe:
        return [exe]
    if importlib.util.find_spec("lupa") and importlib.util.find_spec("lupa.luajit21"):
        return [sys.executable, os.path.abspath(__file__)]
    return None


CMD = _command()


def main(argv):
    from lupa.luajit21 import LuaError, LuaRuntime
    lua = LuaRuntime(encoding="utf-8")
    try:
        if argv[0] == "-bl":
            lua.execute("assert(loadfile(...))", argv[1])
        elif argv[0] == "-e":
            lua.execute(argv[1])
        elif argv[0] == "-":
            lua.execute(sys.stdin.buffer.read().decode("utf-8"))
        else:
            lua.globals().arg = lua.table_from(dict(enumerate(argv)))
            lua.execute("local f = ...; return assert(loadfile(f))(unpack(arg))", argv[0])
    except LuaError as e:
        print(f"luajit: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
