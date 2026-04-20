from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

_GEOMETRY_IMPORT_ERROR: Exception | None = None
_GEOMETRY_MISSING_DEPENDENCIES: list[str] = []

try:
    import numpy as np
except Exception as exc:  # noqa: BLE001
    np = None  # type: ignore[assignment]
    _GEOMETRY_IMPORT_ERROR = _GEOMETRY_IMPORT_ERROR or exc
    _GEOMETRY_MISSING_DEPENDENCIES.append("numpy")

try:
    import trimesh
except Exception as exc:  # noqa: BLE001
    trimesh = None  # type: ignore[assignment]
    _GEOMETRY_IMPORT_ERROR = _GEOMETRY_IMPORT_ERROR or exc
    _GEOMETRY_MISSING_DEPENDENCIES.append("trimesh")

try:
    from PIL import Image
except Exception as exc:  # noqa: BLE001
    Image = None  # type: ignore[assignment]
    _GEOMETRY_IMPORT_ERROR = _GEOMETRY_IMPORT_ERROR or exc
    _GEOMETRY_MISSING_DEPENDENCIES.append("Pillow")

try:
    from fontTools.pens.basePen import BasePen
    from fontTools.svgLib.path.parser import parse_path
    from fontTools.ttLib import TTFont
except Exception as exc:  # noqa: BLE001
    BasePen = object  # type: ignore[assignment,misc]
    parse_path = None  # type: ignore[assignment]
    TTFont = None  # type: ignore[assignment]
    _GEOMETRY_IMPORT_ERROR = _GEOMETRY_IMPORT_ERROR or exc
    _GEOMETRY_MISSING_DEPENDENCIES.append("fonttools")

try:
    from shapely import affinity
    from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
    from shapely.ops import unary_union
except Exception as exc:  # noqa: BLE001
    affinity = None  # type: ignore[assignment]
    LineString = MultiPolygon = Point = Polygon = box = unary_union = None  # type: ignore[assignment]
    _GEOMETRY_IMPORT_ERROR = _GEOMETRY_IMPORT_ERROR or exc
    _GEOMETRY_MISSING_DEPENDENCIES.append("shapely")

from .models import AppSettings, Mesh, ObjectSpec, TagPayload


FONT_OPTIONS = {
    "verdana-bold": {
        "label": "Verdana Bold",
        "filenames": [
            "Verdana Bold.ttf",
            "verdanab.ttf",
            "DejaVuSans-Bold.ttf",
            "LiberationSans-Bold.ttf",
            "Arial Bold.ttf",
            "arialbd.ttf",
        ],
    },
    "georgia-bold": {
        "label": "Georgia Bold",
        "filenames": [
            "Georgia Bold.ttf",
            "georgiab.ttf",
            "DejaVuSerif-Bold.ttf",
            "LiberationSerif-Bold.ttf",
            "Times New Roman Bold.ttf",
            "timesbd.ttf",
        ],
    },
    "courier-new-bold": {
        "label": "Courier New Bold",
        "filenames": [
            "Courier New Bold.ttf",
            "courbd.ttf",
            "DejaVuSansMono-Bold.ttf",
            "LiberationMono-Bold.ttf",
        ],
    },
    "arial-bold": {
        "label": "Arial Bold",
        "filenames": [
            "Arial Bold.ttf",
            "arialbd.ttf",
            "LiberationSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
        ],
    },
}
DEFAULT_FONT_NAME = "verdana-bold"
COMMON_FONT_DIRS = [
    "/System/Library/Fonts",
    "/System/Library/Fonts/Supplemental",
    "/Library/Fonts",
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    str(Path.home() / ".fonts"),
    str(Path.home() / ".local/share/fonts"),
    "C:/Windows/Fonts",
]


@dataclass(slots=True)
class FontResources:
    font: TTFont
    glyph_set: object
    cmap: dict[int, str]
    advances: dict[str, tuple[int, int]]
    kerning: dict[tuple[str, str], int]


def geometry_runtime_diagnostics() -> dict[str, Any]:
    diagnostics: dict[str, Any] = {
        "missing_dependencies": sorted(set(_GEOMETRY_MISSING_DEPENDENCIES)),
        "default_font": None,
        "available_fonts": {},
        "font_overrides": [path for path in os.environ.get("NAMETAG_FONT_DIRS", "").split(os.pathsep) if path],
    }
    for font_name, option in FONT_OPTIONS.items():
        resolved = _resolve_font_path(font_name)
        diagnostics["available_fonts"][font_name] = {
            "label": option["label"],
            "path": str(resolved) if resolved is not None else None,
        }
    default_font = _resolve_font_path(DEFAULT_FONT_NAME)
    diagnostics["default_font"] = str(default_font) if default_font is not None else None
    return diagnostics


def ensure_geometry_runtime() -> None:
    missing = sorted(set(_GEOMETRY_MISSING_DEPENDENCIES))
    if missing:
        deps = ", ".join(missing)
        raise RuntimeError(
            "Missing runtime dependencies for nametag geometry generation: "
            f"{deps}. Run `python3 scripts/bootstrap_vendor.py` from the repository root "
            "to install the required packages into `.vendor`."
        ) from _GEOMETRY_IMPORT_ERROR

    if _resolve_font_path(DEFAULT_FONT_NAME) is None:
        searched = ", ".join(_font_search_directories())
        raise RuntimeError(
            "No supported bold font was found for vector nametag generation. "
            "Install a common system font such as Verdana, Arial, Georgia, Courier New, "
            "DejaVu, or Liberation, or set `NAMETAG_FONT_DIRS` to a directory containing those font files. "
            f"Searched: {searched}"
        )


class FlattenPen(BasePen):
    def __init__(self, glyph_set: object, steps: int = 12) -> None:
        super().__init__(glyph_set)
        self.steps = steps
        self.contours: list[list[tuple[float, float]]] = []
        self.current: list[tuple[float, float]] = []

    def _moveTo(self, pt: tuple[float, float]) -> None:
        if self.current:
            self.contours.append(self.current)
        self.current = [pt]

    def _lineTo(self, pt: tuple[float, float]) -> None:
        self.current.append(pt)

    def _qCurveToOne(self, p1: tuple[float, float], p2: tuple[float, float]) -> None:
        p0 = self._getCurrentPoint()
        for idx in range(1, self.steps + 1):
            t = idx / self.steps
            mt = 1.0 - t
            x = (mt * mt * p0[0]) + (2 * mt * t * p1[0]) + (t * t * p2[0])
            y = (mt * mt * p0[1]) + (2 * mt * t * p1[1]) + (t * t * p2[1])
            self.current.append((x, y))

    def _curveToOne(
        self,
        p1: tuple[float, float],
        p2: tuple[float, float],
        p3: tuple[float, float],
    ) -> None:
        p0 = self._getCurrentPoint()
        for idx in range(1, self.steps + 1):
            t = idx / self.steps
            mt = 1.0 - t
            x = (
                (mt ** 3 * p0[0])
                + (3 * mt * mt * t * p1[0])
                + (3 * mt * t * t * p2[0])
                + (t ** 3 * p3[0])
            )
            y = (
                (mt ** 3 * p0[1])
                + (3 * mt * mt * t * p1[1])
                + (3 * mt * t * t * p2[1])
                + (t ** 3 * p3[1])
            )
            self.current.append((x, y))

    def _closePath(self) -> None:
        if self.current:
            self.contours.append(self.current)
            self.current = []

    def _endPath(self) -> None:
        if self.current:
            self.contours.append(self.current)
            self.current = []


def arrange_plate(tags: list[TagPayload], settings: AppSettings) -> list[tuple[float, float]]:
    columns = max(0, settings.export_columns)
    rows = max(0, settings.export_rows)
    if columns > 0 and rows > 0:
        return _arrange_plate_grid(tags, settings, columns)

    spacing = settings.plate_spacing_mm
    bed_width = settings.bed_width_mm
    cursor_x = spacing
    cursor_y = spacing
    row_height = 0.0
    placements: list[tuple[float, float]] = []

    for _tag in tags:
        width_mm = settings.tag_width_mm
        height_mm = settings.tag_height_mm
        if cursor_x + width_mm + spacing > bed_width and placements:
            cursor_x = spacing
            cursor_y += row_height + spacing
            row_height = 0.0
        placements.append((cursor_x, cursor_y))
        cursor_x += width_mm + spacing
        row_height = max(row_height, height_mm)

    return placements


def _arrange_plate_grid(
    tags: list[TagPayload],
    settings: AppSettings,
    columns: int,
) -> list[tuple[float, float]]:
    spacing = settings.plate_spacing_mm
    width_mm = settings.tag_width_mm
    height_mm = settings.tag_height_mm
    placements: list[tuple[float, float]] = []
    for index, _tag in enumerate(tags):
        col = index % columns
        row = index // columns
        placements.append(
            (
                spacing + (col * (width_mm + spacing)),
                spacing + (row * (height_mm + spacing)),
            )
        )
    return placements


def build_tag_objects(
    tag_index: int,
    tag: TagPayload,
    settings: AppSettings,
    offset_x_mm: float,
    offset_y_mm: float,
) -> list[ObjectSpec]:
    ensure_geometry_runtime()
    base_polygon = _rounded_rect_polygon(
        offset_x_mm,
        offset_y_mm,
        settings.tag_width_mm,
        settings.tag_height_mm,
        settings.corner_radius_mm,
    )

    name_polygon = _text_polygon(
        tag.name,
        tag.name_box,
        settings.tag_height_mm,
        offset_x_mm,
        offset_y_mm,
        settings.font_name,
        settings.name_height_mm,
    )
    title_polygon = _text_polygon(
        tag.title,
        tag.title_box,
        settings.tag_height_mm,
        offset_x_mm,
        offset_y_mm,
        settings.font_name,
        settings.title_height_mm,
    )
    image_polygon = _image_polygon(
        tag.resolved_image_path,
        tag.image_box,
        settings.tag_height_mm,
        offset_x_mm,
        offset_y_mm,
    )
    image_polygon = _flip_artwork_geometry(image_polygon, offset_y_mm, settings.tag_height_mm)
    recess_polygon = _magnet_recess_polygon(base_polygon, settings)
    element_union = unary_union(
        [geom for geom in (name_polygon, title_polygon, image_polygon) if geom is not None and not geom.is_empty]
    )

    base_mesh = _build_base_mesh(base_polygon, element_union, recess_polygon, settings)
    objects = [ObjectSpec(name=f"Tag_{tag_index:02d}_Base", mesh=_mesh_to_spec(base_mesh))]

    if settings.style in {"raised", "flush_multimaterial"}:
        top_start = (
            settings.base_thickness_mm
            if settings.style == "raised"
            else max(0.0, settings.base_thickness_mm - settings.relief_height_mm)
        )
        for suffix, polygon in (
            ("Name", name_polygon),
            ("Title", title_polygon),
            ("Image", image_polygon),
        ):
            if polygon is None or polygon.is_empty:
                continue
            mesh = _extrude_polygon(polygon, settings.relief_height_mm, top_start)
            if mesh is None:
                continue
            objects.append(
                ObjectSpec(name=f"Tag_{tag_index:02d}_{suffix}", mesh=_mesh_to_spec(mesh))
            )

    return objects


def build_tag_preview(
    tag: TagPayload,
    settings: AppSettings,
) -> dict[str, object]:
    ensure_geometry_runtime()
    base_polygon = _rounded_rect_polygon(
        0.0,
        0.0,
        settings.tag_width_mm,
        settings.tag_height_mm,
        settings.corner_radius_mm,
    )
    name_polygon = _text_polygon(
        tag.name,
        tag.name_box,
        settings.tag_height_mm,
        0.0,
        0.0,
        settings.font_name,
        settings.name_height_mm,
    )
    title_polygon = _text_polygon(
        tag.title,
        tag.title_box,
        settings.tag_height_mm,
        0.0,
        0.0,
        settings.font_name,
        settings.title_height_mm,
    )
    image_polygon = _image_polygon(
        tag.resolved_image_path,
        tag.image_box,
        settings.tag_height_mm,
        0.0,
        0.0,
    )
    image_polygon = _flip_artwork_geometry(image_polygon, 0.0, settings.tag_height_mm)
    recess_polygon = _magnet_recess_polygon(base_polygon, settings)
    return {
        "width_mm": settings.tag_width_mm,
        "height_mm": settings.tag_height_mm,
        "base": _serialize_geometry(base_polygon),
        "name": _serialize_geometry(name_polygon),
        "title": _serialize_geometry(title_polygon),
        "image": _serialize_geometry(image_polygon),
        "recess": _serialize_geometry(recess_polygon),
    }


def _build_base_mesh(
    base_polygon: Polygon,
    element_union: object,
    recess_polygon: Polygon | None,
    settings: AppSettings,
) -> trimesh.Trimesh:
    recess_depth = _magnet_recess_depth(settings)
    base_start_z = recess_depth
    upper_height = max(0.0, settings.base_thickness_mm - recess_depth)

    if settings.style == "raised":
        meshes: list[trimesh.Trimesh] = []
        upper_mesh = _extrude_polygon(base_polygon, upper_height, base_start_z)
        if upper_mesh is not None:
            meshes.append(upper_mesh)
        if recess_polygon is not None and recess_depth > 0:
            ring_polygon = base_polygon.difference(recess_polygon).buffer(0)
            ring_mesh = _extrude_polygon(ring_polygon, recess_depth, 0.0)
            if ring_mesh is not None:
                meshes.append(ring_mesh)
        if not meshes:
            raise ValueError("Failed to generate the nametag base mesh.")
        return trimesh.util.concatenate(meshes)

    relief_height = min(settings.relief_height_mm, upper_height if upper_height > 0 else settings.base_thickness_mm)
    lower_height = max(0.0, upper_height - relief_height)
    meshes: list[trimesh.Trimesh] = []

    if lower_height > 0:
        lower_mesh = _extrude_polygon(base_polygon, lower_height, base_start_z)
        if lower_mesh is not None:
            meshes.append(lower_mesh)

    top_polygon = base_polygon
    if element_union is not None and not element_union.is_empty:
        top_polygon = base_polygon.difference(element_union).buffer(0)
    top_mesh = _extrude_polygon(top_polygon, relief_height, base_start_z + lower_height)
    if top_mesh is not None:
        meshes.append(top_mesh)

    if recess_polygon is not None and recess_depth > 0:
        ring_polygon = base_polygon.difference(recess_polygon).buffer(0)
        ring_mesh = _extrude_polygon(ring_polygon, recess_depth, 0.0)
        if ring_mesh is not None:
            meshes.append(ring_mesh)

    if not meshes:
        raise ValueError("Failed to generate the nametag base mesh.")
    return trimesh.util.concatenate(meshes)


def _rounded_rect_polygon(
    offset_x_mm: float,
    offset_y_mm: float,
    width_mm: float,
    height_mm: float,
    radius_mm: float,
) -> Polygon:
    if radius_mm <= 0:
        return box(offset_x_mm, offset_y_mm, offset_x_mm + width_mm, offset_y_mm + height_mm)
    inner = box(
        offset_x_mm + radius_mm,
        offset_y_mm + radius_mm,
        offset_x_mm + width_mm - radius_mm,
        offset_y_mm + height_mm - radius_mm,
    )
    return inner.buffer(radius_mm, quad_segs=12)


def _magnet_recess_polygon(
    base_polygon: Polygon,
    settings: AppSettings,
) -> Polygon | None:
    if not settings.magnet_recess_enabled:
        return None
    if settings.magnet_recess_width_mm <= 0 or settings.magnet_recess_height_mm <= 0:
        return None

    min_x, min_y, max_x, max_y = base_polygon.bounds
    center_x = (min_x + max_x) / 2.0
    center_y = (min_y + max_y) / 2.0
    half_width = settings.magnet_recess_width_mm / 2.0
    half_height = settings.magnet_recess_height_mm / 2.0
    recess = box(
        center_x - half_width,
        center_y - half_height,
        center_x + half_width,
        center_y + half_height,
    )
    if not base_polygon.buffer(-0.2).covers(recess):
        return None
    return recess


def _magnet_recess_depth(settings: AppSettings) -> float:
    if not settings.magnet_recess_enabled:
        return 0.0
    depth = max(0.0, settings.magnet_recess_depth_mm)
    return min(depth, max(0.0, settings.base_thickness_mm - 0.4))


def _text_polygon(
    text: str,
    box_mm: tuple[float, float, float, float] | None,
    tag_height_mm: float,
    offset_x_mm: float,
    offset_y_mm: float,
    font_name: str,
    target_height_mm: float,
) -> Polygon | MultiPolygon | None:
    if not text or box_mm is None:
        return None

    raw_geometry = _glyph_geometry(text, font_name)
    if raw_geometry is None or raw_geometry.is_empty:
        return None

    x_mm, y_mm, width_mm, height_mm = box_mm
    min_x, min_y, max_x, max_y = raw_geometry.bounds
    geom_width = max_x - min_x
    geom_height = max_y - min_y
    if geom_width <= 0 or geom_height <= 0:
        return None

    desired_height = min(target_height_mm, height_mm)
    scale = min(
        desired_height / geom_height,
        width_mm / geom_width,
        height_mm / geom_height,
    )
    scaled = affinity.scale(raw_geometry, xfact=scale, yfact=scale, origin=(0, 0))
    scaled = affinity.translate(scaled, xoff=-scaled.bounds[0], yoff=-scaled.bounds[1])

    placed_width = scaled.bounds[2] - scaled.bounds[0]
    placed_height = scaled.bounds[3] - scaled.bounds[1]
    xoff = offset_x_mm + x_mm + (width_mm - placed_width) / 2
    yoff = offset_y_mm + (tag_height_mm - (y_mm + height_mm)) + (height_mm - placed_height) / 2
    return affinity.translate(scaled, xoff=xoff, yoff=yoff)


def _image_polygon(
    image_path: str | None,
    box_mm: tuple[float, float, float, float] | None,
    tag_height_mm: float,
    offset_x_mm: float,
    offset_y_mm: float,
) -> Polygon | MultiPolygon | None:
    if not image_path or box_mm is None:
        return None

    image_file = Path(image_path)
    if not image_file.is_file():
        return None

    if image_file.suffix.lower() == ".svg":
        return _svg_polygon(
            image_file,
            box_mm,
            tag_height_mm,
            offset_x_mm,
            offset_y_mm,
        )

    x_mm, y_mm, width_mm, height_mm = box_mm
    sample_mm = max(0.16, min(width_mm, height_mm) / 80.0)
    with Image.open(image_file) as image:
        rgba = image.convert("RGBA")
        src_width, src_height = rgba.size
        scale = min(width_mm / src_width, height_mm / src_height)
        fit_width = max(sample_mm, src_width * scale)
        fit_height = max(sample_mm, src_height * scale)
        pixel_width = max(1, int(round(fit_width / sample_mm)))
        pixel_height = max(1, int(round(fit_height / sample_mm)))
        resized = rgba.resize((pixel_width, pixel_height), Image.Resampling.LANCZOS)
        array = np.asarray(resized)

    if array.size == 0:
        return None

    rgb = array[:, :, :3].astype(np.float32)
    alpha = array[:, :, 3]
    luminance = (0.2126 * rgb[:, :, 0]) + (0.7152 * rgb[:, :, 1]) + (0.0722 * rgb[:, :, 2])
    mask = (alpha > 20) & (luminance < 200)
    if not mask.any():
        return None

    boxes = []
    x_origin = offset_x_mm + x_mm + (width_mm - (pixel_width * sample_mm)) / 2
    y_origin = offset_y_mm + (tag_height_mm - (y_mm + height_mm)) + (height_mm - (pixel_height * sample_mm)) / 2
    for row in range(pixel_height):
        for col in range(pixel_width):
            if not bool(mask[row, col]):
                continue
            pixel_left = x_origin + (col * sample_mm)
            pixel_bottom = y_origin + ((pixel_height - row - 1) * sample_mm)
            boxes.append(
                box(
                    pixel_left,
                    pixel_bottom,
                    pixel_left + sample_mm,
                    pixel_bottom + sample_mm,
                )
            )

    if not boxes:
        return None

    geometry = unary_union(boxes)
    smooth_amount = sample_mm * 0.45
    geometry = geometry.buffer(smooth_amount, quad_segs=4).buffer(-smooth_amount, quad_segs=4)
    geometry = geometry.simplify(sample_mm * 0.18, preserve_topology=True).buffer(0)
    return geometry if not geometry.is_empty else None


class SvgPathPen(BasePen):
    def __init__(self) -> None:
        super().__init__(None)
        self.contours: list[list[tuple[float, float]]] = []
        self.current: list[tuple[float, float]] = []

    def _moveTo(self, pt: tuple[float, float]) -> None:
        if self.current:
            self.contours.append(self.current)
        self.current = [pt]

    def _lineTo(self, pt: tuple[float, float]) -> None:
        self.current.append(pt)

    def _qCurveToOne(self, p1: tuple[float, float], p2: tuple[float, float]) -> None:
        p0 = self._getCurrentPoint()
        for idx in range(1, 17):
            t = idx / 16
            mt = 1.0 - t
            x = (mt * mt * p0[0]) + (2 * mt * t * p1[0]) + (t * t * p2[0])
            y = (mt * mt * p0[1]) + (2 * mt * t * p1[1]) + (t * t * p2[1])
            self.current.append((x, y))

    def _curveToOne(
        self,
        p1: tuple[float, float],
        p2: tuple[float, float],
        p3: tuple[float, float],
    ) -> None:
        p0 = self._getCurrentPoint()
        for idx in range(1, 17):
            t = idx / 16
            mt = 1.0 - t
            x = (
                (mt ** 3 * p0[0])
                + (3 * mt * mt * t * p1[0])
                + (3 * mt * t * t * p2[0])
                + (t ** 3 * p3[0])
            )
            y = (
                (mt ** 3 * p0[1])
                + (3 * mt * mt * t * p1[1])
                + (3 * mt * t * t * p2[1])
                + (t ** 3 * p3[1])
            )
            self.current.append((x, y))

    def _closePath(self) -> None:
        if self.current:
            self.contours.append(self.current)
            self.current = []

    def _endPath(self) -> None:
        if self.current:
            self.contours.append(self.current)
            self.current = []


def _svg_polygon(
    image_file: Path,
    box_mm: tuple[float, float, float, float],
    tag_height_mm: float,
    offset_x_mm: float,
    offset_y_mm: float,
) -> Polygon | MultiPolygon | None:
    tree = ET.fromstring(image_file.read_text(encoding="utf-8"))
    raw_geometry = _svg_geometry(tree)
    if raw_geometry is None or raw_geometry.is_empty:
        return None

    min_x, min_y, max_x, max_y = raw_geometry.bounds
    geom_width = max_x - min_x
    geom_height = max_y - min_y
    if geom_width <= 0 or geom_height <= 0:
        return None

    x_mm, y_mm, width_mm, height_mm = box_mm
    scale = min(width_mm / geom_width, height_mm / geom_height)
    scaled = affinity.scale(raw_geometry, xfact=scale, yfact=scale, origin=(0, 0))
    scaled = affinity.translate(scaled, xoff=-scaled.bounds[0], yoff=-scaled.bounds[1])

    placed_width = scaled.bounds[2] - scaled.bounds[0]
    placed_height = scaled.bounds[3] - scaled.bounds[1]
    xoff = offset_x_mm + x_mm + (width_mm - placed_width) / 2
    yoff = offset_y_mm + (tag_height_mm - (y_mm + height_mm)) + (height_mm - placed_height) / 2
    return affinity.translate(scaled, xoff=xoff, yoff=yoff)


def _svg_geometry(root: ET.Element) -> Polygon | MultiPolygon | None:
    namespace = {"svg": root.tag[root.tag.find("{") + 1 : root.tag.find("}")]} if root.tag.startswith("{") else {}
    shapes = []
    transform_stack = [_parse_transform(root.attrib.get("transform"))]

    for element in root.iter():
        if element is root:
            continue
        tag = element.tag.rsplit("}", 1)[-1]
        geometry = _geometry_from_svg_element(tag, element.attrib)
        if geometry is None:
            continue
        transform = _parse_transform(element.attrib.get("transform"))
        if transform is not None:
            geometry = _apply_transform(geometry, transform)
        shapes.append(geometry)

    if not shapes:
        return None
    geometry = unary_union(shapes).buffer(0)
    vb = root.attrib.get("viewBox")
    if vb:
        parts = [float(part) for part in vb.replace(",", " ").split()]
        if len(parts) == 4:
            min_x, min_y, width, height = parts
            geometry = affinity.translate(geometry, xoff=-min_x, yoff=-min_y)
            return geometry
    return geometry


def _geometry_from_svg_element(tag: str, attrib: dict[str, str]) -> Polygon | MultiPolygon | None:
    if tag == "path":
        return _svg_path_geometry(attrib.get("d", ""))
    if tag == "rect":
        x = _svg_length(attrib.get("x"))
        y = _svg_length(attrib.get("y"))
        width = _svg_length(attrib.get("width"))
        height = _svg_length(attrib.get("height"))
        rx = _svg_length(attrib.get("rx"))
        ry = _svg_length(attrib.get("ry"))
        if width <= 0 or height <= 0:
            return None
        rect = box(x, y, x + width, y + height)
        if rx > 0 or ry > 0:
            radius = max(rx, ry)
            rect = rect.buffer(radius, quad_segs=8).intersection(rect.buffer(0))
        return rect
    if tag == "circle":
        cx = _svg_length(attrib.get("cx"))
        cy = _svg_length(attrib.get("cy"))
        r = _svg_length(attrib.get("r"))
        return Point(cx, cy).buffer(r, quad_segs=16) if r > 0 else None
    if tag == "ellipse":
        cx = _svg_length(attrib.get("cx"))
        cy = _svg_length(attrib.get("cy"))
        rx = _svg_length(attrib.get("rx"))
        ry = _svg_length(attrib.get("ry"))
        if rx <= 0 or ry <= 0:
            return None
        circle = Point(0, 0).buffer(1.0, quad_segs=16)
        return affinity.translate(affinity.scale(circle, rx, ry), cx, cy)
    if tag == "line":
        x1 = _svg_length(attrib.get("x1"))
        y1 = _svg_length(attrib.get("y1"))
        x2 = _svg_length(attrib.get("x2"))
        y2 = _svg_length(attrib.get("y2"))
        stroke = _svg_length(attrib.get("stroke-width")) or 1.0
        return LineString([(x1, y1), (x2, y2)]).buffer(stroke / 2, cap_style=1)
    if tag in {"polygon", "polyline"}:
        points = _svg_points(attrib.get("points", ""))
        if len(points) < 2:
            return None
        if tag == "polyline":
            stroke = _svg_length(attrib.get("stroke-width")) or 1.0
            return LineString(points).buffer(stroke / 2, cap_style=1, join_style=1)
        return Polygon(points).buffer(0)
    return None


def _svg_path_geometry(path_data: str) -> Polygon | MultiPolygon | None:
    if not path_data.strip():
        return None
    pen = SvgPathPen()
    parse_path(path_data, pen)
    geometries = []
    for contour in pen.contours:
        polygon = _contour_polygon(contour)
        if polygon is None:
            continue
        geometries.append(polygon)
    if not geometries:
        return None
    geometry = geometries[0]
    for polygon in geometries[1:]:
        geometry = geometry.symmetric_difference(polygon)
    return geometry.buffer(0)


def _svg_points(value: str) -> list[tuple[float, float]]:
    tokens = value.replace(",", " ").split()
    points = []
    for index in range(0, len(tokens) - 1, 2):
        points.append((float(tokens[index]), float(tokens[index + 1])))
    return points


def _svg_length(value: str | None) -> float:
    if not value:
        return 0.0
    cleaned = value.strip().lower()
    for suffix in ("px", "pt", "pc", "cm", "mm", "in", "%"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)]
            break
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _parse_transform(value: str | None) -> tuple[float, float, float, float, float, float] | None:
    if not value:
        return None
    matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    for chunk in value.replace(")", ") ").split():
        if "(" not in chunk or not chunk.endswith(")"):
            continue
        name, arg_text = chunk.split("(", 1)
        args = [float(part) for part in arg_text[:-1].replace(",", " ").split() if part]
        if name == "translate":
            tx = args[0] if args else 0.0
            ty = args[1] if len(args) > 1 else 0.0
            matrix = _multiply_transform(matrix, (1.0, 0.0, 0.0, 1.0, tx, ty))
        elif name == "scale":
            sx = args[0] if args else 1.0
            sy = args[1] if len(args) > 1 else sx
            matrix = _multiply_transform(matrix, (sx, 0.0, 0.0, sy, 0.0, 0.0))
        elif name == "matrix" and len(args) == 6:
            matrix = _multiply_transform(matrix, tuple(args))
    return matrix


def _multiply_transform(
    left: tuple[float, float, float, float, float, float],
    right: tuple[float, float, float, float, float, float],
) -> tuple[float, float, float, float, float, float]:
    a1, b1, c1, d1, e1, f1 = left
    a2, b2, c2, d2, e2, f2 = right
    return (
        (a1 * a2) + (c1 * b2),
        (b1 * a2) + (d1 * b2),
        (a1 * c2) + (c1 * d2),
        (b1 * c2) + (d1 * d2),
        (a1 * e2) + (c1 * f2) + e1,
        (b1 * e2) + (d1 * f2) + f1,
    )


def _apply_transform(
    geometry: Polygon | MultiPolygon,
    transform: tuple[float, float, float, float, float, float],
) -> Polygon | MultiPolygon:
    a, b, c, d, e, f = transform
    return affinity.affine_transform(geometry, [a, c, b, d, e, f])


@lru_cache(maxsize=1)
def _font_search_directories() -> tuple[str, ...]:
    directories: list[str] = []
    seen: set[str] = set()
    overrides = [entry for entry in os.environ.get("NAMETAG_FONT_DIRS", "").split(os.pathsep) if entry]
    for directory in overrides + COMMON_FONT_DIRS:
        resolved = str(Path(directory).expanduser())
        if resolved in seen:
            continue
        seen.add(resolved)
        directories.append(resolved)
    return tuple(directories)


@lru_cache(maxsize=None)
def _resolve_font_path(font_name: str) -> Path | None:
    option = FONT_OPTIONS.get(font_name) or FONT_OPTIONS[DEFAULT_FONT_NAME]
    for directory in _font_search_directories():
        directory_path = Path(directory)
        for filename in option["filenames"]:
            candidate = directory_path / filename
            if candidate.exists():
                return candidate
    return None


@lru_cache(maxsize=None)
def _font_resources(font_name: str) -> FontResources:
    ensure_geometry_runtime()
    candidate = _resolve_font_path(font_name) or _resolve_font_path(DEFAULT_FONT_NAME)
    if candidate is None:
        raise FileNotFoundError("No supported font file was found for vector nametag generation.")

    font = TTFont(candidate)
    glyph_set = font.getGlyphSet()
    cmap = font.getBestCmap()
    advances = font["hmtx"].metrics
    kerning: dict[tuple[str, str], int] = {}
    kern_table = font.get("kern")
    if kern_table is not None:
        for table in kern_table.kernTables:
            kerning.update(table.kernTable)
    return FontResources(
        font=font,
        glyph_set=glyph_set,
        cmap=cmap,
        advances=advances,
        kerning=kerning,
    )


def _glyph_geometry(text: str, font_name: str) -> Polygon | MultiPolygon | None:
    resources = _font_resources(font_name)
    x_cursor = 0
    previous_name: str | None = None
    geometry = None

    for char in text:
        glyph_name = resources.cmap.get(ord(char))
        if glyph_name is None:
            glyph_name = resources.cmap.get(ord("?"), ".notdef")
        if previous_name is not None:
            x_cursor += resources.kerning.get((previous_name, glyph_name), 0)

        pen = FlattenPen(resources.glyph_set)
        resources.glyph_set[glyph_name].draw(pen)
        for contour in pen.contours:
            translated = [(x + x_cursor, y) for x, y in contour]
            polygon = _contour_polygon(translated)
            if polygon is None:
                continue
            geometry = polygon if geometry is None else geometry.symmetric_difference(polygon)

        advance_width = resources.advances.get(glyph_name, (0, 0))[0]
        x_cursor += advance_width
        previous_name = glyph_name

    if geometry is None or geometry.is_empty:
        return None
    return geometry.buffer(0)


def _contour_polygon(points: list[tuple[float, float]]) -> Polygon | None:
    if len(points) < 3:
        return None
    polygon = Polygon(points)
    if polygon.is_empty or polygon.area == 0:
        return None
    return polygon


def _extrude_polygon(
    polygon: object,
    height_mm: float,
    z_offset_mm: float,
) -> trimesh.Trimesh | None:
    if polygon is None or getattr(polygon, "is_empty", True) or height_mm <= 0:
        return None

    geometries = []
    if isinstance(polygon, MultiPolygon):
        geometries = list(polygon.geoms)
    else:
        geometries = [polygon]

    meshes: list[trimesh.Trimesh] = []
    for geometry in geometries:
        if geometry.is_empty:
            continue
        meshes.append(trimesh.creation.extrude_polygon(geometry, height_mm, engine="earcut"))
    if not meshes:
        return None

    mesh = meshes[0] if len(meshes) == 1 else trimesh.util.concatenate(meshes)
    if z_offset_mm:
        mesh.apply_translation((0.0, 0.0, z_offset_mm))
    return mesh


def _mesh_to_spec(mesh: trimesh.Trimesh) -> Mesh:
    vertices = [tuple(float(value) for value in row) for row in mesh.vertices.tolist()]
    triangles = [tuple(int(value) for value in row) for row in mesh.faces.tolist()]
    return Mesh(vertices=vertices, triangles=triangles)


def _flip_artwork_geometry(
    geometry: Polygon | MultiPolygon | None,
    offset_y_mm: float,
    tag_height_mm: float,
) -> Polygon | MultiPolygon | None:
    if geometry is None or geometry.is_empty:
        return geometry
    center_y = offset_y_mm + (tag_height_mm / 2.0)
    return affinity.scale(geometry, xfact=1.0, yfact=-1.0, origin=(0.0, center_y))


def _serialize_geometry(
    geometry: Polygon | MultiPolygon | None,
) -> list[list[list[float]]]:
    if geometry is None or geometry.is_empty:
        return []
    polygons = list(geometry.geoms) if isinstance(geometry, MultiPolygon) else [geometry]
    serialized: list[list[list[float]]] = []
    for polygon in polygons:
        serialized.append(
            [[float(x), float(y)] for x, y in polygon.exterior.coords]
        )
    return serialized
