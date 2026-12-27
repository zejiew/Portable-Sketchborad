"""便携式配置与预设存储（保存在程序同目录 config/presets.json）。"""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

from app.models import AppConfig, BackgroundStyle, CanvasPreset


def get_app_root() -> Path:
    """兼容源码运行与 PyInstaller 单文件打包的根目录定位。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_path(relative_path: str) -> Path:
    """获取打包内嵌资源或源码相对路径。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / relative_path
        if candidate.exists():
            return candidate
    return get_app_root() / relative_path


def get_builtin_presets() -> list[CanvasPreset]:
    return [
        CanvasPreset(
            id="white_hd",
            name="默认纯白 (1280×720)",
            width=1280,
            height=720,
            bg_color="#FFFFFF",
            bg_style=BackgroundStyle.SOLID.value,
            grid_size=32,
            default_pen_color="#1E293B",
            is_builtin=True,
        ),
        CanvasPreset(
            id="white_fhd",
            name="高清宽屏 (1920×1080)",
            width=1920,
            height=1080,
            bg_color="#FFFFFF",
            bg_style=BackgroundStyle.SOLID.value,
            grid_size=32,
            default_pen_color="#1E293B",
            is_builtin=True,
        ),
        CanvasPreset(
            id="square_note",
            name="方形便签 (800×800)",
            width=800,
            height=800,
            bg_color="#FFFDF7",
            bg_style=BackgroundStyle.SOLID.value,
            grid_size=32,
            default_pen_color="#1E293B",
            is_builtin=True,
        ),
        CanvasPreset(
            id="grid_paper",
            name="方格草稿纸 (1280×720)",
            width=1280,
            height=720,
            bg_color="#FFFFFF",
            bg_style=BackgroundStyle.GRID.value,
            grid_size=32,
            default_pen_color="#1E293B",
            is_builtin=True,
        ),
        CanvasPreset(
            id="dot_journal",
            name="点阵手账纸 (1280×720)",
            width=1280,
            height=720,
            bg_color="#FAF9F5",
            bg_style=BackgroundStyle.DOTS.value,
            grid_size=28,
            default_pen_color="#1E293B",
            is_builtin=True,
        ),
        CanvasPreset(
            id="ruled_note",
            name="横线笔记本 (1080×1350)",
            width=1080,
            height=1350,
            bg_color="#FFFFFF",
            bg_style=BackgroundStyle.RULED.value,
            grid_size=40,
            default_pen_color="#1E293B",
            is_builtin=True,
        ),
        CanvasPreset(
            id="chalkboard",
            name="护眼黑板 (1280×720)",
            width=1280,
            height=720,
            bg_color="#1E352F",
            bg_style=BackgroundStyle.SOLID.value,
            grid_size=32,
            default_pen_color="#F8FAFC",
            is_builtin=True,
        ),
        CanvasPreset(
            id="transparent_sticker",
            name="透明贴纸 (800×800)",
            width=800,
            height=800,
            bg_color="#FFFFFF",
            bg_style=BackgroundStyle.TRANSPARENT.value,
            grid_size=32,
            default_pen_color="#1E293B",
            is_builtin=True,
        ),
    ]


class ConfigStore:
    """负责加载与保存用户的预设、最近颜色与导出路径。"""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or get_app_root()
        self.config_dir = self.base_dir / "config"
        self.config_path = self.config_dir / "presets.json"
        self.default_export_dir = self.base_dir / "exports"

    def load(self) -> AppConfig:
        builtins = get_builtin_presets()
        if not self.config_path.exists():
            return AppConfig(
                default_preset_id="white_hd",
                presets=builtins,
                recent_colors=[],
                quick_save_dir=str(self.default_export_dir),
            )

        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            return AppConfig(
                default_preset_id="white_hd",
                presets=builtins,
                recent_colors=[],
                quick_save_dir=str(self.default_export_dir),
            )

        saved_presets = [CanvasPreset.from_dict(p) for p in raw.get("presets", [])]
        if not saved_presets:
            saved_presets = builtins
        else:
            # 确保至少存在核心默认预设
            existing_ids = {p.id for p in saved_presets}
            for bp in builtins:
                if bp.id not in existing_ids and bp.id == "white_hd":
                    saved_presets.insert(0, bp)

        default_id = str(raw.get("default_preset_id", "white_hd"))
        if not any(p.id == default_id for p in saved_presets):
            default_id = saved_presets[0].id

        return AppConfig(
            default_preset_id=default_id,
            presets=saved_presets,
            recent_colors=[str(c) for c in raw.get("recent_colors", [])][:8],
            quick_save_dir=str(raw.get("quick_save_dir") or self.default_export_dir),
            default_brush_size=max(1, min(120, int(raw.get("default_brush_size", 4)))),
            always_on_top=bool(raw.get("always_on_top", False)),
            window_width=max(820, int(raw.get("window_width", 1260))),
            window_height=max(560, int(raw.get("window_height", 820))),
        )

    def save(self, config: AppConfig) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "default_preset_id": config.default_preset_id,
            "presets": [p.to_dict() for p in config.presets],
            "recent_colors": config.recent_colors[:8],
            "quick_save_dir": config.quick_save_dir,
            "default_brush_size": config.default_brush_size,
            "always_on_top": config.always_on_top,
            "window_width": config.window_width,
            "window_height": config.window_height,
        }
        self.config_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def new_preset_id() -> str:
        return f"preset_{uuid.uuid4().hex[:8]}"
