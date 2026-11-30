"""The look: Darkrooms' palette, type and rules, as Qt.

Tokens are mfilm's own design system (its ``DESIGN.md``), which Darkrooms' is
too: a near-black ground, one amber accent, warm neutrals, hairline rules and
Barlow, with every compared number in tabular figures.

The rules that matter, so a later change does not quietly break the feel:

* amber is for actions, the active state and progress, and nowhere else;
* red is for errors and the camera's live signal only;
* grouping is done with hairlines, not boxes;
* a photograph is never rounded, framed or shadowed;
* the page type is set in two weights, 500 and 600.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

# --- colour ---------------------------------------------------------------

GROUND = "#0b0b0a"
SURFACE = "#141413"
SURFACE_RAISED = "#1c1b19"
HAIRLINE = "#2b2a27"
HAIRLINE_STRONG = "#3a3835"
INK_FAINT = "#8a847b"
INK_MUTED = "#b0a99f"
INK = "#ece8e1"
AMBER = "#eca834"
AMBER_HI = "#f4bd5c"
AMBER_INK = "#17110a"
SIGNAL_RED = "#e0442f"
ERROR_INK = "#ff9c8a"

# the darkroom screen is the one place that is not amber: the safelight red
SAFELIGHT = "#5e1410"
SAFELIGHT_DEEP = "#180504"
SAFELIGHT_BRIGHT = "#c8563c"

# --- shape ----------------------------------------------------------------

RADIUS_CONTROL = 6
RADIUS_DIALOG = 10
HEADER_HEIGHT = 56

# --- type -----------------------------------------------------------------

FONTS_DIR = Path(__file__).resolve().parent / "assets" / "fonts"
_family: str | None = None


def load_fonts() -> str:
    """Barlow if it is bundled under ``filmlab/assets/fonts``, else the closest
    the machine has. Barlow is OFL, so it can ship with the app; until it is
    dropped in, Inter (present on most desktops) is the stand-in."""
    global _family
    if _family is not None:
        return _family
    if FONTS_DIR.is_dir():
        for path in sorted(FONTS_DIR.glob("*.ttf")) + sorted(FONTS_DIR.glob("*.otf")):
            QFontDatabase.addApplicationFont(str(path))
    families = set(QFontDatabase.families())
    for want in ("Barlow", "Inter", "Noto Sans", "DejaVu Sans"):
        if want in families:
            _family = want
            break
    else:
        _family = "Sans Serif"
    return _family


def font(size: int = 15, weight: int = 500, tracking: float = 0.0) -> QFont:
    f = QFont(load_fonts(), size)
    f.setWeight(QFont.Weight.DemiBold if weight >= 600 else QFont.Weight.Medium)
    if tracking:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, tracking)
    return f


# --- the sheet ------------------------------------------------------------


#: the two controls Qt does not draw the way this design wants. They live here
#: rather than in the screen that first needed them: a sheet copied about drifts,
#: and both screens must look the same.
COMBO_SHEET = f"""
QComboBox {{
    background: {SURFACE_RAISED};
    color: {INK};
    border: 1px solid {HAIRLINE_STRONG};
    border-radius: {RADIUS_CONTROL}px;
    padding: 0 10px;
    min-height: 34px;
}}
QComboBox:hover {{ border-color: {INK_FAINT}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE};
    color: {INK};
    border: 1px solid {HAIRLINE_STRONG};
    selection-background-color: {AMBER};
    selection-color: {AMBER_INK};
    outline: none;
}}
"""

def stylesheet() -> str:
    return f"""
    QWidget {{
        background: {GROUND};
        color: {INK};
        font-family: "{load_fonts()}";
        font-size: 15px;
    }}
    QLabel {{ background: transparent; }}
    QLabel[role="display"]  {{ font-size: 34px; font-weight: 600; }}
    QLabel[role="headline"] {{ font-size: 26px; font-weight: 600; }}
    QLabel[role="title"]    {{ font-size: 20px; font-weight: 600; }}
    QLabel[role="lede"]     {{ font-size: 15px; color: {INK_MUTED}; }}
    QLabel[role="muted"]    {{ font-size: 13px; color: {INK_MUTED}; }}
    QLabel[role="faint"]    {{ font-size: 13px; color: {INK_FAINT}; }}
    QLabel[role="label"]    {{ font-size: 11px; font-weight: 600; color: {INK_FAINT}; }}
    QLabel[role="wordmark"] {{ font-size: 15px; font-weight: 600; color: {INK}; }}
    QLabel[role="amber-label"] {{ font-size: 11px; font-weight: 600; color: {AMBER}; }}
    QPlainTextEdit[role="log"] {{
        background: {SURFACE}; border: 1px solid {HAIRLINE}; border-radius: {RADIUS_CONTROL}px;
        color: {INK_MUTED}; font-size: 12px; padding: 8px;
        font-family: "SF Mono", Menlo, Consolas, "DejaVu Sans Mono", monospace;
    }}

    QFrame[role="hairline-top"]    {{ border-top: 1px solid {HAIRLINE}; }}
    QFrame[role="hairline-bottom"] {{ border-bottom: 1px solid {HAIRLINE}; }}
    QFrame[role="card"] {{
        background: {SURFACE};
        border: 1px solid {HAIRLINE};
        border-radius: {RADIUS_CONTROL}px;
    }}
    QFrame[role="card"][selected="true"] {{
        background: {SURFACE_RAISED};
        border: 1px solid {AMBER};
    }}
    QFrame[role="rail"] {{
        background: {SURFACE};
        border: 1px solid {HAIRLINE};
        border-radius: {RADIUS_CONTROL}px;
    }}

    QPushButton {{
        background: transparent;
        color: {INK};
        border: 1px solid {HAIRLINE_STRONG};
        border-radius: {RADIUS_CONTROL}px;
        padding: 0 20px;
        height: 38px;
        font-weight: 600;
    }}
    QPushButton:hover {{ border-color: {INK_FAINT}; }}
    QPushButton[role="primary"] {{
        background: {AMBER};
        color: {AMBER_INK};
        border: none;
        height: 40px;
    }}
    QPushButton[role="primary"]:hover {{ background: {AMBER_HI}; }}
    QPushButton[role="primary"]:disabled {{ background: {HAIRLINE_STRONG}; color: {INK_FAINT}; }}
    QPushButton[role="ghost"] {{ border-color: {HAIRLINE_STRONG}; }}
    QPushButton[role="link"] {{
        border: none; color: {INK_MUTED}; padding: 0 6px; font-weight: 500;
    }}
    QPushButton[role="link"]:hover {{ color: {INK}; }}
    QPushButton[role="tab"] {{
        border: none; border-bottom: 2px solid transparent;
        border-radius: 0; color: {INK_MUTED}; padding: 0 2px 12px 2px; height: 30px;
        font-weight: 600;
    }}
    QPushButton[role="tab"][active="true"] {{
        color: {INK}; border-bottom: 2px solid {AMBER};
    }}

    QLineEdit {{
        background: {SURFACE};
        color: {INK};
        border: 1px solid {HAIRLINE_STRONG};
        border-radius: {RADIUS_CONTROL}px;
        padding: 0 14px;
        height: 38px;
    }}
    QLineEdit:focus {{ border-color: {AMBER}; }}

    QScrollArea {{ border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
    QScrollBar::handle:vertical {{
        background: {HAIRLINE_STRONG}; border-radius: 5px; min-height: 40px;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    """
