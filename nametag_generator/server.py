from __future__ import annotations

import json
import mimetypes
import shutil
import tempfile
import urllib.parse
from base64 import b64decode
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .csv_loader import load_csv, load_csv_text, load_csv_text_with_source
from .exporter import export_plate_files
from .geometry import build_tag_preview, ensure_geometry_runtime, geometry_runtime_diagnostics
from .models import AppSettings, TagPayload


ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
TEMP_IMPORT_DIRS: set[Path] = set()


def _json_response(handler: SimpleHTTPRequestHandler, status: int, payload: dict[str, object]) -> None:
    encoded = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(encoded)))
    handler.end_headers()
    handler.wfile.write(encoded)


class AppHandler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self._serve_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            return
        if parsed.path.startswith("/static/"):
            target = STATIC_DIR / parsed.path.removeprefix("/static/")
            if target.is_file():
                mime = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                self._serve_file(target, mime)
                return
            self.send_error(HTTPStatus.NOT_FOUND, "Static file not found.")
            return
        if parsed.path == "/api/image":
            params = urllib.parse.parse_qs(parsed.query)
            raw_path = params.get("path", [""])[0]
            self._serve_image(raw_path)
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Route not found.")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/load_csv":
            self._handle_load_csv()
            return
        if parsed.path == "/api/export":
            self._handle_export()
            return
        if parsed.path == "/api/preview":
            self._handle_preview()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Route not found.")

    def log_message(self, format: str, *args: object) -> None:
        print(format % args)

    def _read_json(self) -> dict[str, object]:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        if not body:
            return {}
        return json.loads(body.decode("utf-8"))

    def _handle_load_csv(self) -> None:
        try:
            payload = self._read_json()
            folder_files = payload.get("folder_files")
            if isinstance(folder_files, list) and folder_files:
                result = self._load_from_folder_payload(folder_files)
            else:
                csv_text = payload.get("csv_text")
                if isinstance(csv_text, str) and csv_text:
                    file_name = str(payload.get("file_name", "uploaded.csv")).strip() or "uploaded.csv"
                    result = load_csv_text(csv_text, file_name=file_name)
                else:
                    csv_path = str(payload.get("csv_path", "")).strip()
                    result = load_csv(csv_path)
            rows = []
            for row in result.rows:
                row_payload = row.to_dict()
                if row.resolved_image_path and Path(row.resolved_image_path).is_file():
                    quoted = urllib.parse.quote(row.resolved_image_path)
                    row_payload["image_url"] = f"/api/image?path={quoted}"
                else:
                    row_payload["image_url"] = None
                rows.append(row_payload)
            _json_response(
                self,
                HTTPStatus.OK,
                {
                    "csv_path": str(result.csv_path),
                    "columns": result.columns,
                    "rows": rows,
                },
            )
        except Exception as exc:  # noqa: BLE001
            _json_response(
                self,
                HTTPStatus.BAD_REQUEST,
                {
                    "error": str(exc),
                },
            )

    def _load_from_folder_payload(self, folder_files: list[object]):
        csv_entries: list[dict[str, object]] = []
        asset_entries: list[dict[str, object]] = []
        seen_asset_names: dict[str, str] = {}

        for item in folder_files:
            if not isinstance(item, dict):
                raise ValueError("Folder import payload is invalid.")
            relative_path = str(item.get("relative_path", "")).strip()
            content = item.get("content_base64")
            if not relative_path or not isinstance(content, str) or not content:
                raise ValueError("Each imported folder file must include a path and file contents.")
            file_name = Path(relative_path).name
            if not file_name:
                continue
            entry = {
                "relative_path": relative_path,
                "file_name": file_name,
                "content_base64": content,
            }
            if file_name.lower().endswith(".csv"):
                csv_entries.append(entry)
            else:
                existing = seen_asset_names.get(file_name.casefold())
                if existing is not None:
                    raise ValueError(
                        f"Folder import found duplicate asset filenames: {existing} and {relative_path}. "
                        "Image references must be unique by file name."
                    )
                seen_asset_names[file_name.casefold()] = relative_path
                asset_entries.append(entry)

        if not csv_entries:
            raise ValueError("The selected folder must contain exactly one .csv file, but none were found.")
        if len(csv_entries) > 1:
            names = ", ".join(sorted(entry["relative_path"] for entry in csv_entries))
            raise ValueError(
                f"The selected folder must contain exactly one .csv file, but found {len(csv_entries)}: {names}"
            )

        staging_dir = Path(tempfile.mkdtemp(prefix="nametag-folder-import-"))
        TEMP_IMPORT_DIRS.add(staging_dir)
        csv_entry = csv_entries[0]
        csv_file_name = str(csv_entry["file_name"])
        for asset_entry in asset_entries:
            asset_path = staging_dir / str(asset_entry["file_name"])
            asset_path.write_bytes(b64decode(str(asset_entry["content_base64"])))

        csv_text = b64decode(str(csv_entry["content_base64"])).decode("utf-8-sig")
        return load_csv_text_with_source(csv_text, file_name=csv_file_name, source_dir=staging_dir)

    def _handle_export(self) -> None:
        try:
            payload = self._read_json()
            settings = _settings_from_payload(payload.get("settings", {}))
            tags = [_tag_from_payload(item) for item in payload.get("tags", [])]
            if not tags:
                raise ValueError("No valid tags were included in the export payload.")
            files = export_plate_files(tags, settings)
            if len(files) == 1:
                filename, model_bytes = files[0]
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "model/3mf")
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(len(model_bytes)))
                self.end_headers()
                self.wfile.write(model_bytes)
                return

            import io
            import zipfile

            bundle = io.BytesIO()
            with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for filename, model_bytes in files:
                    archive.writestr(filename, model_bytes)
            data = bundle.getvalue()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="nametag-plates.zip"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception as exc:  # noqa: BLE001
            _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    def _handle_preview(self) -> None:
        try:
            payload = self._read_json()
            settings = _settings_from_payload(payload.get("settings", {}))
            tag = _tag_from_payload(payload.get("tag", {}))
            preview = build_tag_preview(tag, settings)
            _json_response(self, HTTPStatus.OK, preview)
        except Exception as exc:  # noqa: BLE001
            _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    def _serve_file(self, path: Path, content_type: str) -> None:
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_image(self, raw_path: str) -> None:
        try:
            path = Path(urllib.parse.unquote(raw_path)).expanduser().resolve()
            if not path.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Image not found.")
                return
            mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            self._serve_file(path, mime)
        except Exception:  # noqa: BLE001
            self.send_error(HTTPStatus.BAD_REQUEST, "Invalid image path.")


def _settings_from_payload(payload: object) -> AppSettings:
    if not isinstance(payload, dict):
        raise ValueError("Invalid settings payload.")
    return AppSettings(
        tag_width_mm=float(payload["tag_width_mm"]),
        tag_height_mm=float(payload["tag_height_mm"]),
        corner_radius_mm=float(payload["corner_radius_mm"]),
        base_thickness_mm=float(payload["base_thickness_mm"]),
        relief_height_mm=float(payload["relief_height_mm"]),
        margin_mm=float(payload["margin_mm"]),
        name_height_mm=float(payload["name_height_mm"]),
        title_height_mm=float(payload["title_height_mm"]),
        image_box_mm=float(payload["image_box_mm"]),
        plate_spacing_mm=float(payload["plate_spacing_mm"]),
        bed_width_mm=float(payload["bed_width_mm"]),
        voxel_xy_mm=float(payload["voxel_xy_mm"]),
        layer_height_mm=float(payload["layer_height_mm"]),
        style=str(payload["style"]),
        color_preset=str(payload["color_preset"]),
        font_name=str(payload.get("font_name", "verdana-bold")),
        magnet_recess_enabled=bool(payload.get("magnet_recess_enabled", True)),
        magnet_recess_width_mm=float(payload.get("magnet_recess_width_mm", 17.0)),
        magnet_recess_height_mm=float(payload.get("magnet_recess_height_mm", 8.0)),
        magnet_recess_depth_mm=float(payload.get("magnet_recess_depth_mm", 0.8)),
        export_columns=int(payload.get("export_columns", 0)),
        export_rows=int(payload.get("export_rows", 0)),
    )


def _tag_from_payload(payload: object) -> TagPayload:
    if not isinstance(payload, dict):
        raise ValueError("Invalid tag payload.")

    def as_box(name: str) -> tuple[float, float, float, float] | None:
        value = payload.get(name)
        if value is None:
            return None
        if not isinstance(value, list | tuple) or len(value) != 4:
            raise ValueError(f"Invalid box payload for {name}.")
        return tuple(float(item) for item in value)

    return TagPayload(
        label=str(payload["label"]),
        name=str(payload["name"]),
        title=str(payload.get("title", "")),
        resolved_image_path=(
            str(payload["resolved_image_path"])
            if payload.get("resolved_image_path")
            else None
        ),
        name_box=as_box("name_box") or (0.0, 0.0, 0.0, 0.0),
        title_box=as_box("title_box"),
        image_box=as_box("image_box"),
    )


def main(host: str = "127.0.0.1", port: int = 8501) -> None:
    _print_startup_checks()
    try:
        server = ThreadingHTTPServer((host, port), AppHandler)
    except OSError as exc:
        if exc.errno in {48, 98, 10048}:
            raise SystemExit(
                f"Port {port} is already in use on {host}. Stop the existing process or start the app on another port."
            ) from exc
        raise SystemExit(f"Failed to start the server on {host}:{port}: {exc}") from exc

    print(f"Nametag 3MF Generator running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()
        _cleanup_temp_import_dirs()


def _print_startup_checks() -> None:
    try:
        ensure_geometry_runtime()
    except RuntimeError as exc:
        raise SystemExit(f"Startup check failed: {exc}") from exc

    diagnostics = geometry_runtime_diagnostics()
    default_font = diagnostics.get("default_font")
    if default_font:
        print(f"Using vector font fallback path: {default_font}")


def _cleanup_temp_import_dirs() -> None:
    while TEMP_IMPORT_DIRS:
        path = TEMP_IMPORT_DIRS.pop()
        shutil.rmtree(path, ignore_errors=True)
