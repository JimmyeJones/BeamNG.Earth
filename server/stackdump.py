"""Every thread's stack of this process written to the server log in ONE piece (a slow road tile, a slow cell plan):
faulthandler writes to a file descriptor, line by line; several worker processes dumping at once onto the shared stderr
interleaved character by character into an unreadable log (2026-11-06). Dumped to a temporary file first, then logged
as one record."""
import logging
import os
import sys
import tempfile
import threading

import jobtrace

log = logging.getLogger("earthd.stackdump")


CAP = 100               # threads faulthandler writes (then a line "...")
DEPTH = 40              # frames of a thread written here


def _frames_text(f):
    out = []
    while f is not None and len(out) < DEPTH:
        co = f.f_code
        out.append(f'  File "{co.co_filename}", line {f.f_lineno} in {co.co_name}')
        f = f.f_back
    return "\n".join(out)


def thread_stack(ident):
    """Thread ident's stack, the innermost frame first, or "" when it has ended (no source file read, no lock)."""
    f = sys._current_frames().get(ident)
    return "" if f is None else _frames_text(f)


def _past_cap(text):
    """The stacks of the threads faulthandler left out of its dump text (it stops at CAP, the newest first: the thread
    that did the work was the one missing behind 92 idle pool threads, #174), the pools' idle ones only counted."""
    if not any(ln.strip() == "..." for ln in text.splitlines()):
        return ""
    listed = {int(ln.split("0x", 1)[1].split()[0], 16) for ln in text.splitlines()
              if ln.startswith(("Thread 0x", "Current thread 0x"))}
    names = {i: t.name for i, t in list(threading._active.items())}
    out, idle = [], 0
    for i, f in list(sys._current_frames().items()):
        if i in listed:
            continue
        if f.f_code.co_name == "_worker" and os.path.basename(f.f_code.co_filename) == "thread.py":
            idle += 1
            continue
        out.append(f"Thread 0x{i:016x} [{names.get(i, '?')}] (most recent call first):\n{_frames_text(f)}")
    return "\n\n".join(out + [f"({idle} more idle pool threads)"])


def dump(what):
    """Log every thread's stack of this process under the heading `what` (one warning)."""
    import faulthandler
    try:
        with tempfile.TemporaryFile("w+") as fh:
            faulthandler.dump_traceback(file=fh, all_threads=True)
            fh.flush()
            fh.seek(0)
            text = fh.read()
        try:
            more = _past_cap(text)
            text = text + "\n" + more if more else text
        except Exception:       # (faulthandler's part alone then)
            pass
        log.warning("%s (process %d); its threads' stacks:\n%s", what, os.getpid(), text)
    except Exception:           # (diagnostics only)
        return
    # (BNGE_JOBTRACE, tq449: the plan threads and the threads past faulthandler's 100, after the dump itself is in
    # the log: its own warning, never in the way of the first; jobtrace imported at this module's import, so a stuck
    # process's dump takes no import lock)
    if jobtrace.ON:
        try:
            more = jobtrace.stacks_more(text)
            if more:
                log.warning("%s (process %d); the job trace's stacks:\n%s", what, os.getpid(), more)
        except Exception:
            pass


def watch(seconds, what):
    """A timer that dumps (dump(what)) when not cancelled within `seconds`. Returns it (cancel() when done)."""
    t = threading.Timer(seconds, dump, args=(what,))
    t.daemon = True
    t.start()
    return t
