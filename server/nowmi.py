"""Windows: Python's platform module kept off WMI, in every process that imports this module (npyguard and netfetch do).

platform.machine(), system() and uname() ask WMI first (Python 3.12: _wmi.exec_query, twice). Its helper thread keeps a
pointer into the stack of the thread that asked, and that one gives up after 1 s (0.1 s for the connection to WMI). On a
busy PC the helper goes on after that and ends with CloseHandle on whatever number lies there by then: any handle of the
process (CPython 3.12.10, the last 3.12 with an installer, has it; the 3.13 and 3.14 branches copy the data instead).
Seen here: the handle of Windows' own CSR port closed, so that the next DLL with a manifest ended the process (c0000005 in
ntdll RtlAllocateHeap, 2026-12-22). A module's output pipe closed is a process that ends without a word.

The answers come from sys.getwindowsversion() and, as in platform's own fallback, the PROCESSOR_* variables: no thread, no
wait (a query took 0.1-0.2 s, over 2 s on a busy CPU), and no `cmd /c ver`, which platform's fallback for the version
starts."""
import platform
import sys


def _query(table, *keys):
    """platform._wmi_query's stand-in: the operating system's row; OSError for the CPU's (platform then reads the
    environment, as where there is no WMI)."""
    if table != "OS":
        raise OSError("not asked (nowmi)")
    v = sys.getwindowsversion()
    row = {"Version": "%d.%d.%d" % (v.major, v.minor, v.build), "ProductType": str(v.product_type),
           "BuildType": "Multiprocessor Free", "ServicePackMajorVersion": str(v.service_pack_major),
           "ServicePackMinorVersion": str(v.service_pack_minor)}
    try:
        return tuple(row[k] for k in keys)
    except KeyError as e:
        raise OSError(f"not known (nowmi): {e}") from None


def apply():
    """True when platform asks no WMI from now on (False: not Windows, or a Python whose platform never does)."""
    if sys.platform != "win32" or not hasattr(platform, "_wmi_query"):
        return False
    platform._wmi_query = _query
    return True


apply()
