from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from nametag_generator.exporter import export_plate_files
from nametag_generator.geometry import build_tag_preview
from nametag_generator.models import AppSettings, TagPayload


class ExporterTests(unittest.TestCase):
    def test_export_plate_writes_valid_3mf_archive(self) -> None:
        settings = AppSettings(
            tag_width_mm=40,
            tag_height_mm=20,
            corner_radius_mm=2,
            base_thickness_mm=2,
            relief_height_mm=0.6,
            margin_mm=2,
            name_height_mm=7,
            title_height_mm=4,
            image_box_mm=10,
            plate_spacing_mm=5,
            bed_width_mm=250,
            voxel_xy_mm=0.5,
            layer_height_mm=0.2,
            style="flush_multimaterial",
            color_preset="marine-ice",
            font_name="verdana-bold",
            magnet_recess_enabled=False,
            magnet_recess_width_mm=0.0,
            magnet_recess_height_mm=0.0,
            magnet_recess_depth_mm=0.0,
            export_columns=0,
            export_rows=0,
        )
        tags = [
            TagPayload(
                label="Alice",
                name="Alice",
                title="RN",
                resolved_image_path=None,
                name_box=(16.0, 4.0, 20.0, 10.0),
                title_box=(16.0, 16.0, 12.0, 4.0),
                image_box=None,
            )
        ]

        archive_bytes = export_plate_files(tags, settings)[0][1]
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            self.assertIn("[Content_Types].xml", archive.namelist())
            self.assertIn("3D/3dmodel.model", archive.namelist())
            model_xml = archive.read("3D/3dmodel.model")

        root = ET.fromstring(model_xml)
        namespace = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
        objects = root.findall(".//m:object", namespace)
        names = [obj.attrib.get("name") for obj in objects]
        self.assertIn("All_Baseplates", names)
        self.assertIn("All_Names", names)
        self.assertIn("All_Titles", names)
        self.assertNotIn("All_Images", names)

    def test_export_plate_supports_svg_images(self) -> None:
        settings = AppSettings(
            tag_width_mm=40,
            tag_height_mm=20,
            corner_radius_mm=2,
            base_thickness_mm=2,
            relief_height_mm=0.6,
            margin_mm=2,
            name_height_mm=7,
            title_height_mm=4,
            image_box_mm=10,
            plate_spacing_mm=5,
            bed_width_mm=250,
            voxel_xy_mm=0.5,
            layer_height_mm=0.2,
            style="flush_multimaterial",
            color_preset="marine-ice",
            font_name="verdana-bold",
            magnet_recess_enabled=False,
            magnet_recess_width_mm=0.0,
            magnet_recess_height_mm=0.0,
            magnet_recess_depth_mm=0.0,
            export_columns=0,
            export_rows=0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "logo.svg"
            svg_path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                '<circle cx="50" cy="50" r="35"/>'
                '</svg>',
                encoding="utf-8",
            )
            tags = [
                TagPayload(
                    label="Alice",
                    name="Alice",
                    title="RN",
                    resolved_image_path=str(svg_path),
                    name_box=(16.0, 4.0, 20.0, 10.0),
                    title_box=(16.0, 16.0, 12.0, 4.0),
                    image_box=(2.0, 5.0, 10.0, 10.0),
                )
            ]

            archive_bytes = export_plate_files(tags, settings)[0][1]
            with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
                model_xml = archive.read("3D/3dmodel.model")

        root = ET.fromstring(model_xml)
        namespace = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
        objects = root.findall(".//m:object", namespace)
        names = [obj.attrib.get("name") for obj in objects]
        self.assertIn("All_Images", names)

    def test_build_tag_preview_returns_vector_shapes(self) -> None:
        settings = AppSettings(
            tag_width_mm=40,
            tag_height_mm=20,
            corner_radius_mm=2,
            base_thickness_mm=2,
            relief_height_mm=0.6,
            margin_mm=2,
            name_height_mm=7,
            title_height_mm=4,
            image_box_mm=10,
            plate_spacing_mm=5,
            bed_width_mm=250,
            voxel_xy_mm=0.5,
            layer_height_mm=0.2,
            style="raised",
            color_preset="marine-ice",
            font_name="verdana-bold",
            magnet_recess_enabled=True,
            magnet_recess_width_mm=18.0,
            magnet_recess_height_mm=8.0,
            magnet_recess_depth_mm=0.8,
            export_columns=0,
            export_rows=0,
        )
        tag = TagPayload(
            label="Alice",
            name="Alice",
            title="RN",
            resolved_image_path=None,
            name_box=(16.0, 4.0, 20.0, 10.0),
            title_box=(16.0, 16.0, 12.0, 4.0),
            image_box=None,
        )
        preview = build_tag_preview(tag, settings)
        self.assertEqual(preview["width_mm"], 40)
        self.assertEqual(preview["height_mm"], 20)
        self.assertTrue(preview["base"])
        self.assertTrue(preview["name"])
        self.assertTrue(preview["recess"])

    def test_export_plate_files_batches_grid_exports(self) -> None:
        settings = AppSettings(
            tag_width_mm=40,
            tag_height_mm=20,
            corner_radius_mm=2,
            base_thickness_mm=2,
            relief_height_mm=0.6,
            margin_mm=2,
            name_height_mm=7,
            title_height_mm=4,
            image_box_mm=10,
            plate_spacing_mm=5,
            bed_width_mm=250,
            voxel_xy_mm=0.5,
            layer_height_mm=0.2,
            style="raised",
            color_preset="marine-ice",
            font_name="verdana-bold",
            magnet_recess_enabled=False,
            magnet_recess_width_mm=0.0,
            magnet_recess_height_mm=0.0,
            magnet_recess_depth_mm=0.0,
            export_columns=3,
            export_rows=3,
        )
        tags = [
            TagPayload(
                label=f"Tag {index}",
                name=f"Tag {index}",
                title="RN",
                resolved_image_path=None,
                name_box=(16.0, 4.0, 20.0, 10.0),
                title_box=(16.0, 16.0, 12.0, 4.0),
                image_box=None,
            )
            for index in range(10)
        ]
        files = export_plate_files(tags, settings)
        self.assertEqual([name for name, _ in files], ["nametag-plate-01.3mf", "nametag-plate-02.3mf"])


if __name__ == "__main__":
    unittest.main()
