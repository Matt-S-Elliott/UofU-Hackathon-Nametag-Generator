# Nametag 3MF Generator

Local Python web app for generating PrusaSlicer-friendly `.3mf` nametag plates from a folder that contains one CSV file and its image assets.

## Fresh setup

Recommended baseline:

- Python `3.11`
- A Chromium-based browser such as Chrome, Edge, Arc, or Brave
- One of these bold font families installed locally: `Verdana`, `Arial`, `Georgia`, `Courier New`, `DejaVu`, or `Liberation`

The repository includes a vendored dependency directory at `.vendor`. If your clone does not include it, or if it does not work on your machine, rebuild it with:

```bash
python3 scripts/bootstrap_vendor.py
```

That installs the required Python packages from [requirements.txt](/Users/matthewelliott/Documents/Codex/Nametag%20Generator/requirements.txt) into `.vendor`.

## Run

```bash
python3 server.py
```

Then open the printed local URL in your browser.

If `8501` is already in use, the app will now tell you that directly at startup.

## Import workflow

Use `Browse Folder` in the app and select one folder that contains:

- exactly one `.csv` file
- any referenced image files such as `.png`, `.jpg`, or `.svg`

The app reads the single CSV from that folder and resolves `image_path` values against the other files in the same folder by filename.

Example folder:

```text
badge-batch/
├── nametags.csv
├── clinic-logo.svg
├── heart.png
└── staff-mark.jpg
```

## CSV format

The app expects a CSV with these columns:

```csv
name,title,image_path
Alice Smith,Engineer,clinic-logo.svg
Bob Jones,Volunteer,
```

- `name` is required.
- `title` is optional.
- `image_path` is optional.
- `image_path` should usually be just the image filename from the selected folder, such as `clinic-logo.svg`.
- Absolute image paths still work, but they are usually unnecessary with the folder import flow.
- The selected folder must contain exactly one CSV file.
- Asset filenames should be unique within the selected folder so image references stay unambiguous.
- Font selection is configured in the app and currently supports `Verdana Bold`, `Georgia Bold`, `Courier New Bold`, and `Arial Bold`.
- On systems that do not have those exact fonts, the app will automatically fall back to the closest installed equivalent it can find.

## Runtime notes

- The app now uses a local vector-geometry toolchain in `.vendor` for smooth text and logo extrusion.
- Text and image geometry are converted into smooth printable outlines and exported as a multi-object `.3mf` plate.
- `flush_multimaterial` exports separate bodies so you can assign colors/materials in PrusaSlicer.
- Exported plate objects are grouped by like elements, so all baseplates, names, titles, and image regions can share one slicer color assignment per group.
- Folder imports are staged into a temporary directory while the server is running and are cleaned up automatically on shutdown.

## Fonts

The text generator looks for common bold fonts across macOS, Windows, and Linux. It searches standard system font directories and also honors:

```bash
NAMETAG_FONT_DIRS=/path/to/fonts:/another/font/folder
```

If none of the supported fonts can be found, startup will stop with a clear error instead of failing later during preview or export.

## Troubleshooting

`Startup check failed: Missing runtime dependencies...`

Run:

```bash
python3 scripts/bootstrap_vendor.py
```

`Startup check failed: No supported bold font was found...`

Install one of the supported font families or point `NAMETAG_FONT_DIRS` at a folder containing `.ttf` font files.

`Browse Folder` does not let you pick a folder

Use a Chromium-based browser. The folder import UI relies on browser directory-selection support.

`Port 8501 is already in use`

Stop the other process using port `8501`, or run the app by importing and calling `main()` on a different port in Python.
