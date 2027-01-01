"""界面语言设置：语言元数据、ui.json 存取、Qt 内置翻译切换与分段选择器。"""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from wfp import i18n
from wfp.platform import config_store


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        from wfp.ui.app import create_app

        app = create_app([])
    return app


@pytest.fixture
def ui_home(tmp_path, monkeypatch):
    home = tmp_path / ".icewords"
    monkeypatch.setattr(config_store, "app_home_dir", lambda: home)
    monkeypatch.setattr(config_store, "ui_prefs_path", lambda: home / "ui.json")
    return home


class TestLanguageMetadata:
    def test_supported_languages(self):
        assert i18n.LANGUAGES == (
            ("en", "English"),
            ("zh_CN", "简体中文"),
            ("zh_TW", "繁體中文"),
        )
        assert i18n.SUPPORTED_LANGUAGES == ("en", "zh_CN", "zh_TW")
        assert i18n.DEFAULT_LANGUAGE == "zh_CN"

    def test_normalize_language_falls_back_to_default(self):
        assert i18n.normalize_language("en") == "en"
        assert i18n.normalize_language("zh_TW") == "zh_TW"
        assert i18n.normalize_language("zh_CN") == "zh_CN"
        # 不在支持列表（如旧配置里的 ru）或空值回退到默认语言
        assert i18n.normalize_language("ru") == "zh_CN"
        assert i18n.normalize_language("") == "zh_CN"
        assert i18n.normalize_language(None) == "zh_CN"
        assert i18n.normalize_language("  ") == "zh_CN"

    def test_language_label(self):
        assert i18n.language_label("en") == "English"
        assert i18n.language_label("zh_CN") == "简体中文"
        assert i18n.language_label("zh_TW") == "繁體中文"
        assert i18n.language_label("unknown") == "简体中文"

    def test_qt_translation_names(self):
        assert i18n.qt_translation_name("zh_CN") == "qtbase_zh_CN"
        assert i18n.qt_translation_name("zh_TW") == "qtbase_zh_TW"
        assert i18n.qt_translation_name("en") is None


class TestLanguagePreference:
    def test_default_simplified_chinese(self, ui_home):
        assert config_store.load_language() == "zh_CN"

    def test_save_language_writes_ui_json(self, ui_home):
        config_store.save_language("en")
        prefs = json.loads((ui_home / "ui.json").read_text(encoding="utf-8"))
        assert prefs["language"] == "en"
        assert config_store.load_language() == "en"

    def test_unknown_saved_value_falls_back(self, ui_home):
        ui_home.mkdir(parents=True, exist_ok=True)
        (ui_home / "ui.json").write_text('{"language": "ru"}', encoding="utf-8")
        assert config_store.load_language() == "zh_CN"

    def test_save_invalid_value_normalizes(self, ui_home):
        config_store.save_language("fr")
        prefs = json.loads((ui_home / "ui.json").read_text(encoding="utf-8"))
        assert prefs["language"] == "zh_CN"


class TestQtLanguageTranslator:
    def test_apply_qt_language_switches_translator(self, qapp):
        try:
            installed = i18n.apply_qt_language(qapp, "zh_CN")
            assert installed is not None
            assert getattr(qapp, "_wfp_qt_translator", None) is installed
            assert QCoreApplication.translate("MAC_APPLICATION_MENU", "Services") == "服务"

            assert i18n.apply_qt_language(qapp, "en") is None
            assert getattr(qapp, "_wfp_qt_translator", None) is None
            assert QCoreApplication.translate("MAC_APPLICATION_MENU", "Services") == "Services"

            traditional = i18n.apply_qt_language(qapp, "zh_TW")
            assert traditional is not None
            translated = QCoreApplication.translate("MAC_APPLICATION_MENU", "Services")
            assert translated not in ("Services", "服务")
        finally:
            i18n.apply_qt_language(qapp, "zh_CN")


class TestLanguageSegmented:
    def test_lists_three_languages_and_switches(self, qapp, ui_home):
        from wfp.ui.widgets import LanguageSegmented

        switcher = LanguageSegmented(current="zh_CN")
        assert switcher.labels() == ["English", "简体中文", "繁體中文"]
        assert switcher.current_language() == "zh_CN"
        assert switcher.button("zh_CN").isChecked() is True
        assert switcher.button("en").isChecked() is False
        assert switcher.button("zh_TW").isChecked() is False

        events = []
        switcher.languageChanged.connect(events.append)
        switcher.button("en").click()
        assert switcher.current_language() == "en"
        assert events == ["en"]
        assert switcher.button("en").isChecked() is True
        assert switcher.button("zh_CN").isChecked() is False

        # 重复点击当前语言不再发出信号
        switcher.button("en").click()
        assert events == ["en"]

        # 程序化切换默认不发信号
        switcher.set_language("zh_TW")
        assert switcher.current_language() == "zh_TW"
        assert switcher.button("zh_TW").isChecked() is True
        assert events == ["en"]
        switcher.set_language("en", emit=True)
        assert events == ["en", "en"]
        switcher.deleteLater()

    def test_unknown_initial_language_falls_back(self, qapp, ui_home):
        from wfp.ui.widgets import LanguageSegmented

        switcher = LanguageSegmented(current="ru")
        assert switcher.current_language() == "zh_CN"
        assert switcher.button("zh_CN").isChecked() is True
        switcher.deleteLater()


class TestTranslationCatalog:
    def test_catalogs_cover_every_supported_non_source_language(self):
        for code in i18n.SUPPORTED_LANGUAGES:
            if code == i18n.DEFAULT_LANGUAGE:
                continue
            path = i18n.LOCALES_DIR / f"{code}.json"
            assert path.is_file(), path
            catalog = json.loads(path.read_text(encoding="utf-8"))
            assert catalog, code
            # 每条译文都非空（部分繁体字形与简体相同，不强制与源文案不同）
            for source, target in catalog.items():
                assert isinstance(target, str) and target.strip()

    def test_translate_uses_catalog_and_falls_back_to_source(self):
        assert i18n.translate("开始处理", "en") == "Start"
        assert i18n.translate("开始处理", "zh_TW") == "開始處理"
        assert i18n.translate("开始处理", "zh_CN") == "开始处理"
        # 未收录的文案回退原文
        assert i18n.translate("未收录的文案", "en") == "未收录的文案"

    def test_tr_follows_active_language(self, qapp, ui_home):
        try:
            i18n.set_active_language("en")
            assert i18n.tr("开始处理") == "Start"
            assert i18n.tr("{} 个文件").format(3) == "3 files"
            i18n.set_active_language("zh_TW")
            assert i18n.tr("开始处理") == "開始處理"
            i18n.set_active_language("zh_CN")
            assert i18n.tr("开始处理") == "开始处理"
        finally:
            i18n.set_active_language("zh_CN")


class TestTranslatedWidgets:
    def test_nav_sidebar_translates_titles_and_tooltips(self, qapp, ui_home):
        from wfp.ui.nav_sidebar import NavSidebar

        try:
            i18n.set_active_language("en")
            sidebar = NavSidebar()
            button = sidebar.add_item("layout", "文档排版", "nav_layout.svg")
            assert button.title == "Formatting"
            assert button.toolTip() == "Formatting"
            assert sidebar.settings_btn.title == "Settings"
            sidebar.set_collapsed(True, emit=False)
            assert sidebar.toggle_btn.toolTip() == "Show sidebar"
            sidebar.deleteLater()

            i18n.set_active_language("zh_TW")
            tw_sidebar = NavSidebar()
            tw_button = tw_sidebar.add_item("layout", "文档排版", "nav_layout.svg")
            assert tw_button.title == "文件排版"
            assert tw_sidebar.settings_btn.title == "設定"
            tw_sidebar.deleteLater()
        finally:
            i18n.set_active_language("zh_CN")


class TestFullUiCatalogCoverage:
    def test_catalogs_share_identical_keys(self):
        en = json.loads((i18n.LOCALES_DIR / "en.json").read_text(encoding="utf-8"))
        tw = json.loads((i18n.LOCALES_DIR / "zh_TW.json").read_text(encoding="utf-8"))
        assert set(en) == set(tw)
        # 关键界面文案均已收录
        for key in (
            "参数设置",
            "页面设置",
            "正文与层级",
            "标题样式",
            "表格内容（实验功能）",
            "其他元素",
            "通用开关",
            "输出目录",
            "预览配置",
            "更新管理",
            "处理详情",
            "字体检查：配置字体均可用。",
        ):
            assert key in en, key
            assert key in tw, key

    def test_theme_display_name_follows_language(self, qapp, ui_home):
        from wfp.ui.theme import theme_display_name

        try:
            i18n.set_active_language("zh_CN")
            assert theme_display_name("light_snow") == "素雪 Snow"
            i18n.set_active_language("en")
            assert theme_display_name("light_snow") == "Snow"
            i18n.set_active_language("zh_TW")
            assert theme_display_name("light_snow") == "素雪 Snow"
        finally:
            i18n.set_active_language("zh_CN")

    def test_params_panel_translates_labels_but_keeps_font_data(self, qapp, ui_home):
        from wfp.config import DEFAULT_CONFIG
        from wfp.ui.params_panel import ParamsPanel

        try:
            i18n.set_active_language("en")
            panel = ParamsPanel()
            panel.apply_config(DEFAULT_CONFIG)
            from PySide6.QtWidgets import QLabel

            label_texts = {lbl.text() for lbl in panel.findChildren(QLabel)}
            assert "Heading 1 font" in label_texts
            assert "Heading 1 size" in label_texts
            # 英文字号显示译文，但回写配置仍是原始中文字体名与数值字号
            assert panel.entries["h1_size"].currentText() == "No. 3 (16pt)"
            assert panel.entries["h1_font"].currentText() == "黑体"
            cfg = panel.collect_config()
            assert cfg["title_font"] == DEFAULT_CONFIG["title_font"]
            assert cfg["h1_font"] == DEFAULT_CONFIG["h1_font"]
            assert cfg["body_font"] == DEFAULT_CONFIG["body_font"]
            assert cfg["h1_size"] == 16
            assert cfg["blank_line_mode"] == DEFAULT_CONFIG["blank_line_mode"]
            panel.deleteLater()
        finally:
            i18n.set_active_language("zh_CN")


class TestLiveLanguageSwitch:
    """在设置中切换语言后，已打开的界面（主窗口 + 设置窗口）应实时刷新。"""

    def _build(self, qapp, ui_home, monkeypatch):
        from wfp.config import DEFAULT_CONFIG
        from wfp.ui.main_window import MainWindow
        from wfp.ui.template_dialog import SettingsDialog

        # 避免测试期间读写真实配置目录
        ui_home.mkdir(parents=True, exist_ok=True)
        (ui_home / "ui.json").write_text('{"language": "zh_CN"}', encoding="utf-8")
        i18n.reset_language_cache()
        i18n.set_active_language("zh_CN")
        window = MainWindow()
        window.resize(1180, 760)
        window.show()
        qapp.processEvents()
        dialog = SettingsDialog(
            window.panel.collect_config,
            window.panel.apply_named_template,
            window.append_app_log,
            on_theme_change=window._apply_theme_id,
            current_theme_provider=window._current_theme_id,
            installed_fonts=window.installed_fonts,
            update_manager=window.update_manager,
            parent=window,
        )
        dialog.show()
        qapp.processEvents()
        return window, dialog

    def test_switch_to_english_updates_open_windows_immediately(self, qapp, ui_home, monkeypatch):
        window, dialog = self._build(qapp, ui_home, monkeypatch)
        try:
            assert window.start_btn.text() == "开始处理"
            assert dialog.windowTitle() == "设置"
            assert dialog.nav_list.item(0).text() == "常规"

            dialog.language_switcher.button("en").click()
            qapp.processEvents()

            assert window.windowTitle().startswith("Word Formatter Pro")
            assert window.start_btn.text() == "Start"
            assert window.count_chip.text() == "0 files"
            assert window.remove_files_btn.text() == "Remove"
            assert window.clear_list_btn.text() == "Clear"
            assert dialog.windowTitle() == "Settings"
            assert dialog.search_edit.placeholderText() == "Search settings"
            assert dialog.nav_list.item(0).text() == "General"
            assert dialog.current_theme_label.fullText().startswith("Current theme: ")
            assert "宣纸" not in dialog.current_theme_label.fullText()
            # 参数面板：标签/字号显示译文，字体名仍为原始数据
            from PySide6.QtWidgets import QLabel

            label_texts = {lbl.text() for lbl in window.panel.findChildren(QLabel)}
            assert "Heading 1 size" in label_texts
            assert window.panel.entries["h1_size"].currentText() == "No. 3 (16pt)"
            assert window.panel.entries["h1_font"].currentText() == "黑体"
            assert window.panel.sections[0]._title == "Page setup"
            assert "Language" in {lbl.text() for lbl in dialog.general_page.findChildren(QLabel)}
            cfg = window.panel.collect_config()
            assert cfg["h1_size"] == 16
            assert cfg["h1_font"] == "黑体"
        finally:
            dialog.close()
            window.close()
            dialog.deleteLater()
            window.deleteLater()
            i18n.apply_qt_language(qapp, "zh_CN")

    def test_switch_traditional_and_back_restores_texts(self, qapp, ui_home, monkeypatch):
        window, dialog = self._build(qapp, ui_home, monkeypatch)
        try:
            dialog.language_switcher.button("zh_TW").click()
            qapp.processEvents()
            assert dialog.nav_list.item(0).text() == "一般"
            assert window.start_btn.text() == "開始處理"
            assert window.panel.entries["h1_size"].currentText() == "三號 (16pt)"
            assert dialog.windowTitle() == "設定"

            dialog.language_switcher.button("zh_CN").click()
            qapp.processEvents()
            assert dialog.nav_list.item(0).text() == "常规"
            assert window.start_btn.text() == "开始处理"
            assert window.remove_files_btn.text() == "移除文件"
            assert window.clear_list_btn.text() == "清空列表"
            assert window.panel.entries["h1_size"].currentText() == "三号 (16pt)"
            assert window.panel.sections[0]._title == "页面设置"
            assert dialog.windowTitle() == "设置"
        finally:
            dialog.close()
            window.close()
            dialog.deleteLater()
            window.deleteLater()
            i18n.apply_qt_language(qapp, "zh_CN")
