from pathlib import Path
import tempfile

_CHECK_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14">
  <path fill="none" stroke="#FFFFFF" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" d="M2.5 7.2L5.6 10.3L11.5 3.8"/>
</svg>
"""


def _ensure_check_icon_path() -> str:
    icon_path = Path(tempfile.gettempdir()) / "comfy_batch_editor_check.svg"
    if not icon_path.exists():
        icon_path.write_text(_CHECK_SVG, encoding="utf-8")
    return icon_path.as_posix()


def build_dark_qss() -> str:
    check_url = _ensure_check_icon_path()
    return f"""
QMainWindow, QDialog {{
    background-color: #0B0D14;
    color: #E6E9F2;
    font-family: "Inter", "Noto Sans TC", "Microsoft JhengHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}}

QWidget {{
    color: #E6E9F2;
}}

QWidget#TransparentPane {{
    background-color: transparent;
}}

/* Cards */
QFrame#Card {{
    background-color: #131722;
    border: 1px solid #22283A;
    border-radius: 12px;
}}

QFrame#HeaderBar {{
    background-color: #10141E;
    border-bottom: 1px solid #1F2536;
}}

QFrame#BottomBar {{
    background-color: #10141E;
    border-top: 1px solid #1F2536;
}}

QSplitter::handle {{
    background-color: transparent;
    width: 10px;
}}

QLabel#AppTitle {{
    font-size: 16px;
    font-weight: 700;
    color: #FFFFFF;
    letter-spacing: 0.3px;
}}

QLabel#AppSubtitle {{
    font-size: 12px;
    color: #848EA8;
}}

QLabel#CardTitle {{
    font-size: 13.5px;
    font-weight: 600;
    color: #F4F6FC;
}}

QLabel#FieldLabel {{
    font-size: 12px;
    font-weight: 500;
    color: #96A0BA;
}}

QLabel#HintLabel {{
    font-size: 11.5px;
    color: #727C96;
}}

/* Inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: #0C0F18;
    border: 1px solid #252C40;
    border-radius: 8px;
    padding: 6px 10px;
    color: #EEF1F8;
    selection-background-color: #7C5CFF;
}}

QComboBox::drop-down {{
    border: none;
    width: 22px;
}}

QComboBox QAbstractItemView {{
    background-color: #131722;
    border: 1px solid #2B334D;
    selection-background-color: #231D45;
    color: #EEF1F8;
    outline: none;
}}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid #7C5CFF;
    background-color: #0F1320;
}}

QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    color: #5C647A;
    background-color: #090B11;
    border-color: #1B2030;
}}

/* Buttons */
QPushButton {{
    background-color: #1B2132;
    border: 1px solid #2B334D;
    border-radius: 8px;
    padding: 6px 13px;
    min-height: 20px;
    color: #E6E9F2;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: #242C42;
    border-color: #3D486B;
}}

QPushButton:pressed {{
    background-color: #161B29;
}}

QPushButton#PrimaryBtn {{
    background-color: #7C5CFF;
    border: 1px solid #9378FF;
    color: #FFFFFF;
    font-weight: 600;
    font-size: 13px;
    padding: 7px 18px;
    border-radius: 8px;
}}

QPushButton#PrimaryBtn:hover {{
    background-color: #8B6EFF;
}}

QPushButton#PrimaryBtn:pressed {{
    background-color: #6947F5;
}}

QPushButton#PrimaryBtn:disabled {{
    background-color: #2B2845;
    border-color: #353254;
    color: #7A7899;
}}

QPushButton#GhostBtn {{
    background-color: transparent;
    border: 1px solid #283047;
    color: #B4BDD4;
    padding: 5px 12px;
}}

QPushButton#GhostBtn:hover {{
    background-color: #1A1F2E;
    color: #FFFFFF;
}}

/* Segmented Pill Buttons */
QPushButton#PillBtn {{
    background-color: #0E121C;
    border: 1px solid #232A3E;
    border-radius: 8px;
    padding: 6px 10px;
    color: #96A0BA;
    font-size: 12px;
    font-weight: 500;
}}

QPushButton#PillBtn:hover {{
    border-color: #3E4A6B;
    color: #E6E9F2;
    background-color: #151A28;
}}

QPushButton#PillBtn:checked {{
    background-color: #231D45;
    border: 1px solid #7C5CFF;
    color: #FFFFFF;
    font-weight: 600;
}}

/* ScrollArea & List */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

QListWidget {{
    background-color: #0C0F18;
    border: 1px solid #202638;
    border-radius: 10px;
    padding: 4px;
    outline: none;
}}

QListWidget::item {{
    background-color: transparent;
    border-radius: 8px;
    margin: 1px 2px;
}}

QListWidget::item:hover {{
    background-color: #161B2A;
}}

QListWidget::item:selected {{
    background-color: #1B2134;
}}

/* CheckBox with crisp checkmark */
QCheckBox {{
    spacing: 8px;
    color: #DCE1EE;
}}

QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1px solid #3A435E;
    background-color: #0C0F18;
}}

QCheckBox::indicator:hover {{
    border-color: #7C5CFF;
}}

QCheckBox::indicator:checked {{
    background-color: #7C5CFF;
    border-color: #9378FF;
    image: url({check_url});
}}

/* Scrollbars */
QScrollBar:vertical {{
    background: transparent;
    width: 7px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: #2A324A;
    border-radius: 3px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: #3F4A6B;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
"""
