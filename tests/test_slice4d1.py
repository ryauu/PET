"""Unit tests for Slice 4d.1: CharacterPainter, PebblePainter, SpritePainter, import/validation, LRU cache."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.body_state import BodyState
from mind import expressions
from ui import character_dialog, character_painter as cp
from ui import ui_config as cfg


class _RecorderCanvas:
    def __init__(self, width: int = 200) -> None:
        self.width = int(width)
        self.items: list[dict[str, object]] = []

    def cget(self, key: str) -> str:
        return str(self.width) if key in ("width", "height") else ""

    def delete(self, _tag: str) -> None:
        self.items.clear()

    def create_polygon(self, *args: object, **kwargs: object) -> int:
        self.items.append({"kind": "polygon", "args": args, **kwargs})
        return len(self.items)

    def create_line(self, *args: object, **kwargs: object) -> int:
        self.items.append({"kind": "line", "args": args, **kwargs})
        return len(self.items)

    def create_oval(self, *args: object, **kwargs: object) -> int:
        self.items.append({"kind": "oval", "args": args, **kwargs})
        return len(self.items)

    def create_image(self, *args: object, **kwargs: object) -> int:
        self.items.append({"kind": "image", "args": args, **kwargs})
        return len(self.items)


class _DummyPhoto:
    def __init__(self, img: object) -> None:
        self.size = getattr(img, "size", (200, 200))


class TestSlice4d1(unittest.TestCase):
    def test_1_painter_protocol_and_pebble_fallback_without_pillow(self) -> None:
        """PebblePainter implements CharacterPainter and build_painter falls back safely if Pillow missing."""
        pebble = cp.PebblePainter()
        self.assertIsInstance(pebble, cp.CharacterPainter)

        with mock.patch.object(cp, "is_pillow_available", return_value=False):
            painter, resolved = cp.build_painter("custom_cat")
            self.assertIsInstance(painter, cp.PebblePainter)
            self.assertEqual(resolved, cfg.CHARACTER_DEFAULT_ID)

        painter_bad, resolved_bad = cp.build_painter("../evil")
        self.assertIsInstance(painter_bad, cp.PebblePainter)
        self.assertEqual(resolved_bad, cfg.CHARACTER_DEFAULT_ID)

    @unittest.skipUnless(cp.is_pillow_available(), "Pillow required for sprite import tests")
    def test_2_import_single_sprite_normalizes_alpha_key_and_validates_limits(self) -> None:
        """Single-image import downscales, hardens alpha, shifts #ff00fe, and rejects oversized/corrupt files."""
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            chars_dir = tmp_path / "characters"

            # Valid oversized 600x300 RGBA image with semi-transparent pixel & #ff00fe key pixel
            src = tmp_path / "cat.png"
            img = Image.new("RGBA", (600, 300), (0, 0, 0, 0))
            img.putpixel((100, 100), (255, 0, 254, 255))
            img.putpixel((104, 100), (10, 20, 30, 80))
            img.putpixel((108, 100), (10, 20, 30, 200))
            img.save(src, format="PNG")

            pack = cp.import_single_sprite(src, name="Mèo Mướp", characters_dir=chars_dir)
            self.assertEqual(pack.pack_id, "meo_muop")
            self.assertTrue(pack.manifest_path().exists())
            with Image.open(pack.resolve_image_path("binh_thuong")) as saved:
                self.assertEqual(max(saved.size), cfg.CHARACTER_MAX_IMPORT_DIM)
                self.assertEqual(saved.mode, "RGBA")
                raw = saved.tobytes()
                self.assertNotIn(b"\xff\x00\xfe\xff", raw)
                # Verify all alpha values are strictly 0 or 255 (hard edge)
                alphas = set(saved.getchannel("A").tobytes())
                self.assertTrue(alphas.issubset({0, 255}))

            # Corrupt image rejected
            bad = tmp_path / "bad.png"
            bad.write_bytes(b"not a png file")
            with self.assertRaises(ValueError):
                cp.import_single_sprite(bad, characters_dir=chars_dir)

            # Oversized dimensions rejected (> 2048)
            huge = tmp_path / "huge.png"
            Image.new("RGBA", (cfg.CHARACTER_MAX_SRC_DIM + 2, 32), (100, 100, 100, 255)).save(huge)
            with self.assertRaises(ValueError):
                cp.import_single_sprite(huge, characters_dir=chars_dir)

            # File size limit rejected
            big_file = tmp_path / "big.png"
            big_file.write_bytes(b"x" * (int(cfg.CHARACTER_MAX_FILE_MB * 1024 * 1024) + 1))
            with self.assertRaises(ValueError):
                cp.import_single_sprite(big_file, characters_dir=chars_dir)

    def test_3_sprite_motion_squash_tilt_hop_shadow_mirror_and_blocked_postures(self) -> None:
        """compute_sprite_motion handles mirror, walk hop/land + shadow, whole-body shake, and blocked postures."""
        neutral = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        scared = BodyState.from_expression_dict(expressions.get_expression("so_set"))
        sulking = BodyState.from_expression_dict(expressions.get_expression("doi"))

        m_left = cp.compute_sprite_motion(neutral, phase=0, facing=-1, tilt_offset=0.0, is_moving=False, default_facing=-1)
        m_right = cp.compute_sprite_motion(neutral, phase=0, facing=1, tilt_offset=0.0, is_moving=False, default_facing=-1)
        self.assertFalse(m_left["mirror"])
        self.assertTrue(m_right["mirror"])
        self.assertEqual(m_left["shadow_scale"], 0.0)

        m_air = cp.compute_sprite_motion(neutral, phase=0, facing=-1, tilt_offset=0.0, is_moving=True)
        m_land = cp.compute_sprite_motion(neutral, phase=2, facing=-1, tilt_offset=0.0, is_moving=True)
        self.assertLess(m_air["dy"], m_land["dy"])  # type: ignore[operator]
        self.assertGreater(m_air["squish_y"], m_land["squish_y"])  # type: ignore[operator]
        self.assertGreater(m_air["shadow_scale"], 0.0)  # type: ignore[operator]
        self.assertGreater(m_land["shadow_scale"], m_air["shadow_scale"])  # type: ignore[operator]

        m_scared_0 = cp.compute_sprite_motion(scared, phase=0, facing=-1, tilt_offset=0.0, is_moving=True)
        m_scared_1 = cp.compute_sprite_motion(scared, phase=1, facing=-1, tilt_offset=0.0, is_moving=True)
        self.assertEqual(m_scared_0["shadow_scale"], 0.0)
        self.assertNotEqual(m_scared_0["dx"], m_scared_1["dx"])

        m_doi = cp.compute_sprite_motion(sulking, phase=0, facing=-1, tilt_offset=0.0, is_moving=True)
        self.assertEqual(m_doi["shadow_scale"], 0.0)

    @unittest.skipUnless(cp.is_pillow_available(), "Pillow required for SpritePainter cache tests")
    def test_4_sprite_painter_lru_cache_bounded_and_cleanup_clears(self) -> None:
        """LRU PhotoImage cache stays bounded at CHARACTER_CACHE_SIZE and cleanup() empties caches."""
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "dot.png"
            Image.new("RGBA", (120, 120), (200, 150, 100, 255)).save(src)
            pack = cp.import_single_sprite(src, name="Dot", characters_dir=tmp_path / "chars")

            fake_pil = Image
            fake_tk = mock.Mock(PhotoImage=_DummyPhoto)
            with mock.patch.object(cp, "_load_pillow", return_value=(fake_pil, fake_tk)):
                painter = cp.SpritePainter(pack, cache_size=4)
                rec = _RecorderCanvas(200)
                st = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
                for angle in range(0, 20, 2):
                    painter.draw(rec, st, phase=1, facing=-1, tilt_offset=float(angle), is_moving=False)
                self.assertLessEqual(len(painter._cache), 4)
                self.assertEqual(len(painter._fitted_cache), 1)
                self.assertTrue(any(it["kind"] == "image" for it in rec.items))

                painter.cleanup()
                self.assertEqual(len(painter._cache), 0)
                self.assertEqual(len(painter._fitted_cache), 0)
                self.assertEqual(len(painter._base_images), 0)

    @unittest.skipUnless(cp.is_pillow_available(), "Pillow required for metadata/config tests")
    def test_5_anchor_update_and_config_switch_back_to_pebble(self) -> None:
        """Click-to-anchor helper clamps to [0.05, 0.95], updates manifest, and config switches cleanly to Pebble."""
        from PIL import Image

        self.assertEqual(character_dialog.canvas_click_to_anchor(-50, 300, 200), (0.05, 0.95))
        self.assertEqual(character_dialog.canvas_click_to_anchor(100, 100, 200), (0.5, 0.5))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            chars_dir = tmp_path / "characters"
            cfg_file = tmp_path / "config.json"
            cfg_file.write_text(json.dumps({"db_path": "storage/mind.db", "debug": False}), encoding="utf-8")

            src = tmp_path / "pet.png"
            Image.new("RGBA", (100, 100), (180, 200, 220, 255)).save(src)
            pack = cp.import_single_sprite(src, name="Pet", characters_dir=chars_dir)

            updated = cp.update_pack_metadata(
                pack.pack_id,
                anchor_feet=(0.52, 0.99),
                anchor_mouth=(0.0, 0.40),
                default_facing=1,
                characters_dir=chars_dir,
            )
            self.assertEqual(updated.anchor_feet, (0.52, 0.95))
            self.assertEqual(updated.anchor_mouth, (0.05, 0.4))
            self.assertEqual(updated.default_facing, 1)

            cp.save_character_selection(pack.pack_id, cfg_file)
            self.assertEqual(cp.load_character_selection(cfg_file), pack.pack_id)
            cp.save_character_selection(cfg.CHARACTER_DEFAULT_ID, cfg_file)
            self.assertEqual(cp.load_character_selection(cfg_file), cfg.CHARACTER_DEFAULT_ID)
            raw_cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            self.assertEqual(raw_cfg["db_path"], "storage/mind.db")
            self.assertFalse(raw_cfg["debug"])

    def test_6_pillow_isolation_and_characters_gitignored(self) -> None:
        """PIL is imported only inside ui/, and characters/ is ignored by git."""
        root_dir = Path(__file__).resolve().parent.parent
        for folder in ("core", "mind", "storage", "sensors"):
            for py_file in (root_dir / folder).glob("*.py"):
                src = py_file.read_text(encoding="utf-8")
                self.assertNotIn("import PIL", src, msg=f"Unexpected PIL import in {py_file}")
                self.assertNotIn("from PIL", src, msg=f"Unexpected PIL import in {py_file}")

        gitignore_lines = [ln.strip() for ln in (root_dir / ".gitignore").read_text(encoding="utf-8").splitlines()]
        self.assertIn("characters/", gitignore_lines)
        chk = subprocess.run(
            ["git", "check-ignore", "characters/demo/binh_thuong.png"],
            cwd=str(root_dir),
            capture_output=True,
            text=True,
        )
        self.assertEqual(chk.returncode, 0)


if __name__ == "__main__":
    unittest.main()
