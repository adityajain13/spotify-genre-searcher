"""PyInstaller entry point.

Normal runs start the app. "--smoke-test <log>" runs the Windows checks from tests/windows_smoke.py
and writes their output to <log>, because the windowed build has no console to print to.
"""
import sys

if "--smoke-test" in sys.argv:
    log_path = sys.argv[sys.argv.index("--smoke-test") + 1]
    log_file = open(log_path, "w", encoding="utf-8", buffering=1)  # line-buffered: visible even if a check hangs
    sys.stdout = log_file
    sys.stderr = log_file
    import windows_smoke  # noqa: E402  (also importable from the bundle: its sys.path insert is harmless)
    windows_smoke.main()
else:
    from spotify_genre import main
    main()
