"""Give each offline geotile build its own writable provider data on disk."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(os.environ.get("BNGE_GEO_TEST_SOURCE") or Path.home() / ".cache" / "beamng-earth")
# Provider inputs consumed by the Fells Point fixtures. Worker output starts empty in each copy.
PROVIDERS = ("dem", "mapdata", "mapdata-mirror", "roadz", "airports", "fra")


PREFIX = "geotile-"
OWNER = "owner.lock"            # in each copy, locked by the process that made it: the system drops the lock with it
FREE_GB = 20.0                  # what a copy leaves free on its drive, at least (it is about 8 GB of a player's cache)


def _lock(folder):
    """folder's owner file held (an open fd), or None: another process holds it, or the folder has none."""
    import xproc
    try:
        fd = os.open(folder / OWNER, os.O_RDWR)
    except OSError:
        return None
    if xproc._try_lock(fd):
        return fd
    os.close(fd)
    return None


def _remove(folder):
    """The copy removed, its owner file last: one that could not go whole (a file a child process still has open) is
    known by it to the next run."""
    for p in folder.iterdir():
        if p.name != OWNER:
            shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
    (folder / OWNER).unlink(missing_ok=True)
    folder.rmdir()


def remove_leftovers(disk):
    """The copies of runs that were stopped (their process is gone: its lock with it) removed; the names. A folder without
    an owner file is not known to be one and stays."""
    gone = []
    for folder in sorted(disk.glob(PREFIX + "*")):
        if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)() or not folder.is_dir():
            continue
        fd = _lock(folder)
        if fd is None:
            continue
        os.close(fd)            # (Windows removes no open file; two runs at it together: one finds less to remove)
        try:
            _remove(folder)
        except OSError as e:
            print(f"geo_test_cache: {folder} is a stopped run's and could not be removed whole: {e}", file=sys.stderr)
        else:
            gone.append(folder.name)
    return gone


def _bytes(folder):
    return sum(p.lstat().st_size for p in folder.rglob("*") if not p.is_dir()) if folder.is_dir() else 0


def _room(disk):
    """Skips the test when the copy would leave less than FREE_GB on disk's drive."""
    need, free = sum(_bytes(SOURCE / name) for name in PROVIDERS), shutil.disk_usage(disk).free
    if free - need < FREE_GB * 1e9:
        raise unittest.SkipTest(f"a copy of the map data takes {need / 1e9:.1f} GB and {disk} has {free / 1e9:.1f} GB free: "
                                f"less than {FREE_GB:g} GB would stay (BNGE_GEO_TEST_TMP: a folder on another drive)")


@contextmanager
def work_cache():
    disk = Path(os.environ.get("BNGE_GEO_TEST_TMP") or Path.home() / "bnge-tests")
    disk.mkdir(parents=True, exist_ok=True)
    remove_leftovers(disk)
    _room(disk)
    tmp = Path(tempfile.mkdtemp(prefix=PREFIX, dir=disk))
    (tmp / OWNER).touch()
    fd = _lock(tmp)
    try:
        if fd is None:
            raise RuntimeError(f"{tmp / OWNER} could not be locked")
        for name in PROVIDERS:
            src = SOURCE / name
            if not src.is_dir():
                continue
            dst = tmp / name
            if src.is_symlink():
                raise ValueError(f"linked geotile input: {src}")
            if sys.platform.startswith("linux"):
                subprocess.run(["cp", "-R", "--reflink=auto", "--", src, dst], check=True)
            else:
                shutil.copytree(src, dst, symlinks=True)
            # cp -R preserves links. Refuse the private copy before a worker can follow one.
            if any(p.is_symlink() for p in dst.rglob("*")):
                raise ValueError(f"linked file inside geotile input: {src}")
        _adopt_legacy_mapterhorn(tmp / "dem")
        yield str(tmp)
    finally:
        if fd is not None:
            os.close(fd)
        try:
            _remove(tmp)
        except OSError as e:            # (Windows: a file or folder still held; its owner file stays, the next run removes it)
            print(f"geotile copy not removed whole, left for the next run: {tmp} ({e})", flush=True)


def _adopt_legacy_mapterhorn(dem_dir):
    """Raw Mapterhorn tiles are keyed by release (dem/mapterhorn/<release>/<z>/...). A cache warmed before that has them
    in dem/mapterhorn/<z>/..., of no known release, which the code never reads (offline: DemUnavailable). In this private
    copy only, they are renamed under dem.IDENTITY_RELEASE (the release the old layout is defined to be, ELEVATION_ID 1),
    and only while that is the active pin: the player's cache and the code's lookups are untouched, and a tile is never
    read under another release than the one it is filed under."""
    import mtrelease
    IDENTITY_RELEASE = "0.0.13"  # the release the old layout is defined to be (dem.IDENTITY_RELEASE is gone since tq153)
    root = dem_dir / "mapterhorn"
    if mtrelease.pinned_release() != IDENTITY_RELEASE or not root.is_dir():
        return
    dst = root / mtrelease.release_dir(IDENTITY_RELEASE)
    for d in sorted(root.iterdir()):
        if not (d.is_dir() and d.name.isdigit()):
            continue
        if not (dst / d.name).exists():
            dst.mkdir(exist_ok=True)
            d.rename(dst / d.name)
            continue
        # The zoom dir exists already (other runs wrote tiles there): merge per file, never overwriting.
        for f in sorted(p for p in d.rglob("*") if p.is_file()):
            target = dst / d.name / f.relative_to(d)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                f.rename(target)
