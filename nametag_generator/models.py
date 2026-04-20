from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class ImportedRow:
    index: int
    name: str
    title: str
    image_path: str
    resolved_image_path: str | None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "name": self.name,
            "title": self.title,
            "image_path": self.image_path,
            "resolved_image_path": self.resolved_image_path,
            "errors": self.errors,
            "warnings": self.warnings,
        }


@dataclass(slots=True)
class CsvLoadResult:
    csv_path: Path
    rows: list[ImportedRow]
    columns: list[str]


@dataclass(slots=True)
class AppSettings:
    tag_width_mm: float
    tag_height_mm: float
    corner_radius_mm: float
    base_thickness_mm: float
    relief_height_mm: float
    margin_mm: float
    name_height_mm: float
    title_height_mm: float
    image_box_mm: float
    plate_spacing_mm: float
    bed_width_mm: float
    voxel_xy_mm: float
    layer_height_mm: float
    style: str
    color_preset: str
    font_name: str
    magnet_recess_enabled: bool
    magnet_recess_width_mm: float
    magnet_recess_height_mm: float
    magnet_recess_depth_mm: float
    export_columns: int
    export_rows: int


@dataclass(slots=True)
class TagPayload:
    label: str
    name: str
    title: str
    resolved_image_path: str | None
    name_box: tuple[float, float, float, float]
    title_box: tuple[float, float, float, float] | None
    image_box: tuple[float, float, float, float] | None


@dataclass(slots=True)
class Mesh:
    vertices: list[tuple[float, float, float]]
    triangles: list[tuple[int, int, int]]


@dataclass(slots=True)
class ObjectSpec:
    name: str
    mesh: Mesh
