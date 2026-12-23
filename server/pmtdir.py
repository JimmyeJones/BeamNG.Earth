"""PMTiles' stored header and directories, checked when they come from the disk (pmtiles, bnwt, osmtagshards, mtarchive):
one a power loss damaged keeps its name and often its length, and every tile looked up in it failed for good (or, in one
of zeros, which reads as a directory without entries, was kept as a tile the archive does not have)."""
import fast
import staging

HEAD_BYTES = 16384      # each reader's first read of an archive (its own HEAD_BYTES); the whole archive when smaller


def dir_ok(b):
    """Can a directory's stored bytes (gzip, with its CRC) be read? None is empty."""
    if staging.zeroed(b):
        return False
    try:
        fast._ef.pmt_find(b, 0)
        return True
    except ValueError:
        return False


def head_ok(b):
    """Is b a sound first read of an archive: its header, and the root directory where a read of HEAD_BYTES holds the
    whole of it?"""
    try:
        h = fast._ef.pmt_header(b)
    except ValueError:
        return False
    if not h["internal_compression"]:
        return False                    # (0: "unknown", a hole over it: every archive read here says 1 or 2)
    ro, rl = h["root_offset"], h["root_length"]
    if ro + rl > len(b):
        return len(b) >= HEAD_BYTES     # (else cut short)
    return dir_ok(b[ro:ro + rl])
