# AGENTS.md

## Commands

- Install runtime dependencies: `pip3 install -r requirements.txt`
- Install test dependencies: `pip3 install -r requirements-dev.txt`
- Put the CLI wrappers on `PATH`: `source ./env.sh` (or add `bin/` manually)
- Run the diff tool: `kidiff path/to/board.kicad_pcb`
  - `-w` generate output without starting the webserver
  - `-p PORT` webserver port (default `9092`)
  - `-o DIR` output directory (default is `<board dir>/.kidiff`)
  - `-a REV1 -b REV2` select revisions explicitly
  - `-s git|svn|fossil` force an SCM
  - `-g` use the GUI commit picker
  - `-f` plot the whole PCB page frame (also disables the default crop-to-content)
  - `-n` use layer IDs only in SVG filenames
  - `-l` list commits and exit
  - `-r` remove the output directory before generating
  - `--live-assets` (alias `--dev`) serve `style.css`, `triptych.css`, `triptych.js`, and `favicon.ico` from `kidiff/assets/` and re-render `index.html`/triptych pages from the current templates on every request, so asset edits show up on a normal reload without re-plotting. No effect with `-w`.
  - `--no-browser` keep the webserver running without calling `webbrowser.open()`. Useful for tests, CI and headless/remote machines. The system tests pass it so they do not hijack your default browser.
- Plot PCB layers directly: `plot_kicad_pcb path/to/board.kicad_pcb -o out/`
  - This must run with KiCad's bundled Python because it imports `pcbnew`.
  - On macOS, `bin/plot_kicad_pcb` selects the KiCad Python automatically.
- Run tests from the repo root: `python3 -m pytest -q`
  - `pytest.ini` sets `pythonpath = kidiff` and `testpaths = tests`.
  - SVN tests require `svn` and `svnadmin`; they skip when those tools are missing.
  - The live-asset system test (`tests/test_system_live_assets.py`) is marked `slow` and skipped by default; run it with `python3 -m pytest --slow`. It needs Playwright (`python3 -m playwright install chromium`), KiCad (`pcbnew` + `kicad-cli`), and `git`; it skips otherwise. It builds a throwaway git repo from `tests/fixtures/system/v1|v2`, runs `kidiff --live-assets`, drives the site with Playwright, and edits `kidiff/assets/` in place (restored afterwards) to prove live asset/template reload.
- Check browser JS syntax: `node --check kidiff/assets/triptych.js`
- If `kicad-cli` is not on `PATH`, common macOS locations are:
  - `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`
  - `/Applications/KiCad 10/KiCad 10.app/Contents/MacOS/kicad-cli`
- Install the KiCad action plugin from the `kicad/` directory: `cd kicad && ./install_plugin.sh`
- Build the PCM package: `cd kicad/pcm && make pack` (requires `jq`; the Makefile uses `sha256sum`).

## Architecture

- `kidiff/kidiff.py` is the CLI/GUI entry point. It detects the SCM, extracts two revisions, exports SVGs, writes `web/index.html` and `web/triptych/*.html`, and optionally serves the output.
- `kidiff/plot_kicad_pcb.py` uses KiCad's `pcbnew` Python API to plot PCB layers to SVG. It writes `pcb/*.svg` under each revision directory and intentionally plots `Edge_Cuts` into every layer SVG. By default each SVG's `viewBox` is cropped to the union of its layer items and `Edge_Cuts` (plus a small mm margin); `-f/--frame` or `--no-crop` keeps the full page viewBox. Schematic SVGs are not cropped (they come from `kicad-cli`).
- `kidiff/scms/` contains the SCM adapters. `generic.scm` defines the interface; `git.py`, `svn.py`, and `fossil.py` implement `get_boards`, `get_pages`, `get_artefacts`, and `split_repo_path` as static methods.
- `kidiff/settings.py` holds process-wide settings (`verbose`, `output_dir`, tool paths) and the `run_cmd()` helper. `sch_plot_prog` is resolved with `shutil.which("kicad-cli")` at import time.
- `kidiff/assets/` contains HTML/CSS/JS assets. `html_data.py` reads the HTML templates at import time; `generate_assets()` copies `style.css`, `triptych.css`, `triptych.js`, and `favicon.ico` into the output tree. Triptych pages link `triptych.js` from the bottom of the page.
- Output layout under `settings.output_dir` is:
  - `<hash1>/pcb/`, `<hash2>/pcb/`
  - `<hash1>/sch/`, `<hash2>/sch/`
  - `web/`, `web/triptych/`
  - `diff.txt`
- The webserver root is `settings.output_dir`.
- Triptych pages use `svg-pan-zoom`; the combined diff overlays the `hash1` and `hash2` SVG images and persists pan/zoom state in cookies.
- The GUI is wxPython/wxGlade-based. `kidiff_wxglade.py` is generated from `kidiff_wxglade.wxg`; prefer editing the `.wxg` when changing the GUI.

## Conventions

- Python: 4-space indentation, `snake_case`, `str.format()` for strings. SCM adapters are static-method containers.
- Use `settings.run_cmd(cwd, [args...])` for external commands instead of raw `subprocess`, so verbosity and logging stay consistent. It returns `(stdout, stderr)` with stdout stripped; it does not raise on non-zero exit codes, so callers must inspect the output.
- Keep SCM commands relative to the repo/project directories. Support both repository roots and nested KiCad project directories.
- HTML templates are Python `str.format()` templates. Avoid unescaped literal `{}` in `.html` files that are formatted; put JS/CSS in their own files when possible.
- Browser JS uses `var`, `snake_case` function names, 4-space indentation, and semicolons. `triptych.js` is copied to `web/triptych/` at generation time and linked from the bottom of each page.
- Keep the layer-ID list in `html_class_from_layer_id` ordered. Inner layers cycle colors with `layer_id % 8`; schematic pages use negative IDs and the `F_Fab` class.
- Tests are minimal `pytest` tests. Use real CLI tools and `tmp_path`; do not add `pytest-mock` or similar mocking dependencies.
- Keep runtime and development dependencies separate: `requirements.txt` vs `requirements-dev.txt`.
- Generated triptych image URLs are relative (`../../<hash>/<filename>`). Keep them fetchable from the page and same-origin if you change the output layout.

## Guardrails

- Do not edit generated output (`<output_dir>/web/`, triptych HTML, SVGs, `diff.txt`). Edit `kidiff/assets/` and re-run `kidiff`.
- HTML templates are read at import time and `triptych.js` is copied during generation. Re-run `kidiff` after changing them. Browser cache and pan/zoom cookies can hide changes; hard-reload and clear cookies when testing.
- Keep `triptych.js` copied in `generate_assets()`; triptych pages load it with `<script src="triptych.js"></script>` at the bottom so the load order stays after the generated diff HTML.
- Do not commit generated `.kidiff/`, `web/`, SVG output, `__pycache__`, or `.pytest_cache`.
- Do not run `plot_kicad_pcb.py` with a generic Python. `pcbnew` is only available in KiCad's Python; use `bin/plot_kicad_pcb` or the KiCad Python path.
- Do not assume `kicad-cli` is on `PATH`. If schematic export is skipped, check `settings.sch_plot_prog` and install/path KiCad CLI.
- `Edge_Cuts` is intentionally plotted into every PCB layer SVG. Do not remove it.
- The duplicate-last-layer workaround in `plot_kicad_pcb.py` is deliberate. Verify against the target KiCad versions before removing it.
- The layer color list in `html_class_from_layer_id` is order-sensitive and tied to `assets/style.css`. Do not reorder it casually.
- SVN sheet discovery must stay recursive (`svn ls -R`) so nested `.kicad_sch` sheets are included.
- `kidiff.py` imports `wx` at module import, so even the headless CLI needs wxPython. Tests avoid importing `kidiff.py`; keep SCM logic independently importable.
- `kidiff.py` uses `from kidiff_gui import ...` and `import settings`, so it must run as a script or with `kidiff/` on `sys.path` (as `pytest.ini` does).
- `README.md` is partly stale (KiCad 5/6 era and missing newer flags). Use `kidiff --help` and the code as the source of truth.
- Keep platform-specific KiCad paths in `bin/kidiff`, `bin/plot_kicad_pcb`, and `plot_kicad_pcb.py` in sync when adding KiCad versions.
- Generated HTML depends on CDNs for jQuery, Bootstrap, Iconify, and `svg-pan-zoom`; offline previews will lose some controls.
- `-f/--frame` currently affects PCB plotting only; schematic export always includes the drawing sheet.
