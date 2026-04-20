from __future__ import annotations

import io
import json
import zipfile
from collections import defaultdict
from xml.etree import ElementTree as ET

from .geometry import arrange_plate, build_tag_objects
from .models import AppSettings, Mesh, ObjectSpec, TagPayload


MODEL_NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PACKAGE_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def _model_tree(objects: list[ObjectSpec], settings: AppSettings) -> ET.Element:
    ET.register_namespace("", MODEL_NS)
    model = ET.Element(
        ET.QName(MODEL_NS, "model"),
        attrib={"unit": "millimeter", "xml:lang": "en-US"},
    )
    metadata_title = ET.SubElement(model, ET.QName(MODEL_NS, "metadata"), attrib={"name": "Title"})
    metadata_title.text = "Nametag 3MF Generator Export"
    metadata_style = ET.SubElement(
        model, ET.QName(MODEL_NS, "metadata"), attrib={"name": "nametag:style"}
    )
    metadata_style.text = settings.style
    metadata_preset = ET.SubElement(
        model, ET.QName(MODEL_NS, "metadata"), attrib={"name": "nametag:color-preset"}
    )
    metadata_preset.text = settings.color_preset

    resources = ET.SubElement(model, ET.QName(MODEL_NS, "resources"))
    build = ET.SubElement(model, ET.QName(MODEL_NS, "build"))

    for object_id, spec in enumerate(objects, start=1):
        obj = ET.SubElement(
            resources,
            ET.QName(MODEL_NS, "object"),
            attrib={"id": str(object_id), "type": "model", "name": spec.name},
        )
        mesh = ET.SubElement(obj, ET.QName(MODEL_NS, "mesh"))
        vertices = ET.SubElement(mesh, ET.QName(MODEL_NS, "vertices"))
        triangles = ET.SubElement(mesh, ET.QName(MODEL_NS, "triangles"))
        for x, y, z in spec.mesh.vertices:
            ET.SubElement(
                vertices,
                ET.QName(MODEL_NS, "vertex"),
                attrib={"x": f"{x:.4f}", "y": f"{y:.4f}", "z": f"{z:.4f}"},
            )
        for v1, v2, v3 in spec.mesh.triangles:
            ET.SubElement(
                triangles,
                ET.QName(MODEL_NS, "triangle"),
                attrib={"v1": str(v1), "v2": str(v2), "v3": str(v3)},
            )
        ET.SubElement(build, ET.QName(MODEL_NS, "item"), attrib={"objectid": str(object_id)})

    return model


def _package_relationships() -> bytes:
    ET.register_namespace("", PACKAGE_REL_NS)
    root = ET.Element(ET.QName(PACKAGE_REL_NS, "Relationships"))
    ET.SubElement(
        root,
        ET.QName(PACKAGE_REL_NS, "Relationship"),
        attrib={
            "Id": "rel0",
            "Type": "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel",
            "Target": "/3D/3dmodel.model",
        },
    )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _content_types() -> bytes:
    root = ET.Element(
        "Types",
        attrib={"xmlns": "http://schemas.openxmlformats.org/package/2006/content-types"},
    )
    ET.SubElement(
        root,
        "Default",
        attrib={"Extension": "rels", "ContentType": "application/vnd.openxmlformats-package.relationships+xml"},
    )
    ET.SubElement(root, "Default", attrib={"Extension": "model", "ContentType": "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"})
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _merge_meshes(meshes: list[Mesh]) -> Mesh:
    vertices: list[tuple[float, float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    vertex_offset = 0

    for mesh in meshes:
        vertices.extend(mesh.vertices)
        triangles.extend(
            (a + vertex_offset, b + vertex_offset, c + vertex_offset)
            for a, b, c in mesh.triangles
        )
        vertex_offset += len(mesh.vertices)

    return Mesh(vertices=vertices, triangles=triangles)


def _group_name(kind: str) -> str:
    return {
        "Base": "All_Baseplates",
        "Name": "All_Names",
        "Title": "All_Titles",
        "Image": "All_Images",
    }[kind]


def _export_plate(tags: list[TagPayload], settings: AppSettings) -> bytes:
    placements = arrange_plate(tags, settings)
    grouped_meshes: dict[str, list[Mesh]] = defaultdict(list)
    for index, (tag, (offset_x, offset_y)) in enumerate(zip(tags, placements), start=1):
        for spec in build_tag_objects(index, tag, settings, offset_x, offset_y):
            kind = spec.name.rsplit("_", 1)[-1]
            grouped_meshes[kind].append(spec.mesh)

    objects = [
        ObjectSpec(name=_group_name(kind), mesh=_merge_meshes(meshes))
        for kind, meshes in grouped_meshes.items()
        if meshes
    ]

    model = _model_tree(objects, settings)
    model_bytes = ET.tostring(model, encoding="utf-8", xml_declaration=True)

    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _content_types())
        archive.writestr("_rels/.rels", _package_relationships())
        archive.writestr("3D/3dmodel.model", model_bytes)
        archive.writestr(
            "Metadata/export-settings.json",
            json.dumps(
                {
                    "style": settings.style,
                    "color_preset": settings.color_preset,
                    "tag_count": len(tags),
                },
                indent=2,
            ),
        )
    return payload.getvalue()


def _chunk_tags(tags: list[TagPayload], settings: AppSettings) -> list[list[TagPayload]]:
    columns = max(0, settings.export_columns)
    rows = max(0, settings.export_rows)
    if columns <= 0 or rows <= 0:
        return [tags]

    batch_size = columns * rows
    return [tags[index:index + batch_size] for index in range(0, len(tags), batch_size)]


def export_plate_files(tags: list[TagPayload], settings: AppSettings) -> list[tuple[str, bytes]]:
    chunks = _chunk_tags(tags, settings)
    multiple = len(chunks) > 1
    files: list[tuple[str, bytes]] = []
    for index, chunk in enumerate(chunks, start=1):
        suffix = f"-{index:02d}" if multiple else ""
        files.append((f"nametag-plate{suffix}.3mf", _export_plate(chunk, settings)))
    return files
