import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.config import AppConfig, load_config, save_config
from core.logger import get_app_base_dir, get_logger
from core.workflow_processor import (
    BatchOptions,
    ScanSummary,
    WorkflowInfo,
    execute_batch,
    execute_outfit_pack,
    export_workflows_from_images,
    find_local_workflow_dir,
    match_filenames_from_reference,
    preview_workflow,
    scan_workflows_folder,
)
from ui.nodes_tab import NodesTabWidget
from ui.widgets import (
    BadgeLabel,
    Card,
    DiffPreviewDialog,
    LogViewerDialog,
    PillSelector,
    WorkflowRowWidget,
)

logger = get_logger("ComfyBatchEditor.UI")


class WorkerThread(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            res = self._fn()
            self.succeeded.emit(res)
        except Exception as exc:
            logger.exception("Background task failed")
            self.failed.emit(str(exc))


def _enable_windows_dark_titlebar(hwnd: int) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        value = ctypes.c_int(1)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            )
    except Exception:
        pass


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ComfyUI 工作流批量工具")
        self.resize(1280, 820)
        self.setMinimumSize(1080, 700)
        self.setAcceptDrops(True)

        self.config: AppConfig = load_config()
        self.workflows: List[WorkflowInfo] = []
        self.excluded_extra: Set[str] = set(self.config.excluded_extra_workflows)
        self.row_widgets: Dict[str, WorkflowRowWidget] = {}
        self.detected_bra_color: str = "black"
        self._dark_titlebar_applied = False
        self._active_worker: Optional[WorkerThread] = None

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
        header_layout.setSpacing(10)

        title = QLabel("ComfyUI 工作流批量工具")
        title.setObjectName("AppTitle")
        header_layout.addWidget(title)

        header_layout.addStretch(1)

        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("選擇或拖放工作流 / 圖片資料夾...")
        self.folder_edit.setMinimumWidth(320)
        self.folder_edit.setReadOnly(True)
        header_layout.addWidget(self.folder_edit)

        self.pick_btn = QPushButton("選擇資料夾")
        self.pick_btn.setObjectName("PrimaryBtn")
        self.pick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pick_btn.clicked.connect(self._choose_workflow_folder)
        header_layout.addWidget(self.pick_btn)

        self.reload_btn = QPushButton("重新掃描")
        self.reload_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reload_btn.clicked.connect(self._reload_current_folder)
        header_layout.addWidget(self.reload_btn)

        self.match_names_btn = QPushButton("還原檔名")
        self.match_names_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.match_names_btn.setToolTip("比對既有 .json 工作流資料夾的姿勢標籤，自動將流水號圖片對應回原檔名")
        self.match_names_btn.setVisible(False)
        self.match_names_btn.clicked.connect(self._match_png_filenames)
        header_layout.addWidget(self.match_names_btn)

        self.export_json_btn = QPushButton("匯出 JSON")
        self.export_json_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_json_btn.setToolTip("將圖片內嵌的工作流直接匯出為原始 .json 檔案")
        self.export_json_btn.setVisible(False)
        self.export_json_btn.clicked.connect(self._export_png_workflows)
        header_layout.addWidget(self.export_json_btn)

        log_btn = QPushButton("執行日誌")
        log_btn.setObjectName("GhostBtn")
        log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        log_btn.clicked.connect(self._open_log_viewer)
        header_layout.addWidget(log_btn)

        root.addWidget(header)

        # ── Main Content Splitter ───────────────────────────────────────
        body_wrap = QWidget()
        body_layout = QHBoxLayout(body_wrap)
        body_layout.setContentsMargins(18, 14, 18, 14)
        body_layout.setSpacing(14)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(10)
        body_layout.addWidget(splitter)

        # Left Panel Wrapper
        left_panel = QWidget()
        left_panel.setObjectName("TransparentPane")
        left_panel_lay = QVBoxLayout(left_panel)
        left_panel_lay.setContentsMargins(0, 0, 0, 0)
        left_panel_lay.setSpacing(10)

        self.left_tab_selector = PillSelector(
            [
                ("character", "日常換角"),
                ("nodes", "節點設定"),
            ],
            default_value="character",
        )
        self.left_tab_selector.changed.connect(self._on_left_tab_changed)
        left_panel_lay.addWidget(self.left_tab_selector)

        self.left_stack = QStackedWidget()
        left_panel_lay.addWidget(self.left_stack, 1)

        # Page 0: Daily Character & Outfit
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_scroll.viewport().setObjectName("TransparentPane")
        left_container = QWidget()
        left_container.setObjectName("TransparentPane")
        left_col = QVBoxLayout(left_container)
        left_col.setContentsMargins(0, 0, 2, 0)
        left_col.setSpacing(12)

        # Card 1: Character & LoRA
        char_card = Card()
        char_lay = QVBoxLayout(char_card)
        char_lay.setContentsMargins(16, 14, 16, 14)
        char_lay.setSpacing(9)

        # Compact detected summary bar + collapsible old-value editor
        summary_row = QHBoxLayout()
        summary_row.setSpacing(6)
        self.detected_summary_lbl = QLabel("尚未載入資料夾")
        self.detected_summary_lbl.setObjectName("HintLabel")
        self.detected_summary_lbl.setMinimumWidth(0)
        self.detected_summary_lbl.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        summary_row.addWidget(self.detected_summary_lbl, 1)

        self.toggle_old_btn = QPushButton("修改舊值")
        self.toggle_old_btn.setObjectName("GhostBtn")
        self.toggle_old_btn.setCheckable(True)
        self.toggle_old_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_old_btn.setToolTip("展開或收起自動偵測到的舊角色特徵與舊 LoRA")
        self.toggle_old_btn.toggled.connect(self._toggle_old_values)
        summary_row.addWidget(self.toggle_old_btn)

        clear_new_btn = QPushButton("清空")
        clear_new_btn.setObjectName("GhostBtn")
        clear_new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_new_btn.setToolTip("清空新角色特徵與新 LoRA")
        clear_new_btn.clicked.connect(self._clear_new_character)
        summary_row.addWidget(clear_new_btn)
        char_lay.addLayout(summary_row)

        self.old_values_panel = QFrame()
        self.old_values_panel.setObjectName("LoraBox")
        self.old_values_panel.setStyleSheet(
            "QFrame#LoraBox { background-color: #0C0F18; border: 1px solid #202638; border-radius: 8px; }"
        )
        old_lay = QVBoxLayout(self.old_values_panel)
        old_lay.setContentsMargins(10, 8, 10, 8)
        old_lay.setSpacing(6)

        old_t_lbl = QLabel("目前角色特徵")
        old_t_lbl.setObjectName("FieldLabel")
        old_lay.addWidget(old_t_lbl)
        self.old_traits_edit = QPlainTextEdit()
        self.old_traits_edit.setFixedHeight(46)
        old_lay.addWidget(self.old_traits_edit)

        old_l_lbl = QLabel("目前角色 LoRA")
        old_l_lbl.setObjectName("FieldLabel")
        old_lay.addWidget(old_l_lbl)
        self.old_lora_edit = QLineEdit()
        old_lay.addWidget(self.old_lora_edit)

        self.old_values_panel.setVisible(False)
        char_lay.addWidget(self.old_values_panel)

        # Character Preset bar
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        preset_lbl = QLabel("常用角色")
        preset_lbl.setObjectName("FieldLabel")
        preset_row.addWidget(preset_lbl)

        self.preset_combo = QComboBox()
        self.preset_combo.setMinimumWidth(160)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        preset_row.addWidget(self.preset_combo, 1)

        save_preset_btn = QPushButton("存為 Preset")
        save_preset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_preset_btn.clicked.connect(self._save_character_preset)
        preset_row.addWidget(save_preset_btn)

        del_preset_btn = QPushButton("刪")
        del_preset_btn.setObjectName("GhostBtn")
        del_preset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_preset_btn.setToolTip("刪除目前選中的角色 Preset")
        del_preset_btn.clicked.connect(self._delete_character_preset)
        preset_row.addWidget(del_preset_btn)
        char_lay.addLayout(preset_row)

        new_traits_lbl = QLabel("角色特徵")
        new_traits_lbl.setObjectName("CardTitle")
        char_lay.addWidget(new_traits_lbl)

        self.new_traits_edit = QPlainTextEdit()
        self.new_traits_edit.setPlaceholderText("貼上新角色特徵（留空 = 不修改）")
        self.new_traits_edit.setFixedHeight(68)
        char_lay.addWidget(self.new_traits_edit)

        new_lora_lbl = QLabel("角色 LoRA")
        new_lora_lbl.setObjectName("CardTitle")
        char_lay.addWidget(new_lora_lbl)

        lora_row = QHBoxLayout()
        lora_row.setSpacing(8)
        self.new_lora_edit = QLineEdit()
        self.new_lora_edit.setPlaceholderText("xxx.safetensors（留空 = 不修改）")
        lora_row.addWidget(self.new_lora_edit, 1)

        browse_lora_btn = QPushButton("挑選")
        browse_lora_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_lora_btn.clicked.connect(self._browse_lora_file)
        lora_row.addWidget(browse_lora_btn)

        self.override_strength_cb = QCheckBox("強度")
        self.override_strength_cb.setToolTip("勾選後同步修改角色 LoRA 強度；其他風格 LoRA 請至「節點設定」調整")
        lora_row.addWidget(self.override_strength_cb)

        self.lora_strength_spin = QDoubleSpinBox()
        self.lora_strength_spin.setRange(-5.0, 5.0)
        self.lora_strength_spin.setSingleStep(0.05)
        self.lora_strength_spin.setDecimals(2)
        self.lora_strength_spin.setValue(1.0)
        self.lora_strength_spin.setFixedWidth(74)
        self.lora_strength_spin.setEnabled(False)
        self.override_strength_cb.toggled.connect(self.lora_strength_spin.setEnabled)
        lora_row.addWidget(self.lora_strength_spin)
        char_lay.addLayout(lora_row)

        left_col.addWidget(char_card)

        # Card 2: Outfit & Expression
        cloth_card = Card()
        cloth_lay = QVBoxLayout(cloth_card)
        cloth_lay.setContentsMargins(16, 14, 16, 14)
        cloth_lay.setSpacing(8)

        bra_lbl = QLabel("內衣")
        bra_lbl.setObjectName("CardTitle")
        bra_lbl.setToolTip("同步切換 lace bra 與 lace underwear；全裸會寫入 nude, nipples")
        cloth_lay.addWidget(bra_lbl)

        self.clothing_color_selector = PillSelector(
            [
                ("keep", "保持"),
                ("black", "黑色"),
                ("white", "白色"),
                ("nude", "全裸"),
            ],
            default_value="keep",
        )
        cloth_lay.addWidget(self.clothing_color_selector)

        extra_lbl = QLabel("絲襪")
        extra_lbl.setObjectName("CardTitle")
        extra_lbl.setToolTip("僅套用到右側已勾選的工作流，切換時會自動取代舊的絲襪標籤")
        cloth_lay.addWidget(extra_lbl)

        self.extra_clothing_selector = PillSelector(
            [
                ("keep", "保持"),
                ("none", "移除"),
                ("black thighhighs", "black thighhighs"),
                ("white thighhighs", "white thighhighs"),
                ("black pantyhose", "black pantyhose"),
                ("white pantyhose", "white pantyhose"),
            ],
            default_value="keep",
            columns=3,
        )
        cloth_lay.addWidget(self.extra_clothing_selector)

        expr_lbl = QLabel("表情")
        expr_lbl.setObjectName("CardTitle")
        expr_lbl.setToolTip("全部工作流同步切換，不影響姿勢專用表情詞")
        cloth_lay.addWidget(expr_lbl)

        self.expression_selector = PillSelector(
            [
                ("keep", "保持"),
                ("happy", "happy"),
                ("shy", "shy"),
            ],
            default_value="keep",
        )
        cloth_lay.addWidget(self.expression_selector)

        opts_row = QHBoxLayout()
        opts_row.setSpacing(10)
        self.bare_shoulders_cb = QCheckBox("補 bare shoulders")
        self.bare_shoulders_cb.setToolTip("在 bare neck / bare arms 旁自動補上 bare shoulders，壓制原角色上衣／外套／袖子殘留（不重複新增）")
        opts_row.addWidget(self.bare_shoulders_cb)

        opts_row.addStretch(1)

        self.clothing_weight_cb = QCheckBox("內衣/絲襪權重")
        self.clothing_weight_cb.setChecked(True)
        self.clothing_weight_cb.setToolTip("提高 lace bra、lace underwear、thighhighs、pantyhose 的權重（例如 1.2 → (black lace bra:1.2)）；取消勾選則保持原樣")
        opts_row.addWidget(self.clothing_weight_cb)

        self.clothing_weight_spin = QDoubleSpinBox()
        self.clothing_weight_spin.setRange(0.5, 2.0)
        self.clothing_weight_spin.setSingleStep(0.05)
        self.clothing_weight_spin.setDecimals(2)
        self.clothing_weight_spin.setValue(1.2)
        self.clothing_weight_spin.setFixedWidth(74)
        self.clothing_weight_cb.toggled.connect(self.clothing_weight_spin.setEnabled)
        opts_row.addWidget(self.clothing_weight_spin)

        cloth_lay.addLayout(opts_row)

        left_col.addWidget(cloth_card)
        left_col.addStretch(1)

        left_scroll.setWidget(left_container)
        self.left_stack.addWidget(left_scroll)

        # Page 1: Modular Batch Node Editor Tab
        self.nodes_tab = NodesTabWidget(lambda: self.config.last_workflow_dir)
        self.left_stack.addWidget(self.nodes_tab)
        splitter.addWidget(left_panel)

        # Right Panel: Clean Workflow List
        right_card = Card()
        right_lay = QVBoxLayout(right_card)
        right_lay.setContentsMargins(16, 14, 16, 14)
        right_lay.setSpacing(10)

        wf_hdr = QHBoxLayout()
        wf_title = QLabel("絲襪套用範圍")
        wf_title.setObjectName("CardTitle")
        wf_hdr.addWidget(wf_title)

        wf_sub = QLabel("打勾 = 加絲襪")
        wf_sub.setObjectName("HintLabel")
        wf_hdr.addWidget(wf_sub)

        wf_hdr.addStretch(1)
        self.wf_count_badge = BadgeLabel("0 / 0", "#1D2233", "#9DA6BF", "#2A3147")
        wf_hdr.addWidget(self.wf_count_badge)
        right_lay.addLayout(wf_hdr)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜尋檔名...")
        self.search_edit.textChanged.connect(self._filter_workflow_list)
        filter_row.addWidget(self.search_edit, 1)

        select_all_btn = QPushButton("全選")
        select_all_btn.clicked.connect(lambda: self._set_all_extra(True))
        filter_row.addWidget(select_all_btn)

        deselect_all_btn = QPushButton("全不選")
        deselect_all_btn.clicked.connect(lambda: self._set_all_extra(False))
        filter_row.addWidget(deselect_all_btn)

        save_preset_btn2 = QPushButton("記住排除")
        save_preset_btn2.setToolTip("儲存目前的排除名單，下次開啟自動套用")
        save_preset_btn2.clicked.connect(self._save_exclude_preset)
        filter_row.addWidget(save_preset_btn2)

        right_lay.addLayout(filter_row)

        self.wf_list = QListWidget()
        self.wf_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.wf_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_lay.addWidget(self.wf_list)

        splitter.addWidget(right_card)
        splitter.setStretchFactor(0, 50)
        splitter.setStretchFactor(1, 50)

        root.addWidget(body_wrap, 1)

        # ── Bottom Action Bar ───────────────────────────────────────────
        bottom = QFrame()
        bottom.setObjectName("BottomBar")
        bot_lay = QHBoxLayout(bottom)
        bot_lay.setContentsMargins(20, 12, 20, 12)
        bot_lay.setSpacing(10)

        self.overwrite_cb = QCheckBox("覆寫原檔")
        self.overwrite_cb.setToolTip("直接覆寫原檔案（JSON 自動備份至 _backup；PNG 會在旁產生 .json）")
        self.overwrite_cb.toggled.connect(self._on_output_mode_toggled)
        bot_lay.addWidget(self.overwrite_cb)

        self.out_dir_edit = QLineEdit()
        self.out_dir_edit.setPlaceholderText("輸出資料夾路徑...")
        self.out_dir_edit.setMinimumWidth(260)
        bot_lay.addWidget(self.out_dir_edit, 1)

        self.pick_out_btn = QPushButton("選擇路徑")
        self.pick_out_btn.clicked.connect(self._choose_output_folder)
        bot_lay.addWidget(self.pick_out_btn)

        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("HintLabel")
        bot_lay.addWidget(self.status_lbl)

        self.outfit_pack_btn = QPushButton("產出 6 種服裝")
        self.outfit_pack_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.outfit_pack_btn.setToolTip(
            "自動產出 bra、nude、bra and thighhigh、nude and thighhigh、bra and pantyhose、nude and pantyhose 共 6 個資料夾"
        )
        self.outfit_pack_btn.clicked.connect(self._run_outfit_pack)
        bot_lay.addWidget(self.outfit_pack_btn)

        self.apply_btn = QPushButton("批量套用")
        self.apply_btn.setObjectName("PrimaryBtn")
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.clicked.connect(self._run_batch)
        bot_lay.addWidget(self.apply_btn)

        root.addWidget(bottom)

    def _restore_state(self) -> None:
        self.overwrite_cb.setChecked(self.config.output_mode == "overwrite")
        self._on_output_mode_toggled(self.overwrite_cb.isChecked())
        self._refresh_preset_combo()

        if self.config.last_output_dir:
            self.out_dir_edit.setText(self.config.last_output_dir)

        if self.config.last_workflow_dir and Path(self.config.last_workflow_dir).is_dir():
            target = Path(self.config.last_workflow_dir)
            QTimer.singleShot(0, lambda p=target: self._load_folder(p))
        else:
            local_dir = find_local_workflow_dir(get_app_base_dir())
            if local_dir is not None:
                logger.info("Auto-detected local workflow folder: %s", local_dir)
                QTimer.singleShot(0, lambda p=local_dir: self._load_folder(p))

    # ── Background Task Runner ──────────────────────────────────────────
    def _set_busy(self, busy: bool, status_text: str = "") -> None:
        self.status_lbl.setText(status_text)
        for btn in (
            self.pick_btn,
            self.reload_btn,
            self.match_names_btn,
            self.export_json_btn,
            self.outfit_pack_btn,
            self.apply_btn,
        ):
            btn.setEnabled(not busy)

    def _run_async(
        self,
        status_text: str,
        fn: Callable[[], Any],
        on_success: Callable[[Any], None],
    ) -> None:
        if self._active_worker is not None and self._active_worker.isRunning():
            return
        self._set_busy(True, status_text)
        worker = WorkerThread(fn, self)
        self._active_worker = worker

        def _done(res: Any) -> None:
            self._set_busy(False, "")
            on_success(res)

        def _err(msg: str) -> None:
            self._set_busy(False, "")
            QMessageBox.critical(self, "執行失敗", f"發生錯誤：{msg}\n\n請打開「執行日誌」複製詳細記錄。")

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    # ── Drag & Drop ─────────────────────────────────────────────────────
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if Path(url.toLocalFile()).is_dir():
                    event.acceptProposedAction()
                    return

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.is_dir():
                self._load_folder(p)
                break

    # ── Character Presets & Helpers ─────────────────────────────────────
    def _toggle_old_values(self, visible: bool) -> None:
        self.old_values_panel.setVisible(visible)

    def _clear_new_character(self) -> None:
        self.new_traits_edit.clear()
        self.new_lora_edit.clear()
        self.override_strength_cb.setChecked(False)

    def _refresh_preset_combo(self, select_name: str = "") -> None:
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self.preset_combo.addItem("選擇已存角色...", "")
        for name in sorted(self.config.character_presets.keys(), key=str.lower):
            self.preset_combo.addItem(name, name)
        if select_name:
            idx = self.preset_combo.findData(select_name)
            if idx >= 0:
                self.preset_combo.setCurrentIndex(idx)
        self.preset_combo.blockSignals(False)

    def _on_preset_selected(self, idx: int) -> None:
        name = self.preset_combo.itemData(idx)
        if not name:
            return
        preset = self.config.character_presets.get(name)
        if not isinstance(preset, dict):
            return
        self.new_traits_edit.setPlainText(str(preset.get("traits", "")))
        self.new_lora_edit.setText(str(preset.get("lora", "")))
        strength = preset.get("strength")
        if strength is not None:
            self.override_strength_cb.setChecked(True)
            self.lora_strength_spin.setValue(float(strength))
        else:
            self.override_strength_cb.setChecked(False)

    def _save_character_preset(self) -> None:
        traits = self.new_traits_edit.toPlainText().strip()
        lora = self.new_lora_edit.text().strip()
        if not traits and not lora:
            QMessageBox.information(self, "提示", "請先輸入新角色特徵或角色 LoRA 再儲存 Preset。")
            return
        default_name = traits.split(",")[0].strip() if traits else Path(lora).stem
        name, ok = QInputDialog.getText(self, "儲存角色 Preset", "角色名稱：", text=default_name)
        if not ok or not name.strip():
            return
        key = name.strip()
        self.config.character_presets[key] = {
            "traits": traits,
            "lora": lora,
            "strength": self.lora_strength_spin.value() if self.override_strength_cb.isChecked() else None,
        }
        save_config(self.config)
        self._refresh_preset_combo(select_name=key)

    def _delete_character_preset(self) -> None:
        key = self.preset_combo.currentData()
        if not key or key not in self.config.character_presets:
            return
        del self.config.character_presets[key]
        save_config(self.config)
        self._refresh_preset_combo()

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
            self.out_dir_edit.setText(str(folder.parent / f"{folder.name}_updated"))
        save_config(self.config)

        def _on_scanned(summary: ScanSummary) -> None:
            self.workflows = summary.workflows

            if summary.detected_traits:
                self.old_traits_edit.setPlainText(summary.detected_traits)
            if summary.detected_lora:
                self.old_lora_edit.setText(summary.detected_lora)
                self.lora_strength_spin.setValue(summary.detected_lora_strength)

            if summary.detected_bra_color in ("black", "white"):
                self.detected_bra_color = summary.detected_bra_color

            short_traits = (
                summary.detected_traits[:24] + "…"
                if len(summary.detected_traits) > 24
                else summary.detected_traits
            )
            short_lora = (
                summary.detected_lora[:22] + "…"
                if len(summary.detected_lora) > 22
                else summary.detected_lora
            )
            color_map = {"black": "黑", "white": "白", "nude": "全裸", "unknown": "?"}
            self.detected_summary_lbl.setText(
                f"目前：{short_traits or '無'}  ·  {short_lora or '無'}  ·  {color_map.get(summary.detected_bra_color, '?')}"
            )

            is_png = summary.source_kind == "png"
            self.export_json_btn.setVisible(is_png)
            self.match_names_btn.setVisible(is_png)

            self.nodes_tab.populate(summary)
            self._populate_workflow_list()

            if summary.errors:
                QMessageBox.warning(
                    self,
                    "部分檔案解析失敗",
                    f"有 {len(summary.errors)} 個檔案讀取失敗，詳細請查看執行日誌。\n"
                    + "\n".join(summary.errors[:5]),
                )

        self._run_async("掃描中...", lambda: scan_workflows_folder(folder), _on_scanned)

    def _match_png_filenames(self) -> None:
        if not self.workflows:
            return
        start = self.config.last_workflow_dir or str(Path.home())
        ref_dir = QFileDialog.getExistingDirectory(
            self, "選擇用來比對原檔名的 .json 工作流資料夾", start
        )
        if not ref_dir:
            return

        def _do_match():
            return match_filenames_from_reference(self.workflows, Path(ref_dir))

        def _on_matched(res) -> None:
            matched, total = res
            self._populate_workflow_list()
            QMessageBox.information(
                self,
                "檔名比對完成",
                f"成功比對並還原 {matched} / {total} 個檔案的原檔名！\n"
                "之後點擊「匯出 JSON」、「批量套用」或「產出 6 種服裝」都會使用還原後的檔名。",
            )

        self._run_async("比對檔名中...", _do_match, _on_matched)

    def _export_png_workflows(self) -> None:
        if not self.workflows:
            return
        start = self.out_dir_edit.text().strip() or self.config.last_workflow_dir or str(Path.home())
        out_dir = QFileDialog.getExistingDirectory(self, "選擇要匯出 .json 的資料夾", start)
        if not out_dir:
            return

        def _on_exported(res) -> None:
            msg = f"已匯出 {res.updated_files} / {res.total_files} 個 .json 工作流至：\n{out_dir}"
            if res.skipped_errors:
                msg += f"\n\n略過 {len(res.skipped_errors)} 個檔案（詳見執行日誌）"
            QMessageBox.information(self, "匯出完成", msg)

        self._run_async(
            "匯出 JSON 中...",
            lambda: export_workflows_from_images(self.workflows, Path(out_dir)),
            _on_exported,
        )

    def _on_left_tab_changed(self, tab_key: str) -> None:
        self.left_stack.setCurrentIndex(0 if tab_key == "character" else 1)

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
            f"已儲存 {len(self.excluded_extra)} 個排除項目。",
        )

    def _update_wf_count_badge(self) -> None:
        total = len(self.workflows)
        excluded = sum(1 for w in self.workflows if w.filename in self.excluded_extra)
        applied = total - excluded
        self.wf_count_badge.setText(f"{applied} / {total}")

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
        strength = self.lora_strength_spin.value() if self.override_strength_cb.isChecked() else None
        clothing_weight = (
            self.clothing_weight_spin.value() if self.clothing_weight_cb.isChecked() else None
        )

        return BatchOptions(
            old_traits=self.old_traits_edit.toPlainText().strip(),
            new_traits=self.new_traits_edit.toPlainText().strip(),
            old_lora=self.old_lora_edit.text().strip(),
            new_lora=self.new_lora_edit.text().strip(),
            lora_strength=strength,
            node_overrides=self.nodes_tab.get_overrides(),
            clothing_color=self.clothing_color_selector.value(),
            extra_clothing=self.extra_clothing_selector.value(),
            expression=self.expression_selector.value(),
            add_bare_shoulders=self.bare_shoulders_cb.isChecked(),
            clothing_weight=clothing_weight,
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

    def _run_batch(self) -> None:
        if not self.workflows:
            QMessageBox.information(self, "提示", "請先選擇工作流資料夾。")
            return

        options = self._build_options()
        if options.output_mode == "new_folder" and not options.output_dir:
            QMessageBox.warning(self, "缺少輸出資料夾", "請指定輸出資料夾，或勾選覆寫原檔。")
            return

        if options.output_mode == "overwrite":
            reply = QMessageBox.question(
                self,
                "確認覆寫",
                f"即將更新 {len(self.workflows)} 個工作流（原檔備份至 _backup）。確定繼續？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self.config.excluded_extra_workflows = sorted(self.excluded_extra)
        if options.output_dir:
            self.config.last_output_dir = str(options.output_dir)
        save_config(self.config)

        workflows_snap = list(self.workflows)

        def _on_done(result) -> None:
            msg = f"已更新 {result.updated_files} / {result.total_files} 個工作流"
            if options.output_mode == "new_folder" and options.output_dir:
                msg += f"\n輸出：{options.output_dir}"
            else:
                msg += "\n原檔已備份至 _backup"
            if result.skipped_errors:
                msg += f"\n錯誤：{len(result.skipped_errors)} 個（詳見執行日誌）"
            QMessageBox.information(self, "完成", msg)
            if options.output_mode == "overwrite":
                self._reload_current_folder()

        self._run_async(
            "批量處理中...",
            lambda: execute_batch(workflows_snap, options),
            _on_done,
        )

    def _run_outfit_pack(self) -> None:
        if not self.workflows:
            QMessageBox.information(self, "提示", "請先選擇工作流資料夾。")
            return

        out_dir_text = self.out_dir_edit.text().strip()
        if not out_dir_text or self.overwrite_cb.isChecked():
            start = self.config.last_workflow_dir or str(Path.home())
            picked = QFileDialog.getExistingDirectory(self, "選擇 6 種服裝輸出根目錄", start)
            if not picked:
                return
            out_dir_text = picked
            if not self.overwrite_cb.isChecked():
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

        workflows_snap = list(self.workflows)

        def _on_done(pack_res) -> None:
            lines = [
                f"• {name}：{res.updated_files}/{res.total_files}"
                for name, res in pack_res.folder_results.items()
            ]
            QMessageBox.information(
                self,
                "6 種服裝產出完成",
                f"輸出位置：{pack_res.base_output_dir}\n"
                f"內衣：{bra_color} ｜ 絲襪：{extra_color}\n\n"
                + "\n".join(lines),
            )

        self._run_async(
            "產出 6 種服裝中...",
            lambda: execute_outfit_pack(
                workflows_snap,
                options,
                base_out_dir,
                bra_color=bra_color,
                extra_color=extra_color,
            ),
            _on_done,
        )

    def _open_log_viewer(self) -> None:
        dlg = LogViewerDialog(self)
        dlg.exec()
