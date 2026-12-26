#!/usr/bin/env python3
"""Bounded foundation regression gate. Uses synthetic data, not a gameplay benchmark.

Run after installing server/requirements.txt, lupa and scipy and building tools/build_native.py.
The existing full server suite remains available through tools/run_tests.py.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MODULES = (
    "test_localization", "test_protocol", "test_protocol_agreement", "test_serverport", "test_geodesy", "test_cache",
    "test_budget", "test_class_grid", "test_install", "test_updates", "test_selfupdate", "test_bmplaunch",
    "test_launcher_linux", "test_launcher_lifecycle", "test_launcher_update", "test_process_lifecycle", "test_srvrestart",
    "test_connection_cleanup", "test_initial_loading", "test_tile_ownership", "test_matslots", "test_stream_reconnect",
    "test_netfetch", "test_mapdata", "test_rangeread", "test_grading", "test_deck_ground", "test_roadz", "test_roadz_inputs",
    "test_road_seams", "test_drivability", "test_determinism", "test_npyguard", "test_nowmi", "test_run_tests", "test_graded_again", "test_roadgeo", "test_fast", "test_snowpack", "test_restart",
    "test_revisit", "test_revisit_side", "test_revisitpack", "test_plancache", "test_bake_formats", "test_chunkcache", "test_pools",
    "test_plan_neutral", "test_seamprobe", "test_ground_rules", "test_cip_pin",
    "test_prefetch_chain", "test_demand", "test_roadwidth", "test_roadcorners",
    "test_sketchfab_assets", "test_subsea_tunnels", "test_tunnels",
    "test_host_package", "test_carriageway_solver",
    "test_portugal_imagery",
    "test_rail_crossing_assets",
    "test_native_stress",
    "test_bridge_level_spans",
    "test_container",
    "test_designs", "test_de_signs", "test_germany", "test_lane_rules", "test_regionaldata", "test_bdtopo",
    "test_check_locales_tool", "test_i18n_readable",
    "test_species",
    # The areas merged since dev.144 that nothing above covered (2026-12-23: a merge broke test_paintlist unseen)
    # decks, bridges
    "test_decks_measured", "test_deck_lanes", "test_deckjoins", "test_shallow_decks", "test_deck_seam_review",
    "test_apart_joins", "test_bridge_scenarios", "test_bridgeprofile", "test_hold_abut", "test_approaches",
    # tunnels
    "test_tubejoins", "test_portal_stub", "test_subsea_final",
    # roads as planned, drawn and painted
    "test_roads", "test_roadmesh", "test_paintlist", "test_road_classification", "test_roundabouts",
    "test_navgraph", "test_markings", "test_guardrails", "test_medians", "test_roadhits_tool",
    # railways
    "test_railways", "test_railprofile", "test_railtags", "test_rail_embankment",
    # buildings and what stands beside the road
    "test_buildings", "test_batter", "test_town_layouts", "test_worldprops", "test_towersource", "test_radiodishes",
    # water's edge, car parks, airfields, ground
    "test_seacarve", "test_seaislands", "test_docks", "test_gravity", "test_aprons", "test_lotlevel",
    "test_lots_refresh", "test_areas", "test_parking", "test_airfield", "test_surface",
    # files: damaged, shared between processes, replaced on Windows
    "test_damaged_files", "test_xproc_local", "test_staging", "test_blockcache", "test_overture_release",
    "test_geo_test_cache",
    # builds: order, waits, given up, memory
    "test_blockworker", "test_worker_end", "test_worker_waits", "test_quickthread", "test_standin_ahead",
    "test_firstreads", "test_admit", "test_abandon", "test_catchup", "test_halo_reads", "test_quick_once",
    "test_warm_queue", "test_gen_seam", "test_env_keys", "test_memwatch", "test_shed", "test_serverlog",
    "test_netstate", "test_short_recovery", "test_far_owner_races", "test_retex", "test_maptiles",
    # the mod's own Lua beside the server's rules, and what the app is packed with
    "test_modsim", "test_geotiles", "test_weather", "test_drive_tool", "test_m4_probes_tool", "test_tail_trace",
    "test_ui_lua_calls", "test_gameinstall", "test_apppaths", "test_app_data", "test_sign_packaging",
    "test_species_maps_sources",
)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--par", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=600, help="seconds per Python test module")
    args = ap.parse_args()
    if args.par < 1 or args.timeout < 1:
        ap.error("--par and --timeout must be positive")
    # Optional cached-world tests must not silently change the CI workload on a developer's machine.
    os.environ.pop("BNGE_UPDATE_GOLDEN", None)
    os.environ["BNGE_QUALITY_GATE"] = "1"
    os.environ["BNGE_ROADGEO_REAL"] = "0"
    # Fail before tests instead of accepting skipped native/data-provider coverage.
    sys.path.insert(0, str(ROOT / "server"))
    import fast
    import duckdb
    import fsspec
    import lupa.luajit21
    import lupa.lua53
    import scipy.optimize       # test-only independent reference for the native carriageway QP
    fast.require_far_lease("quality gate")     # (the server's startup guard: names the far lease and species interfaces)
    print(f"Python {sys.version.split()[0]}, earthfast {fast._ef.VERSION}, "
          f"DuckDB {duckdb.__version__}, fsspec {fsspec.__version__}", flush=True)
    commands = [
        [sys.executable, "tools/check_locales.py", "--require-all"],
        [sys.executable, "tools/run_tests.py", *MODULES, "--par", str(args.par),
         "--timeout", str(args.timeout), "--logs", "build/quality-tests"],
        [sys.executable, "tools/run_lua_tests.py"],
        ["node", "--test", *(p.relative_to(ROOT).as_posix() for folder in ("mod/tests", "server/tests")
                             for p in sorted((ROOT / folder).glob("test_*.mjs")))],
        ["cargo", "test", "--locked", "--manifest-path", "native/serverlist/Cargo.toml"],
        [sys.executable, "tools/package.py", "--beammp", "--out", "build/quality-packages"],
    ]
    for command in commands:
        print("+ " + " ".join(command), flush=True)
        result = subprocess.run(command, cwd=ROOT)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
