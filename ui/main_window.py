import sys
from pathlib import Path
from typing import Dict, List, Optional, Set

from PySide6.QtCore import Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.config import AppConfig, load_config, save_config
from core.logger import get_logger
from core.workflow_processor import (
    BatchOptions,
    ScanSummary,
    WorkflowInfo,
    execute_batch,
    execute_outfit_pack,
    load_template_nodes,
    preview_workflow,
    scan_workflows_folder,
)
from ui.widgets import (
    BadgeLabel,
    Card,
    DiffPreviewDialog,
    LogViewerDialog,
    LoraStrengthRowWidget,
    NodeOverrideCard,
    PillSelector,
    WorkflowRowWidget,
)

logger = get_logger("ComfyBatchEditor.UI")


def _enable_windows_dark_titlebar(hwnd: int) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        value = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (Win11 / Win10)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            )
    except Exception:
        pass


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ComfyUI 角色工作流批量編輯器")
        self.resize(1300, 880)
        self.setMinimumSize(1080, 740)
        self.setAcceptDrops(True)

        self.config: AppConfig = load_config()
        self.workflows: List[WorkflowInfo] = []
        self.excluded_extra: Set[str] = set(self.config.excluded_extra_workflows)
        self.row_widgets: Dict[str, WorkflowRowWidget] = {}
        self.lora_strength_rows: List[LoraStrengthRowWidget] = []
        self.node_cards: List[NodeOverrideCard] = []
        self.detected_bra_color: str = "black"
        self._dark_titlebar_applied = False

        self._build_ui()
        self._restore_state()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._dark_titlebar_applied:
            _enable_windows_dark_titlebar(int(self.winId()))
            self._dark_titlebar_applied = True

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Top Header Bar ──────────────────────────────────────────────
        header = QFrame()
        header.setObjectName("HeaderBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 12, 20, 12)
        header_layout.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("ComfyUI 角色工作流批量編輯器")
        title.setObjectName("AppTitle")
        subtitle = QLabel("支援拖放工作流資料夾 · 一鍵替換角色特徵、LoRA、內衣顏色與絲襪配置")
        subtitle.setObjectName("AppSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header_layout.addLayout(title_col)

        header_layout.addStretch(1)

        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("請選擇或拖放包含 .json 工作流的資料夾...")
        self.folder_edit.setMinimumWidth(340)
        self.folder_edit.setReadOnly(True)
        header_layout.addWidget(self.folder_edit)

        pick_btn = QPushButton("選擇資料夾")
        pick_btn.setObjectName("PrimaryBtn")
        pick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pick_btn.clicked.connect(self._choose_workflow_folder)
        header_layout.addWidget(pick_btn)

        reload_btn = QPushButton("重新掃描")
        reload_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reload_btn.clicked.connect(self._reload_current_folder)
        header_layout.addWidget(reload_btn)

        log_btn = QPushButton("執行日誌")
        log_btn.setObjectName("GhostBtn")
        log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        log_btn.clicked.connect(self._open_log_viewer)
        header_layout.addWidget(log_btn)

        root.addWidget(header)

        # ── Main Content Splitter ───────────────────────────────────────
        body_wrap = QWidget()
        body_layout = QHBoxLayout(body_wrap)
        body_layout.setContentsMargins(18, 16, 18, 16)
        body_layout.setSpacing(16)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)
        body_layout.addWidget(splitter)

        # Left Panel Wrapper with Mode Switcher (Character/Clothing vs Batch Node Editor)
        left_panel = QWidget()
        left_panel.setObjectName("TransparentPane")
        left_panel_lay = QVBoxLayout(left_panel)
        left_panel_lay.setContentsMargins(0, 0, 0, 0)
        left_panel_lay.setSpacing(10)

        self.left_tab_selector = PillSelector(
            [
                ("character", "角色與衣物"),
                ("nodes", "節點批量設定（LoRA / 模型 / 參數）"),
            ],
            default_value="character",
        )
        self.left_tab_selector.changed.connect(self._on_left_tab_changed)
        left_panel_lay.addWidget(self.left_tab_selector)

        self.left_stack = QStackedWidget()
        left_panel_lay.addWidget(self.left_stack, 1)

        # Page 0: Character & Clothing Scrollable Controls
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_scroll.viewport().setObjectName("TransparentPane")
        left_container = QWidget()
        left_container.setObjectName("TransparentPane")
        left_col = QVBoxLayout(left_container)
        left_col.setContentsMargins(0, 0, 4, 0)
        left_col.setSpacing(10)

        # Card 1: Character Traits
        char_card = Card()
        char_lay = QVBoxLayout(char_card)
        char_lay.setContentsMargins(14, 11, 14, 11)
        char_lay.setSpacing(6)

        char_hdr = QHBoxLayout()
        char_title = QLabel("1. 角色特徵提示詞")
        char_title.setObjectName("CardTitle")
        char_hdr.addWidget(char_title)
        char_hdr.addStretch(1)
        self.detected_badge = BadgeLabel("尚未載入", "#1D2233", "#8E97B0", "#2A3147")
        char_hdr.addWidget(self.detected_badge)
        char_lay.addLayout(char_hdr)

        old_lbl = QLabel("目前工作流中的角色特徵（自動偵測，也可手動微調）：")
        old_lbl.setObjectName("FieldLabel")
        char_lay.addWidget(old_lbl)

        self.old_traits_edit = QPlainTextEdit()
        self.old_traits_edit.setPlaceholderText("例如：Jeanne Alter, 1girl, solo, long hair, ...")
        self.old_traits_edit.setFixedHeight(44)
        char_lay.addWidget(self.old_traits_edit)

        new_lbl = QLabel("替換成的新角色特徵（留空表示不修改角色特徵）：")
        new_lbl.setObjectName("FieldLabel")
        char_lay.addWidget(new_lbl)

        self.new_traits_edit = QPlainTextEdit()
        self.new_traits_edit.setPlaceholderText("貼上新角色的提示詞，例如：Artoria Pendragon, 1girl, solo, blonde hair, green eyes, ...")
        self.new_traits_edit.setFixedHeight(50)
        char_lay.addWidget(self.new_traits_edit)

        left_col.addWidget(char_card)

        # Card 2: Character LoRA
        lora_card = Card()
        lora_lay = QVBoxLayout(lora_card)
        lora_lay.setContentsMargins(14, 10, 14, 10)
        lora_lay.setSpacing(5)

        lora_title = QLabel("2. 角色 LoRA（純檔名）")
        lora_title.setObjectName("CardTitle")
        lora_lay.addWidget(lora_title)

        old_lora_lbl = QLabel("目前角色 LoRA（自動偵測，僅替換此節點，不動其他風格 LoRA）：")
        old_lora_lbl.setObjectName("FieldLabel")
        lora_lay.addWidget(old_lora_lbl)

        self.old_lora_edit = QLineEdit()
        self.old_lora_edit.setPlaceholderText("例如：character_Jeanne_Alter_lora.safetensors")
        lora_lay.addWidget(self.old_lora_edit)

        new_lora_lbl = QLabel("新的角色 LoRA 檔名（留空表示不修改 LoRA）：")
        new_lora_lbl.setObjectName("FieldLabel")
        lora_lay.addWidget(new_lora_lbl)

        new_lora_row = QHBoxLayout()
        new_lora_row.setSpacing(8)
        self.new_lora_edit = QLineEdit()
        self.new_lora_edit.setPlaceholderText("例如：character_Saber_lora.safetensors")
        new_lora_row.addWidget(self.new_lora_edit)

        browse_lora_btn = QPushButton("從檔案挑選")
        browse_lora_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_lora_btn.clicked.connect(self._browse_lora_file)
        new_lora_row.addWidget(browse_lora_btn)
        lora_lay.addLayout(new_lora_row)

        strengths_lbl = QLabel("各 LoRA 強度批量調整（勾選或直接改數值即套用，未勾選維持原值）：")
        strengths_lbl.setObjectName("FieldLabel")
        lora_lay.addWidget(strengths_lbl)

        self.lora_strengths_box = QFrame()
        self.lora_strengths_box.setObjectName("LoraBox")
        self.lora_strengths_box.setStyleSheet(
            "QFrame#LoraBox { background-color: #0C0F18; border: 1px solid #202638; border-radius: 8px; }"
        )
        self.lora_strengths_layout = QVBoxLayout(self.lora_strengths_box)
        self.lora_strengths_layout.setContentsMargins(6, 4, 6, 4)
        self.lora_strengths_layout.setSpacing(2)
        self.lora_strengths_placeholder = QLabel("載入工作流資料夾後，將自動列出所有 LoRA 節點")
        self.lora_strengths_placeholder.setObjectName("HintLabel")
        self.lora_strengths_layout.addWidget(self.lora_strengths_placeholder)
        lora_lay.addWidget(self.lora_strengths_box)

        left_col.addWidget(lora_card)

        # Card 3: Clothing & Extra Accessories
        cloth_card = Card()
        cloth_lay = QVBoxLayout(cloth_card)
        cloth_lay.setContentsMargins(14, 11, 14, 11)
        cloth_lay.setSpacing(7)

        cloth_title = QLabel("3. 衣物顏色與額外絲襪配件")
        cloth_title.setObjectName("CardTitle")
        cloth_lay.addWidget(cloth_title)

        bra_lbl = QLabel("內衣顏色（自動同步修改 lace bra 與有出現的 lace underwear）：")
        bra_lbl.setObjectName("FieldLabel")
        cloth_lay.addWidget(bra_lbl)

        self.clothing_color_selector = PillSelector(
            [
                ("keep", "保持原樣"),
                ("black", "黑色 (Black)"),
                ("white", "白色 (White)"),
                ("nude", "全裸 (Nude)"),
            ],
            default_value="keep",
        )
        cloth_lay.addWidget(self.clothing_color_selector)

        extra_lbl = QLabel("額外衣物（僅套用到右側已勾選的工作流，會自動取代舊的絲襪標籤）：")
        extra_lbl.setObjectName("FieldLabel")
        cloth_lay.addWidget(extra_lbl)

        self.extra_clothing_selector = PillSelector(
            [
                ("keep", "保持原樣"),
                ("none", "移除絲襪"),
                ("black thighhighs", "black thighhighs"),
                ("white thighhighs", "white thighhighs"),
                ("black pantyhose", "black pantyhose"),
                ("white pantyhose", "white pantyhose"),
            ],
            default_value="keep",
            columns=3,
        )
        cloth_lay.addWidget(self.extra_clothing_selector)

        expr_lbl = QLabel("人物表情（全部工作流同步切換，不影響特定姿勢詞）：")
        expr_lbl.setObjectName("FieldLabel")
        cloth_lay.addWidget(expr_lbl)

        self.expression_selector = PillSelector(
            [
                ("keep", "保持原樣"),
                ("happy", "開心 (happy)"),
                ("shy", "害羞 (shy)"),
            ],
            default_value="keep",
        )
        cloth_lay.addWidget(self.expression_selector)

        left_col.addWidget(cloth_card)
        left_col.addStretch(1)

        left_scroll.setWidget(left_container)
        self.left_stack.addWidget(left_scroll)

        # Page 1: Batch Node Editor
        nodes_page = QWidget()
        nodes_page.setObjectName("TransparentPane")
        nodes_page_lay = QVBoxLayout(nodes_page)
        nodes_page_lay.setContentsMargins(0, 0, 0, 0)
        nodes_page_lay.setSpacing(8)

        nodes_toolbar = Card()
        nt_lay = QHBoxLayout(nodes_toolbar)
        nt_lay.setContentsMargins(12, 8, 12, 8)
        nt_lay.setSpacing(8)

        import_tpl_btn = QPushButton("從範本 .json 匯入差異")
        import_tpl_btn.setObjectName("PrimaryBtn")
        import_tpl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        import_tpl_btn.setToolTip("選擇一個已改好的工作流 .json，自動比對並勾選所有變動的節點（LoRA、模型、負向提示詞、KSampler 等）")
        import_tpl_btn.clicked.connect(self._import_template_nodes)
        nt_lay.addWidget(import_tpl_btn)

        clear_nodes_btn = QPushButton("全部取消勾選")
        clear_nodes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_nodes_btn.clicked.connect(self._clear_all_node_checks)
        nt_lay.addWidget(clear_nodes_btn)

        nt_lay.addStretch(1)
        self.nodes_checked_badge = BadgeLabel("已勾選 0 個節點", "#1D2233", "#9DA6BF", "#2A3147")
        nt_lay.addWidget(self.nodes_checked_badge)
        nodes_page_lay.addWidget(nodes_toolbar)

        nodes_scroll = QScrollArea()
        nodes_scroll.setWidgetResizable(True)
        nodes_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nodes_scroll.viewport().setObjectName("TransparentPane")
        nodes_container = QWidget()
        nodes_container.setObjectName("TransparentPane")
        self.nodes_list_layout = QVBoxLayout(nodes_container)
        self.nodes_list_layout.setContentsMargins(0, 0, 4, 0)
        self.nodes_list_layout.setSpacing(8)
        nodes_placeholder = QLabel("載入工作流資料夾後，這裡會列出所有可批量修改的節點。")
        nodes_placeholder.setObjectName("HintLabel")
        self.nodes_list_layout.addWidget(nodes_placeholder)
        self.nodes_list_layout.addStretch(1)
        nodes_scroll.setWidget(nodes_container)
        nodes_page_lay.addWidget(nodes_scroll, 1)

        self.left_stack.addWidget(nodes_page)
        splitter.addWidget(left_panel)

        # Right Panel: Workflow List & Exclusion Controls
        right_card = Card()
        right_lay = QVBoxLayout(right_card)
        right_lay.setContentsMargins(16, 14, 16, 14)
        right_lay.setSpacing(10)

        wf_hdr = QHBoxLayout()
        wf_title = QLabel("額外衣物套用名單（取消勾選 = 排除 thighhighs / pantyhose）")
        wf_title.setObjectName("CardTitle")
        wf_hdr.addWidget(wf_title)
        wf_hdr.addStretch(1)
        self.wf_count_badge = BadgeLabel("0 個工作流", "#1D2233", "#9DA6BF", "#2A3147")
        wf_hdr.addWidget(self.wf_count_badge)
        right_lay.addLayout(wf_hdr)

        wf_hint = QLabel("提示：即使取消勾選（排除額外衣物），該工作流的角色特徵、LoRA 與內衣顏色仍會一起更新。")
        wf_hint.setObjectName("HintLabel")
        wf_hint.setWordWrap(True)
        right_lay.addWidget(wf_hint)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜尋工作流檔名（例如：bra, butt, riding, pov）...")
        self.search_edit.textChanged.connect(self._filter_workflow_list)
        filter_row.addWidget(self.search_edit)

        select_all_btn = QPushButton("全選套用")
        select_all_btn.clicked.connect(lambda: self._set_all_extra(True))
        filter_row.addWidget(select_all_btn)

        deselect_all_btn = QPushButton("全部排除")
        deselect_all_btn.clicked.connect(lambda: self._set_all_extra(False))
        filter_row.addWidget(deselect_all_btn)

        save_preset_btn = QPushButton("記住目前排除")
        save_preset_btn.setToolTip("將目前的排除名單儲存為預設，下次開啟自動套用")
        save_preset_btn.clicked.connect(self._save_exclude_preset)
        filter_row.addWidget(save_preset_btn)

        right_lay.addLayout(filter_row)

        self.wf_list = QListWidget()
        self.wf_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        right_lay.addWidget(self.wf_list)

        splitter.addWidget(right_card)
        splitter.setStretchFactor(0, 46)
        splitter.setStretchFactor(1, 54)

        root.addWidget(body_wrap, 1)

        # ── Bottom Action Bar ───────────────────────────────────────────
        bottom = QFrame()
        bottom.setObjectName("BottomBar")
        bot_lay = QHBoxLayout(bottom)
        bot_lay.setContentsMargins(20, 12, 20, 12)
        bot_lay.setSpacing(12)

        self.overwrite_cb = QCheckBox("直接覆寫原檔案（自動備份至 _backup）")
        self.overwrite_cb.toggled.connect(self._on_output_mode_toggled)
        bot_lay.addWidget(self.overwrite_cb)

        self.out_dir_edit = QLineEdit()
        self.out_dir_edit.setPlaceholderText("輸出新資料夾路徑（保持 01bra_lace.json 原檔名）...")
        self.out_dir_edit.setMinimumWidth(260)
        bot_lay.addWidget(self.out_dir_edit, 1)

        self.pick_out_btn = QPushButton("選擇輸出位置")
        self.pick_out_btn.clicked.connect(self._choose_output_folder)
        bot_lay.addWidget(self.pick_out_btn)

        preview_first_btn = QPushButton("預覽首個差異")
        preview_first_btn.clicked.connect(self._preview_first_workflow)
        bot_lay.addWidget(preview_first_btn)

        self.outfit_pack_btn = QPushButton("一鍵產出 6 種服裝")
        self.outfit_pack_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.outfit_pack_btn.setToolTip(
            "沿用目前設定，一次產出 bra、nude、bra and thighhigh、nude and thighhigh、bra and pantyhose、nude and pantyhose 共 6 個資料夾"
        )
        self.outfit_pack_btn.clicked.connect(self._run_outfit_pack)
        bot_lay.addWidget(self.outfit_pack_btn)

        self.apply_btn = QPushButton("開始批量套用")
        self.apply_btn.setObjectName("PrimaryBtn")
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.clicked.connect(self._run_batch)
        bot_lay.addWidget(self.apply_btn)

        root.addWidget(bottom)

    def _restore_state(self) -> None:
        if self.config.output_mode == "overwrite":
            self.overwrite_cb.setChecked(True)
        else:
            self.overwrite_cb.setChecked(False)
        self._on_output_mode_toggled(self.overwrite_cb.isChecked())

        if self.config.last_output_dir:
            self.out_dir_edit.setText(self.config.last_output_dir)

        if self.config.last_workflow_dir and Path(self.config.last_workflow_dir).is_dir():
            self._load_folder(Path(self.config.last_workflow_dir))

    # ── Drag & Drop ─────────────────────────────────────────────────────
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                p = Path(url.toLocalFile())
                if p.is_dir():
                    event.acceptProposedAction()
                    return

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.is_dir():
                self._load_folder(p)
                break

    # ── Folder & File Actions ───────────────────────────────────────────
    def _choose_workflow_folder(self) -> None:
        start = self.config.last_workflow_dir or str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "選擇 ComfyUI 工作流資料夾", start)
        if folder:
            self._load_folder(Path(folder))

    def _reload_current_folder(self) -> None:
        current = self.folder_edit.text().strip()
        if current:
            self._load_folder(Path(current))

    def _load_folder(self, folder: Path) -> None:
        self.folder_edit.setText(str(folder))
        self.config.last_workflow_dir = str(folder)
        if not self.out_dir_edit.text().strip():
            suggested = folder.parent / f"{folder.name}_updated"
            self.out_dir_edit.setText(str(suggested))
        save_config(self.config)

        summary: ScanSummary = scan_workflows_folder(folder)
        self.workflows = summary.workflows

        if summary.detected_traits:
            self.old_traits_edit.setPlainText(summary.detected_traits)
        if summary.detected_lora:
            self.old_lora_edit.setText(summary.detected_lora)

        self._populate_lora_strengths(summary)
        self._populate_node_cards(summary)

        if summary.detected_bra_color in ("black", "white"):
            self.detected_bra_color = summary.detected_bra_color

        color_map = {
            "black": "黑色 (Black)",
            "white": "白色 (White)",
            "nude": "全裸 (Nude)",
            "unknown": "未知",
        }
        self.detected_badge.setText(
            f"已掃描 {len(self.workflows)} 個 · 內衣: {color_map.get(summary.detected_bra_color, '未知')}"
        )

        self._populate_workflow_list()

        if summary.errors:
            QMessageBox.warning(
                self,
                "部分檔案解析失敗",
                f"有 {len(summary.errors)} 個檔案讀取失敗，詳細請查看執行日誌。\n"
                + "\n".join(summary.errors[:5]),
            )

    def _on_left_tab_changed(self, tab_key: str) -> None:
        self.left_stack.setCurrentIndex(0 if tab_key == "character" else 1)

    def _populate_node_cards(self, summary: ScanSummary) -> None:
        while self.nodes_list_layout.count():
            item = self.nodes_list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.node_cards.clear()

        editable = [n for n in summary.detected_nodes if not n.is_positive_prompt]
        if not editable:
            lbl = QLabel("未偵測到可編輯的節點")
            lbl.setObjectName("HintLabel")
            self.nodes_list_layout.addWidget(lbl)
            self.nodes_list_layout.addStretch(1)
            self._update_nodes_checked_badge()
            return

        for ninfo in editable:
            card = NodeOverrideCard(ninfo)
            card.checkbox.stateChanged.connect(self._update_nodes_checked_badge)
            self.nodes_list_layout.addWidget(card)
            self.node_cards.append(card)

        self.nodes_list_layout.addStretch(1)
        self._update_nodes_checked_badge()

    def _update_nodes_checked_badge(self) -> None:
        checked = sum(1 for c in self.node_cards if c.checkbox.isChecked())
        self.nodes_checked_badge.setText(f"已勾選 {checked} 個節點")

    def _clear_all_node_checks(self) -> None:
        for card in self.node_cards:
            card.set_checked(False)
        self._update_nodes_checked_badge()

    def _import_template_nodes(self) -> None:
        if not self.node_cards:
            QMessageBox.information(self, "提示", "請先載入工作流資料夾。")
            return
        start = self.config.last_workflow_dir or str(Path.home())
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "選擇已改好的範本工作流 (.json)",
            start,
            "ComfyUI Workflow (*.json);;All Files (*)",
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

        self._update_nodes_checked_badge()
        logger.info("Imported template %s: %d nodes differed and auto-checked", file_path, changed_count)
        QMessageBox.information(
            self,
            "範本比對完成",
            f"已從範本匯入並自動勾選 {changed_count} 個有變動的節點。\n"
            "確認右側套用清單與輸出位置後，點擊「開始批量套用」即可同步到所有工作流！",
        )

    def _populate_lora_strengths(self, summary: ScanSummary) -> None:
        while self.lora_strengths_layout.count():
            item = self.lora_strengths_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.lora_strength_rows.clear()

        if not summary.detected_lora_slots:
            lbl = QLabel("未偵測到 LoRA 節點")
            lbl.setObjectName("HintLabel")
            self.lora_strengths_layout.addWidget(lbl)
            return

        for slot in summary.detected_lora_slots:
            row = LoraStrengthRowWidget(slot)
            self.lora_strengths_layout.addWidget(row)
            self.lora_strength_rows.append(row)

    def _populate_workflow_list(self) -> None:
        self.wf_list.clear()
        self.row_widgets.clear()

        for wf in self.workflows:
            apply_extra = wf.filename not in self.excluded_extra
            row_widget = WorkflowRowWidget(wf, apply_extra=apply_extra)
            row_widget.toggled_apply_extra.connect(self._on_row_toggled)
            row_widget.preview_requested.connect(self._preview_single_workflow)

            item = QListWidgetItem(self.wf_list)
            item.setSizeHint(row_widget.sizeHint())
            item.setData(Qt.ItemDataRole.UserRole, wf.filename)
            self.wf_list.addItem(item)
            self.wf_list.setItemWidget(item, row_widget)
            self.row_widgets[wf.filename] = row_widget

        self._filter_workflow_list(self.search_edit.text())
        self._update_wf_count_badge()

    def _filter_workflow_list(self, text: str) -> None:
        query = text.strip().lower()
        for i in range(self.wf_list.count()):
            item = self.wf_list.item(i)
            fname = str(item.data(Qt.ItemDataRole.UserRole)).lower()
            item.setHidden(bool(query) and query not in fname)

    def _on_row_toggled(self, filename: str, apply_extra: bool) -> None:
        if apply_extra:
            self.excluded_extra.discard(filename)
        else:
            self.excluded_extra.add(filename)
        self._update_wf_count_badge()

    def _set_all_extra(self, apply_extra: bool) -> None:
        for fname, widget in self.row_widgets.items():
            # Only affect currently visible items if searching, or all if search is empty
            widget.set_apply_extra(apply_extra)
            if apply_extra:
                self.excluded_extra.discard(fname)
            else:
                self.excluded_extra.add(fname)
        self._update_wf_count_badge()

    def _save_exclude_preset(self) -> None:
        self.config.excluded_extra_workflows = sorted(self.excluded_extra)
        save_config(self.config)
        logger.info("Saved %d excluded workflows to config", len(self.excluded_extra))
        QMessageBox.information(
            self,
            "已記住排除名單",
            f"已將目前的 {len(self.excluded_extra)} 個排除工作流儲存為預設。",
        )

    def _update_wf_count_badge(self) -> None:
        total = len(self.workflows)
        excluded = sum(1 for w in self.workflows if w.filename in self.excluded_extra)
        applied = total - excluded
        self.wf_count_badge.setText(f"共 {total} 個 · 套用 {applied} · 排除 {excluded}")

    def _browse_lora_file(self) -> None:
        start = self.config.last_loras_dir or str(Path.home())
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "選擇角色 LoRA (.safetensors)",
            start,
            "Safetensors (*.safetensors);;All Files (*)",
        )
        if file_path:
            p = Path(file_path)
            self.config.last_loras_dir = str(p.parent)
            save_config(self.config)
            # User stores LoRAs directly under loras/ root, so use pure filename
            self.new_lora_edit.setText(p.name)

    def _choose_output_folder(self) -> None:
        start = self.out_dir_edit.text().strip() or self.config.last_workflow_dir or str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "選擇輸出資料夾", start)
        if folder:
            self.out_dir_edit.setText(folder)
            self.config.last_output_dir = folder
            save_config(self.config)

    def _on_output_mode_toggled(self, overwrite: bool) -> None:
        self.out_dir_edit.setEnabled(not overwrite)
        self.pick_out_btn.setEnabled(not overwrite)
        self.config.output_mode = "overwrite" if overwrite else "new_folder"
        save_config(self.config)

    def _build_options(self) -> BatchOptions:
        overwrite = self.overwrite_cb.isChecked()
        out_dir_text = self.out_dir_edit.text().strip()
        out_dir = Path(out_dir_text) if out_dir_text else None
        strength_overrides = {
            row.node_id: row.strength_value()
            for row in self.lora_strength_rows
            if row.is_enabled()
        }
        node_overrides = [
            ov for card in self.node_cards if (ov := card.to_node_override()) is not None
        ]

        return BatchOptions(
            old_traits=self.old_traits_edit.toPlainText().strip(),
            new_traits=self.new_traits_edit.toPlainText().strip(),
            old_lora=self.old_lora_edit.text().strip(),
            new_lora=self.new_lora_edit.text().strip(),
            lora_strength_overrides=strength_overrides,
            node_overrides=node_overrides,
            clothing_color=self.clothing_color_selector.value(),
            extra_clothing=self.extra_clothing_selector.value(),
            expression=self.expression_selector.value(),
            excluded_extra_filenames=set(self.excluded_extra),
            output_mode="overwrite" if overwrite else "new_folder",
            output_dir=out_dir,
            create_backup=True,
        )

    def _preview_single_workflow(self, filename: str) -> None:
        wf = next((w for w in self.workflows if w.filename == filename), None)
        if not wf or wf.parse_error:
            return
        try:
            diff = preview_workflow(wf.path, self._build_options())
            dlg = DiffPreviewDialog(diff, self)
            dlg.exec()
        except Exception as exc:
            logger.exception("Preview failed for %s", filename)
            QMessageBox.critical(self, "預覽失敗", str(exc))

    def _preview_first_workflow(self) -> None:
        valid = [w for w in self.workflows if not w.parse_error]
        if not valid:
            QMessageBox.information(self, "提示", "請先載入包含有效工作流的資料夾。")
            return
        self._preview_single_workflow(valid[0].filename)

    def _run_batch(self) -> None:
        if not self.workflows:
            QMessageBox.information(self, "提示", "請先選擇工作流資料夾。")
            return

        options = self._build_options()
        if options.output_mode == "new_folder" and not options.output_dir:
            QMessageBox.warning(self, "缺少輸出資料夾", "請指定輸出的新資料夾路徑，或勾選直接覆寫原檔案。")
            return

        if options.output_mode == "overwrite":
            reply = QMessageBox.question(
                self,
                "確認覆寫原檔案",
                f"即將直接更新 {len(self.workflows)} 個工作流檔案（原檔會自動備份到 _backup 資料夾）。\n確定要繼續嗎？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        # Save current excluded list & output dir to config
        self.config.excluded_extra_workflows = sorted(self.excluded_extra)
        if options.output_dir:
            self.config.last_output_dir = str(options.output_dir)
        save_config(self.config)

        try:
            result = execute_batch(self.workflows, options)
        except Exception as exc:
            logger.exception("Batch execution failed")
            QMessageBox.critical(self, "執行失敗", f"批量處理發生錯誤：{exc}\n\n請打開「執行日誌」複製詳細記錄。")
            return

        msg = (
            f"已完成批量更新！\n\n"
            f"• 成功更新：{result.updated_files} / {result.total_files} 個工作流\n"
            f"• 排除額外衣物：{result.excluded_extra_count} 個工作流\n"
        )
        if options.output_mode == "new_folder" and options.output_dir:
            msg += f"• 輸出位置：{options.output_dir}\n"
        else:
            msg += "• 原檔案已備份至 _backup 資料夾\n"

        if result.skipped_errors:
            msg += f"\n有 {len(result.skipped_errors)} 個檔案發生錯誤（詳見執行日誌）。"

        QMessageBox.information(self, "批量更新完成", msg)

        # Refresh if overwritten so UI reflects new state
        if options.output_mode == "overwrite":
            self._reload_current_folder()

    def _run_outfit_pack(self) -> None:
        if not self.workflows:
            QMessageBox.information(self, "提示", "請先選擇工作流資料夾。")
            return

        out_dir_text = self.out_dir_edit.text().strip()
        if not out_dir_text:
            start = self.config.last_workflow_dir or str(Path.home())
            picked = QFileDialog.getExistingDirectory(self, "選擇要建立 6 種服裝資料夾的根目錄", start)
            if not picked:
                return
            out_dir_text = picked
            self.out_dir_edit.setText(out_dir_text)

        base_out_dir = Path(out_dir_text)
        options = self._build_options()

        ui_bra = self.clothing_color_selector.value()
        bra_color = ui_bra if ui_bra in ("black", "white") else self.detected_bra_color
        if bra_color not in ("black", "white"):
            bra_color = "black"

        ui_extra = self.extra_clothing_selector.value()
        extra_color = "white" if "white" in ui_extra else "black"

        self.config.excluded_extra_workflows = sorted(self.excluded_extra)
        self.config.last_output_dir = str(base_out_dir)
        save_config(self.config)

        try:
            pack_res = execute_outfit_pack(
                self.workflows,
                options,
                base_out_dir,
                bra_color=bra_color,
                extra_color=extra_color,
            )
        except Exception as exc:
            logger.exception("6-outfit pack export failed")
            QMessageBox.critical(self, "產出失敗", f"產出 6 種服裝發生錯誤：{exc}\n\n請打開「執行日誌」複製詳細記錄。")
            return

        lines = [
            f"• {name}：{res.updated_files}/{res.total_files} 個（排除絲襪 {res.excluded_extra_count} 個）"
            for name, res in pack_res.folder_results.items()
        ]
        QMessageBox.information(
            self,
            "6 種服裝組合產出完成",
            f"已於 {pack_res.base_output_dir} 建立 6 個服裝資料夾\n"
            f"（內衣顏色：{bra_color} ｜ 絲襪顏色：{extra_color}）：\n\n"
            + "\n".join(lines),
        )

    def _open_log_viewer(self) -> None:
        dlg = LogViewerDialog(self)
        dlg.exec()
