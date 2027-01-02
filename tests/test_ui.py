"""Offscreen GUI tests (PySide6)."""

from __future__ import annotations

import os
import shutil
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from docx import Document
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QWidget,
)

from wfp.config import DEFAULT_CONFIG
from wfp.engine.core import WordProcessor
from wfp.platform import config_store as config_store_module
from wfp.platform import templates as template_store
from wfp.ui import main_window as mw_module
from wfp.ui.app import create_app
from wfp.ui.app_log import app_log
from wfp.ui.help_text import SEPARATOR_TEXT, build_help_text
from wfp.ui.main_window import MainWindow


INITIAL_UI_CONFIG = dict(DEFAULT_CONFIG)
INITIAL_UI_CONFIG["margin_top"] = 2.9


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = create_app([])
    return app


@pytest.fixture(scope="module")
def ui_home(tmp_path_factory):
    """共享的用户数据目录（.icewords）。

    主窗口整个模块只构造一次（构造约 0.5s/次 × 60+ 用例太慢），
    用例之间靠 ``_reset_shared_window`` 重置状态来隔离。
    """
    hs_dir = tmp_path_factory.mktemp(".icewords")
    mp = pytest.MonkeyPatch()
    mp.setattr(config_store_module, "user_config_path", lambda: hs_dir / "config.json")
    mp.setattr(config_store_module, "ui_prefs_path", lambda: hs_dir / "ui.json")
    mp.setattr(config_store_module, "app_home_dir", lambda: hs_dir)
    mp.setattr(config_store_module, "default_output_dir", lambda: hs_dir / "Downloads")
    mp.setattr(
        mw_module, "load_initial_config", lambda: (dict(INITIAL_UI_CONFIG), "测试配置")
    )
    try:
        yield hs_dir
    finally:
        mp.undo()


def _dispose_window(win, qapp) -> None:
    win.close()
    win.deleteLater()
    # 测试里没有真正的事件循环，deleteLater 投递的 DeferredDelete 需要手动冲刷，
    # 否则旧窗口会残留在 topLevelWidgets() 里，拖累后续每次 apply_theme 的
    # _polish_windows（耗时随用例数增长）
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture(scope="module")
def window(qapp, ui_home):
    # 固定初始主题，避免模块级 qapp 读到真实用户配置里的主题
    from wfp.ui.theme import apply_theme

    apply_theme(qapp, "light_snow")
    app_log.clear()
    win = MainWindow()
    yield win
    _dispose_window(win, qapp)


@pytest.fixture
def fresh_window(qapp, ui_home):
    """需要“全新主窗口”的个别用例（会关闭窗口或注册额外模块页）。"""
    from wfp.ui.theme import apply_theme

    apply_theme(qapp, "light_snow")
    app_log.clear()
    win = MainWindow()
    yield win
    _dispose_window(win, qapp)


def _reset_shared_window(win, qapp, ui_home) -> None:
    """把一个用例折腾过的共享窗口恢复到初始状态。"""
    # 1) 关闭并销毁上一用例遗留的对话框/额外窗口（SettingsDialog、临时 MainWindow 等）
    for widget in list(QApplication.topLevelWidgets()):
        if widget is win:
            continue
        if isinstance(widget, (QDialog, QMainWindow)):
            widget.close()
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()

    # 2) 清空共享数据目录（配置 / 界面偏好 / 模板 / 输出）
    win.panel._autosave_timer.stop()
    for name in ("config.json", "ui.json"):
        (ui_home / name).unlink(missing_ok=True)
    for name in ("template", "Downloads"):
        shutil.rmtree(ui_home / name, ignore_errors=True)

    # 3) 主题恢复默认（未被切走时跳过，避免每次无谓 re-polish）
    if win._current_theme_id() != "light_snow":
        win._apply_theme_id("light_snow")

    # 4) 导航栏展开、页面回到排版模块
    win.nav_sidebar.set_collapsed(False, emit=False)
    win.nav_sidebar.set_current("layout", emit=True)

    # 5) 参数面板恢复初始配置、所有分区展开、模板下拉刷新
    win.panel.apply_config(INITIAL_UI_CONFIG)
    for section in win.panel.sections:
        section.set_expanded(True)
    win.panel._sync_toggle_sections_button()
    win.panel.refresh_templates()
    win.panel.config_status_label.setFullText(
        f"参数修改自动保存至：{config_store_module.user_config_path()}"
    )

    # 6) 文件列表 / 文本 / 标签页 / 进度 / 输出目录
    win.file_list.clear()
    win.text_input.clear()
    win.tab_file_btn.setChecked(True)
    win._update_list_placeholder()
    win._session_output_dir = None
    win._refresh_output_dir_label()
    win.is_processing = False
    win.worker = None
    win.start_btn.setEnabled(True)
    win.start_btn.setText("开始处理")
    win._set_progress(0, "就绪")

    # 7) 日志
    win._clear_log()
    app_log.clear()


@pytest.fixture(autouse=True)
def _isolate_shared_window(request, qapp, ui_home):
    """每个用例开始前重置共享窗口与共享数据目录，保证用例互不影响。"""
    _reset_shared_window(request.getfixturevalue("window"), qapp, ui_home)
    yield


def _wait_until(predicate, timeout=20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        QApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return False


class TestConfigPanel:
    def test_initial_state_reflects_config(self, window):
        cfg = window.panel.collect_config()
        assert list(cfg.keys()) == list(DEFAULT_CONFIG.keys())
        assert len(cfg) == 48
        assert cfg["margin_top"] == pytest.approx(2.9)
        assert cfg["use_custom_english_font"] is False
        assert cfg["enable_table_formatting"] is False
        assert cfg["enable_attachment_formatting"] is True
        # dependent widgets disabled
        assert window.panel.entries["english_font"].isEnabled() is False
        assert window.panel.entries["attachment_font"].isEnabled() is True
        assert window.panel.checks["table_auto_col_width"].isEnabled() is False

    def test_dependent_toggles(self, window):
        panel = window.panel
        panel.checks["use_custom_english_font"].setChecked(True)
        assert panel.entries["english_font"].isEnabled() is True
        panel.checks["use_custom_english_font"].setChecked(False)
        assert panel.entries["english_font"].isEnabled() is False

        panel.checks["enable_attachment_formatting"].setChecked(False)
        assert panel.entries["attachment_font"].isEnabled() is False
        assert panel.entries["attachment_size"].isEnabled() is False
        panel.checks["enable_attachment_formatting"].setChecked(True)
        assert panel.entries["attachment_font"].isEnabled() is True

        panel.checks["enable_table_formatting"].setChecked(True)
        assert panel.checks["table_auto_col_width"].isEnabled() is True
        assert panel.entries["table_font"].isEnabled() is True
        panel.checks["enable_table_formatting"].setChecked(False)
        assert panel.entries["table_font"].isEnabled() is False

    def test_collect_parses_values_and_sizes(self, window):
        panel = window.panel
        panel.entries["margin_top"].setText("2.5")
        panel.entries["table_width_percent"].setText("80")
        panel.entries["table_font"].setEditText("黑体")
        panel.entries["h1_size"].setEditText("二号 (22pt)")
        panel.entries["body_size"].setEditText("17.5")
        panel.entries["title_font"].setEditText("华文中宋")
        panel.checks["normalize_punctuation"].setChecked(True)
        cfg = panel.collect_config()
        assert cfg["margin_top"] == pytest.approx(2.5)
        assert isinstance(cfg["margin_top"], float)
        assert cfg["table_width_percent"] == 80 and isinstance(cfg["table_width_percent"], int)
        assert cfg["table_font"] == "黑体"
        assert cfg["h1_size"] == pytest.approx(22.0)
        assert cfg["body_size"] == pytest.approx(17.5)
        assert cfg["title_font"] == "华文中宋"
        assert cfg["normalize_punctuation"] is True

    def test_empty_value_falls_back_to_default(self, window):
        window.panel.entries["page_number_font"].setEditText("")
        cfg = window.panel.collect_config()
        assert cfg["page_number_font"] == DEFAULT_CONFIG["page_number_font"]

    def test_apply_legacy_config_and_separator_guard(self, window):
        panel = window.panel
        panel.apply_config(
            {
                "use_times_new_roman": True,
                "remove_blank_lines": False,
                "margin_left": 3.0,
                "title_font": "华文中宋",
            }
        )
        cfg = panel.collect_config()
        assert cfg["use_custom_english_font"] is True
        assert cfg["english_font"] == "Times New Roman"
        assert cfg["blank_line_mode"] == "保留单个空行，多个空行保留至1个空行"
        assert cfg["margin_left"] == pytest.approx(3.0)
        assert cfg["title_font"] == "华文中宋"
        assert panel.entries["english_font"].isEnabled() is True

        combo = panel.entries["title_font"]
        combo.setEditText(SEPARATOR_TEXT)
        assert combo.currentText() == "华文中宋"

    def test_reset_defaults(self, window):
        panel = window.panel
        panel.entries["margin_top"].setText("9.9")
        panel.checks["enable_table_formatting"].setChecked(True)
        panel.reset_defaults()
        cfg = panel.collect_config()
        assert cfg == DEFAULT_CONFIG
        assert "已恢复内置默认配置" in app_log.text()
        assert "已恢复内置默认配置" not in window.log_view.toPlainText()


class TestFileList:
    def test_add_dedupe_remove_clear(self, window, tmp_path):
        folder = tmp_path / "folder"
        nested = folder / "nested"
        nested.mkdir(parents=True)
        f1 = tmp_path / "a.txt"
        f2 = tmp_path / "b.md"
        f3 = nested / "c.docx"
        bad = tmp_path / "bad.pdf"
        for f in (f1, f2, f3, bad):
            f.write_text("x", encoding="utf-8")

        window._add_paths([str(f1), str(f1), str(f2), str(folder), str(bad)])
        items = [window._row_file_path(i) for i in range(window.file_list.count())]
        assert sorted(items) == sorted([str(f1), str(f2), str(f3)])
        # 表格第一列显示文件名（完整路径存 role/tooltip）
        assert {window.file_list.item(i).text() for i in range(window.file_list.count())} == {"a.txt", "b.md", "c.docx"}
        assert window.count_chip.text() == "3 个文件"

        # duplicates across calls are ignored
        window._add_paths([str(f2)])
        assert window.file_list.count() == 3

        window.file_list.item(0).setSelected(True)
        window._remove_files()
        assert window.file_list.count() == 2

        window._clear_list()
        assert window.file_list.count() == 0
        assert window.count_chip.text() == "0 个文件"

    def test_large_folder_confirmation_declined(self, window, tmp_path, monkeypatch):
        folder = tmp_path / "big"
        folder.mkdir()
        for i in range(3):
            (folder / f"f{i}.txt").write_text("x", encoding="utf-8")
        monkeypatch.setattr(mw_module, "LARGE_FOLDER_FILE_CONFIRM_THRESHOLD", 2)
        asked = []

        def fake_question(*args, **kwargs):
            asked.append(args)
            return QMessageBox.StandardButton.No

        monkeypatch.setattr(QMessageBox, "question", staticmethod(fake_question))
        window._add_paths([str(folder)])
        assert asked, "confirmation dialog should be shown"
        assert window.file_list.count() == 0
        assert "已跳过文件夹" in window.log_view.toPlainText()

    def test_large_folder_confirmation_accepted(self, window, tmp_path, monkeypatch):
        folder = tmp_path / "big2"
        folder.mkdir()
        for i in range(3):
            (folder / f"f{i}.txt").write_text("x", encoding="utf-8")
        monkeypatch.setattr(mw_module, "LARGE_FOLDER_FILE_CONFIRM_THRESHOLD", 2)
        monkeypatch.setattr(
            QMessageBox,
            "question",
            staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
        )
        window._add_paths([str(folder)])
        assert window.file_list.count() == 3


class TestProcessingFlows:
    def test_empty_file_list_warns(self, window, monkeypatch):
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda *a, **k: warnings.append(a))
        )
        window._start_processing()
        assert warnings and "文件列表为空" in warnings[0][2]
        assert window.is_processing is False

    def test_cancel_warning_dialog_logs_and_returns(self, window, tmp_path, monkeypatch):
        src = tmp_path / "a.txt"
        src.write_text("标题\n正文", encoding="utf-8")
        window._add_paths([str(src)])
        monkeypatch.setattr(mw_module, "should_confirm_processing", lambda *a, **k: True)
        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Cancel)
        )
        window._start_processing()
        assert window.is_processing is False
        assert "用户已取消操作" in window.log_view.toPlainText()

    def test_no_confirmation_when_word_not_invoked(self, window, tmp_path, monkeypatch):
        src = tmp_path / "a.txt"
        src.write_text("标题\n\n一、总体要求\n\n这是正文内容。", encoding="utf-8")
        window._add_paths([str(src)])
        asked = []

        def fake_question(*args, **kwargs):
            asked.append(args)
            return QMessageBox.StandardButton.Cancel

        monkeypatch.setattr(QMessageBox, "question", staticmethod(fake_question))
        for name in ("information", "warning", "critical"):
            monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: None))
        window._start_processing()
        assert _wait_until(lambda: not window.is_processing), "worker did not finish in time"
        assert not asked, "word not invoked, pre-processing confirmation must not be shown"

    def test_direct_text_full_flow(self, window, ui_home, monkeypatch):
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: infos.append(("ERR",) + a)))

        def forbid_dialog(*args, **kwargs):
            raise AssertionError("conversion must not open output file dialogs")

        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(forbid_dialog))
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(forbid_dialog))
        out_path = ui_home / "Downloads" / "formatted_document.docx"
        window.tab_text_btn.setChecked(True)
        assert window.stack.currentIndex() == 1
        window.text_input.setPlainText("测试标题\n\n一、总体要求\n\n这是正文内容。")
        window._start_processing()
        assert _wait_until(lambda: not window.is_processing), "worker did not finish in time"
        assert out_path.exists()
        log_text = window.log_view.toPlainText()
        assert "输出目录" in log_text and "输出文件" in log_text
        doc = Document(out_path)
        texts = [p.text for p in doc.paragraphs]
        assert texts[0] == "测试标题"
        assert "一、总体要求" in texts
        assert window.start_btn.isEnabled() is True
        assert window.start_btn.text() == "开始处理"
        assert window.progress_bar.value() == 100
        assert any("文档排版成功" in str(info) for info in infos)

        # A second text run must not overwrite the first output file.
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        window._start_processing()
        assert _wait_until(lambda: not window.is_processing), "second worker did not finish in time"
        assert (out_path.parent / "formatted_document_1.docx").exists()

    def test_batch_files_flow(self, window, ui_home, tmp_path, monkeypatch):
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: infos.append(("ERR",) + a)))

        def forbid_dialog(*args, **kwargs):
            raise AssertionError("conversion must not open output file dialogs")

        monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(forbid_dialog))
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(forbid_dialog))
        out_dir = ui_home / "Downloads"
        f1 = tmp_path / "one.txt"
        f1.write_text("通知\n\n正文一", encoding="utf-8")
        f2 = tmp_path / "two.md"
        f2.write_text("# 方案\n\n**正文二**", encoding="utf-8")
        window._add_paths([str(f1), str(f2)])
        window._start_processing()
        assert _wait_until(lambda: not window.is_processing), "worker did not finish in time"
        assert (out_dir / "one_formatted.docx").exists()
        assert (out_dir / "two_formatted.docx").exists()
        log_text = window.log_view.toPlainText()
        assert "批量处理完成" in log_text
        assert "成功: 2个" in log_text
        assert any("批量处理完成" in str(info) for info in infos)
        assert window.progress_bar.value() == 100

        # Running the same batch again must append numeric suffixes, never overwrite.
        first_bytes = (out_dir / "one_formatted.docx").read_bytes()
        window._start_processing()
        assert _wait_until(lambda: not window.is_processing), "second batch did not finish in time"
        assert (out_dir / "one_formatted_1.docx").exists()
        assert (out_dir / "two_formatted_1.docx").exists()
        assert (out_dir / "one_formatted.docx").read_bytes() == first_bytes

    def test_unique_output_path_increments_suffix(self, tmp_path):
        from wfp.platform.paths import unique_output_path

        assert unique_output_path(tmp_path, "demo_formatted").name == "demo_formatted.docx"
        (tmp_path / "demo_formatted.docx").write_text("a", encoding="utf-8")
        assert unique_output_path(tmp_path, "demo_formatted").name == "demo_formatted_1.docx"
        (tmp_path / "demo_formatted_1.docx").write_text("b", encoding="utf-8")
        assert unique_output_path(tmp_path, "demo_formatted").name == "demo_formatted_2.docx"

    def test_formatted_output_stem_never_doubles_suffix(self):
        from wfp.platform.paths import formatted_output_stem

        assert formatted_output_stem("demo") == "demo_formatted"
        assert formatted_output_stem("demo_formatted") == "demo_formatted"
        assert formatted_output_stem("demo_formatted_1") == "demo_formatted"
        assert formatted_output_stem("demo_formatted_formatted") == "demo_formatted"
        assert formatted_output_stem("demo_FORMATTED") == "demo_formatted"
        assert formatted_output_stem("demo_final") == "demo_final_formatted"

    def test_reprocessing_formatted_file_keeps_single_suffix(self, window, ui_home, tmp_path, monkeypatch):
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: None))
        source = tmp_path / "demo_formatted.txt"
        source.write_text("标题\n\n正文内容", encoding="utf-8")
        window._add_paths([str(source)])
        window._start_processing()
        assert _wait_until(lambda: not window.is_processing), "worker did not finish in time"
        out_dir = ui_home / "Downloads"
        assert (out_dir / "demo_formatted.docx").exists()
        assert not (out_dir / "demo_formatted_formatted.docx").exists()
        from wfp.ui.widgets import FILE_OUTPUT_ROLE, file_detail_text

        item = window.file_list.item(0, 0)
        output = str(item.data(FILE_OUTPUT_ROLE) or "")
        assert os.path.basename(output) == "demo_formatted.docx"
        assert file_detail_text("success", str(source), output, "") == "输出 · demo_formatted.docx"

    def test_session_output_dir_override(self, window, tmp_path, monkeypatch):
        custom_dir = tmp_path / "session_out"
        custom_dir.mkdir()
        monkeypatch.setattr(
            QFileDialog,
            "getExistingDirectory",
            staticmethod(lambda *a, **k: str(custom_dir)),
        )
        window.change_output_btn.click()
        assert "（临时）" in window.output_dir_label.fullText()
        assert str(custom_dir) in window.output_dir_label.fullText()

        def forbid_dialog(*args, **kwargs):
            raise AssertionError("conversion must not open output file dialogs")

        monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(forbid_dialog))
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(forbid_dialog))
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: None))

        src = tmp_path / "note.txt"
        src.write_text("通知\n\n正文", encoding="utf-8")
        window._add_paths([str(src)])
        window._start_processing()
        assert _wait_until(lambda: not window.is_processing), "worker did not finish in time"
        assert (custom_dir / "note_formatted.docx").exists()

        # Saving a persistent output dir in settings clears the session override.
        window._session_output_dir = custom_dir
        window._on_output_dir_setting_changed()
        assert "（临时）" not in window.output_dir_label.fullText()

    def test_unusable_output_dir_reports_error(self, window, tmp_path, monkeypatch):
        blocker = tmp_path / "not_a_dir"
        blocker.write_text("file", encoding="utf-8")
        window._session_output_dir = blocker
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        errors = []
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: errors.append(a)))
        window.tab_text_btn.setChecked(True)
        window.text_input.setPlainText("标题\n\n正文")
        window._start_processing()
        assert window.is_processing is False
        assert errors and "输出目录不可用" in errors[0][1]

    def test_help_text_build(self):
        text = build_help_text()
        assert "使用说明" in text and "智能识别规则详解" in text and "字体说明" in text


class TestProcessingConfirmationRules:
    def test_only_when_word_would_be_invoked(self, monkeypatch):
        from wfp.ui import help_text as help_module

        monkeypatch.setattr(help_module, "IS_WINDOWS", True)
        monkeypatch.setattr(help_module, "com_available", lambda: True)
        assert help_module.should_confirm_processing(["a.doc"]) is True
        assert help_module.should_confirm_processing(["a.wps"]) is True
        assert help_module.should_confirm_processing(["a.docx", "b.doc"]) is True
        assert help_module.should_confirm_processing(["a.docx"]) is False
        assert help_module.should_confirm_processing(["a.txt", "b.md"]) is False
        assert help_module.should_confirm_processing(["a.doc"], text_mode=True) is False
        assert help_module.should_confirm_processing([]) is False

        monkeypatch.setattr(help_module, "com_available", lambda: False)
        assert help_module.should_confirm_processing(["a.doc"]) is False

        monkeypatch.setattr(help_module, "com_available", lambda: True)
        monkeypatch.setattr(help_module, "IS_WINDOWS", False)
        assert help_module.should_confirm_processing(["a.doc"]) is False


class TestAutoSaveConfig:
    def test_no_save_as_buttons_remain(self, window):
        panel = window.panel
        assert not hasattr(panel, "load_config")
        assert not hasattr(panel, "save_config")
        assert not hasattr(panel, "save_default_config")
        assert panel.reset_defaults_btn.text() == "恢复内置默认"
        assert "自动保存" in panel.config_status_label.fullText()

    def test_edit_autosaves_to_fixed_config_path(self, window, ui_home):
        cfg_path = ui_home / "config.json"
        assert not cfg_path.exists()
        window.panel.entries["margin_top"].setText("2.35")
        assert _wait_until(lambda: cfg_path.exists(), timeout=3.0)
        saved = __import__("json").loads(cfg_path.read_text(encoding="utf-8"))
        assert saved["margin_top"] == pytest.approx(2.35)
        assert str(cfg_path) in window.panel.config_status_label.fullText()

    def test_checkbox_and_combo_changes_autosave(self, window, ui_home):
        cfg_path = ui_home / "config.json"
        window.panel.checks["enable_table_formatting"].setChecked(True)
        assert _wait_until(lambda: cfg_path.exists(), timeout=3.0)
        saved = __import__("json").loads(cfg_path.read_text(encoding="utf-8"))
        assert saved["enable_table_formatting"] is True

        panel = window.panel
        idx = panel.entries["page_number_align"].findText("居中")
        panel.entries["page_number_align"].setCurrentIndex(idx)
        panel.entries["title_font"].setEditText("华文中宋")
        panel.flush_autosave()
        saved = __import__("json").loads(cfg_path.read_text(encoding="utf-8"))
        assert saved["page_number_align"] == "居中"
        assert saved["title_font"] == "华文中宋"

    def test_reset_defaults_autosaves_defaults(self, window, ui_home):
        cfg_path = ui_home / "config.json"
        window.panel.entries["margin_top"].setText("9.9")
        window.panel.flush_autosave()
        assert __import__("json").loads(cfg_path.read_text(encoding="utf-8"))["margin_top"] == pytest.approx(9.9)
        window.panel.reset_defaults()
        window.panel.flush_autosave()
        saved = __import__("json").loads(cfg_path.read_text(encoding="utf-8"))
        assert saved == {k: DEFAULT_CONFIG[k] for k in DEFAULT_CONFIG}

    def test_close_flushes_pending_autosave(self, fresh_window, ui_home):
        window = fresh_window
        cfg_path = ui_home / "config.json"
        window.panel.entries["margin_left"].setText("3.15")
        assert window.panel._autosave_timer.isActive()
        window.close()
        assert not window.panel._autosave_timer.isActive()
        assert cfg_path.exists()
        saved = __import__("json").loads(cfg_path.read_text(encoding="utf-8"))
        assert saved["margin_left"] == pytest.approx(3.15)



class TestSvgLogo:
    def test_svg_asset_and_render(self, qapp):
        from PySide6.QtGui import QPixmap
        from wfp.ui.theme import asset_path, render_svg_pixmap

        svg_path = asset_path("app_icon.svg")
        assert os.path.isfile(svg_path)
        assert "<svg" in open(svg_path, encoding="utf-8").read(300)

        pixmap = render_svg_pixmap("app_icon.svg", 30, 30, 2.0)
        assert isinstance(pixmap, QPixmap) and not pixmap.isNull()
        assert pixmap.width() == 60 and pixmap.height() == 60
        assert pixmap.devicePixelRatio() == pytest.approx(2.0)
        assert pixmap.toImage().pixelColor(30, 30).alpha() > 0

    def test_top_bar_hides_logo_title_and_version(self, window):
        from PySide6.QtWidgets import QLabel

        # 顶栏不再显示应用 Logo、产品名称与版本号
        assert window.findChild(QLabel, "AppLogo") is None
        assert window.findChild(QLabel, "AppTitle") is None
        assert window.findChild(QLabel, "VersionChip") is None
        assert not hasattr(window, "app_logo_label")
        assert window.top_bar.findChildren(QLabel) == []

    def test_app_logo_follows_theme_primary(self, window, qapp):
        from PySide6.QtGui import QColor, QImage

        from wfp.ui.theme import (
            ASSETS_DIR,
            app_logo_color_map,
            render_app_logo,
            tokens_for,
        )
        from wfp.ui.theme_presets import THEME_SPECS

        svg = (ASSETS_DIR / "app_logo.svg").read_text(encoding="utf-8")
        assert "#111111" in svg and "#222222" in svg and "#333333" in svg
        assert "app_icon.svg" not in svg

        def _solid_names(pixmap):
            image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
            return {
                QColor(image.pixel(x, y)).name().lower()
                for x in range(image.width())
                for y in range(image.height())
                if QColor.fromRgba(image.pixel(x, y)).alpha() >= 250
            }

        primaries = []
        for spec in THEME_SPECS:
            tid = spec["id"]
            pixmap = render_app_logo(44, 2.0, tid)
            assert not pixmap.isNull()
            primary = QColor(tokens_for(tid)["primary"]).name().lower()
            primaries.append(primary)
            assert primary in _solid_names(pixmap), tid
            assert app_logo_color_map(tid)["#111111"].lower() == primary
            # 白色文档与白圈始终保持白色
            assert "#ffffff" in _solid_names(pixmap)
        assert len(set(primaries)) == len(THEME_SPECS)

    def test_settings_button_uses_tinted_svg_gear(self, window):
        from wfp.ui.theme import asset_path, render_svg_pixmap

        assert os.path.isfile(asset_path("settings.svg"))
        pixmap = render_svg_pixmap("settings.svg", 20, 20, 1.0, color="#FF0000")
        image = pixmap.toImage()
        opaque = [
            image.pixelColor(x, y)
            for x in range(image.width())
            for y in range(image.height())
            if image.pixelColor(x, y).alpha() > 200
        ]
        assert opaque
        assert all(c.red() > 200 and c.green() < 60 and c.blue() < 60 for c in opaque)

        def icon_colors():
            pm = window.settings_btn.icon().pixmap(20, 20)
            img = pm.toImage()
            return {
                img.pixelColor(x, y).name()
                for x in range(img.width())
                for y in range(img.height())
                if img.pixelColor(x, y).alpha() > 200
            }

        window._apply_theme_mode("light")
        light_colors = icon_colors()
        assert light_colors
        window._apply_theme_mode("dark")
        dark_colors = icon_colors()
        assert dark_colors
        assert light_colors != dark_colors
        window._apply_theme_mode("light")

    def test_top_bar_github_button_opens_repo(self, window, monkeypatch):
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QColor, QDesktopServices, QIcon, QImage

        from wfp.ui.theme import ASSETS_DIR, render_svg_pixmap, tokens_for
        from wfp.version import PROJECT_URL

        svg = (ASSETS_DIR / "github.svg").read_text(encoding="utf-8")
        assert "<svg" in svg and 'fill="#000000"' in svg

        button = window.github_btn
        assert button.parentWidget() is window.top_bar
        assert button.objectName() == "IconButton"
        assert (button.width(), button.height()) == (32, 32)
        assert not button.icon().isNull()
        assert "GitHub" in button.toolTip()
        assert "GitHub" in button.accessibleName()

        layout = window.top_bar.layout()
        assert (
            layout.indexOf(window.theme_btn)
            < layout.indexOf(button)
            < layout.indexOf(window.settings_btn)
        )

        # 图标使用主题文字色渲染，悬停使用主题主色
        window._refresh_github_icon("dark_ink")
        normal = button.icon().pixmap(QSize(20, 20), QIcon.Mode.Normal, QIcon.State.Off)
        image = normal.toImage().convertToFormat(QImage.Format.Format_ARGB32)

        def opaque_colors(img):
            return [
                QColor.fromRgba(img.pixel(x, y))
                for x in range(img.width())
                for y in range(img.height())
                if QColor.fromRgba(img.pixel(x, y)).alpha() >= 250
            ]

        def close_to(color, hex_color, tolerance=2):
            target = QColor(hex_color)
            return max(
                abs(color.red() - target.red()),
                abs(color.green() - target.green()),
                abs(color.blue() - target.blue()),
            ) <= tolerance

        # 主体像素精确等于主题文字色；抗锯齿/预乘像素在不同架构（x86_64 与
        # arm64）上的取整可能差 1 个色阶，这里对边缘像素留极小容差。
        normal_colors = opaque_colors(image)
        expected_text = tokens_for("dark_ink")["text_label"]
        assert normal_colors
        assert any(color.name().lower() == expected_text.lower() for color in normal_colors)
        assert all(close_to(color, expected_text) for color in normal_colors)

        hover = render_svg_pixmap("github.svg", 20, 20, 1.0, color=tokens_for("dark_ink")["text_strong"])
        hover_image = hover.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        hover_colors = opaque_colors(hover_image)
        expected_hover = tokens_for("dark_ink")["text_strong"]
        assert hover_colors
        assert any(close_to(color, expected_hover) for color in hover_colors)
        window._refresh_github_icon()

        opened = []
        monkeypatch.setattr(
            QDesktopServices,
            "openUrl",
            staticmethod(lambda url: opened.append(url.toString()) or True),
        )
        button.click()
        assert opened == [PROJECT_URL]


class TestTemplateBar:
    def test_initial_placeholder_and_save_creates_file(self, window, ui_home, monkeypatch):
        panel = window.panel
        assert panel.template_combo.currentIndex() == 0
        assert panel.template_combo.currentData() is None
        assert panel.template_combo.itemText(0) == "选择配置模板…"
        assert panel.save_template_btn.text() == "新建模板"

        panel.entries["margin_top"].setText("2.45")
        panel.checks["enable_table_formatting"].setChecked(True)
        monkeypatch.setattr(
            QInputDialog,
            "getText",
            staticmethod(lambda *a, **k: (_ for _ in ()).throw(AssertionError("新建模板不应弹名称输入框"))),
        )
        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        panel.save_template_btn.click()

        tpl_file = ui_home / "template" / "我的模板.json"
        assert tpl_file.is_file()
        saved = __import__("json").loads(tpl_file.read_text(encoding="utf-8"))
        assert saved["margin_top"] == pytest.approx(2.45)
        assert saved["enable_table_formatting"] is True
        assert panel.template_combo.currentData() == "我的模板"
        assert panel.save_template_btn.text() == "保存模板"
        assert infos == []
        assert "已保存配置模板" in app_log.text()
        assert "已保存配置模板" not in window.log_view.toPlainText()

    def test_save_button_updates_selected_template_without_dialog(self, window, tmp_path, monkeypatch):
        panel = window.panel
        template_store.save_template("方案甲", {**DEFAULT_CONFIG, "margin_top": 2.0})
        template_store.save_template("方案乙", {**DEFAULT_CONFIG, "margin_top": 3.0})
        panel.refresh_templates()
        idx = panel.template_combo.findData("方案甲")
        panel.template_combo.setCurrentIndex(idx)
        assert panel.save_template_btn.text() == "保存模板"
        assert panel.collect_config()["margin_top"] == pytest.approx(2.0)

        # 主界面修改参数后点击保存：直接更新当前选中的模板，不弹输入框
        panel.entries["margin_top"].setText("1.55")
        panel.checks["normalize_punctuation"].setChecked(True)
        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        monkeypatch.setattr(
            QInputDialog,
            "getText",
            staticmethod(lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应弹出命名对话框"))),
        )
        panel.save_template_btn.click()
        saved = template_store.load_template("方案甲")
        assert saved["margin_top"] == pytest.approx(1.55)
        assert saved["normalize_punctuation"] is True
        assert template_store.load_template("方案乙")["margin_top"] == pytest.approx(3.0)
        assert infos and "已更新配置模板" in infos[-1][2]
        assert "已更新配置模板" in app_log.text()

        # 切回占位项后按钮恢复为新建模板
        panel.template_combo.setCurrentIndex(0)
        assert panel.save_template_btn.text() == "新建模板"

    def test_new_template_then_rename_via_row_context_menu(self, window, ui_home, monkeypatch):
        from PySide6.QtCore import QPoint, Qt

        from wfp.ui import params_panel as params_panel_module

        panel = window.panel
        # 模板栏不再有独立的重命名按钮，改为模板项右键重命名
        assert not hasattr(panel, "rename_template_btn")
        view = panel.template_combo.view()
        assert view.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu

        panel.entries["margin_top"].setText("2.2")
        panel.save_template_btn.click()
        assert panel.template_combo.currentData() == "我的模板"

        target_row = panel.template_combo.findData("我的模板")

        class _FakeIndex:
            def isValid(self):
                return True

            def row(self):
                return target_row

        monkeypatch.setattr(view, "indexAt", lambda pos: _FakeIndex())

        captured = {}

        class _FakeMenu:
            def __init__(self, parent):
                captured["menu_parent"] = parent
                self.token = object()

            def addAction(self, text):
                captured["action_text"] = text
                self.token = text
                return self.token

            def exec(self, global_pos):
                captured["shown"] = True
                return self.token

        class _FakeRenameDialog:
            def __init__(self, parent, old_name):
                self.old_name = old_name
                self.new_name = "会议纪要排版"

            def exec(self):
                return QDialog.DialogCode.Accepted

        monkeypatch.setattr(params_panel_module, "RoundedMenu", _FakeMenu)
        monkeypatch.setattr(params_panel_module, "TemplateRenameDialog", _FakeRenameDialog)
        monkeypatch.setattr(
            QMessageBox,
            "information",
            staticmethod(lambda *a, **k: (_ for _ in ()).throw(AssertionError("重命名不应弹框"))),
        )

        # 占位项没有右键菜单
        monkeypatch.setattr(view, "indexAt", lambda pos: type("_Invalid", (), {"isValid": lambda self: False})())
        panel._on_template_context_menu(QPoint(1, 1))
        assert "shown" not in captured

        monkeypatch.setattr(view, "indexAt", lambda pos: _FakeIndex())
        panel._on_template_context_menu(QPoint(1, 1))
        assert captured.get("shown") is True
        assert captured.get("action_text") == "重命名…"
        assert template_store.load_template("我的模板") is None
        assert template_store.load_template("会议纪要排版")["margin_top"] == pytest.approx(2.2)
        assert panel.template_combo.currentData() == "会议纪要排版"
        assert "已将模板“我的模板”重命名为“会议纪要排版”" in app_log.text()

    def test_selecting_template_applies_and_autosaves(self, window, ui_home):
        panel = window.panel
        template_store.save_template(
            "表格方案",
            {**DEFAULT_CONFIG, "enable_table_formatting": True, "table_smart_align": True},
        )
        template_store.save_template("窄边距", {**DEFAULT_CONFIG, "margin_left": 1.5})
        panel.refresh_templates()
        names = [panel.template_combo.itemText(i) for i in range(panel.template_combo.count())]
        assert names[0] == "选择配置模板…"
        assert "表格方案" in names and "窄边距" in names

        idx = panel.template_combo.findData("表格方案")
        panel.template_combo.setCurrentIndex(idx)
        cfg = panel.collect_config()
        assert cfg["enable_table_formatting"] is True
        assert cfg["table_smart_align"] is True
        assert panel.entries["table_font"].isEnabled() is True
        assert "已套用配置模板" in app_log.text()
        assert "已套用配置模板" not in window.log_view.toPlainText()
        panel.flush_autosave()
        current = __import__("json").loads(
            (ui_home / "config.json").read_text(encoding="utf-8")
        )
        assert current["enable_table_formatting"] is True

    def test_new_template_auto_names_without_dialog(self, window, tmp_path, monkeypatch):
        panel = window.panel
        template_store.save_template("已有模板", {**DEFAULT_CONFIG, "margin_top": 1.0})
        panel.refresh_templates()
        panel.entries["margin_top"].setText("2.0")
        monkeypatch.setattr(
            QInputDialog,
            "getText",
            staticmethod(lambda *a, **k: (_ for _ in ()).throw(AssertionError("新建模板不应弹名称输入框"))),
        )
        infos, questions = [], []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *a, **k: (questions.append(a), QMessageBox.StandardButton.No)[1])
        )

        # 已有模板存在时，新建仍自动取唯一名称，且不打断操作
        panel.save_template_btn.click()
        assert template_store.load_template("我的模板")["margin_top"] == pytest.approx(2.0)
        assert panel.template_combo.currentData() == "我的模板"
        assert template_store.load_template("已有模板")["margin_top"] == pytest.approx(1.0)
        assert infos == [] and questions == []

        # 切回占位项再次新建：名称自动递增为“我的模板 2”
        panel.template_combo.setCurrentIndex(0)
        assert panel.save_template_btn.text() == "新建模板"
        panel.entries["margin_top"].setText("3.5")
        panel.save_template_btn.click()
        assert template_store.load_template("我的模板 2")["margin_top"] == pytest.approx(3.5)
        assert panel.template_combo.currentData() == "我的模板 2"
        assert template_store.load_template("我的模板")["margin_top"] == pytest.approx(2.0)

    def test_apply_named_template_and_refresh_after_delete(self, window, monkeypatch):
        panel = window.panel
        template_store.save_template("方案一", {**DEFAULT_CONFIG, "margin_left": 1.1})
        panel.refresh_templates()
        assert panel.apply_named_template("方案一") is True
        assert panel.collect_config()["margin_left"] == pytest.approx(1.1)
        assert panel.template_combo.currentData() == "方案一"
        assert panel.apply_named_template("不存在") is False

        template_store.delete_template("方案一")
        panel.refresh_templates()
        assert panel.template_combo.currentData() is None
        assert panel.template_combo.currentIndex() == 0

    def test_settings_button_opens_dialog_and_refreshes(self, window, monkeypatch):
        calls = {}

        class FakeDialog:
            def __init__(self, provider, apply_cb, log_cb, **kwargs):
                calls["provider"] = provider
                calls["apply"] = apply_cb
                template_store.save_template("设置中新建", {**DEFAULT_CONFIG, "margin_top": 1.9})

            def exec(self):
                return 1

        monkeypatch.setattr(mw_module, "SettingsDialog", FakeDialog)
        window.settings_btn.click()
        assert "provider" in calls and "apply" in calls
        names = [window.panel.template_combo.itemData(i) for i in range(window.panel.template_combo.count())]
        assert "设置中新建" in names


class TestThemeSwitching:
    def test_theme_presets_and_compiled_stylesheet(self, qapp):
        from PySide6.QtGui import QPalette

        from wfp.ui.theme import (
            THEME_SPECS,
            build_palette,
            build_stylesheet,
            normalize_theme_id,
            normalize_theme_mode,
            theme_mode,
            tokens_for,
        )

        light_qss = build_stylesheet("light_snow")
        lilac_qss = build_stylesheet("light_lilac")
        dark_qss = build_stylesheet("dark_ink")
        assert "@" not in light_qss and "@" not in dark_qss
        # 14 套主题共用一份样式表，颜色通过 QPalette 角色随主题切换（性能关键）
        assert light_qss == dark_qss == lilac_qss
        assert "palette(highlight)" in light_qss and "palette(window)" in light_qss
        assert "combobox-popup: 0" in light_qss
        # 排版日志 / 软件日志 / 处理详情框跟随主题调色板（浅色浅底深字 / 深色深底浅字）
        assert "QPlainTextEdit#LogView, QPlainTextEdit#AppLogView, QPlainTextEdit#DetailView {\n    background-color: palette(base);" in light_qss
        # 文件表格表头自身透明，否则方形表头会盖住表格顶部圆角与上边框
        assert "QTableWidget#FileTable QHeaderView {\n    background: transparent;\n    border: none;" in light_qss
        # 选中行用主题浅主色（palette(button)），不再直接压在饱和主色上
        assert "QTableWidget#FileTable::item:selected {\n    background: palette(button);" in light_qss
        assert "QListWidget::item:selected {\n    background: palette(button);" in light_qss
        assert "color: palette(text);" in light_qss
        assert "font-family" not in light_qss.split("QWidget {", 1)[1][:120]
        assert "* {" not in light_qss

        # 14 套内置主题：7 浅 + 7 深，tokens 键完整一致
        assert len(THEME_SPECS) == 14
        assert sum(1 for spec in THEME_SPECS if spec["mode"] == "light") == 7
        assert sum(1 for spec in THEME_SPECS if spec["mode"] == "dark") == 7
        base_keys = set(tokens_for("light_snow"))
        for spec in THEME_SPECS:
            assert set(tokens_for(spec["id"])) == base_keys
        ids = [spec["id"] for spec in THEME_SPECS]
        assert len(set(ids)) == 14
        # 兼容旧别名
        assert normalize_theme_id("light") == "light_snow"
        assert normalize_theme_id("dark") == "dark_ink"
        assert theme_mode("light_lilac") == "light" and theme_mode("dark_dusk") == "dark"

        light_palette = build_palette("light")
        dark_palette = build_palette("dark")
        # tooltip 跟随主题：颜色由该主题的墨色/浮层色派生（浅深主题各自不同）
        assert light_palette.color(QPalette.ColorRole.ToolTipBase).name().lower() == tokens_for("light_snow")["tooltip_bg"].lower()
        assert light_palette.color(QPalette.ColorRole.ToolTipText).name().lower() == tokens_for("light_snow")["tooltip_text"].lower()
        assert dark_palette.color(QPalette.ColorRole.ToolTipBase).name().lower() == tokens_for("dark_ink")["tooltip_bg"].lower()
        assert tokens_for("light_snow")["tooltip_bg"] != tokens_for("dark_ink")["tooltip_bg"]
        assert light_palette.window().color().name() == "#f2f5fa"
        assert dark_palette.window().color().name() == "#0e1524"
        assert light_palette.highlight().color().name() == "#2563eb"
        assert dark_palette.highlight().color().name() == "#4f8ef7"
        assert normalize_theme_mode("DARK") == "dark" and normalize_theme_mode(None) == "light"

    def test_every_theme_palette_selection_and_text_contrast(self, qapp):
        from PySide6.QtGui import QPalette

        from wfp.ui.theme import THEME_SPECS, build_palette, tokens_for

        def _luminance(hex_color: str) -> float:
            value = hex_color.lstrip("#")
            channels = [int(value[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
            linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
            return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

        def _contrast(fg: str, bg: str) -> float:
            a, b = _luminance(fg), _luminance(bg)
            hi, lo = max(a, b), min(a, b)
            return (hi + 0.05) / (lo + 0.05)

        # (前景, 背景, 最低对比度)：正文类按 4.5/7，强调色按 3.0（大号/加粗文字 AA）
        pairs = (
            ("text_strong", "surface_alt", 7.0),
            ("text_strong", "primary_soft_bg", 7.0),
            ("text_body", "surface", 4.5),
            ("text", "app_bg", 7.0),
            ("primary", "surface", 3.0),
            ("primary", "primary_soft_bg", 3.0),
        )
        for spec in THEME_SPECS:
            tid = spec["id"]
            tokens = tokens_for(tid)
            palette = build_palette(tid)
            # 选中行 / 软底：使用主题浅主色（palette(button)）；高亮仍是主色
            assert palette.color(QPalette.ColorRole.Button).name().lower() == tokens["primary_soft_bg"].lower(), tid
            assert palette.color(QPalette.ColorRole.Highlight).name().lower() == tokens["primary"].lower(), tid
            for fg, bg, minimum in pairs:
                ratio = _contrast(tokens[fg], tokens[bg])
                assert ratio >= minimum, f"{tid}: {fg} on {bg} contrast {ratio:.2f} < {minimum}"

    def test_every_theme_status_colors_follow_theme_tokens(self):
        from wfp.ui.theme import THEME_SPECS, tokens_for
        from wfp.ui.widgets import _status_accent

        for spec in THEME_SPECS:
            tokens = tokens_for(spec["id"])
            # 成功/进行中跟随主题主色，失败跟随主题危险色，避免与主题色系冲突
            assert _status_accent("success", tokens) == tokens["primary"]
            assert _status_accent("running", tokens) == tokens["primary"]
            assert _status_accent("failed", tokens) == tokens["danger"]
            assert _status_accent("pending", tokens) == tokens["text_faint"]

    def test_every_theme_can_be_applied_without_rebuilding_stylesheet(self, window, qapp):
        from PySide6.QtGui import QPalette

        from wfp.ui.theme import THEME_SPECS, tokens_for

        app_sheet = qapp.styleSheet()
        window_sheet = None
        for spec in THEME_SPECS:
            tid = spec["id"]
            window._apply_theme_id(tid)
            QApplication.processEvents()
            if window_sheet is None:
                window_sheet = window.styleSheet()
                assert window_sheet
            assert qapp.property("wfpThemeId") == tid
            assert qapp.property("wfpTheme") == spec["mode"]
            tokens = tokens_for(tid)
            assert qapp.palette().color(QPalette.ColorRole.Window).name().lower() == tokens["app_bg"].lower()
            assert qapp.palette().color(QPalette.ColorRole.AlternateBase).name().lower() == tokens["surface"].lower()
            assert qapp.palette().color(QPalette.ColorRole.Button).name().lower() == tokens["primary_soft_bg"].lower()
            # 主题切换只换调色板，不重建样式表
            assert window.styleSheet() == window_sheet
            assert qapp.styleSheet() == app_sheet

    def test_theme_switch_in_settings_updates_app_and_persists(self, window, ui_home, qapp, monkeypatch):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPalette
        from wfp.ui.template_dialog import SettingsDialog

        window.show()
        QApplication.processEvents()
        assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
        dialog = SettingsDialog(
            window.panel.collect_config,
            window.panel.apply_named_template,
            window.append_log,
            on_theme_change=window._apply_theme_id,
            current_theme_provider=window._current_theme_id,
            on_show_help=window._show_help_window,
            on_reset_layout=window._reset_layout,
            parent=window,
        )
        dialog.show()
        gallery = dialog.theme_gallery
        assert gallery.current_theme() == "light_snow"
        window_sheet = window.styleSheet()
        assert window_sheet and "palette(" in window_sheet
        # QToolTip 独立顶层弹窗需应用级样式表；颜色走 palette 角色随主题切换
        app_sheet = qapp.styleSheet()
        assert "QToolTip" in app_sheet and "palette(" in app_sheet

        # 性能约束：切换主题不重建样式表，只换调色板 + 轻量 re-polish
        swapped = []
        monkeypatch.setattr(window, "setStyleSheet", lambda sheet: swapped.append(sheet))
        monkeypatch.setattr(dialog, "setStyleSheet", lambda sheet: swapped.append(sheet))

        # 点击外观画廊里的深色主题：换调色板并保存
        gallery.button("dark_ink").click()
        QApplication.processEvents()
        assert qapp.property("wfpTheme") == "dark"
        assert qapp.property("wfpThemeId") == "dark_ink"
        assert swapped == []
        assert window.styleSheet() == window_sheet
        # 对话框挂在主窗口下，继承主窗口样式表，无需重复设置
        assert dialog.styleSheet() == ""
        assert qapp.styleSheet() == app_sheet
        assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#0e1524"
        assert window.palette().color(QPalette.ColorRole.AlternateBase).name() == "#172133"
        assert dialog.palette().color(QPalette.ColorRole.Window).name() == "#0e1524"
        if qapp.styleHints().colorScheme() != Qt.ColorScheme.Unknown:
            assert qapp.styleHints().colorScheme() == Qt.ColorScheme.Dark
        prefs = ui_home / "ui.json"
        assert prefs.is_file()
        data = __import__("json").loads(prefs.read_text(encoding="utf-8"))
        assert data["theme"] == "dark_ink"
        assert data["theme_by_mode"]["dark"] == "dark_ink"
        assert "已切换为深色模式" in app_log.text()
        assert "已切换为深色模式" not in window.log_view.toPlainText()
        assert gallery.current_theme() == "dark_ink"

        # 切回默认浅色主题
        gallery.button("light_snow").click()
        QApplication.processEvents()
        assert qapp.property("wfpTheme") == "light"
        assert qapp.property("wfpThemeId") == "light_snow"
        assert qapp.styleSheet() == app_sheet
        assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#f2f5fa"
        assert window.palette().color(QPalette.ColorRole.AlternateBase).name() == "#ffffff"
        assert dialog.palette().color(QPalette.ColorRole.Window).name() == "#f2f5fa"
        if qapp.styleHints().colorScheme() != Qt.ColorScheme.Unknown:
            assert qapp.styleHints().colorScheme() == Qt.ColorScheme.Light
        data = __import__("json").loads(prefs.read_text(encoding="utf-8"))
        assert data["theme"] == "light_snow"
        assert "已切换为浅色模式" in app_log.text()

        # 同模式内换色系（丁香）：仅主题变化，日志提示主题名
        gallery.button("light_lilac").click()
        QApplication.processEvents()
        assert qapp.property("wfpTheme") == "light"
        assert qapp.property("wfpThemeId") == "light_lilac"
        assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#f2f0f8"
        data = __import__("json").loads(prefs.read_text(encoding="utf-8"))
        assert data["theme"] == "light_lilac"
        assert data["theme_by_mode"]["light"] == "light_lilac"
        assert "已切换为「丁香 Lilac」主题" in app_log.text()
        assert "丁香" not in window.log_view.toPlainText()
        dialog.close()

    def test_top_bar_keeps_settings_and_theme_entries(self, window, monkeypatch):
        from PySide6.QtWidgets import QPushButton

        texts = [b.text() for b in window.top_bar.findChildren(QPushButton)]
        assert "设置" not in texts  # 顶栏设置入口为纯图标按钮（导航栏底部另有文字入口）
        assert "使用说明" not in texts
        assert "重置布局" not in texts

        # 主题切换为顶栏的太阳/月亮图标按钮
        assert window.theme_btn.objectName() == "IconButton"
        assert window.theme_btn.icon().isNull() is False

        button = window.settings_btn
        assert isinstance(button, QPushButton)
        assert button.text() == ""
        assert button.objectName() == "IconButton"
        assert button.icon().isNull() is False
        assert "设置" in button.toolTip()
        assert button.accessibleName() == "设置"
        assert button.size().width() >= 32 and button.size().height() >= 32

        calls = {}

        class FakeDialog:
            def __init__(self, provider, apply_cb, log_cb, **kwargs):
                calls["kwargs"] = kwargs
                calls["provider"] = provider

            def exec(self):
                return 0

        monkeypatch.setattr(mw_module, "SettingsDialog", FakeDialog)
        window.settings_btn.click()
        assert calls["provider"] is not None
        kwargs = calls["kwargs"]
        for key in ("on_theme_change", "current_theme_provider", "on_show_help", "on_reset_layout"):
            assert kwargs.get(key) is not None

    def test_theme_button_left_of_settings_and_toggles(self, window):
        window.show()
        QApplication.processEvents()
        layout = window.top_bar.layout()
        theme_idx = next(
            i for i in range(layout.count()) if layout.itemAt(i).widget() is window.theme_btn
        )
        settings_idx = next(
            i for i in range(layout.count()) if layout.itemAt(i).widget() is window.settings_btn
        )
        assert theme_idx < settings_idx
        assert window.theme_btn.parentWidget() is window.top_bar
        assert window.theme_btn.width() == 32 and window.theme_btn.height() == 32

        start = window._current_theme_mode()
        assert window.theme_btn.toolTip() == (
            "切换为深色模式" if start == "light" else "切换为浅色模式"
        )
        window.theme_btn.click()
        QApplication.processEvents()
        toggled = "dark" if start == "light" else "light"
        assert window._current_theme_mode() == toggled
        assert window.theme_btn.toolTip() == (
            "切换为浅色模式" if toggled == "dark" else "切换为深色模式"
        )
        assert window.settings_btn.icon().isNull() is False
        # 再点击一次切回原主题
        window.theme_btn.click()
        QApplication.processEvents()
        assert window._current_theme_mode() == start

    def test_theme_toggle_icon_uses_neutral_label_colors_for_all_themes(self, window):
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QColor, QIcon, QImage

        from wfp.ui.theme import tokens_for
        from wfp.ui.theme_presets import THEME_SPECS

        def solid_colors(pixmap):
            image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
            return {
                QColor(image.pixel(x, y)).name().lower()
                for x in range(image.width())
                for y in range(image.height())
                if QColor.fromRgba(image.pixel(x, y)).alpha() >= 250
            }

        def close_to(color_name, target, tolerance=3):
            a, b = QColor(color_name), QColor(target)
            return max(
                abs(a.red() - b.red()),
                abs(a.green() - b.green()),
                abs(a.blue() - b.blue()),
            ) <= tolerance

        button = window.theme_btn
        for spec in THEME_SPECS:
            tid = spec["id"]
            tokens = tokens_for(tid)
            window._refresh_theme_icon(spec["mode"], tid)
            normal = button.icon().pixmap(QSize(20, 20), QIcon.Mode.Normal, QIcon.State.Off)
            normal_colors = solid_colors(normal)
            assert tokens["text_label"].lower() in normal_colors, (tid, normal_colors)
            assert all(close_to(c, tokens["text_label"]) for c in normal_colors), (tid, normal_colors)
            hover = button.icon().pixmap(QSize(20, 20), QIcon.Mode.Active, QIcon.State.Off)
            hover_colors = solid_colors(hover)
            assert tokens["text_strong"].lower() in hover_colors, (tid, hover_colors)
            assert all(close_to(c, tokens["text_strong"]) for c in hover_colors), (tid, hover_colors)
            # 顶栏图标统一使用中性文字色，不跟着主题强调色（避免某套主题里突兀）
            assert tokens["text_label"].lower() != tokens["primary"].lower()
        window._refresh_theme_icon()

    def test_custom_titlebar_window_controls_and_edges(self, window):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtWidgets import QLabel

        from wfp.ui.widgets import WinWindowButton, WinWindowControls

        if window._use_native_titlebar:
            # macOS：保留系统原生红黄绿按钮（左上角），顶栏不再自绘窗口按钮
            assert not (window.windowFlags() & Qt.WindowType.FramelessWindowHint)
            assert window.window_controls is None
            layout = window.top_bar.layout()
            assert layout.itemAt(layout.count() - 1).widget() is window.settings_btn
            return

        # Windows / Linux：无边框窗口 + 自绘 Windows 风格窗口按钮（右上角：最小化/最大化/关闭）
        assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
        assert window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        controls = window.window_controls
        assert isinstance(controls, WinWindowControls)
        buttons = (controls.min_btn, controls.max_btn, controls.close_btn)
        assert [b.kind for b in buttons] == ["minimize", "maximize", "close"]
        assert all(isinstance(b, WinWindowButton) for b in buttons)
        assert controls.parentWidget() is window.top_bar
        for button in buttons:
            assert (button.width(), button.height()) == (46, 32)
        assert [b.toolTip() for b in buttons] == ["最小化", "最大化", "关闭"]

        # Windows 风格：窗口控制按钮位于顶栏最右侧，设置按钮紧邻其左
        layout = window.top_bar.layout()
        assert layout.itemAt(layout.count() - 1).widget() is controls
        settings_index = next(
            i for i in range(layout.count()) if layout.itemAt(i).widget() is window.settings_btn
        )
        controls_index = next(
            i for i in range(layout.count()) if layout.itemAt(i).widget() is controls
        )
        assert settings_index < controls_index
        assert window.settings_btn.parentWidget() is window.top_bar
        assert window.top_bar.findChildren(QLabel, "TopHint") == []
        assert window.top_bar.height() == 50

        # 最大化图标随窗口状态切换为「还原」图标
        controls.set_maximized(True)
        assert controls.max_btn.toolTip() == "还原"
        controls.set_maximized(False)
        assert controls.max_btn.toolTip() == "最大化"

        # 无边框窗口的四边/四角缩放命中与光标
        rect = window.rect()
        assert window._edges_at(rect.topLeft()) == (Qt.Edge.LeftEdge | Qt.Edge.TopEdge)
        assert window._edges_at(rect.topRight()) == (Qt.Edge.RightEdge | Qt.Edge.TopEdge)
        assert window._edges_at(rect.bottomLeft()) == (Qt.Edge.LeftEdge | Qt.Edge.BottomEdge)
        assert window._edges_at(rect.bottomRight()) == (Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
        assert window._edges_at(rect.center()) is None
        center_y = rect.center().y()
        assert window._edges_at(QPoint(2, center_y)) == Qt.Edge.LeftEdge
        assert window._edges_at(QPoint(rect.width() - 3, center_y)) == Qt.Edge.RightEdge
        assert window._cursor_shape_for(Qt.Edge.LeftEdge | Qt.Edge.TopEdge) == Qt.CursorShape.SizeFDiagCursor
        assert window._cursor_shape_for(Qt.Edge.RightEdge | Qt.Edge.TopEdge) == Qt.CursorShape.SizeBDiagCursor
        assert window._cursor_shape_for(Qt.Edge.LeftEdge) == Qt.CursorShape.SizeHorCursor
        assert window._cursor_shape_for(Qt.Edge.BottomEdge) == Qt.CursorShape.SizeVerCursor
        assert window._cursor_shape_for(None) is None

    def test_frameless_maximize_chrome_and_drag_restore(self, fresh_window):
        from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        window = fresh_window
        if window._use_native_titlebar:
            return
        window.show()
        QApplication.processEvents()
        root = window.centralWidget()
        assert not root.is_maximized_chrome()
        assert root.layout().contentsMargins().left() == 1

        # 最大化：贴齐屏幕工作区，去掉圆角与 1px 外框，按钮图标切为「还原」
        window._toggle_maximized()
        QApplication.processEvents()
        assert window.isMaximized()
        assert root.is_maximized_chrome()
        margins = root.layout().contentsMargins()
        assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)
        assert window.window_controls.max_btn.toolTip() == "还原"

        # 还原：恢复圆角边框与「最大化」图标
        window._toggle_maximized()
        QApplication.processEvents()
        assert not window.isMaximized()
        assert not root.is_maximized_chrome()
        margins = root.layout().contentsMargins()
        assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (1, 1, 1, 1)
        assert window.window_controls.max_btn.toolTip() == "最大化"

        # 最大化时按住顶栏：单击不还原（留给双击），拖动超过阈值才还原窗口
        window.showMaximized()
        QApplication.processEvents()
        assert window.isMaximized()
        bar = window.top_bar
        local = QPointF(bar.width() / 2.0, bar.height() / 2.0)
        global_start = bar.mapToGlobal(QPoint(int(local.x()), int(local.y())))
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            local,
            QPointF(global_start),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(bar, press)
        assert window._pending_drag_origin == global_start
        assert window.isMaximized()
        release = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            local,
            QPointF(global_start),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(bar, release)
        assert window._pending_drag_origin is None
        assert window.isMaximized()

        # 再次按下并移动超过拖拽阈值：先还原为普通窗口，再交给系统拖动
        QApplication.sendEvent(bar, press)
        assert window._pending_drag_origin == global_start
        moved_local = local + QPointF(40, 6)
        moved_global = global_start + QPoint(40, 6)
        move = QMouseEvent(
            QEvent.Type.MouseMove,
            moved_local,
            QPointF(moved_global),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(bar, move)
        QApplication.processEvents()
        assert window._pending_drag_origin is None
        assert not window.isMaximized()
        assert not window.centralWidget().is_maximized_chrome()
        assert window.window_controls.max_btn.toolTip() == "最大化"

    def test_native_titlebar_fill_and_fullscreen_restore(self, fresh_window, monkeypatch):
        import wfp.ui.main_window as main_window_module
        from PySide6.QtCore import QRect

        window = fresh_window
        monkeypatch.setattr(main_window_module, "macos_unified_titlebar_lost", lambda _w: False)
        monkeypatch.setattr(main_window_module, "apply_window_theme", lambda _w, _t: None)
        monkeypatch.setattr(window, "_use_native_titlebar", True)
        monkeypatch.setattr(window, "_current_theme_id", lambda: "light_snow")

        # 中心控件被 Qt 放到标题栏下方（y=28）或尺寸不等时，贴齐为铺满整窗
        window.resize(1100, 720)
        central = window.centralWidget()
        central.setGeometry(0, 28, 1100, 700)
        window._fill_native_titlebar_area()
        assert central.geometry() == QRect(0, 0, window.width(), window.height())

        # 原生全屏切换过程中 Qt 的 isFullScreen() 会滞后：窗口已铺满屏幕但 Qt
        # 仍报告非全屏时，不能把全屏尺寸记录成普通窗口尺寸，否则退出全屏会把
        # 这个尺寸还原回去，窗口突然变成铺满屏幕的大窗口
        saved = QRect(120, 70, 720, 480)
        window._windowed_geometry = saved
        window._restoring_fullscreen = False
        monkeypatch.setattr(main_window_module, "macos_window_is_fullscreen", lambda _w: True)
        window.resize(900, 600)
        central.setGeometry(0, 28, 900, 600)
        window._fill_native_titlebar_area()
        assert window._windowed_geometry == saved
        monkeypatch.setattr(main_window_module, "macos_window_is_fullscreen", lambda _w: False)
        window.resize(720, 480)
        central.setGeometry(0, 28, 720, 480)
        window._fill_native_titlebar_area()
        assert window._windowed_geometry == window.geometry()
        window._windowed_geometry = None

        # 全屏时系统红黄绿按钮隐藏，侧边栏开关自动贴到最左侧；退出全屏恢复留白
        monkeypatch.setattr(window, "isFullScreen", lambda: True)
        window._sync_top_bar_margins()
        assert window._top_bar_layout.contentsMargins().left() == 12
        monkeypatch.setattr(window, "isFullScreen", lambda: False)
        window._sync_top_bar_margins()
        assert window._top_bar_layout.contentsMargins().left() == 123

        # 全屏切换时边距平滑过渡：不是瞬跳，动画结束后回到目标值
        from PySide6.QtTest import QTest

        def left_margin() -> int:
            return window._top_bar_layout.contentsMargins().left()

        def pump_until(predicate, timeout: int = 5000) -> bool:
            waited = 0
            while not predicate() and waited < timeout:
                QTest.qWait(10)
                waited += 10
            return bool(predicate())

        window.show()
        window._top_bar_layout.setContentsMargins(12, 0, 12, 0)
        window._sync_top_bar_margins(animate=True)
        assert window._margin_anim is not None
        assert window._top_bar_margin_animating()
        # 逐帧采样：过渡期间应出现中间值（不是瞬跳），最后停在目标值。
        # 用轮询等待动画结束而不是固定 sleep，避免 CI 机器较慢时误报。
        samples: list[int] = []
        waited = 0
        while window._top_bar_margin_animating() and waited < 5000:
            samples.append(left_margin())
            QTest.qWait(10)
            waited += 10
        samples.append(left_margin())
        assert not window._top_bar_margin_animating()
        assert left_margin() == 123
        assert any(12 < value < 123 for value in samples)

        # 动画进行中布局刷新不会把中间值瞬跳到终值
        window._top_bar_layout.setContentsMargins(12, 0, 12, 0)
        window._sync_top_bar_margins(animate=True)
        pump_until(lambda: left_margin() > 12, timeout=1000)
        mid = left_margin()
        window._fill_native_titlebar_area()
        assert left_margin() == mid
        assert pump_until(lambda: not window._top_bar_margin_animating())
        assert left_margin() == 123

        # 退出全屏过渡期间：Qt 的 isFullScreen() 仍为 True，但窗口已缩回普通尺寸
        # （不再铺满屏幕）。此时应按普通窗口布局：侧边栏按钮滑回 123，中心控件
        # 贴齐窗口顶部而不是被挤到 y=28。
        monkeypatch.setattr(window, "isFullScreen", lambda: True)
        window._restoring_fullscreen = False
        window._fs_covered = True
        window._top_bar_layout.setContentsMargins(12, 0, 12, 0)
        window.resize(720, 480)
        window._fs_covered = True
        central.setGeometry(0, 28, 720, 452)
        assert window._in_fullscreen_layout() is False
        window._fill_native_titlebar_area()
        assert central.geometry() == QRect(0, 0, window.width(), window.height())
        assert pump_until(lambda: left_margin() > 12, timeout=1000)
        assert pump_until(lambda: not window._top_bar_margin_animating())
        assert left_margin() == 123

        # 进入全屏过渡（窗口已铺满屏幕但 Qt 仍报非全屏）同样提前按全屏布局
        monkeypatch.setattr(window, "isFullScreen", lambda: False)
        window._fs_covered = True
        window._window_covers_screen = lambda: True  # 模拟窗口已铺满整屏
        assert window._in_fullscreen_layout() is True
        window._sync_top_bar_margins(animate=True)
        assert pump_until(lambda: not window._top_bar_margin_animating())
        assert left_margin() == 12
        del window._window_covers_screen
        window._fs_covered = False
        window._top_bar_layout.setContentsMargins(123, 0, 12, 0)

        # 退出全屏时恢复缓存的普通窗口几何，避免窗口每次缩小一个标题栏高度
        target = QRect(120, 80, 1300, 860)
        window._windowed_geometry = target
        window._restoring_fullscreen = True
        window.resize(1000, 600)
        window._reapply_native_titlebar()
        assert window.geometry() == target
        window._finish_fullscreen_restore()
        assert window._restoring_fullscreen is False
        window._titlebar_timer.stop()


class TestCollapsibleSections:
    def test_sections_list_and_default_expanded(self, window):
        window.show()
        QApplication.processEvents()
        titles = [section._title for section in window.panel.sections]
        assert titles == ["页面设置", "标题样式", "正文与层级", "表格内容（实验功能）", "其他元素", "通用开关"]
        assert all(section.expanded for section in window.panel.sections)
        assert all(section.content.isVisible() for section in window.panel.sections)
        assert all(section.caret.text() == "▾" for section in window.panel.sections)

    def test_click_header_toggles_collapse_and_expand(self, window):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        window.show()
        QApplication.processEvents()
        panel = window.panel
        section = panel.sections[0]
        before = panel.collect_config()
        QTest.mouseClick(section.header, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert section.expanded is False
        assert section.content.isVisible() is False
        assert section.caret.text() == "▸"
        assert "展开" in section.header.toolTip()
        # 折叠后参数依然完整采集
        assert panel.collect_config() == before
        QTest.mouseClick(section.header, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert section.expanded is True
        assert section.caret.text() == "▾"

    def test_help_badge_click_does_not_toggle(self, window, monkeypatch):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        window.show()
        QApplication.processEvents()
        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        section = window.panel.sections[1]
        badge = section.header.findChild(QPushButton, "HelpBadge")
        assert badge is not None
        QTest.mouseClick(badge, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert section.expanded is True
        assert section.content.isVisible() is True
        assert infos and "标题样式" in infos[0][1]

    def test_toggle_all_sections_button_collapse_and_expand(self, window):
        window.show()
        QApplication.processEvents()
        panel = window.panel
        button = panel.toggle_sections_btn
        assert button is not None
        assert button.isVisible()
        assert button.toolTip() == "全部折叠"

        # 第一次点击：全部折叠
        button.click()
        QApplication.processEvents()
        assert all(not section.expanded for section in panel.sections)
        assert all(not section.content.isVisible() for section in panel.sections)
        assert button.toolTip() == "全部展开"

        # 再次点击：全部展开
        button.click()
        QApplication.processEvents()
        assert all(section.expanded for section in panel.sections)
        assert all(section.content.isVisible() for section in panel.sections)
        assert button.toolTip() == "全部折叠"

    def test_manual_section_collapse_updates_toggle_all_icon(self, window):
        window.show()
        QApplication.processEvents()
        panel = window.panel
        assert panel.toggle_sections_btn.toolTip() == "全部折叠"
        # 手动折叠其中一个分区，按钮应切换为「全部展开」
        panel.sections[1].header.clicked.emit()
        QApplication.processEvents()
        assert panel.sections[1].expanded is False
        assert panel.toggle_sections_btn.toolTip() == "全部展开"
        # 此时点击按钮是全部展开而非全部折叠
        panel.toggle_sections_btn.click()
        QApplication.processEvents()
        assert all(section.expanded for section in panel.sections)

    def test_footer_fixed_outside_scroll_area(self, window):
        window.show()
        QApplication.processEvents()
        panel = window.panel
        assert hasattr(panel, "footer_bar")
        # 底部固定栏不在卡片/滚动内容内，而是直接位于面板底部区域
        assert panel.footer_bar.parentWidget() is not panel.card
        assert not panel.card.isAncestorOf(panel.footer_bar)
        assert panel.reset_defaults_btn.parentWidget() is panel.footer_bar
        assert panel.config_status_label.parentWidget() is panel.footer_bar
        assert panel.footer_bar.isVisible()
        # 折叠所有分区后，底部固定栏位置不变（不随内容滚动而移动）
        y_before = panel.footer_bar.mapTo(panel, panel.footer_bar.rect().topLeft()).y()
        for section in panel.sections:
            section.set_expanded(False)
        QApplication.processEvents()
        y_after = panel.footer_bar.mapTo(panel, panel.footer_bar.rect().topLeft()).y()
        assert y_before == y_after


class TestWheelSafeCombos:
    def test_all_combos_ignore_mouse_wheel(self, window):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QComboBox
        from wfp.ui.widgets import WheelSafeComboBox

        combos = window.panel.findChildren(QComboBox)
        assert combos
        assert all(isinstance(combo, WheelSafeComboBox) for combo in combos)

        combo = window.panel.entries["page_number_align"]
        before = combo.currentIndex()
        event = QWheelEvent(
            QPointF(5, 5),
            QPointF(5, 5),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(combo, event)
        assert combo.currentIndex() == before
        assert event.isAccepted() is False

    def test_theme_picker_is_gallery_not_combo(self, window):
        from wfp.ui.template_dialog import SettingsDialog

        dialog = SettingsDialog(
            window.panel.collect_config,
            window.panel.apply_named_template,
            window.append_log,
            on_theme_change=window._apply_theme_id,
            current_theme_provider=window._current_theme_id,
            parent=window,
        )
        dialog.show()
        assert not hasattr(dialog, "theme_combo")
        buttons = dialog.theme_gallery.buttons()
        assert len(buttons) == 14
        assert dialog.theme_gallery.button("light_snow") is not None
        assert dialog.theme_gallery.button("dark_lamplight") is not None
        dialog.close()

class TestNavSidebar:
    def test_sidebar_has_no_section_caption(self, window):
        from PySide6.QtWidgets import QLabel

        assert not hasattr(window.nav_sidebar, "section_label")
        texts = [lbl.text() for lbl in window.nav_sidebar.findChildren(QLabel)]
        assert "功能模块" not in texts

    def test_sidebar_and_layout_module_page(self, window):
        from wfp.ui.nav_sidebar import NavSidebar

        assert isinstance(window.nav_sidebar, NavSidebar)
        assert window.nav_sidebar.parentWidget() is window.workspace
        # 导航栏位于主内容区左侧：当前只有「文档排版」一个模块
        assert window.nav_sidebar.keys() == ["layout"]
        button = window.nav_sidebar.item_button("layout")
        assert button is not None
        assert button.title == "文档排版"
        assert button.isChecked() is True
        assert window.nav_sidebar.current_key() == "layout"
        # 现有主界面（splitter 含左右面板）作为第一个模块页面
        assert window.page_stack.currentWidget() is window.body
        assert window.splitter.parentWidget() is window.body
        assert window.splitter.count() == 2

    def test_sidebar_toggle_uses_panel_icon_in_top_bar(self, window):
        from wfp.ui.theme import ASSETS_DIR

        asset = ASSETS_DIR / "sidebar_toggle.svg"
        assert asset.is_file()
        svg = asset.read_text(encoding="utf-8")
        assert "<rect" in svg and "M9.2 4.5v15" in svg
        btn = window.sidebar_toggle_btn
        assert btn.parentWidget() is window.top_bar
        assert btn.objectName() == "IconButton"
        assert btn.width() == 32 and btn.height() == 32
        assert not btn.icon().isNull()
        layout = window.top_bar.layout()
        # 顶栏从左到右：侧边栏开关、主题、GitHub、设置（Windows 无原生标题栏时同样成立）
        assert layout.indexOf(btn) < layout.indexOf(window.theme_btn)
        assert layout.indexOf(window.theme_btn) < layout.indexOf(window.github_btn)
        assert layout.indexOf(window.github_btn) < layout.indexOf(window.settings_btn)

    def test_sidebar_collapse_and_expand(self, window, qapp):
        from wfp.ui.nav_sidebar import NAV_COLLAPSED_WIDTH, NAV_EXPANDED_WIDTH

        window.show()
        qapp.processEvents()
        assert window.nav_sidebar.collapsed is False
        assert window.nav_sidebar.width() == NAV_EXPANDED_WIDTH
        assert window.nav_sidebar.toggle_btn is window.sidebar_toggle_btn
        # 开关已从侧栏内部挪到顶栏图标区（兼容 Windows 无原生标题栏布局）
        assert window.sidebar_toggle_btn.parentWidget() is window.top_bar
        assert window.sidebar_toggle_btn.parentWidget() is not window.nav_sidebar
        assert window.nav_sidebar.toggle_btn.toolTip() == "收起侧边栏"
        button = window.nav_sidebar.item_button("layout")
        assert button.text() == "文档排版"

        window.nav_sidebar.toggle_btn.click()
        qapp.processEvents()
        assert window.nav_sidebar.collapsed is True
        # 收起后侧边栏完全隐藏（宽度归 0、不可见），仅顶栏开关保留
        assert window.nav_sidebar.width() == NAV_COLLAPSED_WIDTH == 0
        assert window.nav_sidebar.isHidden() is True
        assert window.nav_sidebar.isVisible() is False
        assert window.nav_sidebar.toggle_btn.toolTip() == "展开侧边栏"
        assert button.text() == ""
        assert button.toolTip() == "文档排版"
        assert window.nav_sidebar.settings_btn.text() == ""
        # 收起状态持久化到 ui.json
        prefs = config_store_module.load_ui_preferences()
        assert prefs.get("nav_collapsed") is True

        window.nav_sidebar.toggle_btn.click()
        qapp.processEvents()
        assert window.nav_sidebar.collapsed is False
        assert window.nav_sidebar.width() == NAV_EXPANDED_WIDTH
        assert window.nav_sidebar.isHidden() is False
        assert window.nav_sidebar.isVisible() is True
        assert button.text() == "文档排版"
        assert window.nav_sidebar.settings_btn.text() == "设置"
        assert config_store_module.load_ui_preferences().get("nav_collapsed") is False

    def test_sidebar_switches_module_pages(self, fresh_window, monkeypatch, qapp):
        window = fresh_window
        from PySide6.QtWidgets import QLabel

        monkeypatch.setattr(
            mw_module.MainWindow,
            "MODULE_PAGES",
            MainWindow.MODULE_PAGES + (("demo", "示例模块", "nav_layout.svg"),),
        )
        placeholder = QLabel("示例模块页面")
        window._register_module_page("demo", placeholder)
        assert window.nav_sidebar.keys() == ["layout", "demo"]
        assert window.page_stack.count() == 2

        window.nav_sidebar.item_button("demo").click()
        qapp.processEvents()
        assert window.page_stack.currentWidget() is placeholder
        assert window.nav_sidebar.current_key() == "demo"

        window.nav_sidebar.item_button("layout").click()
        qapp.processEvents()
        assert window.page_stack.currentWidget() is window.body
        assert window.nav_sidebar.current_key() == "layout"

    def test_sidebar_collapsed_state_persists_across_windows(self, window, qapp):
        from wfp.ui.nav_sidebar import NAV_COLLAPSED_WIDTH

        config_store_module.save_nav_collapsed(True)
        second = MainWindow()
        try:
            assert second.nav_sidebar.collapsed is True
            assert second.nav_sidebar.width() == NAV_COLLAPSED_WIDTH == 0
            assert second.nav_sidebar.isHidden() is True
            assert second.nav_sidebar.item_button("layout").text() == ""
            # 初始化恢复状态不应反向写入偏好
            assert config_store_module.load_ui_preferences().get("nav_collapsed") is True
        finally:
            second.close()
            qapp.processEvents()

    def test_sidebar_footer_settings_entry(self, window, monkeypatch, qapp):
        sidebar = window.nav_sidebar
        btn = sidebar.settings_btn
        assert btn is not None
        assert btn.text() == "设置"
        assert btn.isCheckable() is False
        assert btn.toolTip().startswith("设置")

        window.show()
        qapp.processEvents()
        module_btn = sidebar.item_button("layout")
        assert (
            btn.mapTo(sidebar, btn.rect().topLeft()).y()
            > module_btn.mapTo(sidebar, module_btn.rect().bottomLeft()).y()
        )

        calls = {}

        class FakeDialog:
            def __init__(self, *args, **kwargs):
                calls["opened"] = True

            def exec(self):
                return 0

        monkeypatch.setattr(mw_module, "SettingsDialog", FakeDialog)
        fired = []
        sidebar.settingsRequested.connect(lambda: fired.append(True))
        btn.click()
        qapp.processEvents()
        assert fired == [True]
        assert calls.get("opened") is True

    def test_sidebar_icons_follow_theme_switch(self, window, qapp):
        window.nav_sidebar.refresh_theme("light")
        light_icon = window.nav_sidebar.item_button("layout").icon().pixmap(20, 20)
        assert not light_icon.isNull()
        assert not window.nav_sidebar.toggle_btn.icon().isNull()
        assert window.nav_sidebar.item_button("layout").accessibleName() == "文档排版"
        # 切到深色后图标重渲染不报错且仍有效
        window._apply_theme_mode("dark")
        qapp.processEvents()
        assert not window.nav_sidebar.item_button("layout").icon().isNull()
        window._apply_theme_mode("light")
        qapp.processEvents()


class TestAppLogSeparation:
    """操作日志（文档排版模块）与软件日志（设置 → 软件日志）互不混流。"""

    def test_layout_log_title_and_separation(self, window, qapp):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel

        labels = [lbl.text() for lbl in window.findChildren(QLabel)]
        assert "操作日志" in labels
        assert "排版日志" not in labels and "调试日志" not in labels

        window.append_log("处理第 1 个文件")
        window.append_app_log("已重置界面布局。")
        qapp.processEvents()
        assert "处理第 1 个文件" in window.log_view.toPlainText()
        assert "已重置界面布局" not in window.log_view.toPlainText()
        assert "已重置界面布局" in app_log.text()
        assert "处理第 1 个文件" not in app_log.text()

    def test_settings_app_log_page_shows_copy_and_clear(self, window, qapp):
        from wfp.ui.template_dialog import SettingsDialog

        app_log.add("测试软件日志 A")
        app_log.add("测试软件日志 B")
        dialog = SettingsDialog(
            window.panel.collect_config,
            window.panel.apply_named_template,
            window.append_app_log,
            on_theme_change=window._apply_theme_id,
            current_theme_provider=window._current_theme_id,
            parent=window,
        )
        dialog.show()
        qapp.processEvents()
        assert dialog._page_indices["logs"] == dialog.stack.count() - 2  # about 之前
        text = dialog.app_log_view.toPlainText()
        assert "测试软件日志 A" in text and "测试软件日志 B" in text
        # 主界面排版日志不受影响
        assert "测试软件日志 A" not in window.log_view.toPlainText()

        dialog.app_log_copy_btn.click()
        assert QApplication.clipboard().text() == app_log.text()

        dialog.app_log_clear_btn.click()
        qapp.processEvents()
        assert app_log.text() == ""
        assert dialog.app_log_view.toPlainText() == ""

        # 新写入的软件日志实时刷新到页面
        window._apply_theme_id("dark_ink")
        qapp.processEvents()
        assert "已切换为深色模式" in dialog.app_log_view.toPlainText()
        dialog.close()


class TestBubbleTooltip:
    """自绘气泡 tooltip：深色圆角气泡 + 指向箭头，颜色跟随主题。"""

    def test_when_bubble_tooltip_is_used(self):
        from wfp.ui.tooltip import should_use_bubble_tooltip

        assert should_use_bubble_tooltip("收起侧边栏") is True
        assert should_use_bubble_tooltip("设置（主题、配置模板与常用操作）") is True
        assert should_use_bubble_tooltip("") is False
        assert should_use_bubble_tooltip("   ") is False
        assert should_use_bubble_tooltip("x" * 121) is False
        # HTML / 富文本提示继续使用系统 tooltip
        assert should_use_bubble_tooltip("<b>大段说明</b>") is False

    def test_bubble_position_arrow_and_theme_colors(self, window, qapp):
        from PySide6.QtCore import QPoint
        from wfp.ui import tooltip as tip_module

        window.show()
        qapp.processEvents()
        btn = window.nav_sidebar.toggle_btn
        tip_module.show_bubble_tooltip(btn, "收起侧边栏")
        qapp.processEvents()
        bubble = tip_module._instance
        try:
            assert bubble is not None and bubble.isVisible()
            assert bubble.size().width() > bubble.size().height() - 20
            # 默认在锚点下方弹出，箭头朝上指向按钮
            assert bubble._arrow_up is True
            anchor_global = btn.mapToGlobal(QPoint(0, 0))
            assert bubble.x() >= 0 and bubble.y() > anchor_global.y() + btn.height()
            # 箭头尖端 x 落在按钮水平范围内（居中）；按钮贴近屏幕边缘时气泡会贴边收拢
            arrow_x = bubble.x() + bubble._arrow_cx
            screen = window.screen()
            avail = screen.availableGeometry() if screen is not None else None
            at_edge = (
                avail is not None
                and (
                    bubble.x() <= avail.left() + 4
                    or bubble.x() + bubble.width() >= avail.right() - 4
                )
            )
            if at_edge:
                assert 0 <= bubble._arrow_cx <= bubble.width()
            else:
                assert anchor_global.x() <= arrow_x <= anchor_global.x() + btn.width()

            # 颜色跟随当前主题（浅色主题气泡 = 该主题墨色派生）
            from wfp.ui.theme import current_theme_id, tokens_for

            tokens = tokens_for(current_theme_id())
            assert tokens["tooltip_bg"].lower() in (tokens_for("light_snow")["tooltip_bg"].lower())
            # 切换深色主题后气泡配色随之改变
            window._apply_theme_id("dark_ink")
            qapp.processEvents()
            dark_tokens = tokens_for(current_theme_id())
            assert dark_tokens["tooltip_bg"].lower() == tokens_for("dark_ink")["tooltip_bg"].lower()
            assert dark_tokens["tooltip_bg"] != tokens_for("light_snow")["tooltip_bg"]
        finally:
            if bubble is not None:
                bubble.hide()
            qapp.processEvents()

    def test_tooltip_event_is_intercepted_for_short_hints(self, window, qapp):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QHelpEvent
        from wfp.ui import tooltip as tip_module

        window.show()
        qapp.processEvents()
        btn = window.nav_sidebar.toggle_btn
        assert btn.toolTip() == "收起侧边栏"
        event = QHelpEvent(
            QHelpEvent.Type.ToolTip, QPoint(4, 4), btn.mapToGlobal(QPoint(4, 4))
        )
        consumed = QApplication.sendEvent(btn, event)
        qapp.processEvents()
        assert consumed is True
        bubble = tip_module._instance
        assert bubble is not None and bubble.isVisible()
        assert bubble._text == "收起侧边栏"
        bubble.hide()
        qapp.processEvents()

        # 长文本/富文本不拦截，回退系统 tooltip（自定义气泡保持隐藏）
        btn.setToolTip("<b>" + "说明" * 80 + "</b>")
        event2 = QHelpEvent(
            QHelpEvent.Type.ToolTip, QPoint(4, 4), btn.mapToGlobal(QPoint(4, 4))
        )
        QApplication.sendEvent(btn, event2)
        qapp.processEvents()
        assert bubble.isVisible() is False
        btn.setToolTip("收起侧边栏")


class TestFileActionBar:
    def test_file_actions_single_row_and_menu(self, window, qapp, tmp_path, monkeypatch):
        window.show()
        qapp.processEvents()
        buttons = (window.add_files_btn, window.remove_files_btn, window.clear_list_btn)
        # 三个操作整合到同一行，位于列表上方
        centers = {b.mapTo(window, b.rect().center()).y() for b in buttons}
        assert max(centers) - min(centers) <= 2
        list_top = window.file_list.mapTo(window, window.file_list.rect().topLeft()).y()
        assert all(b.mapTo(window, b.rect().bottomLeft()).y() < list_top for b in buttons)

        # 「添加文件 / 添加文件夹」已合并为一个下拉菜单按钮
        assert not hasattr(window, "add_folder_btn")
        menu = window.add_files_btn.menu()
        assert menu is not None
        action_labels = [a.text() for a in menu.actions()]
        assert action_labels == ["添加文件…", "添加文件夹…"]
        called = []
        monkeypatch.setattr(window, "_add_files", lambda: called.append("files"))
        monkeypatch.setattr(window, "_add_folder", lambda: called.append("folder"))
        menu.actions()[0].trigger()
        menu.actions()[1].trigger()
        assert called == ["files", "folder"]

        # 空列表：移除 / 清空 / 定位原文档禁用
        assert window.remove_files_btn.isEnabled() is False
        assert window.clear_list_btn.isEnabled() is False
        assert window.reveal_file_btn.isEnabled() is False

        f1 = tmp_path / "one.txt"
        f1.write_text("a", encoding="utf-8")
        window._add_paths([str(f1)])
        qapp.processEvents()
        assert window.clear_list_btn.isEnabled() is True
        assert window.remove_files_btn.isEnabled() is False
        assert window.reveal_file_btn.isEnabled() is False

        window.file_list.item(0).setSelected(True)
        qapp.processEvents()
        assert window.remove_files_btn.isEnabled() is True
        assert window.reveal_file_btn.isEnabled() is True

        window.clear_list_btn.click()
        qapp.processEvents()
        assert window.file_list.count() == 0
        assert window.clear_list_btn.isEnabled() is False
        assert window.remove_files_btn.isEnabled() is False
        assert window.reveal_file_btn.isEnabled() is False


class TestFileStatusList:
    """文件列表展示处理状态、输出位置，并支持定位原文档 / 打开输出。"""

    def test_initial_status_and_double_click_reveals_source(self, window, qapp, tmp_path, monkeypatch):
        from wfp.ui import main_window as mw
        from wfp.ui.widgets import FILE_STATUS_ROLE

        f1 = tmp_path / "report.txt"
        f1.write_text("x", encoding="utf-8")
        window._add_paths([str(f1)])
        item = window.file_list.item(0)
        assert item.data(FILE_STATUS_ROLE) == "pending"
        assert "原文档：" in item.toolTip()

        revealed = []
        monkeypatch.setattr(window, "_reveal_path", lambda p: revealed.append(p))
        window._on_file_double_clicked(item)
        assert revealed == [str(f1)]
        monkeypatch.undo()

        # 真实实现：调用系统文件管理器定位原文档
        popen_calls = []
        monkeypatch.setattr(mw.subprocess, "Popen", lambda *a, **k: popen_calls.append(a))
        monkeypatch.setattr(mw.sys, "platform", "darwin")
        window._reveal_path(str(f1))
        assert popen_calls, "expected file manager launched for existing file"

    def test_file_state_updates_item_and_opens_output(self, window, qapp, tmp_path, monkeypatch):
        from PySide6.QtWidgets import QMessageBox
        from wfp.ui.widgets import FILE_MESSAGE_ROLE, FILE_OUTPUT_ROLE, FILE_STATUS_ROLE

        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
        f1 = tmp_path / "doc.txt"
        f1.write_text("标题\n\n正文", encoding="utf-8")
        window._add_paths([str(f1)])
        window._start_processing()
        assert _wait_until(lambda: not window.is_processing), "worker did not finish"
        qapp.processEvents()

        item = window.file_list.item(0)
        assert item.data(FILE_STATUS_ROLE) == "success"
        output = str(item.data(FILE_OUTPUT_ROLE) or "")
        assert output and output.endswith(".docx")
        assert os.path.exists(output)
        assert "输出文件：" in item.toolTip()
        # 逐文件处理细节被记录下来（详情对话框展示）
        from wfp.ui.widgets import FILE_DETAIL_ROLE

        details = str(item.data(FILE_DETAIL_ROLE) or "")
        assert "开始处理文件" in details and output in details
        # 表格列：文档(文件名+说明) / 状态 / 操作(详情按钮)
        assert window.file_list.columnCount() == 3
        assert window._row_file_path(0) == str(f1)
        assert item.text() == "doc.txt"
        assert window.file_list.item(0, 1).text() == "已完成"
        assert window.file_list.cellWidget(0, 2) is not None

        # 完成后双击 -> 打开输出文件
        opened = []
        monkeypatch.setattr(window, "_open_local_path", lambda p: opened.append(p))
        window._on_file_double_clicked(item)
        assert opened == [output]

        # 失败状态写入并展示
        window._on_file_state({"index": 0, "status": "failed", "message": "模拟失败原因"})
        assert item.data(FILE_STATUS_ROLE) == "failed"
        assert item.data(FILE_MESSAGE_ROLE) == "模拟失败原因"
        assert "模拟失败原因" in item.toolTip()
        # 再次开始处理会重置为待处理
        window._reset_file_states()
        assert item.data(FILE_STATUS_ROLE) == "pending"
        assert item.data(FILE_OUTPUT_ROLE) == ""

    def test_row_actions_have_process_detail_remove_buttons(self, window, tmp_path):
        from wfp.ui.widgets import FILE_STATUS_ROLE

        f1 = tmp_path / "alpha.txt"
        f2 = tmp_path / "beta.txt"
        f1.write_text("a", encoding="utf-8")
        f2.write_text("b", encoding="utf-8")
        window._add_paths([str(f1), str(f2)])
        assert window.file_list.columnCount() == 3
        assert window.file_list.columnWidth(2) >= 120
        for row in range(2):
            holder = window.file_list.cellWidget(row, 2)
            btn_texts = [b.text() for b in holder.findChildren(QPushButton)]
            # 预览默认关闭：只能在「设置 → 预览配置」开启后出现
            assert btn_texts == ["处理", "详情", "移除"]
            assert holder.preview_btn is None
            assert all(b.objectName() == "LinkButton" for b in holder.findChildren(QPushButton))
        # 开启预览配置后，所有行即时出现「预览」按钮；关闭后移除
        window._set_preview_enabled(True)
        try:
            for row in range(2):
                holder = window.file_list.cellWidget(row, 2)
                btn_texts = [b.text() for b in holder.findChildren(QPushButton)]
                assert btn_texts == ["处理", "预览", "详情", "移除"]
                assert holder.preview_btn is not None
        finally:
            window._set_preview_enabled(False)
        holder = window.file_list.cellWidget(0, 2)
        assert [b.text() for b in holder.findChildren(QPushButton)] == ["处理", "详情", "移除"]
        # 移除第二行：只移除该文件，第一行保留、原文件仍在磁盘上
        holder = window.file_list.cellWidget(1, 2)
        holder.remove_btn.click()
        QApplication.processEvents()
        assert window.file_list.count() == 1
        assert window.file_list.item(0, 0).text() == "alpha.txt"
        assert f2.exists() and f1.exists()
        assert window.file_list.item(0, 0).data(FILE_STATUS_ROLE) == "pending"

    def test_single_row_process_only_updates_that_row(self, window, ui_home, tmp_path, monkeypatch):
        from wfp.ui.widgets import FILE_OUTPUT_ROLE, FILE_STATUS_ROLE

        infos = []
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: None))
        first = tmp_path / "first.txt"
        second = tmp_path / "second.txt"
        first.write_text("标题一\n\n正文一", encoding="utf-8")
        second.write_text("标题二\n\n正文二", encoding="utf-8")
        window._add_paths([str(first), str(second)])

        holder = window.file_list.cellWidget(1, 2)
        holder.process_btn.click()
        assert window.is_processing is True
        assert holder.process_btn.isEnabled() is False
        assert _wait_until(lambda: not window.is_processing), "single worker did not finish"
        QApplication.processEvents()

        row0 = window.file_list.item(0, 0)
        row1 = window.file_list.item(1, 0)
        assert row0.data(FILE_STATUS_ROLE) == "pending"
        assert row1.data(FILE_STATUS_ROLE) == "success"
        out_dir = ui_home / "Downloads"
        assert (out_dir / "second_formatted.docx").exists()
        assert not (out_dir / "first_formatted.docx").exists()
        output = str(row1.data(FILE_OUTPUT_ROLE) or "")
        assert os.path.basename(output) == "second_formatted.docx"
        # 单独处理结束恢复按钮可用、进度到 100，且不弹批量完成提示框
        assert holder.process_btn.isEnabled() is True
        assert window.start_btn.isEnabled() is True
        assert window.progress_bar.value() == 100
        assert not any("处理完成" in str(a) for a in infos)
        log_text = window.log_view.toPlainText()
        assert "单独处理" in log_text and "单独处理完成" in log_text

    def test_batch_processing_disables_row_action_buttons(self, window, ui_home, tmp_path, monkeypatch):
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
        src = tmp_path / "batch.txt"
        src.write_text("标题\n\n正文", encoding="utf-8")
        window._add_paths([str(src)])
        window._start_processing()
        holder = window.file_list.cellWidget(0, 2)
        assert holder.process_btn.isEnabled() is False
        assert holder.remove_btn.isEnabled() is False
        assert _wait_until(lambda: not window.is_processing), "worker did not finish"
        QApplication.processEvents()
        assert holder.process_btn.isEnabled() is True
        assert holder.remove_btn.isEnabled() is True


class TestFileDetailDialog:
    def test_success_dialog_shows_rows_actions_and_copy(self, qapp, tmp_path):
        from wfp.ui.detail_dialog import FileDetailDialog
        from wfp.ui.widgets import ElidedLabel

        src = tmp_path / "样例文档.docx"
        out = tmp_path / "样例文档_已排版.docx"
        src.write_text("x", encoding="utf-8")
        out.write_text("ok", encoding="utf-8")
        revealed, opened = [], []
        dlg = FileDetailDialog(
            None,
            name=src.name,
            path=str(src),
            status="success",
            output=str(out),
            details="第一行\n第二行",
            on_reveal=revealed.append,
            on_open=opened.append,
        )
        assert dlg.objectName() == "FileDetailDialog"
        assert dlg.status_pill.status() == "success"
        # 标题栏与对话框内容使用同一主题底色（surface），避免出现色差
        assert dlg.property("wfpTitlebarBg") == "surface"

        paths = [w for w in dlg.findChildren(ElidedLabel) if w.objectName() == "DetailPath"]
        assert [w.fullText() for w in paths] == [str(src), str(out)]
        assert dlg.detail_view.toPlainText() == "第一行\n第二行"
        assert dlg.open_btn.isEnabled()

        # 复制按钮把完整路径写入剪贴板
        copy_btns = [b for b in dlg.findChildren(QPushButton) if b.objectName() == "GhostButton"]
        assert len(copy_btns) == 2
        copy_btns[0].click()
        assert QApplication.clipboard().text() == str(src)
        assert copy_btns[0].text() == "已复制"

        dlg.open_btn.click()
        assert opened == [str(out)]
        dlg.deleteLater()

    def test_pending_dialog_shows_placeholder_and_disables_open(self, qapp, tmp_path):
        from wfp.ui.detail_dialog import FileDetailDialog
        from wfp.ui.widgets import ElidedLabel

        src = tmp_path / "待处理.docx"
        src.write_text("x", encoding="utf-8")
        dlg = FileDetailDialog(None, name=src.name, path=str(src), status="pending")
        assert dlg.status_pill.status() == "pending"
        assert "尚未处理" in dlg.detail_view.placeholderText()
        assert dlg.detail_view.toPlainText() == ""
        assert not dlg.open_btn.isEnabled()
        paths = [w for w in dlg.findChildren(ElidedLabel) if w.objectName() == "DetailPath"]
        assert len(paths) == 1
        dlg.deleteLater()

    def test_failed_dialog_shows_message_note(self, qapp, tmp_path):
        from wfp.ui.detail_dialog import FileDetailDialog
        from wfp.ui.widgets import ElidedLabel

        src = tmp_path / "损坏文档.docx"
        src.write_text("x", encoding="utf-8")
        dlg = FileDetailDialog(
            None,
            name=src.name,
            path=str(src),
            status="failed",
            message="模拟失败原因",
            details="处理日志",
        )
        notes = [w for w in dlg.findChildren(ElidedLabel) if w.objectName() == "DetailNote"]
        assert [w.fullText() for w in notes] == ["模拟失败原因"]
        assert "color:" in notes[0].styleSheet()
        assert not dlg.open_btn.isEnabled()
        dlg.deleteLater()

    def test_detail_button_opens_dialog(self, window, monkeypatch, tmp_path):
        from wfp.ui import main_window as mw

        src = tmp_path / "示例.docx"
        src.write_text("x", encoding="utf-8")
        window._add_paths([str(src)])
        seen = {}

        class FakeDialog:
            def __init__(self, parent, **kwargs):
                seen.update(kwargs)

            def exec(self):
                return 1

        monkeypatch.setattr(mw, "FileDetailDialog", FakeDialog)
        window._show_file_detail(str(src))
        assert seen["name"] == "示例.docx"
        assert seen["status"] == "pending"

    def test_titlebar_matches_dialog_surface_for_every_theme(self, qapp, tmp_path):
        from wfp.ui.detail_dialog import FileDetailDialog
        from wfp.ui.theme import _titlebar_colors, tokens_for
        from wfp.ui.theme_presets import THEME_SPECS

        detail = FileDetailDialog(
            None, name="样例.docx", path=str(tmp_path / "样例.docx"), status="pending"
        )
        plain_dialog = QDialog()
        message_box = QMessageBox()
        input_dialog = QInputDialog()
        plain_window = QWidget()
        # 弹框底色是 QSS 的 @surface，标题栏默认跟随；非弹框窗口保持 app_bg
        popups = [detail, plain_dialog, message_box, input_dialog]
        for spec in THEME_SPECS:
            tid = spec["id"]
            tokens = tokens_for(tid)
            for popup in popups:
                bg, fg = _titlebar_colors(popup, tid)
                assert bg == tokens["surface"], (tid, type(popup).__name__)
                assert fg == tokens["text_strong"], tid
            bg, _ = _titlebar_colors(plain_window, tid)
            assert bg == tokens["app_bg"], tid
        for widget in (*popups, plain_window):
            widget.deleteLater()


class TestDocxPreviewIntegration:
    """列表「预览」入口、系统能力判断与 .docx 限制提示。"""

    @pytest.fixture
    def preview_on(self, window):
        window._set_preview_enabled(True)
        yield
        window._set_preview_enabled(False)

    def test_preview_button_opens_preview_for_docx(self, window, preview_on, tmp_path, monkeypatch):
        from docx import Document

        from wfp.ui import preview_dialog as preview_module

        src = tmp_path / "示例文档.docx"
        Document().save(str(src))
        opened = []
        monkeypatch.setattr(
            preview_module, "preview_support", lambda: preview_module.PreviewSupport(True)
        )
        monkeypatch.setattr(
            preview_module, "open_docx_preview", lambda p, **kw: opened.append((p, kw))
        )
        window._add_paths([str(src)])
        holder = window.file_list.cellWidget(0, 2)
        assert holder.preview_btn.text() == "预览"
        assert holder.preview_btn.isEnabled() is True
        assert "系统浏览器" in holder.preview_btn.toolTip()
        holder.preview_btn.click()
        assert len(opened) == 1
        assert opened[0][0] == str(src)
        assert "browser_id" in opened[0][1]
        window._remove_file_path(str(src))

    def test_preview_disabled_when_system_lacks_capability(
        self, window, preview_on, tmp_path, monkeypatch
    ):
        from wfp.ui import preview_dialog as preview_module

        src = tmp_path / "能力检测.docx"
        src.write_bytes(b"x")
        monkeypatch.setattr(
            preview_module,
            "preview_support",
            lambda: preview_module.PreviewSupport(False, "系统未检测到默认浏览器"),
        )
        window._add_paths([str(src)])
        holder = window.file_list.cellWidget(0, 2)
        assert holder.preview_btn.isEnabled() is False
        assert "当前系统不支持预览" in holder.preview_btn.toolTip()
        assert "系统未检测到默认浏览器" in holder.preview_btn.toolTip()

        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        window._preview_file(str(src))
        assert infos and "不支持文档预览" in infos[0][2]
        assert "系统未检测到默认浏览器" in infos[0][2]
        window._remove_file_path(str(src))

    def test_preview_uses_configured_browser_id(self, window, tmp_path, monkeypatch):
        from wfp.ui import preview_dialog as preview_module

        src = tmp_path / "浏览器选择.docx"
        src.write_bytes(b"x")
        calls = []
        monkeypatch.setattr(
            preview_module, "preview_support", lambda: preview_module.PreviewSupport(True)
        )
        monkeypatch.setattr(
            preview_module,
            "open_docx_preview",
            lambda p, **kw: calls.append((p, kw)),
        )
        window._set_preview_browser("chrome")
        try:
            window._preview_file(str(src))
        finally:
            window._set_preview_browser("default")
        assert calls == [(str(src), {"browser_id": "chrome"})]

    def test_preview_only_allows_existing_docx(self, window, tmp_path, monkeypatch):
        from wfp.ui import preview_dialog as preview_module

        infos, warnings, opened = [], [], []
        monkeypatch.setattr(
            preview_module, "preview_support", lambda: preview_module.PreviewSupport(True)
        )
        monkeypatch.setattr(preview_module, "open_docx_preview", lambda p: opened.append(p))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warnings.append(a)))

        legacy = tmp_path / "旧格式.doc"
        legacy.write_bytes(b"legacy")
        sketch = tmp_path / "旧格式.wps"
        sketch.write_bytes(b"legacy")
        plain = tmp_path / "说明.txt"
        plain.write_text("text", encoding="utf-8")
        missing = tmp_path / "不存在.docx"

        window._preview_file(str(legacy))
        window._preview_file(str(sketch))
        window._preview_file(str(plain))
        assert len(infos) == 3
        assert "仅支持预览 .docx" in infos[0][2] and ".doc / .wps" in infos[0][2]
        assert "仅支持预览 .docx" in infos[1][2]
        assert "仅支持预览 .docx" in infos[2][2]
        assert opened == []

        window._preview_file(str(missing))
        assert warnings and "文件不存在" in warnings[0][2]


class TestProcessorTabs:
    """左侧处理方式标签页使用简短文案。"""

    def test_tabs_use_short_labels(self, window):
        assert window.tab_file_btn.text() == "文档处理"
        assert window.tab_text_btn.text() == "文本处理"
        window.tab_text_btn.setChecked(True)
        assert window.stack.currentIndex() == 1
        window.tab_file_btn.setChecked(True)
        assert window.stack.currentIndex() == 0


class TestMacAppMenu:
    """macOS 应用菜单：关于 / 检查更新… / 偏好设置… / 退出，及系统标准项中文翻译。"""

    def test_qt_chinese_translator_covers_standard_menu_items(self, qapp):
        from PySide6.QtCore import QCoreApplication

        from wfp.ui.app import _install_qt_translator

        _install_qt_translator(qapp)
        assert QCoreApplication.translate("MAC_APPLICATION_MENU", "Hide %1") == "隐藏 %1"
        assert QCoreApplication.translate("MAC_APPLICATION_MENU", "Hide Others") == "隐藏其他"
        assert QCoreApplication.translate("MAC_APPLICATION_MENU", "Show All") == "全部显示"
        assert QCoreApplication.translate("MAC_APPLICATION_MENU", "Services") == "服务"

    def test_native_app_menu_actions_and_roles(self, fresh_window, monkeypatch, qapp):
        from PySide6.QtGui import QAction, QKeySequence
        from PySide6.QtWidgets import QMenu

        from wfp.version import APP_NAME

        win = fresh_window
        win._install_native_app_menu()
        qapp.processEvents()

        about = win._native_about_action
        check_update = win._native_check_update_action
        preferences = win._native_preferences_action
        quit_action = win._native_quit_action

        assert about.text() == f"关于 {APP_NAME}"
        assert about.menuRole() == QAction.MenuRole.ApplicationSpecificRole
        assert check_update.text() == "检查更新…"
        assert check_update.menuRole() == QAction.MenuRole.ApplicationSpecificRole
        assert preferences.text() == "偏好设置…"
        assert preferences.menuRole() == QAction.MenuRole.ApplicationSpecificRole
        assert preferences.shortcut() == QKeySequence(QKeySequence.StandardKey.Preferences)
        assert quit_action.text() == f"退出 {APP_NAME}"
        assert quit_action.menuRole() == QAction.MenuRole.QuitRole
        assert quit_action.shortcut() == QKeySequence(QKeySequence.StandardKey.Quit)
        # Qt 6 Cocoa 只会把 QMenu 内的角色动作合并进系统应用菜单，因此这些动作必须
        # 挂在菜单栏下的承载子菜单里，而不是直接 addAction 到 menuBar（那样会被丢弃）
        holder = win._native_app_menu_holder
        assert isinstance(holder, QMenu)
        assert holder.menuAction() in win.menuBar().actions()
        assert holder.actions() == [about, check_update, preferences, quit_action]

        calls = []

        class FakeDialog:
            def __init__(self, provider, apply_cb, log_cb, **kwargs):
                self.kwargs = dict(kwargs)
                self.checked = False
                calls.append(self)

            def start_update_check(self):
                self.checked = True

            def exec(self):
                return 0

        monkeypatch.setattr(mw_module, "SettingsDialog", FakeDialog)
        preferences.trigger()
        assert calls[-1].kwargs.get("initial_page") is None
        assert calls[-1].checked is False
        about.trigger()
        assert calls[-1].kwargs.get("initial_page") == "about"
        assert calls[-1].checked is False
        check_update.trigger()
        assert calls[-1].kwargs.get("initial_page") == "updates"
        assert calls[-1].checked is True


class TestThemeMenu:
    """主题切换菜单：Windows 标题栏下拉菜单与 macOS 系统菜单栏共用同一份动作。"""

    def test_titlebar_theme_menu_lists_all_themes_and_switches(self, window, qapp):
        from wfp.ui.theme import THEME_SPECS

        # 离屏 / Windows 分支：标题栏「主题」下拉菜单（macOS 走系统菜单栏，动作相同）
        btn = window.theme_menu_btn
        assert btn.text() == "主题"
        menu = btn.menu()
        assert menu is not None
        actions = [a for a in menu.actions() if a.isCheckable()]
        assert len(actions) == 14 == len(THEME_SPECS)
        assert [a.data() for a in actions] == [s["id"] for s in THEME_SPECS]
        assert [a.data() for a in actions if a.isChecked()] == [window._current_theme_id()]
        try:
            target = next(a for a in actions if a.data() == "dark_lacquer")
            target.trigger()
            qapp.processEvents()
            assert window._current_theme_id() == "dark_lacquer"
            assert [a.data() for a in actions if a.isChecked()] == ["dark_lacquer"]
            # 标题栏月亮/太阳按钮快捷切换后，菜单勾选同步
            window.theme_btn.click()
            qapp.processEvents()
            assert [a.data() for a in actions if a.isChecked()] == [window._current_theme_id()]
        finally:
            window._apply_theme_id("light_snow")
            qapp.processEvents()

    def test_native_menu_bar_can_host_theme_menu(self, fresh_window, qapp):
        win = fresh_window
        win._install_native_theme_menu()
        qapp.processEvents()
        menu = win._native_theme_menu
        assert menu.title() == "主题"
        actions = [a for a in menu.actions() if a.isCheckable()]
        assert len(actions) == 14
        assert [a.data() for a in actions if a.isChecked()] == [win._current_theme_id()]


class TestSvgControls:
    """下拉箭头使用 SVG 图标；菜单弹窗为圆角透明窗口。"""

    def test_combo_chevron_is_svg_and_painted(self, window, qapp):
        from pathlib import Path
        from wfp.ui.theme import build_stylesheet
        from wfp.ui.widgets import WheelSafeComboBox, _combo_arrow_pixmap

        qss = build_stylesheet("light_snow")
        assert "QComboBox::down-arrow {\n    image: none;" in qss
        assert 'url("@arrow_down")' not in qss
        asset = (
            Path(__file__).resolve().parents[1] / "src" / "wfp" / "ui" / "assets" / "arrow_down.svg"
        )
        assert asset.exists()
        combo = window.panel.entries["page_number_align"]
        assert isinstance(combo, WheelSafeComboBox)
        pix = _combo_arrow_pixmap("#64748B", 1.0)
        assert not pix.isNull() and pix.width() == 12 and pix.height() == 12

    def test_menus_are_rounded_translucent_windows(self, window):
        from PySide6.QtCore import Qt
        from wfp.ui.widgets import RoundedMenu

        for menu in (window._add_menu, window.theme_menu_btn.menu()):
            assert isinstance(menu, RoundedMenu)
            assert menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            assert menu.windowFlags() & Qt.WindowType.FramelessWindowHint


class TestResponsiveLayout:
    """参数面板随宽度自适应（3 组 / 2 组），分割条可正常拖动。"""

    def test_params_grid_adapts_to_panel_width(self, qapp):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QScrollArea
        from wfp.ui.params_panel import ParamsPanel

        panel = ParamsPanel(
            installed_fonts=["宋体"],
            show_template_bar=False,
            show_footer=False,
            enable_autosave=False,
        )
        try:
            wide, narrow = panel._wide_threshold, panel._narrow_threshold
            assert narrow < wide
            panel.resize(wide + 40, 600)
            panel.show()
            qapp.processEvents()
            assert panel._grid_pairs == 3
            counts_wide = [grid.count() for grid, _ in panel._section_specs]
            expected = 2 * len(panel.entries) + len(panel.checks)
            assert sum(counts_wide) == expected

            # 变窄：每行自动降为两组，控件一个不少（重排而非丢弃）
            panel.resize(narrow + 20, 600)
            qapp.processEvents()
            assert panel._grid_pairs == 2
            counts_narrow = [grid.count() for grid, _ in panel._section_specs]
            assert sum(counts_narrow) == expected
            assert counts_narrow == counts_wide

            # 再窄：降到每行一组，仍完整铺满且不出现横向滚动条
            panel.resize(max(220, narrow - 60), 600)
            assert _wait_until(lambda: panel._grid_pairs == 1, timeout=2.0)
            scroll = panel.findChild(QScrollArea)
            assert scroll.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            assert _wait_until(
                lambda: scroll.widget().minimumSizeHint().width() <= scroll.viewport().width(),
                timeout=2.0,
            )
            assert _wait_until(lambda: scroll.horizontalScrollBar().maximum() == 0, timeout=2.0)
            assert [grid.count() for grid, _ in panel._section_specs] == counts_wide

            # 再拉宽：恢复三组布局
            panel.resize(wide + 40, 600)
            qapp.processEvents()
            assert panel._grid_pairs == 3
            assert panel.entries["margin_top"].isVisible()
        finally:
            panel.close()
            panel.deleteLater()

    def test_splitter_drag_respects_min_and_panels_resize(self, fresh_window, qapp):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QScrollArea

        win = fresh_window
        win.resize(1220, 820)
        win.show()
        qapp.processEvents()
        win._apply_splitter_defaults()
        qapp.processEvents()
        total = win.splitter.width()
        assert total >= 900
        left, right = win.splitter.sizes()
        assert left >= win.splitter.widget(0).minimumWidth()
        assert right >= win.splitter.widget(1).minimumWidth()
        assert left + right + win.splitter.handleWidth() == pytest.approx(total, abs=2)

        # 右侧参数区设置了最小宽度（2 组布局所需），窗口最小宽度能容纳左右两栏最小宽
        panel = win.panel
        assert panel.minimumWidth() == panel.min_content_width() == panel._narrow_threshold
        assert win.minimumWidth() >= (
            win.splitter.widget(0).minimumWidth() + panel.minimumWidth() + win.splitter.handleWidth()
        )
        # 默认宽度下右侧参数面板自适应选择列数，内容不会超出可用宽度被裁切
        assert panel._grid_pairs in (2, 3)
        assert panel.card.minimumSizeHint().width() + 26 <= panel.width()

        # 往左拖到底：左栏停在最小宽度，右栏吃掉剩余空间
        win.splitter.setSizes([200, total - 200])
        qapp.processEvents()
        dragged_left, dragged_right = win.splitter.sizes()
        assert dragged_left == win.splitter.widget(0).minimumWidth()
        assert dragged_right > right

        # 往右拖到底：右栏停在最小宽度，左栏不会被挤没
        win.splitter.setSizes([total - 200, 200])
        qapp.processEvents()
        dragged_left, dragged_right = win.splitter.sizes()
        assert dragged_right == win.splitter.widget(1).minimumWidth()
        assert dragged_left > 0

        # 拖到最窄时右栏停在最小宽度，仍保持 2 组完整布局且始终不出现横向滚动条
        assert dragged_right == panel.minimumWidth()
        assert panel._grid_pairs == 2
        scroll = panel.findChild(QScrollArea)
        assert scroll.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        assert scroll.horizontalScrollBar().maximum() == 0


class TestDividerSplitter:
    """左右分栏之间的可见分割线（中间一条 1px 细线，颜色跟随主题）。"""

    def test_splitter_uses_visible_divider_handle(self, window, qapp):
        from wfp.ui.widgets import DividerSplitter, _DividerHandle

        splitter = window.splitter
        assert isinstance(splitter, DividerSplitter)
        assert splitter.handleWidth() == 10
        handle = splitter.handle(1)
        assert isinstance(handle, _DividerHandle)

        window.show()
        qapp.processEvents()
        handle.repaint()
        image = handle.grab().toImage()
        assert image.width() == 10 and image.height() > 0
        expected = handle._line_color(handle).name()
        row = image.height() // 2
        cols = [
            x
            for x in range(image.width())
            if image.pixelColor(x, row).name() == expected
        ]
        # 只在中间画一条线，左右留白
        assert len(cols) == 1
        assert abs(cols[0] - image.width() // 2) <= 1
        # 线贯穿整个手柄高度（顶部/底部也有线）
        assert image.pixelColor(cols[0], 0).name() == expected
        assert image.pixelColor(cols[0], image.height() - 1).name() == expected

    def test_divider_color_follows_theme_switch(self, window, qapp):
        from wfp.ui.widgets import _DividerHandle

        window.show()
        qapp.processEvents()
        handle = window.splitter.handle(1)
        assert isinstance(handle, _DividerHandle)
        light = handle._line_color(handle).name()
        try:
            window._apply_theme_id("dark_ink")
            qapp.processEvents()
            handle.repaint()
            dark = handle._line_color(handle).name()
            assert dark != light
            image = handle.grab().toImage()
            row = image.height() // 2
            cols = [
                x
                for x in range(image.width())
                if image.pixelColor(x, row).name() == dark
            ]
            assert len(cols) == 1
            assert image.pixelColor(cols[0], 0).name() == dark
        finally:
            window._apply_theme_id("light_snow")
            qapp.processEvents()


class TestUpdateQuitFallback:
    def test_force_exit_calls_os_exit(self, monkeypatch):
        # 兜底强制退出路径：确保自动更新后旧进程一定退出，重启脚本只启动一个实例
        calls = []
        monkeypatch.setattr(mw_module.os, "_exit", lambda code: calls.append(code))
        MainWindow._force_exit_for_update()
        assert calls == [0]


class TestTopBarUpdateBadge:
    def test_update_button_uses_svg_icon_and_shows_only_when_update_available(self, window, monkeypatch):
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QColor, QIcon, QImage

        from wfp.platform.updater import UpdateCheckResult
        from wfp.ui.theme import tokens_for

        button = window.update_btn
        assert button.parentWidget() is window.top_bar
        assert button.objectName() == "IconButton"
        assert (button.width(), button.height()) == (32, 32)
        assert button.text() == ""
        assert not button.icon().isNull()

        def solid_colors(pixmap):
            image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
            return {
                QColor(image.pixel(x, y)).name().lower()
                for x in range(image.width())
                for y in range(image.height())
                if QColor.fromRgba(image.pixel(x, y)).alpha() >= 250
            }

        # 初始没有检测结果：隐藏
        window.update_manager.result = None
        window._refresh_update_button()
        assert button.isHidden()

        # 有新版本：显示在顶栏右侧（主题按钮左侧），使用中性配色的 SVG 图标
        window.update_manager.result = UpdateCheckResult(
            status="update_available",
            current_version="1.0.0",
            latest_version="9.9.9",
            release_url="https://example.test/releases/v9.9.9",
        )
        window._refresh_update_button()
        assert not button.isHidden()
        assert button.text() == ""
        assert "9.9.9" in button.toolTip()
        layout = window.top_bar.layout()
        assert layout.indexOf(button) < layout.indexOf(window.theme_btn)

        tokens = tokens_for(window._current_theme_id())
        normal = button.icon().pixmap(QSize(20, 20), QIcon.Mode.Normal, QIcon.State.Off)
        normal_colors = solid_colors(normal)
        assert tokens["text_label"].lower() in normal_colors
        assert tokens["primary"].lower() not in normal_colors
        hover = button.icon().pixmap(QSize(20, 20), QIcon.Mode.Active, QIcon.State.Off)
        assert tokens["text_strong"].lower() in solid_colors(hover)

        # 点击图标打开设置的更新管理页
        calls = []
        monkeypatch.setattr(window, "_open_settings_page", lambda page=None, **kw: calls.append(page))
        button.click()
        assert calls == ["updates"]

        # 更新到最新（无可用更新）后隐藏
        window.update_manager.result = UpdateCheckResult(
            status="up_to_date",
            current_version="9.9.9",
            latest_version="9.9.9",
        )
        window._refresh_update_button()
        assert button.isHidden()
        window.update_manager.result = None
        window._refresh_update_button()

    def test_update_icon_uses_ring_and_arrow_asset_tinted_by_every_theme(self, window):
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QColor, QIcon, QImage

        from wfp.ui.theme import THEME_SPECS, tokens_for

        def solid_colors(pixmap):
            image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
            return {
                QColor(image.pixel(x, y)).name().lower()
                for x in range(image.width())
                for y in range(image.height())
                if QColor.fromRgba(image.pixel(x, y)).alpha() >= 250
            }

        button = window.update_btn
        # 所有主题都用同一枚中性图标（圆环 + 实心向下箭头），颜色跟随主题 token
        for spec in THEME_SPECS:
            tokens = tokens_for(spec["id"])
            window._refresh_update_icon(spec["id"])
            normal = button.icon().pixmap(QSize(20, 20), QIcon.Mode.Normal, QIcon.State.Off)
            normal_colors = solid_colors(normal)
            assert normal_colors, spec["id"]
            assert tokens["text_label"].lower() in normal_colors, spec["id"]
            # 不写死固定色（例如状态绿），避免和主题主色/底色冲突
            assert tokens["primary"].lower() not in normal_colors, spec["id"]
            assert "#16a34a" not in normal_colors, spec["id"]
            hover = button.icon().pixmap(QSize(20, 20), QIcon.Mode.Active, QIcon.State.Off)
            assert tokens["text_strong"].lower() in solid_colors(hover), spec["id"]
        window._refresh_update_icon()

    def test_update_tooltip_is_translated(self):
        from wfp import i18n

        source = "发现新版本 v{}，点击前往更新管理"
        assert i18n.translate(source, "en") != source
        assert i18n.translate(source, "zh_TW") != source
        assert i18n.translate("发现新版本 v{}", "en") != "发现新版本 v{}"
        assert i18n.translate("打开设置—更新管理，查看并安装 v{}", "en") != "打开设置—更新管理，查看并安装 v{}"
