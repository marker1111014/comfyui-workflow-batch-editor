DARK_QSS = """
QMainWindow, QDialog {
    background-color: #0B0D14;
    color: #E6E9F2;
    font-family: "Inter", "Noto Sans TC", "Microsoft JhengHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #E6E9F2;
}

/* Cards */
QFrame#Card {
    background-color: #141824;
    border: 1px solid #23293A;
    border-radius: 14px;
}

QFrame#HeaderBar {
    background-color: #111520;
    border-bottom: 1px solid #22283A;
}

QFrame#BottomBar {
    background-color: #111520;
    border-top: 1px solid #22283A;
}

QLabel#AppTitle {
    font-size: 17px;
    font-weight: 700;
    color: #FFFFFF;
    letter-spacing: 0.3px;
}

QLabel#AppSubtitle {
    font-size: 12px;
    color: #8E97B0;
}

QLabel#CardTitle {
    font-size: 14px;
    font-weight: 600;
    color: #F4F6FC;
}

QLabel#FieldLabel {
    font-size: 12px;
    font-weight: 500;
    color: #9DA6BF;
}

QLabel#HintLabel {
    font-size: 11px;
    color: #747E99;
}

/* Inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QDoubleSpinBox {
    background-color: #0D1019;
    border: 1px solid #262D40;
    border-radius: 8px;
    padding: 7px 10px;
    color: #EEF1F8;
    selection-background-color: #7C5CFF;
}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QDoubleSpinBox:focus {
    border: 1px solid #7C5CFF;
    background-color: #101421;
}

QLineEdit:disabled, QPlainTextEdit:disabled {
    color: #656E85;
    background-color: #0A0C12;
}

/* Buttons */
QPushButton {
    background-color: #1C2233;
    border: 1px solid #2C344D;
    border-radius: 8px;
    padding: 7px 14px;
    color: #E6E9F2;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #252D42;
    border-color: #3D486B;
}

QPushButton:pressed {
    background-color: #181D2B;
}

QPushButton#PrimaryBtn {
    background-color: #7C5CFF;
    border: 1px solid #9378FF;
    color: #FFFFFF;
    font-weight: 600;
    font-size: 13px;
    padding: 9px 22px;
    border-radius: 9px;
}

QPushButton#PrimaryBtn:hover {
    background-color: #8B6EFF;
}

QPushButton#PrimaryBtn:pressed {
    background-color: #6947F5;
}

QPushButton#PrimaryBtn:disabled {
    background-color: #2B2845;
    border-color: #353254;
    color: #7A7899;
}

QPushButton#GhostBtn {
    background-color: transparent;
    border: 1px solid #293045;
    color: #B4BDD4;
    padding: 6px 12px;
}

QPushButton#GhostBtn:hover {
    background-color: #1A1F2E;
    color: #FFFFFF;
}

/* Segmented Pill Buttons */
QPushButton#PillBtn {
    background-color: #10141F;
    border: 1px solid #252C40;
    border-radius: 8px;
    padding: 6px 12px;
    color: #9AA3BC;
    font-size: 12px;
    font-weight: 500;
}

QPushButton#PillBtn:hover {
    border-color: #3E4A6B;
    color: #E6E9F2;
}

QPushButton#PillBtn:checked {
    background-color: #251F47;
    border: 1px solid #7C5CFF;
    color: #FFFFFF;
    font-weight: 600;
}

/* List / ScrollArea */
QScrollArea {
    border: none;
    background-color: transparent;
}

QListWidget {
    background-color: #0D1019;
    border: 1px solid #22283A;
    border-radius: 10px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    background-color: transparent;
    border-radius: 8px;
    margin: 2px 2px;
}

QListWidget::item:hover {
    background-color: #171C2B;
}

QListWidget::item:selected {
    background-color: #1D2236;
}

/* CheckBox */
QCheckBox {
    spacing: 8px;
    color: #DCE1EE;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid #3A435E;
    background-color: #0D1019;
}

QCheckBox::indicator:hover {
    border-color: #7C5CFF;
}

QCheckBox::indicator:checked {
    background-color: #7C5CFF;
    border-color: #9378FF;
}

/* Scrollbars */
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #2B334B;
    border-radius: 4px;
    min-height: 28px;
}

QScrollBar::handle:vertical:hover {
    background: #3F4A6B;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""
