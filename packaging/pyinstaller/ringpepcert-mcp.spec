# -*- mode: python ; coding: utf-8 -*-
# PyInstaller one-folder build of the RingpepCert stdio MCP server.
#
# Written from the PyInstaller 6.22.3 documentation as recorded in
# docs/research-notes/2026-12-07_packaging_toolchain.md section 7.
#
# Built and run: 2026-12-09, Windows 11, Python 3.13.5, PyInstaller 6.22.3,
# pyinstaller-hooks-contrib 2026.11.
#   * The spec built without error. One warning: Hidden import "tzdata" not found.
#   * Output folder 77.7 MB; ringpepcert-mcp.exe 12.4 MB.
#   * The frozen server, started with "--allow-dir <folder>" and C:\Windows\System32 as the
#     working directory, answered initialize (protocol 2025-11-25) and tools/list, then
#     validate_case ("supported"), analyze_case ("completed", 133 of 133 pairs scored with
#     the synthetic example bundle) and get_report. The input was a copy of the cyc8_demo
#     example in a folder whose name has a blank and Korean letters. So importlib.resources
#     finds the built-in bundle and the report template in the frozen build.
#   * scripts/build_dist.py packed that folder into a binary .mcpb (36.3 MB); its manifest
#     passed "mcpb validate" 2.1.2.
#
# [검증 필요] Not checked: SmartScreen and Smart App Control on the unsigned executable, any
# OS other than Windows, and the installation of the .mcpb in Claude Desktop. Build on
# each target OS and run all three tools over stdio with the frozen server before a release.
#
# Build (run from the project root, on the OS the build is for):
#
#   uv sync --locked --no-default-groups --group build --no-editable
#   uv run --no-sync pyinstaller --noconfirm --clean \
#       --distpath dist/pyinstaller --workpath build/pyinstaller \
#       packaging/pyinstaller/ringpepcert-mcp.spec
#   python scripts/build_dist.py --only binary-mcpb --binary-dir dist/pyinstaller/ringpepcert-mcp
#
# Output: dist/pyinstaller/ringpepcert-mcp/ringpepcert-mcp(.exe) and, next to it, the
# folder _internal/. scripts/build_dist.py copies that whole folder to server/ in the
# .mcpb archive.
#
# Notes on the points that were open when the spec was written:
#   * gemmi and mcp have no PyInstaller hook. gemmi is imported statically
#     (gemmi/__init__.py imports its extension module); collect_dynamic_libs("gemmi") is a
#     precaution in case the wheel ships extra libraries beside the extension. validate_case
#     reads the pose files through gemmi, and it returned "supported" in the Windows build
#     above.
#   * settings.builtin_bundle_dir() uses importlib.resources.files("ringpepcert"). In the
#     Windows build above it resolved to the collected data folder (validate_case found the
#     synthetic bundle).
#   * On Windows mcp depends on pywin32; the frozen stdio server started on Windows.
#   * [검증 필요] An unsigned executable may be blocked by SmartScreen or Smart App Control.
#   * [검증 필요] The warning about "tzdata": nothing in the three calls above needed time
#     zone data; whether any code path of the server does was not checked.

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

# Non-Python files inside the package: data/bundles/*.json, data/bundles/SHA256SUMS and
# report/templates/*.j2. PyInstaller collects only .py files on its own.
datas = collect_data_files("ringpepcert")
binaries = collect_dynamic_libs("gemmi")

# Environment variables such as PYTHONUTF8 do not apply to a frozen application; interpreter
# options are passed to EXE instead.
options = [
    ("X utf8", None, "OPTION"),
    ("u", None, "OPTION"),  # unbuffered stdio for the stdio transport
]

a = Analysis(
    ["entry_mcp.py"],  # relative to this spec file
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Research path and its packages must never enter the frozen server.
        "ringpepcert.research",
        "sklearn",
        "scipy",
        "pandas",
        "pyarrow",
        "pytest",
        "IPython",
        "matplotlib",
        "tkinter",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    options,
    exclude_binaries=True,
    name="ringpepcert-mcp",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ringpepcert-mcp",
)
