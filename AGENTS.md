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
- Playwright/Chromium inside a restricted sandbox (e.g. agent runtimes on macOS): `chromium.launch()` fails with `TargetClosedError` and the browser log shows `bootstrap_check_in ... Permission denied (1100)` and/or `bind() .../SingletonSocket: Operation not permitted`. That is the *outer* macOS sandbox denying Mach port registration and Unix socket creation — not Chromium's own sandbox — so `--no-sandbox` does not fix it. What works is a single-process launch: `chromium.launch(args=["--no-sandbox", "--single-process"])`. `tests/test_system_tab_layout.py` uses exactly that as a fallback (plain launch first) so the suite runs both in the sandbox and on normal machines.
  - To check whether the sandbox permits browsers at all, probe with a bare Python `socket.bind()` (AF_UNIX); sandbox-profile changes only apply to newly spawned process trees, so a session started before the change keeps failing until it is restarted.
  - The sandboxed headless-shell Chromium build lacks `NodeList.prototype.map`; use `Array.from(...)` in any JS you evaluate in a page.
- Check browser JS syntax: `node --check kidiff/assets/triptych.js`
- If `kicad-cli` is not on `PATH`, common macOS locations are:
  - `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`
  - `/Applications/KiCad 10/KiCad 10.app/Contents/MacOS/kicad-cli`
- Install the KiCad action plugin from the `kicad/` directory: `cd kicad && ./install_plugin.sh`
- Build the PCM package: `cd kicad/pcm && make pack` (requires `jq`; the Makefile uses `sha256sum`).

## Architecture

- `kidiff/kidiff.py` is the CLI/GUI entry point. It detects the SCM, extracts two revisions, exports SVGs, writes `web/index.html` and `web/triptych/*.html`, and optionally serves the output.
- `kidiff/board_diff.py` builds the per-layer diff tables for board triptych pages: it parses a `.kicad_pcb` file into primitives (`parse_board_items`), tags each with its canonical layer, and renders changed/added/removed primitives into the tabbed HTML (`process_diff`).
- `kidiff/schematic_diff.py` does the same for schematic triptych pages: it parses the `.kicad_sch` file of the sheet that drew the page (`parse_schematic_items`) and renders changed/added/removed primitives into the per-sheet tabbed HTML (`process_schematic_diff`). `schematic_file_for_page` maps a plotted sheet SVG to its `.kicad_sch` file: KiCad names sub-sheet SVGs after the `Sheetname`s from the top sheet down, joined by `-` (e.g. `board-sub.svg`), which the mapping resolves back to a file by walking the `Sheetname`/`Sheetfile` hierarchy. This depends on kicad-cli's naming (an external contract), so a page that resolves to no file in either revision renders a visible warning (`schematic_diff_warning`) above its empty tables instead of failing silently; a sheet present in only one revision is a real diff (added/removed items) and gets no warning.
- `kidiff/sexpr.py` and `kidiff/diff_tabs.py` are the shared building blocks both diff modules use: a minimal KiCad s-expression reader (tokenize/parse/accessors) and the generic tabbed-diff renderer (`render_diff_tabs`), which appends " (=)" to a tab's label when the tab has no entries so an empty table does not look like a mistake. All four are wx/KiCad-free and unit tested directly in `tests/test_board_diff.py` and `tests/test_sch_diff.py` (no system test needed for the parsing logic).
- `kidiff/plot_kicad_pcb.py` uses KiCad's `pcbnew` Python API to plot PCB layers to SVG. It writes `pcb/*.svg` under each revision directory and intentionally plots `Edge_Cuts` into every layer SVG. By default each SVG's `viewBox` is cropped to the union of its layer items and `Edge_Cuts` (plus a small mm margin); `-f/--frame` or `--no-crop` keeps the full page viewBox. Schematic SVGs are not cropped (they come from `kicad-cli`). Every SVG root is stamped `data-kidiff-view="cropped"|"page"` by the plotter (`plot_kicad_pcb.set_svg_view_flag`) or, for schematics, by `kidiff.tag_svg_view`; empty layers have nothing to crop to and stay `page`.
- `kidiff/scms/` contains the SCM adapters. `generic.scm` defines the interface; `git.py`, `svn.py`, and `fossil.py` implement `get_boards`, `get_pages`, `get_artefacts`, and `split_repo_path` as static methods. The git and svn `get_pages` extract every `.kicad_sch` file under the project (sub-sheets included, subdirectories preserved) into each revision directory so multi-sheet schematics can be plotted and diffed; fossil has no `get_pages` override, so it extracts no schematic files (its schematic export fails and must be treated as unsupported).
- `kidiff/settings.py` holds process-wide settings (`verbose`, `output_dir`, tool paths) and the `run_cmd()` helper. `sch_plot_prog` is resolved with `shutil.which("kicad-cli")` at import time.
- `kidiff/assets/` contains HTML/CSS/JS assets. `html_data.py` reads the HTML templates at import time; `generate_assets()` copies `style.css`, `triptych.css`, `triptych.js`, and `favicon.ico` into the output tree. Triptych pages link `triptych.js` from the bottom of the page.
- Output layout under `settings.output_dir` is:
  - `<hash1>/pcb/`, `<hash2>/pcb/`
  - `<hash1>/sch/`, `<hash2>/sch/`
  - `web/`, `web/triptych/`
  - `diff.txt`
- The webserver root is `settings.output_dir`.
- Triptych pages use `svg-pan-zoom`; the combined diff overlays the `hash1` and `hash2` SVG images and persists pan/zoom state in cookies. The diff pane has no `viewBox` of its own, so fitting uses `fit_to_content()` (reads each cropped SVG's root `viewBox`, derives the aspect, and letterboxes it into the `<image>` box). "Zoom to Fit" always works: it fits whatever the SVG draws (the board, or the whole page under `-f`/`--no-crop`), falling back to `fit()`/`center()` when content bounds cannot be measured. There is no "actual size" control: browsers cannot map CSS pixels to real display DPI without user calibration.
- The GUI is wxPython/wxGlade-based. `kidiff_wxglade.py` is generated from `kidiff_wxglade.wxg`; prefer editing the `.wxg` when changing the GUI.
- The main page marks each tile's caption with ` (=)` when its source file did not change between the two revisions. PCB tiles compare `board.kicad_pcb`; schematic tiles compare the resolved `.kicad_sch` for the page. The check is **binary** (byte equality): KiCad-side reordering of primitives, uuid/tstamp churn, or whitespace-only edits to the source file are not flagged as equal even though the rendered SVG is identical. Switching to a graphical-sameness check is non-trivial — KiCad embeds a per-run `<title>date …</title>` and `<desc>` in every SVG, so byte-comparing the SVGs is unreliable, and order-insensitive SVG comparison would need its own parser. The current rule is documented; revisit if it becomes a real source of confusion.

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

## Verifying changes

These come from mistakes that were actually made while building `--live-assets`, the SVG crop, the system tests, and the run-header options table. Each one cost a round trip.

- **Compare against the old behaviour, not against a guess.** It is easy to "fix" something that was never broken. Before claiming a change helps, run the same check on the pre-change code (e.g. `git stash` the change, or check out the file) and confirm the symptom reproduces without it. A teardown refactor was reported as a fix for leaked browsers when the original code already closed them; the real culprit was `webbrowser.open()` inside `kidiff` itself.
- **A test that passes immediately is suspicious.** Prove the assertion is not vacuous: temporarily break the thing under test, or print the measured values, and confirm the test fails or the numbers are meaningful. Several tests passed on first run because they asserted the wrong thing (tile count double-counted both revisions; a "content fits" check ran before the async fit resolved).
- **Measure before and after in the real system.** For UI/workflow changes, drive the actual app and inspect state (DOM counts, `pan_zoom_diff.getSizes()`, SVG `viewBox`, HTTP headers) instead of trusting the diff. Static reading of `triptych.js` suggested `fit()` would work; measuring showed `#svg-compo-diff` has no `viewBox`, so only `fit_to_content()` works there.
- **Watch for silent no-ops and dead branches.** Grep the code being called: `webbrowser.open` hides surprising side effects, and `retrieve_svg_pan_zoom_settings()` treated empty cookie strings as valid values and called `zoom("")`. Confirm a value actually changes rather than assuming an assignment landed.
- **Async work needs an explicit wait.** Anything that resolves on a promise (`fit_to_content`, fetches, `requestAnimationFrame`) must be awaited in tests via `page.wait_for_function(...)`, not `sleep` or an immediate read.
- **Verify a new CLI flag on its own.** Run it in isolation with a harness that records the effect (e.g. `BROWSER` set to a script that touches a file) and confirm both states: without the flag the effect happens, with it the effect does not.
- **Python block-buffers stdout when it is not a terminal.** Verifying the webserver banner by redirecting kidiff's output to a file and grepping for the line made it look like the line never arrived for minutes — the process was alive and had printed it, but `print()` output sat in an unflushed block buffer. When observing a script's stdout through a pipe or file, run it with `python3 -u` (or `PYTHONUNBUFFERED=1`), or observe a side channel instead: the system tests avoid this entirely by polling the webserver's HTTP endpoint rather than parsing stdout.
- **Check what a flag actually does before redefining it.** `-f` was assumed to mean "crop to the board" from its help text; measuring showed it only toggles drawing the page frame and the `viewBox` was the full page in both modes. Read the implementation (`SetPlotFrameRef`) before building on a flag.
- **Clean up after tests that touch the working copy.** Tests that edit `kidiff/assets/` must restore the original bytes in a `finally` and strip stale markers so a crashed run cannot compound across runs. Check `git status` after a test run.
- **Prefer an oracle independent of the implementation.** Derive expected values from a separate source (files on disk, generated page counts) rather than re-running the same logic the feature uses; a mirrored oracle agrees with a buggy implementation. When the tile-count test globbed both revision directories, it expected twice the real count — the test would have locked in the bug had the count been "correct".
- **The browser is headless in tests, the user's browser is not.** Playwright tests prove the HTML/JS works; they do not prove the user's real browser behaves (tabs opened by `webbrowser.open`, cookie state, cache). Verify user-visible behaviour separately.
- **Run both test modes.** `python3 -m pytest -q` must stay fast and skip the slow tests; `python3 -m pytest --slow` must actually execute them. Run both before reporting results, and confirm `--slow` did not get silently skipped.

