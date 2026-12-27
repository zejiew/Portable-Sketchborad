"""核心数据模型：工具类型、背景样式、画布预设与全局配置。"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class ToolType(str, Enum):
    PEN = "pen"                  # 钢笔（平滑抗锯齿）
    PENCIL = "pencil"            # 铅笔（细腻质感）
    HIGHLIGHTER = "highlighter"  # 荧光笔 / 马克笔（半透明叠加）
    AIRBRUSH = "airbrush"        # 喷枪 / 柔边画笔
    ERASER = "eraser"            # 橡皮擦
    LINE = "line"                # 直线
    ARROW = "arrow"              # 箭头
    RECT = "rect"                # 矩形
    ELLIPSE = "ellipse"          # 椭圆
    TEXT = "text"                # 文字
    FILL = "fill"                # 油漆桶填充
    EYEDROPPER = "eyedropper"    # 吸管取色


class BackgroundStyle(str, Enum):
    SOLID = "solid"              # 纯色背景（默认纯白）
    GRID = "grid"                # 方格纸
    DOTS = "dots"                # 点阵纸
    RULED = "ruled"              # 横线笔记纸
    TRANSPARENT = "transparent"  # 透明背景


BACKGROUND_STYLE_LABELS: dict[BackgroundStyle, str] = {
    BackgroundStyle.SOLID: "纯色背景",
    BackgroundStyle.GRID: "方格纸",
    BackgroundStyle.DOTS: "点阵纸",
    BackgroundStyle.RULED: "横线纸",
    BackgroundStyle.TRANSPARENT: "透明背景",
}


@dataclass
class CanvasPreset:
    """画板预设：支持尺寸、背景颜色、背景样式及默认画笔颜色。"""
    id: str
    name: str
    width: int = 1280
    height: int = 720
    bg_color: str = "#FFFFFF"
    bg_style: str = BackgroundStyle.SOLID.value
    grid_size: int = 32
    default_pen_color: str = "#1E293B"
    is_builtin: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CanvasPreset":
        return cls(
            id=str(data.get("id", "custom")),
            name=str(data.get("name", "自定义预设")),
            width=max(64, min(8192, int(data.get("width", 1280)))),
            height=max(64, min(8192, int(data.get("height", 720)))),
            bg_color=str(data.get("bg_color", "#FFFFFF")),
            bg_style=str(data.get("bg_style", BackgroundStyle.SOLID.value)),
            grid_size=max(8, min(128, int(data.get("grid_size", 32)))),
            default_pen_color=str(data.get("default_pen_color", "#1E293B")),
            is_builtin=bool(data.get("is_builtin", False)),
        )


@dataclass
class AppConfig:
    """持久化便携配置。"""
    default_preset_id: str = "white_hd"
    presets: list[CanvasPreset] = field(default_factory=list)
    recent_colors: list[str] = field(default_factory=list)
    quick_save_dir: str = ""
    default_brush_size: int = 4
    always_on_top: bool = False
    window_width: int = 1260
    window_height: int = 820
