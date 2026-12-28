from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.logger import get_logger
from core.workflow_processor import NodeOverride, ScanSummary, load_template_nodes
from ui.widgets import BadgeLabel, Card, NodeOverrideCard

logger = get_logger("ComfyBatchEditor.NodesTab")


class NodesTabWidget(QWidget):
    """Dedicated tab for batch-editing workflow nodes and importing diffs from a template."""

    def __init__(self, get_last_dir, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("TransparentPane")
        self._get_last_dir = get_last_dir
        self.node_cards: List[NodeOverrideCard] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        toolbar = Card()
        tb_lay = QHBoxLayout(toolbar)
        tb_lay.setContentsMargins(12, 8, 12, 8)
        tb_lay.setSpacing(8)

        import_btn = QPushButton("從範本匯入")
        import_btn.setObjectName("PrimaryBtn")
        import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        import_btn.setToolTip("選擇一個已改好的 .json 或 .png，自動比對並勾選變動的節點")
        import_btn.clicked.connect(self._import_template_nodes)
        tb_lay.addWidget(import_btn)

        clear_btn = QPushButton("取消全選")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self.clear_all_checks)
        tb_lay.addWidget(clear_btn)

        tb_lay.addStretch(1)
        self.checked_badge = BadgeLabel("已選 0 個", "#1D2233", "#9DA6BF", "#2A3147")
        tb_lay.addWidget(self.checked_badge)
        layout.addWidget(toolbar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setObjectName("TransparentPane")
        container = QWidget()
        container.setObjectName("TransparentPane")
        self.list_layout = QVBoxLayout(container)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(8)

        placeholder = QLabel("載入資料夾後會列出所有可編輯節點")
        placeholder.setObjectName("HintLabel")
        self.list_layout.addWidget(placeholder)
        self.list_layout.addStretch(1)

        scroll.setWidget(container)
        layout.addWidget(scroll, 1)

    def populate(self, summary: ScanSummary) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.node_cards.clear()

        editable = [n for n in summary.detected_nodes if not n.is_positive_prompt]
        if not editable:
            lbl = QLabel("未偵測到可編輯節點")
            lbl.setObjectName("HintLabel")
            self.list_layout.addWidget(lbl)
            self.list_layout.addStretch(1)
            self._update_checked_badge()
            return

        for ninfo in editable:
            card = NodeOverrideCard(ninfo)
            card.checkbox.stateChanged.connect(self._update_checked_badge)
            self.list_layout.addWidget(card)
            self.node_cards.append(card)

        self.list_layout.addStretch(1)
        self._update_checked_badge()

    def _update_checked_badge(self) -> None:
        checked = sum(1 for c in self.node_cards if c.checkbox.isChecked())
        self.checked_badge.setText(f"已選 {checked} 個")

    def clear_all_checks(self) -> None:
        for card in self.node_cards:
            card.set_checked(False)
        self._update_checked_badge()

    def get_overrides(self) -> List[NodeOverride]:
        return [ov for card in self.node_cards if (ov := card.to_node_override()) is not None]

    def _import_template_nodes(self) -> None:
        if not self.node_cards:
            QMessageBox.information(self, "提示", "請先載入工作流資料夾。")
            return
        start = self._get_last_dir() or str(Path.home())
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "選擇範本工作流 (.json / .png)",
            start,
            "ComfyUI Workflow (*.json *.png);;All Files (*)",
        )
        if not file_path:
            return
        try:
            tpl_nodes = load_template_nodes(Path(file_path))
        except Exception as exc:
            logger.exception("Failed to load template nodes from %s", file_path)
            QMessageBox.critical(self, "讀取範本失敗", str(exc))
            return

        tpl_by_id = {n.node_id: n for n in tpl_nodes}
        changed_count = 0
        for card in self.node_cards:
            tpl_node = tpl_by_id.get(card.node_id)
            if tpl_node and tpl_node.node_type == card.node_type:
                if card.apply_template_values(tpl_node.widgets):
                    changed_count += 1
            else:
                card.set_checked(False)

        self._update_checked_badge()
        logger.info("Imported template %s: %d nodes differed and auto-checked", file_path, changed_count)
        QMessageBox.information(
            self,
            "範本比對完成",
            f"已從範本自動勾選 {changed_count} 個有變動的節點，點擊「批量套用」即可同步。",
        )
