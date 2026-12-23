"""mapdata.MapData hands its cache folder and fetcher to modules that keep one source a process (the server and each of
its workers have one MapData for their life). A test's own MapData, offline and in a folder removed after it, stayed
their source for the rest of the test process: every later build near Germany's surveyed roads or a height source faulted
and was not kept (test_livelate294, test_blockworker after test_gen_seam, 2026-12-23)."""
from unittest import mock

import decisions
import germanroads
import nbiskew
import powerplants
import regionaldata
import roadsys
import roadz


def restored(case):
    """The modules' sources as they are now, put back when the test case ends. Before the test's MapData is made."""
    for p in (mock.patch.dict(germanroads._state, shards={}, bad={}, down_at=0.0),
              mock.patch.dict(regionaldata._state),
              mock.patch.object(roadz, "PROVIDER", roadz.PROVIDER),
              mock.patch.object(roadsys, "WATER_FN", roadsys.WATER_FN),
              mock.patch.multiple(nbiskew, _pack=nbiskew._pack, _table=nbiskew._table, _table_at=nbiskew._table_at),
              mock.patch.multiple(powerplants, _pack=powerplants._pack, _live=powerplants._live,
                                  _live_id=powerplants._live_id)):
        p.start()
        case.addCleanup(p.stop)
    case.addCleanup(decisions._SOURCES.__setitem__, slice(None), list(decisions._SOURCES))
