"""Offscreen GUI tests (PySide6)."""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from docx import Document
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox, QPushButton

from wfp.config import DEFAULT_CONFIG
from wfp.engine.core import WordProcessor
from wfp.platform import config_store as config_store_module
from wfp.platform import templates as template_store
from wfp.ui import main_window as mw_module
from wfp.ui.app import create_app
from wfp.ui.help_text import SEPARATOR_TEXT, build_help_text
from wfp.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = create_app([])
    return app


@pytest.fixture
def window(qapp, monkeypatch, tmp_path):
    hs_dir = tmp_path / "hs-words"
    monkeypatch.setattr(config_store_module, "user_config_path", lambda: hs_dir / "config.json")
    monkeypatch.setattr(config_store_module, "ui_prefs_path", lambda: hs_dir / "ui.json")
    monkeypatch.setattr(config_store_module, "app_home_dir", lambda: hs_dir)
    monkeypatch.setattr(config_store_module, "default_output_dir", lambda: hs_dir / "Downloads")
    config = dict(DEFAULT_CONFIG)
    config["margin_top"] = 2.9
    monkeypatch.setattr(
        mw_module, "load_initial_config", lambda: (config, "测试配置")
    )
    win = MainWindow()
    yield win
    win.close()
    win.deleteLater()
    qapp.processEvents()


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
        assert "已恢复内置默认配置" in window.log_view.toPlainText()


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
        items = [window.file_list.item(i).text() for i in range(window.file_list.count())]
        assert sorted(items) == sorted([str(f1), str(f2), str(f3)])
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

    def test_cancel_warning_dialog_logs_and_returns(self, window, monkeypatch):
        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Cancel)
        )
        window._start_processing()
        assert window.is_processing is False
        assert "用户已取消操作" in window.log_view.toPlainText()

    def test_direct_text_full_flow(self, window, tmp_path, monkeypatch):
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: infos.append(("ERR",) + a)))

        def forbid_dialog(*args, **kwargs):
            raise AssertionError("conversion must not open output file dialogs")

        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(forbid_dialog))
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(forbid_dialog))
        out_path = tmp_path / "hs-words" / "Downloads" / "formatted_document.docx"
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
        assert window.start_btn.text() == "开始排版"
        assert window.progress_bar.value() == 100
        assert any("文档排版成功" in str(info) for info in infos)

        # A second text run must not overwrite the first output file.
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        window._start_processing()
        assert _wait_until(lambda: not window.is_processing), "second worker did not finish in time"
        assert (out_path.parent / "formatted_document_1.docx").exists()

    def test_batch_files_flow(self, window, tmp_path, monkeypatch):
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: infos.append(("ERR",) + a)))

        def forbid_dialog(*args, **kwargs):
            raise AssertionError("conversion must not open output file dialogs")

        monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(forbid_dialog))
        monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(forbid_dialog))
        out_dir = tmp_path / "hs-words" / "Downloads"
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


class TestAutoSaveConfig:
    def test_no_save_as_buttons_remain(self, window):
        panel = window.panel
        assert not hasattr(panel, "load_config")
        assert not hasattr(panel, "save_config")
        assert not hasattr(panel, "save_default_config")
        assert panel.reset_defaults_btn.text() == "恢复内置默认"
        assert "自动保存" in panel.config_status_label.fullText()

    def test_edit_autosaves_to_fixed_config_path(self, window, tmp_path):
        cfg_path = tmp_path / "hs-words" / "config.json"
        assert not cfg_path.exists()
        window.panel.entries["margin_top"].setText("2.35")
        assert _wait_until(lambda: cfg_path.exists(), timeout=3.0)
        saved = __import__("json").loads(cfg_path.read_text(encoding="utf-8"))
        assert saved["margin_top"] == pytest.approx(2.35)
        assert str(cfg_path) in window.panel.config_status_label.fullText()

    def test_checkbox_and_combo_changes_autosave(self, window, tmp_path):
        cfg_path = tmp_path / "hs-words" / "config.json"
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

    def test_reset_defaults_autosaves_defaults(self, window, tmp_path):
        cfg_path = tmp_path / "hs-words" / "config.json"
        window.panel.entries["margin_top"].setText("9.9")
        window.panel.flush_autosave()
        assert __import__("json").loads(cfg_path.read_text(encoding="utf-8"))["margin_top"] == pytest.approx(9.9)
        window.panel.reset_defaults()
        window.panel.flush_autosave()
        saved = __import__("json").loads(cfg_path.read_text(encoding="utf-8"))
        assert saved == {k: DEFAULT_CONFIG[k] for k in DEFAULT_CONFIG}

    def test_close_flushes_pending_autosave(self, window, tmp_path):
        cfg_path = tmp_path / "hs-words" / "config.json"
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

    def test_top_bar_uses_svg_logo(self, window):
        from PySide6.QtWidgets import QLabel

        logo = window.findChild(QLabel, "AppLogo")
        assert logo is not None
        expected = 20 if window._use_native_titlebar else 28
        assert logo.size().width() == expected and logo.size().height() == expected
        pix = logo.pixmap()
        assert pix is not None and not pix.isNull()
        assert pix.width() >= expected and pix.height() >= expected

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


class TestTemplateBar:
    def test_initial_placeholder_and_save_creates_file(self, window, tmp_path, monkeypatch):
        panel = window.panel
        assert panel.template_combo.currentIndex() == 0
        assert panel.template_combo.currentData() is None
        assert panel.template_combo.itemText(0) == "选择配置模板…"
        assert panel.save_template_btn.text() == "新建模板"

        panel.entries["margin_top"].setText("2.45")
        panel.checks["enable_table_formatting"].setChecked(True)
        monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("测试模板A", True)))
        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        panel.save_template_btn.click()

        tpl_file = tmp_path / "hs-words" / "template" / "测试模板A.json"
        assert tpl_file.is_file()
        saved = __import__("json").loads(tpl_file.read_text(encoding="utf-8"))
        assert saved["margin_top"] == pytest.approx(2.45)
        assert saved["enable_table_formatting"] is True
        assert panel.template_combo.currentData() == "测试模板A"
        assert panel.save_template_btn.text() == "保存模板"
        assert infos and "测试模板A" in infos[0][2]
        assert "已保存配置模板" in window.log_view.toPlainText()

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
        assert "已更新配置模板" in window.log_view.toPlainText()

        # 切回占位项后按钮恢复为新建模板
        panel.template_combo.setCurrentIndex(0)
        assert panel.save_template_btn.text() == "新建模板"

    def test_selecting_template_applies_and_autosaves(self, window, tmp_path):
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
        assert "已套用配置模板" in window.log_view.toPlainText()
        panel.flush_autosave()
        current = __import__("json").loads(
            (tmp_path / "hs-words" / "config.json").read_text(encoding="utf-8")
        )
        assert current["enable_table_formatting"] is True

    def test_save_template_overwrite_and_invalid_name(self, window, tmp_path, monkeypatch):
        panel = window.panel
        template_store.save_template("已有模板", {**DEFAULT_CONFIG, "margin_top": 1.0})
        panel.refresh_templates()
        panel.entries["margin_top"].setText("2.0")
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))

        # invalid name rejected
        warnings = []
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warnings.append(a)))
        monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("a/b", True)))
        panel.save_template_btn.click()
        assert warnings and "不能包含" in warnings[0][2]

        # overwrite declined -> unchanged
        monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("已有模板", True)))
        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)
        )
        panel.save_template_btn.click()
        assert template_store.load_template("已有模板")["margin_top"] == pytest.approx(1.0)

        # overwrite accepted -> updated
        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
        )
        panel.save_template_btn.click()
        assert template_store.load_template("已有模板")["margin_top"] == pytest.approx(2.0)
        assert panel.template_combo.currentData() == "已有模板"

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
    def test_static_palette_driven_stylesheet(self, qapp):
        from wfp.ui.theme import build_palette, build_stylesheet, normalize_theme_mode

        light_qss = build_stylesheet("light")
        dark_qss = build_stylesheet("dark")
        assert "@" not in light_qss and "@" not in dark_qss
        # The stylesheet is shared by both themes; colors come from palette roles.
        assert light_qss == dark_qss
        assert "palette(highlight)" in light_qss and "palette(window)" in light_qss
        assert "combobox-popup: 0" in light_qss
        # The debug log stays a dark console with readable light text in both themes.
        assert "QPlainTextEdit#LogView {\n    background-color: #0F172A;" in light_qss
        assert "color: #D7E0EE;" in light_qss
        assert light_qss.startswith("\nQWidget {\n    color: palette(window-text);\n}")
        assert "font-family" not in light_qss.split("QWidget {", 1)[1][:120]
        assert "* {" not in light_qss

        light_palette = build_palette("light")
        dark_palette = build_palette("dark")
        assert light_palette.window().color().name() == "#f2f5fa"
        assert dark_palette.window().color().name() == "#0e1524"
        assert light_palette.highlight().color().name() == "#2563eb"
        assert dark_palette.highlight().color().name() == "#4f8ef7"
        assert normalize_theme_mode("DARK") == "dark" and normalize_theme_mode(None) == "light"

    def test_theme_switch_in_settings_updates_app_and_persists(self, window, tmp_path, qapp, monkeypatch):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPalette
        from wfp.ui.template_dialog import SettingsDialog

        window.show()
        QApplication.processEvents()
        from PySide6.QtCore import Qt

        assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
        dialog = SettingsDialog(
            window.panel.collect_config,
            window.panel.apply_named_template,
            window.append_log,
            on_theme_change=window._apply_theme_mode,
            current_theme_provider=window._current_theme_mode,
            on_show_help=window._show_help_window,
            on_reset_layout=window._reset_layout,
            parent=window,
        )
        dialog.show()
        assert dialog.theme_combo.currentData() == "light"
        window_sheet = window.styleSheet()
        dialog_sheet = dialog.styleSheet()
        assert window_sheet and "palette(" in window_sheet
        assert qapp.styleSheet() == ""

        # Switching themes must not re-apply any stylesheet (only palette + polish).
        swapped = []
        monkeypatch.setattr(window, "setStyleSheet", lambda s: swapped.append(s))
        monkeypatch.setattr(dialog, "setStyleSheet", lambda s: swapped.append(s))

        dialog.theme_combo.setCurrentIndex(dialog.theme_combo.findData("dark"))
        assert qapp.property("wfpTheme") == "dark"
        assert swapped == []
        assert window.styleSheet() == window_sheet
        assert dialog.styleSheet() == dialog_sheet
        assert qapp.styleSheet() == ""
        # 主窗口为透明无边框圆角窗口（Window 角色透明），其内容跟随应用调色板
        assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#0e1524"
        assert window.palette().color(QPalette.ColorRole.AlternateBase).name() == "#172133"
        assert dialog.palette().color(QPalette.ColorRole.Window).name() == "#0e1524"
        if qapp.styleHints().colorScheme() != Qt.ColorScheme.Unknown:
            assert qapp.styleHints().colorScheme() == Qt.ColorScheme.Dark
        prefs = tmp_path / "hs-words" / "ui.json"
        assert prefs.is_file()
        assert __import__("json").loads(prefs.read_text(encoding="utf-8"))["theme"] == "dark"
        assert "已切换为深色模式" in window.log_view.toPlainText()

        dialog.theme_combo.setCurrentIndex(dialog.theme_combo.findData("light"))
        assert qapp.property("wfpTheme") == "light"
        assert swapped == []
        assert qapp.styleSheet() == ""
        assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#f2f5fa"
        assert window.palette().color(QPalette.ColorRole.AlternateBase).name() == "#ffffff"
        assert dialog.palette().color(QPalette.ColorRole.Window).name() == "#f2f5fa"
        if qapp.styleHints().colorScheme() != Qt.ColorScheme.Unknown:
            assert qapp.styleHints().colorScheme() == Qt.ColorScheme.Light
        assert __import__("json").loads(prefs.read_text(encoding="utf-8"))["theme"] == "light"
        dialog.close()

    def test_top_bar_keeps_settings_and_theme_entries(self, window, monkeypatch):
        from PySide6.QtWidgets import QPushButton

        texts = [b.text() for b in window.findChildren(QPushButton)]
        assert "设置" not in texts  # settings is now an icon-only button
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

    def test_theme_combo_is_wheel_safe(self, window):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from wfp.ui.template_dialog import SettingsDialog
        from wfp.ui.widgets import WheelSafeComboBox

        dialog = SettingsDialog(
            window.panel.collect_config,
            window.panel.apply_named_template,
            window.append_log,
            on_theme_change=window._apply_theme_mode,
            current_theme_provider=window._current_theme_mode,
            parent=window,
        )
        dialog.show()
        combo = dialog.theme_combo
        assert isinstance(combo, WheelSafeComboBox)
        before = combo.currentIndex()
        event = QWheelEvent(
            QPointF(5, 5),
            QPointF(5, 5),
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(combo, event)
        assert combo.currentIndex() == before
        assert event.isAccepted() is False
        dialog.close()
