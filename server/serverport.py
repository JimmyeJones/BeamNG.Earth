"""The world server's port: the usual one when it can be had, any other free one when not, and how the game finds it.

The usual port (47613) can be unavailable with no program on it: Windows lets drivers and WSL2 (networkingMode=mirrored:
44620-48715 while it runs, 2026-12-22) reserve ranges, a bind there fails with 10048 or 10013 and no list names the
range, so the only test is the bind itself. listen() then takes any free port. The game learns the port from a file in
its own user folder (publish: <user folder>/temp/beamngEarth/server.json, beside srvrestart's restart.key), which every
way of starting the game reads alike (Steam, BeamMP, the player by hand, before or after the app); a launch option
reaches only the games we start.

The file names the server too (id, random per run), because a port alone proves nothing: a file left by a killed server
can name a port another program has now, and another game folder's server can hold the usual port. So whoever connects
asks first ('server_who'; the mod: net.lua; Python: ask) and the server answers its id ('server_here'), before anything
else is said: only the id in one's own folder's file is one's own server. Servers older than this answer no 'server_who'
but any hello; their hello names their session, whose folder shows which game folder they serve.

One server a game folder: the usual start holds a lock on LOCK beside the file (hold) until it ends. The system frees it
with the process, however that ended, so the lock file left behind means nothing. Whoever finds it held asks the holder:
one that answers is running, one that does not for STUCK_S is stuck, and the player is told which (blocker). One that is
silent but at work (its processor time grows: a PC at 100 %) is waited for longer, and is running, not stuck.

A port given by hand (--port N, N not the usual one) is used or refused, never replaced, and not published: the game is
told with -bngeport N, so a test server beside the player's own on the same folder changes nothing for the player.

No imports from the server: the launcher loads this file too."""
import errno
import json
import os
import re
import secrets
import socket
import struct
import time

USUAL = 47613               # (net.lua's USUAL_PORT; test_serverport compares them)
HOST = "127.0.0.1"          # (this PC only, on any port)
FILE = "server.json"        # in the game's temp/beamngEarth (net.lua's PORT_FILE)
CONNECT_S = 0.3             # a listener's connection is accepted by the system at once; a refusal takes Windows 2 s
HELLO_AFTER_S = 1.0         # no answer to 'server_who' this long: an older server? (a bare hello)
ASK_S = 4.0
LOCK = "server.lock"        # beside FILE: empty, its first byte locked while this folder's server runs
TAKE_S = 3.0                # a server that is ending, or somebody's look at the lock (held): waited for this long
STUCK_S = 8.0               # the lock's holder answers nobody this long: stuck (a start's own window is < 1 s)
BUSY_S = 30.0               # ... silent, but its processor time grows: asked for this long, then said to be running
BUSY_SHARE = 0.03           # (of one core: a server that only waits uses less)
MAX_ANSWER = 1 << 20        # a longer frame is no answer of ours (another program's bytes read as a length)
_ID = re.compile(r"[0-9a-f]{32}")
_SESSION = re.compile(r"[0-9A-Za-z-]{1,64}")


class PortError(Exception):
    """The server cannot listen: the text is for the player."""


def folder(user_dir):
    return os.path.join(user_dir, "temp", "beamngEarth")


def read(root):
    """(port, id) of the file in root (folder(user_dir)), or None."""
    try:
        with open(os.path.join(root, FILE), encoding="utf-8") as f:
            d = json.loads(f.read(4096))
        port, sid = d["port"], d["id"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if type(port) is int and 0 < port < 65536 and isinstance(sid, str) and _ID.fullmatch(sid):
        return port, sid
    return None


def publish(root, port, sid):
    """The file written whole or not at all; False when it cannot be."""
    path = os.path.join(root, FILE)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        os.makedirs(root, exist_ok=True)
        with open(tmp, "w", encoding="ascii") as f:
            json.dump({"port": port, "id": sid, "pid": os.getpid()}, f)     # (pid: _cpu_s)
        for left in range(9, -1, -1):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:     # (Windows: the game reads the old one this moment)
                if not left:
                    raise
                time.sleep(0.05)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return False


async def keep(root, port, sid, every=5.0):
    """While the server runs: its file written again when it is gone (the game's temp folder emptied by the player or
    the game). One of a later server is left alone."""
    import asyncio
    while True:
        await asyncio.sleep(every)
        if not os.path.exists(os.path.join(root, FILE)):
            await asyncio.to_thread(publish, root, port, sid)


_held = {}      # (this process's locks: folder -> (the open file, the server's id))


def _key(root):
    return os.path.normcase(os.path.realpath(root))


def _lock(f):
    """True: locked now, by us. False: another has it. None: no locks on this drive."""
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl        # (a record lock: a forked worker that outlives a crashed server does not keep it)
            fcntl.lockf(f, fcntl.LOCK_EX | fcntl.LOCK_NB, 1)
        return True
    except OSError as e:
        return False if e.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK) else None


def hold(root, sid):
    """This folder's lock for the server sid, until release or the process's end: True, False (another server has it) or
    None (no lock can be had here: the folder is read-only, or the drive knows none; the port alone decides then)."""
    key = _key(root)
    if key in _held:
        return False
    try:
        os.makedirs(root, exist_ok=True)
        f = open(os.path.join(root, LOCK), "a+b")
    except OSError:
        return None
    got = _lock(f)
    if got:
        _held[key] = f, sid
    else:
        f.close()
    return got


def held(root):
    """Does a server hold this folder's lock? Nothing is written, no file made."""
    if _key(root) in _held:
        return True
    try:
        with open(os.path.join(root, LOCK), "r+b") as f:
            return _lock(f) is False    # (one we got ends with the file)
    except OSError:
        return False


def release(root, sid):
    """sid's lock given back."""
    key = _key(root)
    if key in _held and _held[key][1] == sid:
        _held.pop(key)[0].close()


def withdraw(root, sid):
    """The file removed and the lock given back at the server's end; a later server's file stays."""
    try:
        _withdraw(root, sid)
    finally:
        release(root, sid)


def _withdraw(root, sid):
    ad = read(root)
    if ad is not None and ad[1] == sid:
        try:
            os.remove(os.path.join(root, FILE))
        except OSError:
            pass


def _frame(msg):
    data = json.dumps(msg, separators=(",", ":")).encode()
    return struct.pack("<I", len(data)) + data


def ask(port, timeout=ASK_S, hello_after=HELLO_AFTER_S):
    """Who listens on 127.0.0.1:port: ("new", id or None), ("old", session id or None) for a server from before
    'server_who', or None (nobody, or not a BeamNG.Earth server)."""
    end = time.monotonic() + timeout
    said_hello = False
    buf = b""
    try:
        with socket.create_connection((HOST, port), timeout=CONNECT_S) as s:
            s.sendall(_frame({"type": "server_who"}))
            hello_at = time.monotonic() + hello_after
            while True:
                now = time.monotonic()
                if now >= end:
                    return None
                if not said_hello and now >= hello_at:
                    s.sendall(_frame({"type": "hello", "protocol": 4}))
                    said_hello = True
                s.settimeout(max(0.01, (end if said_hello else min(end, hello_at)) - now))
                try:
                    data = s.recv(65536)
                except socket.timeout:
                    continue
                if not data:
                    return None
                buf += data
                while len(buf) >= 4:
                    n = struct.unpack_from("<I", buf)[0]
                    if n > MAX_ANSWER:
                        return None
                    if len(buf) < 4 + n:
                        break
                    try:
                        m = json.loads(buf[4:4 + n])
                        kind = m["type"]
                    except (ValueError, KeyError, TypeError):
                        return None
                    buf = buf[4 + n:]
                    if kind == "server_here":
                        return "new", m.get("id")
                    if kind == "hello" and "protocol" in m:
                        if m.get("serverId"):
                            return "new", m["serverId"]
                        return "old", m.get("sessionId")
    except OSError:
        return None


def _serves(root, who, ad):
    """who (ask's answer) is a server of this folder; ad: the folder's file."""
    if who is None or not isinstance(who[1], str):
        return False
    if who[0] == "new":
        return ad is not None and who[1] == ad[1]
    return bool(_SESSION.fullmatch(who[1])) and os.path.isdir(os.path.join(root, who[1]))


def running_here(root, asker=ask):
    """The port of a running server of this game folder, or None. Another folder's server, or another program on the
    usual port, is None: this folder's server starts beside it."""
    ad = read(root)
    if ad is not None and _serves(root, asker(ad[0]), ad):
        return ad[0]
    if ad is None or ad[0] != USUAL:
        if _serves(root, asker(USUAL), read(root)):
            return USUAL
    return None


def already_running(port):
    return (f"another BeamNG.Earth world server is already running for this game folder (port {port}), maybe left over "
            "from an earlier start. Close its window (or end 'BeamNG.Earth' in the task manager), then start again.")


def stuck(port):
    where = f" (port {port})" if port else ""
    return (f"an old BeamNG.Earth world server for this game folder is stuck{where}: it still runs but does not answer. "
            "End 'BeamNG.Earth' in the task manager (or restart the PC), then start again.")


def _cpu_s(root):
    """The processor time (s) that the server named in root's file has used, or None (an older server's file has no
    pid; not known on this system)."""
    try:
        with open(os.path.join(root, FILE), encoding="utf-8") as f:
            pid = json.loads(f.read(4096))["pid"]
        if type(pid) is not int or pid <= 0:
            return None
        if os.name != "nt":
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
                v = f.read().rpartition(")")[2].split()
            return (int(v[11]) + int(v[12])) / os.sysconf("SC_CLK_TCK")
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.c_void_p] * 4
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        h = k.OpenProcess(0x1000, False, pid)       # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            t = [ctypes.c_ulonglong() for _ in range(4)]        # created, ended, kernel, user (100 ns)
            return (t[2].value + t[3].value) / 1e7 if k.GetProcessTimes(h, *map(ctypes.byref, t)) else None
        finally:
            k.CloseHandle(h)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def _holder(root, asker):
    """The server that holds this folder's lock: ("running", port) or ("stuck", port or None);
    None when it ended meanwhile (the last start's, still closing when the next one came)."""
    since = time.monotonic()
    end, give_up, cpu = since + STUCK_S, since + BUSY_S, _cpu_s(root)
    while True:
        ad = read(root)
        if ad is not None and _serves(root, asker(ad[0]), ad):
            return "running", ad[0]
        if ad is None and asker(USUAL) == ("new", None):    # (it could not write its file)
            return "running", USUAL
        if not held(root):
            return None
        now = time.monotonic()
        if now >= end:
            used = _cpu_s(root)
            if ad is None or cpu is None or used is None or used - cpu < BUSY_SHARE * (now - since):
                return "stuck", ad and ad[0]
            if now >= give_up:
                return "running", ad[0]
            since, end, cpu = now, now + STUCK_S, used
        time.sleep(0.2)         # (it only starts now, its file comes in a moment)


def blocker(root, asker=ask):
    """What stops a new server of this folder: ("running", port), ("stuck", port or None), or None."""
    if held(root):
        what = _holder(root, asker)
        if what:
            return what
    here = running_here(root, asker)        # (one from before the lock, or on a drive without locks)
    return here and ("running", here)


def _take(root, sid):
    end = time.monotonic() + TAKE_S
    while True:
        got = hold(root, sid)
        if got is not False or time.monotonic() >= end:
            return got
        time.sleep(0.1)


def _refusal(what):
    return PortError(already_running(what[1]) if what[0] == "running" else stuck(what[1]))


async def listen(start, port, root, port_of, log, asker=ask):
    """(server, id): start(port) (a coroutine function: protocol.start_server on 127.0.0.1) on the port to use, and
    published in root when it is the usual start. id None: the file could not be written (on the usual port the game
    comes there anyway). PortError when the server cannot listen."""
    import asyncio              # (here: the launcher needs none of it)
    sid = secrets.token_hex(16)
    if port != USUAL:
        try:
            return await start(port), sid
        except OSError as e:
            raise PortError(f"port {port}, set with --port, cannot be used on this PC: another program uses it, or "
                            f"Windows has reserved it. Leave --port out and a free one is picked. ({e})") from e
    while await asyncio.to_thread(_take, root, sid) is False:
        what = await asyncio.to_thread(_holder, root, asker)
        if what:
            raise _refusal(what)
    try:
        return await _listen(start, root, sid, port_of, log, asker)
    except BaseException:
        release(root, sid)
        raise


async def _listen(start, root, sid, port_of, log, asker):
    """listen's usual start, the folder's lock taken (or none to be had)."""
    import asyncio
    here = await asyncio.to_thread(running_here, root, asker)
    if here:
        raise PortError(already_running(here))
    try:
        srv = await start(USUAL)
    except OSError as e:
        # (a server of this folder that began to listen since the look above: it answers once its file is written)
        here = await asyncio.to_thread(running_here, root, asker)
        if here:
            raise PortError(already_running(here)) from e
        try:
            srv = await start(0)
        except OSError as e2:
            raise PortError(f"no local connection could be opened on this PC: not on the usual port {USUAL}, and not "
                            "on any other. A security program or a network driver may be blocking it: restart the PC, "
                            f"then check its firewall or antivirus. ({e2})") from e2
        log.warning("the usual port %d cannot be used on this PC (another program has it, or Windows reserved it: %s); "
                    "using port %d, which the game is told", USUAL, e, port_of(srv))
        if not publish(root, port_of(srv), sid):
            srv.close()
            raise PortError(f"the usual port {USUAL} cannot be used on this PC, and the file that tells the game the "
                            f"other port cannot be written: {os.path.join(root, FILE)}. Check that this folder is not "
                            "read-only and that the drive is not full.") from e
        return srv, sid
    if not publish(root, USUAL, sid):
        log.warning("the port's file could not be written: %s", os.path.join(root, FILE))
        return srv, None
    return srv, sid
