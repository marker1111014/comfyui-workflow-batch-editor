import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.logger import get_log_file_path, get_recent_logs
from core.workflow_processor import LoraSlotInfo, WorkflowDiff, WorkflowInfo


class Card(QFrame):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")


class BadgeLabel(QLabel):
    def __init__(self, text: str, bg: str, fg: str, border: str = "transparent") -> None:
        super().__init__(text)
        self.setStyleSheet(
            f"""
            QLabel {{
                background-color: {bg};
                color: {fg};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 2px 7px;
                font-size: 11px;
                font-weight: 600;
            }}
            """
        )


class PillSelector(QWidget):
    changed = Signal(str)

    def __init__(
        self,
        options: List[Tuple[str, str]],  # (value, label)
        default_value: str,
        columns: int = 0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        if columns <= 0:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            outer.addLayout(row)
            for val, label in options:
                btn = self._make_btn(val, label)
                row.addWidget(btn)
        else:
            row = None
            for idx, (val, label) in enumerate(options):
                if idx % columns == 0:
                    row = QHBoxLayout()
                    row.setContentsMargins(0, 0, 0, 0)
                    row.setSpacing(6)
                    outer.addLayout(row)
                btn = self._make_btn(val, label)
                assert row is not None
                row.addWidget(btn)

        self.set_value(default_value)
        self._group.buttonClicked.connect(self._on_clicked)

    def _make_btn(self, val: str, label: str) -> QPushButton:
        btn = QPushButton(label)
        btn.setObjectName("PillBtn")
        btn.setCheckable(True)
        btn.setProperty("pill_value", val)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._group.addButton(btn)
        self._buttons[val] = btn
        return btn

    def _on_clicked(self, btn: QPushButton) -> None:
        val = str(btn.property("pill_value"))
        self.changed.emit(val)

    def value(self) -> str:
        checked = self._group.checkedButton()
        if checked is not None:
            return str(checked.property("pill_value"))
        return ""

    def set_value(self, val: str) -> None:
        btn = self._buttons.get(val)
        if btn is not None:
            btn.setChecked(True)


class WorkflowRowWidget(QWidget):
    toggled_apply_extra = Signal(str, bool)  # filename, apply_extra
    preview_requested = Signal(str)  # filename

    def __init__(
        self,
        info: WorkflowInfo,
        apply_extra: bool,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.filename = info.filename
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(8)

        self.checkbox = QCheckBox()
        self.checkbox.setChecked(apply_extra)
        self.checkbox.setToolTip("勾選 = 會加上額外衣物；取消勾選 = 排除額外衣物（仍會改角色/LoRA/內衣顏色）")
        self.checkbox.stateChanged.connect(self._on_state_changed)
        layout.addWidget(self.checkbox)

        name_lbl = QLabel(info.filename)
        name_lbl.setStyleSheet("font-weight: 600; color: #E8ECF5;")
        layout.addWidget(name_lbl)

        if info.parse_error:
            layout.addWidget(BadgeLabel("解析失敗", "#3B1D24", "#F87171", "#7F1D1D"))
        else:
            if info.has_underwear:
                layout.addWidget(BadgeLabel("含 underwear", "#1D2642", "#93C5FD", "#2E3F6E"))
            if info.current_extra_clothing:
                extra_txt = ", ".join(info.current_extra_clothing)
                layout.addWidget(BadgeLabel(extra_txt, "#24223B", "#C4B5FD", "#3E3869"))

        layout.addStretch(1)

        self.status_badge = BadgeLabel("", "#142E27", "#34D399", "#1F4D3F")
        layout.addWidget(self.status_badge)
        self._update_status_badge(apply_extra)

        preview_btn = QPushButton("預覽")
        preview_btn.setObjectName("GhostBtn")
        preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        preview_btn.setFixedHeight(26)
        preview_btn.clicked.connect(lambda: self.preview_requested.emit(self.filename))
        layout.addWidget(preview_btn)

    def _on_state_changed(self, state: int) -> None:
        checked = state == Qt.CheckState.Checked.value
        self._update_status_badge(checked)
        self.toggled_apply_extra.emit(self.filename, checked)

    def set_apply_extra(self, apply_extra: bool) -> None:
        self.checkbox.blockSignals(True)
        self.checkbox.setChecked(apply_extra)
        self.checkbox.blockSignals(False)
        self._update_status_badge(apply_extra)

    def _update_status_badge(self, apply_extra: bool) -> None:
        if apply_extra:
            self.status_badge.setText("套用額外衣物")
            self.status_badge.setStyleSheet(
                """
                QLabel {
                    background-color: #122B24;
                    color: #34D399;
                    border: 1px solid #1E4A3D;
                    border-radius: 6px;
                    padding: 2px 7px;
                    font-size: 11px;
                    font-weight: 600;
                }
                """
            )
        else:
            self.status_badge.setText("排除額外衣物")
            self.status_badge.setStyleSheet(
                """
                QLabel {
                    background-color: #2E2212;
                    color: #FBBF24;
                    border: 1px solid #573E1B;
                    border-radius: 6px;
                    padding: 2px 7px;
                    font-size: 11px;
                    font-weight: 600;
                }
                """
            )


class LoraStrengthRowWidget(QWidget):
    def __init__(self, slot: LoraSlotInfo, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.node_id = slot.node_id
        self._initial_strength = slot.strength

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 1, 4, 1)
        layout.setSpacing(6)

        self.checkbox = QCheckBox()
        self.checkbox.setChecked(False)
        self.checkbox.setToolTip("勾選後會批量修改此 LoRA 強度；未勾選則保持原樣")
        layout.addWidget(self.checkbox)

        name_lbl = QLabel(slot.lora_name)
        name_lbl.setToolTip(f"Node #{slot.node_id}: {slot.lora_name}")
        name_lbl.setStyleSheet("color: #DCE1EE; font-size: 12px; border: none; background: transparent;")
        layout.addWidget(name_lbl, 1)

        if slot.is_character:
            layout.addWidget(BadgeLabel("角色", "#231D45", "#C4B5FD", "#4C3D99"))

        self.spin = QDoubleSpinBox()
        self.spin.setRange(-5.0, 5.0)
        self.spin.setSingleStep(0.05)
        self.spin.setDecimals(2)
        self.spin.setValue(slot.strength)
        self.spin.setFixedSize(76, 26)
        self.spin.setStyleSheet("padding: 2px 6px;")
        self.spin.valueChanged.connect(self._on_value_changed)
        layout.addWidget(self.spin)

    def _on_value_changed(self, val: float) -> None:
        if abs(val - self._initial_strength) > 1e-6:
            self.checkbox.setChecked(True)

    def is_enabled(self) -> bool:
        return self.checkbox.isChecked()

    def strength_value(self) -> float:
        return float(self.spin.value())


class DiffPreviewDialog(QDialog):
    def __init__(self, diff: WorkflowDiff, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"預覽修改差異 — {diff.filename}")
        self.resize(780, 540)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel(diff.filename)
        title.setObjectName("CardTitle")
        header.addWidget(title)
        if diff.excluded_extra:
            header.addWidget(BadgeLabel("已排除額外衣物", "#2E2212", "#FBBF24", "#573E1B"))
        else:
            header.addWidget(BadgeLabel("套用額外衣物", "#122B24", "#34D399", "#1E4A3D"))
        header.addStretch(1)
        layout.addLayout(header)

        lora_box = Card()
        lora_layout = QVBoxLayout(lora_box)
        lora_layout.setContentsMargins(12, 10, 12, 10)
        lora_layout.setSpacing(4)
        lora_lbl = QLabel(
            f"<b>角色 LoRA：</b> {diff.old_lora} (權重 {diff.old_strength:g})  →  "
            f"<span style='color:#A78BFA;'>{diff.new_lora}</span> (權重 {diff.new_strength:g})"
        )
        lora_lbl.setWordWrap(True)
        lora_layout.addWidget(lora_lbl)

        if diff.lora_strength_changes:
            lines = [
                f"• <b>{name}</b> (Node #{nid}): {old_s:g} → <span style='color:#34D399;'>{new_s:g}</span>"
                for nid, name, old_s, new_s in diff.lora_strength_changes
            ]
            strength_lbl = QLabel("<b>LoRA 強度調整：</b><br>" + "<br>".join(lines))
            strength_lbl.setWordWrap(True)
            lora_layout.addWidget(strength_lbl)

        layout.addWidget(lora_box)

        old_lbl = QLabel("修改前 Positive Prompt：")
        old_lbl.setObjectName("FieldLabel")
        layout.addWidget(old_lbl)
        old_edit = QPlainTextEdit(diff.old_prompt)
        old_edit.setReadOnly(True)
        old_edit.setMinimumHeight(130)
        layout.addWidget(old_edit)

        new_lbl = QLabel("修改後 Positive Prompt：")
        new_lbl.setObjectName("FieldLabel")
        layout.addWidget(new_lbl)
        new_edit = QPlainTextEdit(diff.new_prompt)
        new_edit.setReadOnly(True)
        new_edit.setMinimumHeight(130)
        layout.addWidget(new_edit)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("關閉")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)


class LogViewerDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("執行日誌（預設自動記錄，可用於排錯）")
        self.resize(840, 540)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        log_path = get_log_file_path()
        path_lbl = QLabel(f"日誌檔案位置：{log_path if log_path else '尚未建立'}")
        path_lbl.setObjectName("HintLabel")
        path_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(path_lbl)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setReadOnly(True)
        font = QFont("JetBrains Mono", 10)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.text_edit.setFont(font)
        self.refresh()
        layout.addWidget(self.text_edit)

        btn_row = QHBoxLayout()
        refresh_btn = QPushButton("重新整理")
        refresh_btn.clicked.connect(self.refresh)
        btn_row.addWidget(refresh_btn)

        copy_btn = QPushButton("一鍵複製日誌")
        copy_btn.setObjectName("PrimaryBtn")
        copy_btn.clicked.connect(self._copy_logs)
        btn_row.addWidget(copy_btn)

        open_dir_btn = QPushButton("開啟日誌資料夾")
        open_dir_btn.clicked.connect(self._open_log_dir)
        btn_row.addWidget(open_dir_btn)

        btn_row.addStretch(1)
        close_btn = QPushButton("關閉")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def refresh(self) -> None:
        self.text_edit.setPlainText(get_recent_logs())
        sb = self.text_edit.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _copy_logs(self) -> None:
        QApplication.clipboard().setText(self.text_edit.toPlainText())

    def _open_log_dir(self) -> None:
        log_path = get_log_file_path()
        if not log_path:
            return
        folder = str(log_path.parent)
        if sys.platform.startswith("win"):
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
