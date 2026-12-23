"""serverport.py: the server's port when the usual one cannot be had, the file the game finds it by, and who is asked
before anyone is trusted; net.lua itself (lupa) over real sockets against it."""
import asyncio
import functools
import inspect
import json
import logging
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT))
import earthargs  # noqa: E402
import earthd  # noqa: E402
import launcher  # noqa: E402
import protocol  # noqa: E402
import serverport  # noqa: E402

NET = ROOT / "mod/beamng_earth/lua/ge/extensions/beamngEarth/net.lua"
LOG = logging.getLogger("test.serverport")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Loop:
    """An event loop on a thread of its own."""

    def __enter__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        return self

    def run(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(30)

    def __exit__(self, *_):
        async def end():
            tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        self.run(end())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.loop.close()


class Fake:
    """A server of one game folder: serverport.listen and earthd's own first_message, then the hellos noted.
    old: a server from before 'server_who'."""

    def __init__(self, lp, user_dir, old=False):
        self.lp, self.root, self.old = lp, serverport.folder(user_dir), old
        self.user_dir = user_dir
        self.server_id, self.games, self.srv = None, [], None
        self.sid = "20261222-120000-" + os.urandom(2).hex()
        os.makedirs(os.path.join(self.root, self.sid), exist_ok=True)

    def other_game(self, path):
        return earthd.Server.other_game(self, path)

    async def handle(self, reader, writer):
        conn = types.SimpleNamespace(s=self, reader=reader, writer=writer)
        try:
            while True:
                msg = await (protocol.read_message(reader) if self.old else earthd.Connection.first_message(conn))
                if msg is None:
                    return
                if msg["type"] == "hello":
                    self.games.append(msg)
                    earthd.Server.check_user_dir(self, types.SimpleNamespace(send=self.games.append), msg.get("userPath"))
                    m = {"type": "hello", "protocol": 4, "sessionId": self.sid}
                    if self.server_id:
                        m["serverId"] = self.server_id
                    writer.write(protocol.encode(m))
        except (ConnectionError, protocol.ProtocolError):
            pass
        finally:
            writer.close()

    def start(self, port=None):
        def begin(p):
            return protocol.start_server(self.handle, "127.0.0.1", p, rust=False)
        port = serverport.USUAL if port is None else port
        if self.old:
            self.srv = self.lp.run(begin(port))
        else:
            self.srv, self.server_id = self.lp.run(serverport.listen(begin, port, self.root, protocol.listen_port, LOG))
        self.port = protocol.listen_port(self.srv)
        return self

    def stop(self):
        async def end():
            self.srv.close()
        self.lp.run(end())
        if self.server_id:
            serverport.withdraw(self.root, self.server_id)


class Base(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.a, self.b = os.path.join(tmp.name, "a"), os.path.join(tmp.name, "b")
        self.usual = free_port()        # (never the real one: a player's server may run on this PC)
        p = mock.patch.object(serverport, "USUAL", self.usual)
        p.start()
        self.addCleanup(p.stop)
        self.lp = Loop().__enter__()
        self.addCleanup(self.lp.__exit__)

    def hold(self, answer=None):
        """Another program on the usual port: silent, or answering everything with these bytes."""
        s = socket.create_server(("127.0.0.1", self.usual))
        self.addCleanup(s.close)

        def serve():
            keep = []
            while True:
                try:
                    c, _ = s.accept()
                except OSError:
                    for c in keep:
                        c.close()
                    return
                keep.append(c)
                if answer:
                    c.sendall(answer)
        threading.Thread(target=serve, daemon=True).start()


class ListenTest(Base):
    def test_the_usual_port_when_free(self):
        f = Fake(self.lp, self.a).start()
        self.assertEqual(f.port, self.usual)
        self.assertEqual(serverport.read(f.root), (self.usual, f.server_id))
        self.assertEqual(serverport.ask(f.port), ("new", f.server_id))
        self.assertEqual(f.games, [], "asked, no game connection made")
        self.assertEqual(f.srv.sockets[0].getsockname()[0], "127.0.0.1")
        f.stop()
        self.assertIsNone(serverport.read(f.root), "the file goes with the server")

    def test_another_port_when_not(self):
        self.hold(b"SSH-2.0-other\r\n")
        f = Fake(self.lp, self.a).start()
        self.assertNotEqual(f.port, self.usual)
        self.assertEqual(serverport.read(f.root), (f.port, f.server_id))
        self.assertEqual([s.getsockname()[0] for s in f.srv.sockets], ["127.0.0.1"], "this PC only")

    def test_reserved_range_errors(self):
        # (a bind refused with nothing listening: 10048 WSL2's mirrored range, 10013 an excluded range)
        for code in (10048, 10013):
            tried = []

            async def start(p):
                tried.append(p)
                if p:
                    raise OSError(code, "refused")
                return types.SimpleNamespace(port=50001, close=lambda: None)
            _srv, sid = self.lp.run(serverport.listen(start, self.usual, serverport.folder(self.a), lambda s: s.port, LOG))
            self.assertEqual((tried, serverport.read(serverport.folder(self.a))), ([self.usual, 0], (50001, sid)))
            serverport.withdraw(serverport.folder(self.a), sid)

    def test_two_folders_two_servers(self):
        fa, fb = Fake(self.lp, self.a).start(), Fake(self.lp, self.b).start()
        self.assertEqual(fa.port, self.usual)
        self.assertNotEqual(fb.port, self.usual)
        self.assertEqual(serverport.running_here(fa.root), fa.port)
        self.assertEqual(serverport.running_here(fb.root), fb.port)

    def test_one_server_a_folder(self):
        first = Fake(self.lp, self.a).start()
        with self.assertRaisesRegex(serverport.PortError, "already running for this game folder"):
            Fake(self.lp, self.a).start()
        self.assertEqual(serverport.read(first.root)[1], first.server_id, "the first one's file stays")

    def test_one_server_a_folder_on_another_port(self):
        self.hold(b"\0\0\0\0")
        Fake(self.lp, self.a).start()
        with self.assertRaisesRegex(serverport.PortError, "already running for this game folder"):
            Fake(self.lp, self.a).start()

    def test_an_older_server(self):
        old = Fake(self.lp, self.a, old=True).start()
        self.assertEqual(serverport.ask(old.port, hello_after=0.2), ("old", old.sid))
        self.assertEqual(serverport.running_here(serverport.folder(self.a)), self.usual, "this folder's: its session is here")
        self.assertIsNone(serverport.running_here(serverport.folder(self.b)), "not that folder's")

    def test_a_port_by_hand_is_that_port_and_unpublished(self):
        mine = Fake(self.lp, self.a).start()
        port = free_port()
        f = Fake(self.lp, self.a).start(port)       # (a test server beside the player's own, on the same folder)
        self.assertEqual(f.port, port)
        self.assertEqual(serverport.read(f.root), (mine.port, mine.server_id), "the player's file untouched")
        f.stop()
        self.assertEqual(serverport.read(f.root), (mine.port, mine.server_id))
        with self.assertRaisesRegex(serverport.PortError, f"port {port}, set with --port"):
            with socket.create_server(("127.0.0.1", port)):
                Fake(self.lp, self.b).start(port)

    def test_plain_words_when_nothing_works(self):
        async def start(p):
            raise OSError(10013, "refused")
        with self.assertRaisesRegex(serverport.PortError, "no local connection could be opened on this PC"):
            self.lp.run(serverport.listen(start, self.usual, serverport.folder(self.a), None, LOG))
        self.hold()
        os.makedirs(self.b)
        Path(self.b, "temp").write_text("a file where the folder goes")
        with self.assertRaisesRegex(serverport.PortError, "cannot be written"):
            f = Fake.__new__(Fake)
            f.lp, f.root, f.old = self.lp, serverport.folder(self.b), False
            f.start()

    def test_two_starts_at_once(self):
        """One server a folder whatever the gap, with the usual port free and with it reserved (WSL2)."""
        for reserved in (False, True):
            for gap in (0, 0.02, 0.1, 0.3):
                with self.subTest(reserved=reserved, gap=gap), mock.patch.object(serverport, "TAKE_S", 0.5), \
                        tempfile.TemporaryDirectory(dir=os.path.dirname(self.a)) as d:
                    fakes = [Fake(self.lp, d), Fake(self.lp, d)]

                    async def one(f, wait):
                        async def begin(p):
                            if reserved and p == serverport.USUAL:
                                raise OSError(10013, "reserved")
                            return await protocol.start_server(f.handle, "127.0.0.1", p, rust=False)
                        await asyncio.sleep(wait)
                        try:
                            f.srv, f.server_id = await serverport.listen(begin, serverport.USUAL, f.root,
                                                                         protocol.listen_port, LOG)
                        except serverport.PortError as e:
                            return str(e)

                    async def both():
                        return await asyncio.gather(one(fakes[0], 0), one(fakes[1], gap))
                    said = self.lp.run(both())
                    up = [f for f in fakes if f.srv]
                    self.assertEqual(len(up), 1, said)
                    self.assertIn("already running for this game folder", next(x for x in said if x))
                    self.assertEqual(serverport.read(up[0].root), (protocol.listen_port(up[0].srv), up[0].server_id))
                    up[0].stop()

    def other_process(self, root, more=""):
        """Another process that holds root's lock, started and ready."""
        code = (f"import sys, time; sys.path.insert(0, {str(ROOT / 'server')!r}); import serverport as sp\n"
                f"assert sp.hold({root!r}, 'a' * 32)\n{more}\nprint('ready', flush=True); time.sleep(60)")
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.assertEqual(p.stdout.readline().strip(), "ready")
        return p

    def test_a_crash_leaves_no_lock(self):
        root = serverport.folder(self.a)
        p = self.other_process(root, f"sp.publish({root!r}, 50001, 'a' * 32)")
        self.assertTrue(serverport.held(root))
        p.kill()                        # (nothing of its own clean-up runs)
        p.wait()
        self.assertTrue(os.path.exists(os.path.join(root, serverport.LOCK)))
        t = time.monotonic()
        f = Fake(self.lp, self.a).start()
        self.assertLess(time.monotonic() - t, 3)
        self.assertEqual(serverport.read(root), (f.port, f.server_id))

    def test_a_stuck_server_is_said_and_left_alone(self):
        root = serverport.folder(self.a)
        p = self.other_process(root, "import socket; s = socket.create_server(('127.0.0.1', 0))\n"
                               f"sp.publish({root!r}, s.getsockname()[1], 'a' * 32)")
        port = serverport.read(root)[0]
        quick = functools.partial(serverport.ask, timeout=0.3, hello_after=0.1)
        with mock.patch.object(serverport, "STUCK_S", 0.5), mock.patch.object(serverport, "TAKE_S", 0.2):
            self.assertEqual(serverport.blocker(root, quick), ("stuck", port))
            with self.assertRaisesRegex(serverport.PortError, "is stuck"):
                self.lp.run(serverport.listen(None, self.usual, root, None, LOG, quick))
        self.assertIsNone(p.poll(), "it still runs")
        self.assertEqual(serverport.read(root), (port, "a" * 32), "its file stays")
        self.assertIsNone(serverport.blocker(serverport.folder(self.b), quick), "another folder starts")

    def test_a_silent_server_at_work_is_not_stuck(self):
        """A PC at 100 %: no answer in time, but its processor time grows. Asked for longer, never called stuck."""
        root = serverport.folder(self.a)
        p = self.other_process(root, f"sp.publish({root!r}, 50001, 'a' * 32)\nprint('ready', flush=True)\n"
                                     "while True: pass")
        quick = functools.partial(serverport.ask, timeout=0.3, hello_after=0.1)
        with mock.patch.object(serverport, "STUCK_S", 0.5), mock.patch.object(serverport, "BUSY_S", 2.5):
            t = time.monotonic()
            self.assertEqual(serverport.blocker(root, quick), ("running", 50001))
            self.assertGreater(time.monotonic() - t, 2.4)
            answers = iter([None] * 6)      # (it answers at last)
            self.assertEqual(serverport.blocker(root, lambda port: next(answers, ("new", "a" * 32))), ("running", 50001))
        self.assertIsNone(p.poll(), "it still runs")

    def test_a_server_that_ends_while_it_is_asked(self):
        """An old server still closing (the app quit and started again at once): silent, then gone. Never "stuck"."""
        root = serverport.folder(self.a)
        quick = functools.partial(serverport.ask, timeout=0.3, hello_after=0.1)

        def closing():
            p = self.other_process(root, f"sp.publish({root!r}, 50001, 'a' * 32)")
            self.assertTrue(serverport.held(root))
            t = threading.Timer(1.0, p.kill)
            t.start()
            self.addCleanup(t.join)
        with mock.patch.object(serverport, "STUCK_S", 4.0), mock.patch.object(serverport, "TAKE_S", 0.2):
            closing()
            self.assertIsNone(serverport.blocker(root, quick), "the launcher starts its server")
            closing()
            f = Fake(self.lp, self.a).start()
            self.assertEqual(serverport.read(root), (f.port, f.server_id), "the server takes the folder")

    def test_a_folder_without_locks(self):
        with mock.patch.object(serverport, "_lock", lambda f: None):
            f = Fake(self.lp, self.a).start()
            with self.assertRaisesRegex(serverport.PortError, "already running"):
                Fake(self.lp, self.a).start()
            f.stop()

    def test_files_that_say_nothing(self):
        root = serverport.folder(self.a)
        os.makedirs(root)
        for text in ("", "x", "[]", '{"port": 1}', json.dumps({"port": 0, "id": "a" * 32}),
                     json.dumps({"port": 50001, "id": "../x"}), json.dumps({"port": "1", "id": "a" * 32})):
            Path(root, serverport.FILE).write_text(text)
            self.assertIsNone(serverport.read(root), text)

    def test_ask_other_programs(self):
        self.assertIsNone(serverport.ask(self.usual), "nobody")
        self.hold(b"HTTP/1.1 400 Bad Request\r\n\r\n")
        self.assertIsNone(serverport.ask(self.usual))

    def test_the_file_comes_back(self):
        f = Fake(self.lp, self.a).start()
        path = os.path.join(f.root, serverport.FILE)
        fut = asyncio.run_coroutine_threadsafe(serverport.keep(f.root, f.port, f.server_id, 0.05), self.lp.loop)
        os.remove(path)                 # (the game's temp folder emptied)
        end = time.monotonic() + 5
        while serverport.read(f.root) is None and time.monotonic() < end:
            time.sleep(0.02)
        self.assertEqual(serverport.read(f.root), (f.port, f.server_id))
        serverport.publish(f.root, 50001, "c" * 32)
        time.sleep(0.3)
        self.assertEqual(serverport.read(f.root), (50001, "c" * 32), "a later server's is left alone")
        fut.cancel()

    def test_the_same_constants(self):
        lua = NET.read_text(encoding="utf-8")
        with mock.patch.object(serverport, "USUAL", launcher.SERVER_PORT):
            self.assertIn(f"USUAL_PORT = {serverport.USUAL}\n", lua)
            self.assertEqual(earthargs.build_parser(earthargs.LIGHT).parse_args([]).port, launcher.SERVER_PORT)
        self.assertIn(f"'/temp/beamngEarth/{serverport.FILE}'", lua)
        self.assertIn("serverport.listen(", inspect.getsource(earthd.main_async))


class LauncherTest(Base):
    def setUp(self):
        super().setUp()
        for obj, name, v in ((launcher, "SERVER_PORT", self.usual), (launcher, "LISTENING", {"port": self.usual})):
            p = mock.patch.object(obj, name, v)
            p.start()
            self.addCleanup(p.stop)

    def test_only_this_folders_server_stops_a_start(self):
        f = Fake(self.lp, self.a).start()
        self.assertEqual(launcher.server_in_the_way(self.a, self.usual), ("running", self.usual))
        self.assertIsNone(launcher.server_in_the_way(self.b, self.usual), "another folder's server")
        self.assertEqual(f.port, self.usual)
        port = free_port()
        with socket.create_server(("127.0.0.1", port)):
            self.assertEqual(launcher.server_in_the_way(self.b, port), ("running", port), "a port by hand: anything on it")

    def test_ready_on_whichever_port_it_took(self):
        proc = types.SimpleNamespace(poll=lambda: None)
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "server.log")
            Path(log).write_text("earthd listening on 127.0.0.1:50321 session x\n")
            said = []
            with mock.patch.object(launcher, "say", said.append), mock.patch.object(launcher, "row"):
                launcher.server_up(proc, log, self.usual, False)
            self.assertEqual(launcher.LISTENING["port"], 50321)
            self.assertIn("50321", said[0])
            self.assertFalse(launcher.wait_server_ready(proc, log, 50322, timeout=0.4), "a port by hand: that one")

    def test_the_reason_reaches_the_player(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "server.log")
            Path(log).write_text("2026-12-22 10:00:00,000 ERROR earthd: " + serverport.already_running(50321) + "\n")
            text = launcher.server_start_diagnostic(types.SimpleNamespace(poll=lambda: 1), log)
        self.assertIn("already running for this game folder (port 50321)", text)


class Game:
    """net.lua in lupa over real non-blocking sockets, reading its own user folder."""

    def __init__(self, user_dir, usual, args=()):
        import lupa.luajit21 as lupa
        self.lua = lua = lupa.LuaRuntime(unpack_returned_tuples=True, encoding="latin-1")
        lua.execute(f"package.path = [[{(NET.parents[1]).as_posix()}/?.lua;]] .. package.path")
        g = lua.globals()

        def read_file(p):
            try:
                return Path(user_dir, p.lstrip("/")).read_text()
            except OSError:
                return None

        def table(v):
            return lua.table_from({k: table(x) for k, x in v.items()}) if isinstance(v, dict) else v
        g.readFile = read_file
        g.jsonDecode = lambda s, *_: table(json.loads(s))
        g.py_encode = lambda t: json.dumps(dict(t))
        g.py_tcp, g.py_args = Sock, lua.table_from(list(args))
        g.py_user = self.user = user_dir + os.sep
        lua.execute("""
          jsonEncode = function(t) return py_encode(t) end
          FS = { getUserPath = function() return py_user end }
          Engine = { getStartingArgs = function() return py_args end }
          package.loaded.socket = { tcp = function()
            local s, c = py_tcp(), {}
            function c:settimeout() end
            function c:setoption() end
            function c:connect(h, p) return s.connect(h, p) end
            function c:getpeername() return s.peer() end
            function c:send(d, i, j) return s.send(d:sub(i or 1, j or #d), i or 1) end
            function c:receive() return s.receive() end
            function c:close() s.close() end
            return c
          end }""")
        src = NET.read_text(encoding="utf-8").replace("USUAL_PORT = 47613", f"USUAL_PORT = {usual}")
        self.net = lua.execute(src)
        self.events = []

    def until(self, seconds, stop=lambda g: g.net.isConnected()):
        end, last = time.monotonic() + seconds, time.monotonic()
        while time.monotonic() < end:
            now = time.monotonic()
            for m in self.net.update(now - last).values():
                self.events.append(m["type"])
                if m["type"] == "_connected":
                    self.net.send(self.lua.table_from({"type": "hello", "protocol": 4, "game": "real",
                                                                 "userPath": self.user}))
            last = now
            if stop(self):
                return True
            time.sleep(0.01)
        return False


class Sock:
    def __init__(self):
        self.s = socket.socket()
        self.s.setblocking(False)

    def connect(self, host, port):
        try:
            self.s.connect((host, int(port)))
        except BlockingIOError:
            return None, "timeout"
        except OSError as e:
            return None, str(e)
        return 1, None

    def peer(self):
        try:
            return self.s.getpeername()[0]
        except OSError:
            return None

    def send(self, d, first):
        try:
            return int(first) - 1 + self.s.send(d.encode("latin-1")), None, None
        except BlockingIOError:
            return None, "timeout", int(first) - 1
        except OSError as e:
            return None, str(e), int(first) - 1

    def receive(self):
        try:
            d = self.s.recv(65536)
        except BlockingIOError:
            return None, "timeout", ""
        except OSError as e:
            return None, str(e), ""
        return (None, "timeout", d.decode("latin-1")) if d else (None, "closed", "")

    def close(self):
        self.s.close()


class GameTest(Base):
    def game(self, user_dir, *args):
        g = Game(user_dir, self.usual, args)
        self.addCleanup(g.net.close)
        return g

    def real(self, f):
        """The games that said the mod's own hello (not the question's bare one)."""
        end = time.monotonic() + 3
        while time.monotonic() < end and not any(m.get("game") for m in f.games):
            time.sleep(0.02)
        return sum(1 for m in f.games if m.get("game"))

    def test_the_port_taken_by_another_program(self):
        self.hold(b"SSH-2.0-other\r\n")
        f = Fake(self.lp, self.a).start()
        g = self.game(self.a)
        self.assertTrue(g.until(5))
        self.assertEqual((int(g.net.PORT), self.real(f)), (f.port, 1))

    def test_the_game_started_first(self):
        self.hold()
        g = self.game(self.a)
        self.assertFalse(g.until(1.5))
        f = Fake(self.lp, self.a).start()
        self.assertTrue(g.until(12))
        self.assertEqual(int(g.net.PORT), f.port)

    def test_two_games_two_servers(self):
        fa, fb = Fake(self.lp, self.a).start(), Fake(self.lp, self.b).start()
        ga, gb = self.game(self.a), self.game(self.b)
        self.assertTrue(ga.until(5) and gb.until(5))
        self.assertEqual((int(ga.net.PORT), int(gb.net.PORT)), (fa.port, fb.port))
        self.assertEqual((self.real(fa), self.real(fb)), (1, 1))

    def test_the_other_folders_server_is_not_taken(self):
        fa = Fake(self.lp, self.a).start()
        g = self.game(self.b)
        self.assertFalse(g.until(5))
        self.assertEqual((fa.games, g.events), ([], []))

    def saving(self):
        """app.json in a folder of its own, and the folder saved in it (apppaths)."""
        import apppaths
        for d in (self.a, self.b):
            os.makedirs(os.path.join(d, "mods"), exist_ok=True)
        p = mock.patch.object(apppaths, "data_dir", return_value=os.path.join(os.path.dirname(self.a), "data"))
        p.start()
        self.addCleanup(p.stop)
        return apppaths.saved_user_dir

    def test_the_game_s_folder_was_moved(self):
        """GitHub #770: the app serves a, the game reads b: noticed, saved, said; the next start is found."""
        saved = self.saving()
        fa = Fake(self.lp, self.a).start()
        g = self.game(self.b)
        self.assertTrue(g.until(20, lambda g: "user_dir_mismatch" in g.events))
        self.assertEqual(saved(), os.path.normpath(self.b))
        self.assertEqual(g.net.problem(), "moved")
        self.assertEqual((fa.games, g.net.isConnected()), ([], False), "and it is no game of that server")
        fa.stop()
        fb = Fake(self.lp, saved()).start()     # (the app started again: launcher.user_folder)
        self.assertTrue(g.until(15))
        self.assertEqual((int(g.net.PORT), g.net.problem()), (fb.port, None))

    def test_a_second_game_changes_nothing(self):
        saved = self.saving()
        fa = Fake(self.lp, self.a).start()
        ga = self.game(self.a)
        self.assertTrue(ga.until(5))
        self.real(fa)
        gb = self.game(self.b)                  # (before its own server)
        self.assertFalse(gb.until(11))
        self.assertEqual((saved(), gb.events, gb.net.problem()), (None, [], "other"))
        fb = Fake(self.lp, self.b).start()
        self.assertTrue(gb.until(8))
        self.assertEqual((int(gb.net.PORT), self.real(fb), saved()), (fb.port, 1, None))

    def test_who_is_a_second_game(self):
        saved = self.saving()
        fa, fb = Fake(self.lp, self.a).start(), Fake(self.lp, self.b).start()
        self.assertEqual(fa.other_game(self.b), "other", "its own server runs")
        with mock.patch.object(serverport, "held", lambda root: False):
            self.assertEqual(fa.other_game(self.b), "other", "... seen on a drive without locks too")
        earthd.Server.check_user_dir(fa, types.SimpleNamespace(send=fa.games.append), self.b)     # (an older mod's hello)
        self.assertEqual((saved(), fa.games[-1]["type"]), (None, "user_dir_mismatch"), "told, not saved")
        fb.stop()
        self.assertEqual((fa.other_game(self.a), fa.other_game("C:/users/steamuser/x"), fa.other_game(7)),
                         ("same", "unknown", "unknown"))
        self.assertIsNone(saved())
        import apppaths
        apppaths.set_user_dir(self.a)
        self.assertEqual((fa.other_game(self.b), saved()), ("moved", os.path.normpath(self.b)))
        earthd.Server.check_user_dir(fa, None, self.a)
        self.assertEqual(saved(), os.path.normpath(self.a), "our own game came: the folder it had is back")
        self.assertEqual((fa.other_game(self.b), saved()), ("other", os.path.normpath(self.a)))

    def test_a_restart_on_another_port(self):
        f = Fake(self.lp, self.a).start()
        g = self.game(self.a)
        self.assertTrue(g.until(5))
        f.stop()
        self.lp.run(asyncio.sleep(0))
        g.net.close()               # (asyncio's close leaves the connection open; a server's end does not)
        self.hold()
        f2 = Fake(self.lp, self.a).start()
        self.assertTrue(g.until(8))
        self.assertEqual(int(g.net.PORT), f2.port)

    def test_an_older_app(self):
        f = Fake(self.lp, self.a, old=True).start()
        g = self.game(self.a)
        self.assertTrue(g.until(6))
        self.assertEqual(self.real(f), 1)

    def test_an_older_mod(self):
        # (says hello at once, on the usual port)
        f = Fake(self.lp, self.a).start()
        with socket.create_connection(("127.0.0.1", self.usual), timeout=5) as s:
            d = b'{"type":"hello","protocol":4}'
            s.sendall(struct.pack("<I", len(d)) + d)
            with s.makefile("rb") as r:
                n = struct.unpack("<I", r.read(4))[0]
                self.assertEqual(json.loads(r.read(n))["type"], "hello")
        self.assertEqual(len(f.games), 1)

    def test_bngeport(self):
        port = free_port()
        Fake(self.lp, self.a).start()
        f = Fake(self.lp, self.a).start(port)
        g = self.game(self.a, "-bngeport", str(port))
        self.assertTrue(g.until(5))
        self.assertEqual((int(g.net.PORT), self.real(f)), (port, 1))


if __name__ == "__main__":
    unittest.main()
