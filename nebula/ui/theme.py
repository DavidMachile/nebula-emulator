"""界面主题：深色风格 QSS。"""
from __future__ import annotations

BG = "#12141a"
BG_PANEL = "#1a1d26"
BG_ELEV = "#222634"
BG_INPUT = "#161923"
BORDER = "#2c3145"
BORDER_HI = "#3d4460"
TEXT = "#e8eaf2"
TEXT_DIM = "#8b92a8"
ACCENT = "#5b7cfa"
ACCENT_HOVER = "#6f8dff"
ACCENT_PRESS = "#4867dd"
SUCCESS = "#35c48f"
WARNING = "#f0b04c"
DANGER = "#ef5b6b"

QSS = f"""
* {{
    font-family: "PingFang SC", "SF Pro Text", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
    color: {TEXT};
    outline: none;
}}
QMainWindow, QWidget#Root, QDialog {{
    background-color: {BG};
}}
QWidget#Panel {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QLabel#Title {{ font-size: 20px; font-weight: 600; }}
QLabel#Subtitle {{ color: {TEXT_DIM}; font-size: 12px; }}
QLabel#SectionTitle {{ font-size: 14px; font-weight: 600; }}
QLabel#Hint {{ color: {TEXT_DIM}; font-size: 12px; }}
QLabel#Dim {{ color: {TEXT_DIM}; }}

QPushButton {{
    background-color: {BG_ELEV};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 14px;
    color: {TEXT};
}}
QPushButton:hover {{ background-color: #2a3044; border-color: {BORDER_HI}; }}
QPushButton:pressed {{ background-color: #1f2434; }}
QPushButton:disabled {{ color: #5b6176; background-color: #1b1f2b; border-color: #242838; }}
QPushButton#Primary {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    color: white;
    font-weight: 600;
}}
QPushButton#Primary:hover {{ background-color: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#Primary:pressed {{ background-color: {ACCENT_PRESS}; }}
QPushButton#Primary:disabled {{ background-color: #33406e; border-color: #33406e; color: #9aa6cf; }}
QPushButton#Danger {{
    background-color: transparent;
    border: 1px solid #4a2b33;
    color: {DANGER};
}}
QPushButton#Danger:hover {{ background-color: #3a1f26; }}
QPushButton#Ghost {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {TEXT_DIM};
    padding: 6px 10px;
}}
QPushButton#Ghost:hover {{ background-color: {BG_ELEV}; color: {TEXT}; }}
QPushButton#Tool {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 6px 9px;
    font-size: 12px;
    color: {TEXT};
    min-width: 52px;
}}
QPushButton#Tool:hover {{ background-color: #262c3e; border-color: {BORDER}; }}
QPushButton#Tool:checked {{
    background-color: rgba(91,124,250,0.22);
    border-color: {ACCENT};
    color: #cdd8ff;
}}
QPushButton#ToolDanger {{ color: {DANGER}; }}
QPushButton#SideTool {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 2px 0px;
    font-size: 11px;
    font-weight: 500;
    color: #c9d0e6;
    text-align: center;
}}
QPushButton#SideTool:hover {{ background-color: #262c3e; border-color: {BORDER}; color: #ffffff; }}
QPushButton#SideTool:pressed {{ background-color: #1f2434; }}
QPushButton#SideTool:checked {{ background-color: rgba(91,124,250,0.24); border-color: {ACCENT}; color: #cdd8ff; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {ACCENT};
    min-height: 24px;
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER_HI};
    selection-background-color: {ACCENT};
    outline: none;
    padding: 4px;
}}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; border: none; background: transparent; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid {BORDER_HI}; background: {BG_INPUT};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QRadioButton::indicator {{
    width: 14px; height: 14px; border-radius: 7px;
    border: 1px solid {BORDER_HI}; background: {BG_INPUT};
}}
QRadioButton::indicator:checked {{ background: {ACCENT}; border: 3px solid {BG_PANEL}; }}

QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    width: 14px; height: 14px; margin: -6px 0; border-radius: 7px;
    background: #dfe5ff; border: 1px solid {ACCENT};
}}

QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 10px; background: {BG_PANEL}; top: -1px; }}
QTabBar::tab {{
    background: transparent; color: {TEXT_DIM};
    padding: 8px 18px; margin-right: 2px;
    border: 1px solid transparent; border-top-left-radius: 8px; border-top-right-radius: 8px;
}}
QTabBar::tab:selected {{ color: {TEXT}; background: {BG_PANEL}; border-color: {BORDER}; border-bottom-color: {BG_PANEL}; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #353b52; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: #4a5270; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #353b52; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QMenu {{ background: {BG_PANEL}; border: 1px solid {BORDER_HI}; border-radius: 8px; padding: 6px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {BG_ELEV}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}

QToolTip {{ background: {BG_ELEV}; color: {TEXT}; border: 1px solid {BORDER_HI}; padding: 4px 8px; border-radius: 6px; }}
QProgressBar {{ background: {BG_INPUT}; border: none; border-radius: 4px; height: 8px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QListWidget {{ background: {BG_INPUT}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {ACCENT}; color: white; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 10px; margin-top: 10px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {TEXT_DIM}; }}
"""
