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
