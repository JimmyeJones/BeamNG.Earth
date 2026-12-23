"""What the tests need to run on Windows as they do on Linux; one place for the faults that came back in module after
module: links without the right to make them, the clock's step, files read while they are replaced, waits on a busy PC,
paths written with "/"."""
import contextlib
import os
import shutil
import struct
import time
import types
from unittest import mock

# time.monotonic's step (15.6 ms on Windows, ~0 elsewhere): two stamps in one step are equal, and a loop timer may fire
# (a gap between two stamps read) that much early
TICK_S = time.get_clock_info("monotonic").resolution
# How long something that must happen is waited for: the wait ends with it, so only a real hang takes all of it (a full
# PC takes many times a quiet one's time)
WAIT_S = 60.0
# The same for a place's whole far field or ground (120 s ran out on this at 246 s, beside other builds)
BUILD_S = 600.0


def no_link_right(e):
    """Windows without the right to make symbolic links (no Developer Mode, not elevated): WinError 1314."""
    return getattr(e, "winerror", None) == 1314


def link_dir(target, link):
    """A folder link: a symbolic link, or where Windows gives no right to one a junction (what mklink /J makes)."""
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError as e:
        if not no_link_right(e):
            raise
        import _winapi
        _winapi.CreateJunction(target, link)


def bundle_command(build_app, tmp, icon="icon.ico", onefile=True):
    """The PyInstaller command tools/build_app.py makes for the frozen app, not run. Only build_app's own subprocess is
    replaced: the module's run replaced for everybody also answered platform.machine() (npyguard, imported there), which
    asks "ver" when Windows is slow to answer its WMI question (2026-12-23: every few runs on a busy PC)."""
    with mock.patch.object(build_app, "subprocess") as sub:
        build_app.pyinstaller(tmp, icon, onefile=onefile, ver="0.0.0")
    return sub.run.call_args.args[0]


def deny_writes(path):
    """No one may write to the file or in the folder path from now on, its owner included; returns what allows it again
    (addCleanup). By its mode, on Windows by an access rule: a folder's read-only mark there stops nothing."""
    if os.name != "nt":
        mode = os.stat(path).st_mode
        os.chmod(path, mode & 0o555)
        return lambda: os.path.exists(path) and os.chmod(path, mode)
    import subprocess

    def icacls(*rule):
        subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "icacls.exe"), path, *rule], check=True,
                       stdout=subprocess.DEVNULL)
    icacls("/deny", "*S-1-1-0:(WD,AD)")         # (everyone: write data / add file, append data / add folder)
    return lambda: os.path.exists(path) and icacls("/remove:d", "*S-1-1-0")


def link_file(target, link):
    """A file link; a context manager to use it in. Where Windows gives no right to one (there is no junction to a
    file) link is a copy of target, its times too, whose lstat says reparse point meanwhile, as a link's does."""
    try:
        os.symlink(target, link)
        return contextlib.nullcontext()
    except OSError as e:
        if not no_link_right(e):
            raise
    shutil.copy2(target, link)
    real_lstat, at = os.lstat, os.path.normcase(os.path.abspath(link))

    def lstat(path, *a, **k):
        st = real_lstat(path, *a, **k)
        if isinstance(path, (str, os.PathLike)) and os.path.normcase(os.path.abspath(path)) == at:
            return types.SimpleNamespace(st_mode=st.st_mode, st_mtime=st.st_mtime, st_size=st.st_size,
                                         st_file_attributes=0x400)
        return st
    return mock.patch("os.lstat", lstat)


def read_replaced(path):
    """The text of a file another thread or process replaces, or None when it is not there yet (Windows: nor while the
    rename that makes it is under way, a PermissionError; one that stays is a wait that runs out)."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (FileNotFoundError, PermissionError):
        return None


def posix(path):
    """path as the tests' literals write it, with "/"."""
    return os.fspath(path).replace(os.sep, "/")


def lf(body):
    """A text file's bytes as git keeps them (core.autocrlf checks them out with CRLF on Windows)."""
    return body.replace(b"\r\n", b"\n")


def font_chars(path):
    """The code points a TrueType font's best Unicode cmap maps to a glyph (formats 4 and 12), as fontTools'
    getBestCmap gives them: for where fontTools (a build tool, not in requirements.txt) is not installed."""
    with open(path, "rb") as f:
        b = f.read()
    at = next(struct.unpack_from(">I", b, 12 + 16 * i + 8)[0] for i in range(struct.unpack_from(">H", b, 4)[0])
              if b[12 + 16 * i:16 + 16 * i] == b"cmap")
    subs = {struct.unpack_from(">HH", b, at + 4 + 8 * i): at + struct.unpack_from(">I", b, at + 8 + 8 * i)[0]
            for i in range(struct.unpack_from(">H", b, at + 2)[0])}
    t = next(subs[k] for k in ((3, 10), (0, 6), (0, 4), (3, 1), (0, 3), (0, 2), (0, 1), (0, 0)) if k in subs)
    fmt, out = struct.unpack_from(">H", b, t)[0], set()
    if fmt == 12:
        for i in range(struct.unpack_from(">I", b, t + 12)[0]):
            first, last, glyph = struct.unpack_from(">III", b, t + 16 + 12 * i)
            out.update(c for c in range(first, last + 1) if glyph + c - first)
        return out
    if fmt != 4:
        raise ValueError(f"cmap format {fmt}")
    n = struct.unpack_from(">H", b, t + 6)[0] // 2
    ends, starts, deltas, offs = (struct.unpack_from(f">{n}H", b, t + 14 + 2 * n * k + (2 if k else 0))
                                  for k in range(4))
    for i in range(n):
        for c in range(starts[i], min(ends[i], 0xFFFE) + 1):
            g = c
            if offs[i]:
                g = struct.unpack_from(">H", b, t + 16 + 6 * n + 2 * i + offs[i] + 2 * (c - starts[i]))[0]
            if g and (g + deltas[i]) & 0xFFFF:
                out.add(c)
            elif not offs[i] and (c + deltas[i]) & 0xFFFF:
                out.add(c)
    return out
