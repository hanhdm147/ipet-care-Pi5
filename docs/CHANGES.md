# CHANGES — clean-up of ipet_care_pi5_linked.zip

Source: `ipet_care_pi5_linked.zip` (18 entries, 155,635 bytes unpacked, top folder `ipet_care/`).
Output: `ipet-care_clean.zip`, top folder `ipet-care/`.

## Removed

Nothing. The zip held no junk (no `__pycache__`, `.pyc`, virtual environments, logs, OS files, duplicates or build output).

## Moved / renamed

| Old | New | Why |
|---|---|---|
| `ipet_care/` (top folder) | `ipet-care/` | Requested folder name |
| `README.md` (Vietnamese) | `docs/README.vi.md` | Replaced at the root by an English README; original kept, see "Please confirm" |
| — (attached file `index.html`, Spark restyle of the old `iPET CARE App.html`) | `docs/index.html` | Browser-only demo with simulated camera, ready for GitHub Pages (`/docs`) |

No Python file was moved: `main.py` serves `BASE_DIR / "static" / "index.html"` and `config.py` builds every data path from its own folder, so keeping the Python files at the root and the page in `static/` needs no path edits.

## Edited

| File | What | Why |
|---|---|---|
| `static/index.html` | Replaced the `<style>` block with the Spark design (same tokens as the attached `index.html`), added variable aliases (`--soft`, `--solid`, `--onsolid` and the other old names) and Spark styles for parts that only exist in the Pi version (live stream image, zone tags, vlog cards, alarm screen, red status, sound/demo pills). Markup: wrapped each screen title in `.phead`, added the sidebar brand in `<nav>` (shown at 900 px and wider), removed four inline negative margins and one inline background. Font link now also loads Be Vietnam Pro. | The attached new `index.html` is a restyle of the old Claude-hosted app: it uses `window.claude` and a simulated canvas and never calls the Pi (`/api/*`, `/video_feed`, `/ws`). Dropping it into `static/` would have removed the live camera, zones, uploads for Re-ID, alarms and the local forum. So the Spark look was applied to the Pi version instead. The `<script>` is byte-for-byte unchanged; all 67 element ids and every `data-*` / `on*` attribute are unchanged. |
| `requirements.txt` | Added a comment header (apt packages, torch via ultralytics). Package lines unchanged. | Explain what pip does not install |
| `README.md` | New, English | For graders |
| `.gitignore` | New | Keep `.env`, runtime data, weights and junk out of Git |
| `.gitattributes` | New | Keeps `scripts/setup_pi5.sh` with LF line endings when pushed from Windows, so bash on the Pi can run it |
| `docs/CHANGES.md` | New | This file |

## Secrets found

None. There is no `.env` in the zip. `.env.example` line 15 holds only the placeholder `YOUR_GEMINI_API_KEY_HERE`. No tokens, passwords, Wi-Fi credentials, private keys or photos of people were found. The form placeholders in the web app ("Zhongli, Taiwan", "Name", "Phone") are examples, not personal data.

## Large files left out

None in the zip. Largest file in the output: `docs/index.html`, about 113 KB. `yolo11n.pt` and the MobileNetV3-Small weights download automatically on first run; `*.pt` is ignored by Git.

## Please confirm

1. Layout: Python files stay at the repository root (flat FastAPI layout) instead of a `pi/` or `src/` folder, to avoid path edits.
2. `docs/index.html` (browser-only demo). Its top note says pets and forum posts "are saved for real"; outside Claude that is not true (it changes the note only when running inside Claude). Keep it, or remove it if the grader should only see the Pi version.
3. `docs/README.vi.md` (original Vietnamese README; its unzip commands mention the old zip name). Keep or delete.
4. Comments in the Python files, `.env.example` and `scripts/` are still Vietnamese (without accents). They were not translated, to avoid touching code files.
5. The old `iPET CARE App.html` is not included; it is superseded by the Pi version and by `docs/index.html`.
6. No `LICENSE` file. Add one (for example MIT) if the course allows.
7. README "Credits" has a placeholder for the author name.
8. The zone outline drawn while tapping on the Live screen still uses the old red/blue colours (inside the unchanged script).

## Not verified

- The pages were not opened in a browser here (no headless browser available), so no screenshots or console check. Checked statically instead: HTML tags balance, CSS braces balance, script passes `node --check`, every id the script reads exists.
- Python: `py_compile` passes for all 9 `.py` files; `bash -n` passes for `scripts/setup_pi5.sh`. Nothing was run: no camera, GPIO, network, Gemini, ffmpeg, YOLO or pip install.
- Package versions on Raspberry Pi OS Bookworm and on Windows were not installed or tested.
- The laptop mode with `VIDEO_SOURCE=video` is described from the code, not run.
