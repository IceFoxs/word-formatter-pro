"""Storage + settings dialog tests for formatting templates (synthetic data only)."""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QLabel, QMessageBox

from wfp.config import DEFAULT_CONFIG
from wfp.platform import config_store, templates as template_store
from wfp.ui import template_dialog as template_dialog_module
from wfp.ui.app import create_app
from wfp.ui.rename_dialog import TemplateRenameDialog
from wfp.ui.template_dialog import SettingsDialog


def _nav_labels(dialog, visible_only: bool = False):
    """导航列表中的真实导航项文本（跳过用于顶到底部的占位项）。"""
    nav = dialog.nav_list
    labels = []
    for row in range(nav.count()):
        item = nav.item(row)
        if item.data(Qt.ItemDataRole.UserRole) == "__spacer__":
            continue
        if visible_only and item.isHidden():
            continue
        labels.append(item.text())
    return labels


def _nav_row(dialog, label: str) -> int:
    nav = dialog.nav_list
    for row in range(nav.count()):
        item = nav.item(row)
        if item.data(Qt.ItemDataRole.UserRole) == "__spacer__":
            continue
        if item.text() == label:
            return row
    raise AssertionError(f"导航项不存在：{label}")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = create_app([])
    return app


@pytest.fixture
def tpl_dir(tmp_path, monkeypatch):
    directory = tmp_path / ".icewords" / "template"
    monkeypatch.setattr(template_store, "template_dir", lambda: directory)
    return directory


class TestConfigLocations:
    def test_default_paths_under_user_home(self):
        home = config_store.app_home_dir()
        assert home == config_store.user_home_dir() / ".icewords"
        assert config_store.user_config_dir() == home
        assert config_store.user_config_path() == home / "config.json"
        assert template_store.template_dir() == home / "template"
        assert config_store.default_output_dir() == config_store.user_downloads_dir()
        assert config_store.ui_prefs_path() == home / "ui.json"

    def test_legacy_home_migrates_files_without_overwriting(self, tmp_path, monkeypatch):
        old = tmp_path / "hs-words"
        new = tmp_path / ".icewords"
        (old / "template").mkdir(parents=True)
        (old / "config.json").write_text('{"a": 1}', encoding="utf-8")
        (old / "ui.json").write_text('{"theme": "dark_slate"}', encoding="utf-8")
        (old / "template" / "默认.json").write_text("{}", encoding="utf-8")
        (new / "template").mkdir(parents=True)
        (new / "config.json").write_text('{"keep": true}', encoding="utf-8")
        monkeypatch.setattr(config_store, "app_home_dir", lambda: new)

        assert config_store.legacy_app_home_dir() == old
        assert config_store.migrate_legacy_app_home() is True
        assert json.loads((new / "config.json").read_text(encoding="utf-8")) == {"keep": True}
        assert json.loads((new / "ui.json").read_text(encoding="utf-8")) == {"theme": "dark_slate"}
        assert (new / "template" / "默认.json").is_file()
        # 旧目录保持原样，重复迁移不再复制
        assert (old / "config.json").is_file()
        assert config_store.migrate_legacy_app_home() is False

    def test_migrate_legacy_configuration_reports_home_migration(self, tmp_path, monkeypatch):
        old = tmp_path / "hs-words"
        new = tmp_path / ".icewords"
        old.mkdir()
        (old / "ui.json").write_text("{\"theme\": \"light_snow\"}", encoding="utf-8")
        monkeypatch.setattr(config_store, "app_home_dir", lambda: new)
        monkeypatch.setattr(config_store, "ui_prefs_path", lambda: new / "ui.json")
        monkeypatch.setattr(config_store, "user_config_path", lambda: new / "config.json")
        monkeypatch.setattr(config_store, "legacy_platform_config_path", lambda: tmp_path / "none.json")
        monkeypatch.setattr(template_store, "template_dir", lambda: new / "template")

        report = template_store.migrate_legacy_configuration()
        assert report["home_migrated"] is True
        assert any("迁移" in str(d) for d in report["details"])
        assert (new / "ui.json").is_file()
        # 第二次调用已无可迁移内容
        report2 = template_store.migrate_legacy_configuration()
        assert report2["home_migrated"] is False

    def test_downloads_dir_detection(self, monkeypatch, tmp_path):
        import sys

        if sys.platform == "win32":
            # Windows 使用系统“下载”Known Folder，不走 XDG 配置
            assert config_store._xdg_downloads_dir(tmp_path) is None
            assert config_store.user_downloads_dir() == config_store.user_home_dir() / "Downloads"
            return
        if sys.platform == "darwin":
            assert config_store.user_downloads_dir() == config_store.user_home_dir() / "Downloads"
        xdg_config = tmp_path / "xdg"
        xdg_config.mkdir()
        (xdg_config / "user-dirs.dirs").write_text(
            'XDG_DOWNLOAD_DIR="$HOME/MyDownloads"\n', encoding="utf-8"
        )
        monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg_config))
        monkeypatch.delenv("XDG_DOWNLOAD_DIR", raising=False)
        home = tmp_path / "home"
        assert config_store._xdg_downloads_dir(home) == home / "MyDownloads"

    def test_home_resolution_macos_and_windows(self):
        from pathlib import Path

        assert config_store._home_from_env({"HOME": "/Users/demo"}, False) == Path("/Users/demo")
        assert config_store._home_from_env({}, False) is None
        assert config_store._home_from_env({"USERPROFILE": r"C:\Users\demo"}, True) == Path(r"C:\Users\demo")
        assert config_store._home_from_env({"HOMEDRIVE": "D:", "HOMEPATH": r"\Users\demo"}, True) == Path(r"D:\Users\demo")
        assert config_store._home_from_env({"HOME": "/c/Users/demo"}, True) == Path("/c/Users/demo")
        assert config_store._home_from_env({}, True) is None

    def test_app_home_follows_home_env(self, monkeypatch, tmp_path):
        monkeypatch.setattr(config_store, "_home_from_env", lambda environ, is_windows: tmp_path)
        assert config_store.app_home_dir() == tmp_path / ".icewords"
        assert config_store.user_config_path() == tmp_path / ".icewords" / "config.json"

    def test_settings_dialog_initial_page_selects_nav(self, qapp, tpl_dir):
        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
            log_callback=lambda message: None,
            initial_page="about",
        )
        dialog.show()
        # initial_page 打开即定位到「关于」页
        current_key = dialog.nav_list.currentItem().data(Qt.ItemDataRole.UserRole)
        assert current_key == "about"
        assert dialog.stack.currentIndex() == dialog._page_indices["about"]
        dialog.select_page("updates")
        assert dialog.nav_list.currentItem().data(Qt.ItemDataRole.UserRole) == "updates"
        assert dialog.stack.currentIndex() == dialog._page_indices["updates"]
        dialog.close()

    def test_settings_dialog_misc_callbacks(self, qapp, tpl_dir):
        events = []
        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
            log_callback=lambda message: None,
            on_theme_change=lambda theme_id: events.append(("theme", theme_id)),
            current_theme_provider=lambda: "dark",
            on_show_help=lambda parent: events.append(("help", parent)),
            on_reset_layout=lambda: events.append(("reset", None)),
        )
        dialog.show()
        # 设置对话框内容底色为 @app_bg，原生标题栏需跟随同色
        assert dialog.property("wfpTitlebarBg") == "app_bg"
        assert dialog.theme_gallery.current_theme() == "dark_ink"
        assert dialog.help_btn.isEnabled() and dialog.reset_layout_btn.isEnabled()
        dialog.help_btn.click()
        dialog.reset_layout_btn.click()
        assert ("help", dialog) in events
        assert ("reset", None) in events
        # 在外观页点击主题卡片触发回调（传入具体主题 id）
        dialog.theme_gallery.button("light_lilac").click()
        assert ("theme", "light_lilac") in events
        dialog.close()


class TestTemplateStorage:
    def test_save_list_load_overwrite_delete(self, tpl_dir):
        assert template_store.list_templates() == []
        path = template_store.save_template("我的模板", {**DEFAULT_CONFIG, "margin_top": 2.1})
        assert path == tpl_dir / "我的模板.json"
        assert path.is_file()
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert raw["margin_top"] == pytest.approx(2.1)
        assert list(raw.keys()) == list(DEFAULT_CONFIG.keys())

        entries = template_store.list_templates()
        assert [e["name"] for e in entries] == ["我的模板"]
        assert template_store.load_template("我的模板")["margin_top"] == pytest.approx(2.1)
        assert template_store.template_exists("我的模板") is True

        template_store.save_template("我的模板", {**DEFAULT_CONFIG, "margin_top": 3.0})
        assert template_store.load_template("我的模板")["margin_top"] == pytest.approx(3.0)

        template_store.save_template("另一模板", dict(DEFAULT_CONFIG))
        names = [e["name"] for e in template_store.list_templates()]
        assert set(names) == {"我的模板", "另一模板"}

        assert template_store.delete_template("我的模板") is True
        assert template_store.load_template("我的模板") is None
        assert template_store.delete_template("我的模板") is False

    def test_rename_and_conflict(self, tpl_dir):
        template_store.save_template("旧名", {**DEFAULT_CONFIG, "margin_left": 1.4})
        template_store.save_template("占用名", dict(DEFAULT_CONFIG))
        assert template_store.rename_template("旧名", "新名") is True
        assert template_store.load_template("旧名") is None
        assert template_store.load_template("新名")["margin_left"] == pytest.approx(1.4)
        with pytest.raises(FileExistsError):
            template_store.rename_template("新名", "占用名")
        assert template_store.rename_template("不存在", "随便") is False

    @pytest.mark.parametrize(
        "bad_name",
        ["", "   ", "x" * 41, "a/b", "a\\b", "a:b", "a*b", "a?b", 'a"b', "a<b", "a|b", "CON", "com1", "结尾点."],
    )
    def test_invalid_names_rejected(self, tpl_dir, bad_name):
        ok, message = template_store.validate_template_name(bad_name)
        assert not ok and message
        with pytest.raises(ValueError):
            template_store.save_template(bad_name, dict(DEFAULT_CONFIG))

    def test_corrupt_and_non_object_files_ignored(self, tpl_dir):
        tpl_dir.mkdir(parents=True, exist_ok=True)
        (tpl_dir / "坏文件.json").write_text("{oops", encoding="utf-8")
        (tpl_dir / "数组.json").write_text("[1, 2, 3]", encoding="utf-8")
        (tpl_dir / "说明.txt").write_text("not a template", encoding="utf-8")
        template_store.save_template("正常模板", dict(DEFAULT_CONFIG))
        names = [e["name"] for e in template_store.list_templates()]
        assert names == ["正常模板"]
        assert template_store.load_template("坏文件") is None

    def test_legacy_keys_normalized_when_loading(self, tpl_dir):
        tpl_dir.mkdir(parents=True, exist_ok=True)
        (tpl_dir / "旧版.json").write_text(
            json.dumps({"use_times_new_roman": True, "remove_blank_lines": False}),
            encoding="utf-8",
        )
        cfg = template_store.load_template("旧版")
        assert cfg["use_custom_english_font"] is True
        assert cfg["blank_line_mode"] == "保留单个空行，多个空行保留至1个空行"
        assert set(cfg.keys()) == set(DEFAULT_CONFIG.keys())

    def test_unique_template_name(self, tpl_dir):
        assert template_store.unique_template_name("我的模板") == "我的模板"
        template_store.save_template("我的模板", dict(DEFAULT_CONFIG))
        assert template_store.unique_template_name("我的模板") == "我的模板 2"


class TestSettingsDialog:
    def _make(self, current, applied, **kwargs):
        return SettingsDialog(
            current_config_provider=lambda: dict(current),
            apply_callback=lambda name: applied.append(name),
            log_callback=lambda message: None,
            **kwargs,
        )

    def test_empty_state_and_full_editor(self, qapp, tpl_dir):
        current = {**DEFAULT_CONFIG, "margin_top": 2.85}
        dialog = self._make(current, [])
        dialog.show()
        assert dialog.template_list.count() == 0
        assert dialog.save_btn.isEnabled() is False
        assert dialog.apply_btn.isEnabled() is False
        assert not hasattr(dialog, "rename_btn")
        assert dialog.delete_btn.isEnabled() is False
        assert dialog.save_as_btn.isEnabled() is True
        # 编辑器包含主界面全部参数与 6 个可折叠分区
        assert len(dialog.editor.collect_config()) == 48
        assert dialog.editor.collect_config()["margin_top"] == pytest.approx(2.85)
        assert [sec._title for sec in dialog.editor.sections] == [
            "页面设置", "标题样式", "正文与层级", "表格内容（实验功能）", "其他元素", "通用开关",
        ]
        dialog.close()

    def test_select_template_loads_editor_and_save_updates_file(self, qapp, tpl_dir, monkeypatch):
        template_store.save_template("方案甲", {**DEFAULT_CONFIG, "margin_top": 2.0})
        template_store.save_template("方案乙", {**DEFAULT_CONFIG, "margin_top": 3.0})
        infos = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: infos.append(a)))
        dialog = self._make(DEFAULT_CONFIG, [])
        dialog.show()
        assert dialog.template_list.count() == 2
        for row in range(dialog.template_list.count()):
            if dialog.template_list.item(row).data(Qt.ItemDataRole.UserRole) == "方案甲":
                dialog.template_list.setCurrentRow(row)
                break
        selected = dialog._selected_name()
        assert selected == "方案甲"
        assert dialog.editor_title.text() == f"编辑模板：{selected}"
        assert dialog.editor.collect_config()["margin_top"] == pytest.approx(2.0)
        assert dialog.save_btn.isEnabled() and dialog.apply_btn.isEnabled()

        # 在设置中修改模板的全部配置并保存
        dialog.editor.entries["margin_top"].setText("1.65")
        dialog.editor.checks["enable_table_formatting"].setChecked(True)
        dialog.editor.entries["title_font"].setEditText("华文中宋")
        dialog.save_btn.click()
        saved = template_store.load_template(selected)
        assert saved["margin_top"] == pytest.approx(1.65)
        assert saved["enable_table_formatting"] is True
        assert saved["title_font"] == "华文中宋"
        assert infos and "已更新配置模板" in infos[-1][2]
        # 其他模板不受影响
        other = "方案乙" if selected == "方案甲" else "方案甲"
        assert template_store.load_template(other)["margin_top"] == pytest.approx(3.0)

    def test_save_as_new_rename_delete_apply(self, qapp, tpl_dir, monkeypatch):
        template_store.save_template("方案甲", {**DEFAULT_CONFIG, "margin_top": 2.3})
        template_store.save_template("方案乙", {**DEFAULT_CONFIG, "margin_top": 2.4})
        applied = []
        dialog = self._make(DEFAULT_CONFIG, applied)
        dialog.show()
        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
        )
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))

        # 另存为新模板（保存编辑器当前配置）
        dialog.editor.entries["margin_top"].setText("2.75")
        prompts = iter(["新模板"])
        monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: (next(prompts), True)))
        dialog.save_as_btn.click()
        assert template_store.load_template("新模板")["margin_top"] == pytest.approx(2.75)
        assert dialog._selected_name() == "新模板"

        # 重命名：模板列表项右键菜单 → 重命名（不再有独立按钮）
        class _FakeRenameDialog:
            def __init__(self, parent, old_name):
                self.old_name = old_name
                self.new_name = "新模板改"

            def exec(self):
                return QDialog.DialogCode.Accepted

        class _FakeMenu:
            def __init__(self, *a, **k):
                self.token = object()
                self.text = ""

            def addAction(self, text):
                self.text = text
                return self.token

            def exec(self, *a):
                return self.token

        monkeypatch.setattr(template_dialog_module, "TemplateRenameDialog", _FakeRenameDialog)
        monkeypatch.setattr(template_dialog_module, "RoundedMenu", _FakeMenu)
        assert not hasattr(dialog, "rename_btn")
        dialog.nav_list.setCurrentRow(_nav_row(dialog, "配置模板"))
        qapp.processEvents()
        item = dialog.template_list.currentItem()
        assert item is not None and item.data(Qt.ItemDataRole.UserRole) == "新模板"
        dialog._on_template_context_menu(dialog.template_list.visualItemRect(item).center())
        assert template_store.load_template("新模板") is None
        assert template_store.load_template("新模板改") is not None
        assert dialog._selected_name() == "新模板改"

        # 应用：先保存编辑器改动，再回调主界面
        dialog.editor.entries["margin_left"].setText("1.25")
        dialog.apply_btn.click()
        assert applied == ["新模板改"]
        assert template_store.load_template("新模板改")["margin_left"] == pytest.approx(1.25)

        # 删除当前选中的模板
        dialog2 = self._make(DEFAULT_CONFIG, applied)
        dialog2.show()
        count_before = dialog2.template_list.count()
        deleted_name = dialog2._selected_name()
        dialog2.delete_btn.click()
        assert dialog2.template_list.count() == count_before - 1
        assert template_store.load_template(deleted_name) is None

    def test_rename_conflict_warns(self, qapp, tpl_dir, monkeypatch):
        template_store.save_template("甲", dict(DEFAULT_CONFIG))
        template_store.save_template("乙", dict(DEFAULT_CONFIG))
        warnings = []

        class _ConflictRenameDialog:
            def __init__(self, parent, old_name):
                self.old_name = old_name
                self.new_name = "乙"

            def exec(self):
                return QDialog.DialogCode.Accepted

        class _FakeMenu:
            def __init__(self, *a, **k):
                self.token = object()

            def addAction(self, text):
                return self.token

            def exec(self, *a):
                return self.token

        monkeypatch.setattr(template_dialog_module, "TemplateRenameDialog", _ConflictRenameDialog)
        monkeypatch.setattr(template_dialog_module, "RoundedMenu", _FakeMenu)
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warnings.append(a)))
        dialog = self._make(DEFAULT_CONFIG, [])
        dialog.show()
        dialog.nav_list.setCurrentRow(_nav_row(dialog, "配置模板"))
        qapp.processEvents()
        for row in range(dialog.template_list.count()):
            if dialog.template_list.item(row).data(Qt.ItemDataRole.UserRole) == "甲":
                dialog.template_list.setCurrentRow(row)
                break
        assert dialog._selected_name() == "甲"
        item = dialog.template_list.currentItem()
        dialog._on_template_context_menu(dialog.template_list.visualItemRect(item).center())
        assert warnings and "重命名失败" in warnings[0][1]
        assert template_store.template_exists("甲")

    def test_rename_context_menu_ignores_empty_area(self, qapp, tpl_dir, monkeypatch):
        from PySide6.QtCore import QPoint

        template_store.save_template("甲", dict(DEFAULT_CONFIG))
        dialog = self._make(DEFAULT_CONFIG, [])
        dialog.show()
        dialog.nav_list.setCurrentRow(_nav_row(dialog, "配置模板"))
        qapp.processEvents()
        assert dialog.template_list.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu
        called = []
        monkeypatch.setattr(
            template_dialog_module,
            "RoundedMenu",
            lambda *a, **k: called.append(True),
        )
        # 点击列表空白处（底部）不弹菜单
        empty = QPoint(4, dialog.template_list.viewport().height() - 2)
        assert dialog.template_list.itemAt(empty) is None
        dialog._on_template_context_menu(empty)
        assert called == []


class TestTemplateRenameDialog:
    def test_inline_validation_accepts_valid_rename(self, qapp, tpl_dir, monkeypatch):
        template_store.save_template("甲", dict(DEFAULT_CONFIG))
        template_store.save_template("乙", dict(DEFAULT_CONFIG))
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应弹框")))
        )
        dialog = TemplateRenameDialog(None, "甲")
        dialog.show()
        assert dialog.windowTitle() == "重命名模板"
        assert dialog.name_edit.text() == "甲"
        assert dialog.error_label.isHidden()

        # 空名 / 非法字符 / 重名：就地提示错误，不关闭对话框
        dialog.name_edit.setText("   ")
        dialog.ok_btn.click()
        assert not dialog.error_label.isHidden() and "不能为空" in dialog.error_label.text()
        assert dialog.result() == 0

        dialog.name_edit.setText("a/b")
        dialog.ok_btn.click()
        assert "不能包含" in dialog.error_label.text()

        dialog.name_edit.setText("乙")
        dialog.ok_btn.click()
        assert "已存在名为“乙”的模板" in dialog.error_label.text()
        assert dialog.new_name is None

        # 重新输入时错误提示自动消失；合法名称通过
        dialog.name_edit.setText("甲改")
        assert dialog.error_label.isHidden()
        dialog.ok_btn.click()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.new_name == "甲改"

    def test_same_name_or_cancel_rejects(self, qapp, tpl_dir):
        template_store.save_template("甲", dict(DEFAULT_CONFIG))
        dialog = TemplateRenameDialog(None, "甲")
        dialog.show()
        dialog.name_edit.setText("甲")
        dialog.ok_btn.click()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert dialog.new_name is None

        dialog2 = TemplateRenameDialog(None, "甲")
        dialog2.show()
        dialog2.cancel_btn.click()
        assert dialog2.result() == QDialog.DialogCode.Rejected
        assert dialog2.new_name is None


class TestSettingsLayout:
    def test_sidebar_navigation_switches_pages(self, qapp, tpl_dir, monkeypatch):
        from wfp.platform import updater

        # 切到“更新管理”页会触发更新日志加载，测试里不走真实网络
        monkeypatch.setattr(updater, "fetch_releases", lambda *a, **k: ())
        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
        )
        dialog.show()
        labels = _nav_labels(dialog)
        assert labels == ["常规", "外观", "预览配置", "配置模板", "模板与迁移", "更新管理", "软件日志", "关于"]
        assert dialog.stack.currentIndex() == 0
        for label, index in (
            ("外观", 1),
            ("预览配置", 2),
            ("配置模板", 3),
            ("模板与迁移", 4),
            ("更新管理", 5),
            ("软件日志", 6),
            ("关于", 7),
        ):
            dialog.nav_list.setCurrentRow(_nav_row(dialog, label))
            assert dialog.stack.currentIndex() == index
        assert dialog.nav_list.width() > 150
        dialog.close()

    def test_sidebar_nav_icons_groups_and_about_pinned_bottom(self, qapp, tpl_dir, monkeypatch):
        from PySide6.QtWidgets import QLabel

        from wfp.platform import updater

        monkeypatch.setattr(updater, "fetch_releases", lambda *a, **k: ())
        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
        )
        dialog.show()
        for _ in range(10):
            QApplication.processEvents()
        nav = dialog.nav_list
        # 每个导航项都有图标，搜索框也带图标
        for row in range(nav.count()):
            item = nav.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == "__spacer__":
                continue
            assert not item.icon().isNull(), item.text()
        assert not dialog.search_icon_action.icon().isNull()
        assert dialog.search_edit.placeholderText() == "搜索设置"
        # 分组分隔线与旧“设置”分组标题已移除
        assert nav._divider_rows == [_nav_row(dialog, "配置模板"), _nav_row(dialog, "更新管理")]
        assert not [label for label in dialog.findChildren(QLabel, "SettingsNavSection")]
        # 所有导航项完整可见，“关于”固定在侧栏底部
        viewport = nav.viewport().rect()
        for row in range(nav.count()):
            item = nav.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == "__spacer__":
                continue
            rect = nav.visualItemRect(item)
            assert rect.top() >= 0 and rect.bottom() <= viewport.height(), item.text()
        about_rect = nav.visualItemRect(nav.item(_nav_row(dialog, "关于")))
        assert about_rect.bottom() >= viewport.height() - 12
        assert nav.verticalScrollBar().maximum() == 0
        dialog.close()

    def test_templates_editor_is_built_lazily(self, qapp, tpl_dir):
        template_store.save_template("测试模板", {**DEFAULT_CONFIG, "margin_top": 2.2})
        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
        )
        dialog.show()
        # 常规页不构建重型参数编辑器，避免切换主题/打开设置时重建数百控件
        assert dialog._editor is None
        assert dialog.template_list.count() == 1
        dialog.nav_list.setCurrentRow(_nav_row(dialog, "配置模板"))
        assert dialog._editor is not None
        assert dialog.editor.collect_config()["margin_top"] == pytest.approx(2.2)
        dialog.close()

    def test_search_filters_navigation_items(self, qapp, tpl_dir):
        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
        )
        dialog.show()
        dialog.search_edit.setText("迁移")
        assert _nav_labels(dialog, visible_only=True) == ["模板与迁移"]
        assert dialog.stack.currentIndex() == 4

        dialog.search_edit.setText("预览")
        assert _nav_labels(dialog, visible_only=True) == ["预览配置"]
        assert dialog.stack.currentIndex() == 2

        dialog.search_edit.setText("主题")
        assert _nav_labels(dialog, visible_only=True) == ["外观"]
        assert dialog.stack.currentIndex() == 1

        dialog.search_edit.setText("输出")
        assert _nav_labels(dialog, visible_only=True) == ["常规"]

        dialog.search_edit.setText("不存在的关键词")
        assert _nav_labels(dialog, visible_only=True) == []

        dialog.search_edit.setText("")
        assert _nav_labels(dialog, visible_only=True) == [
            "常规", "外观", "预览配置", "配置模板", "模板与迁移", "更新管理", "软件日志", "关于",
        ]
        dialog.close()


class TestOutputDirectorySetting:
    def test_output_dir_setting_persists_and_restores(self, qapp, tpl_dir, tmp_path, monkeypatch):
        hs_dir = tmp_path / ".icewords"
        monkeypatch.setattr(config_store, "app_home_dir", lambda: hs_dir)
        monkeypatch.setattr(config_store, "ui_prefs_path", lambda: hs_dir / "ui.json")
        downloads = tmp_path / "Downloads"
        monkeypatch.setattr(config_store, "user_downloads_dir", lambda: downloads)
        events = []
        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
            log_callback=lambda message: None,
            current_theme_provider=lambda: "light",
            on_output_dir_change=lambda: events.append("changed"),
        )
        dialog.show()
        assert dialog.output_path_label.fullText() == str(downloads)
        assert dialog.restore_output_dir_btn.isEnabled() is False

        custom = tmp_path / "custom_out"
        custom.mkdir()
        monkeypatch.setattr(
            QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(custom))
        )
        dialog.change_output_dir_btn.click()
        assert config_store.load_output_dir_setting() == str(custom)
        assert config_store.resolved_output_dir() == custom
        assert dialog.output_path_label.fullText() == f"{custom}（自定义）"
        assert dialog.restore_output_dir_btn.isEnabled() is True
        prefs = json.loads((hs_dir / "ui.json").read_text(encoding="utf-8"))
        assert prefs["output_dir"] == str(custom)
        assert events == ["changed"]

        dialog.restore_output_dir_btn.click()
        assert config_store.load_output_dir_setting() is None
        assert config_store.resolved_output_dir() == downloads
        assert dialog.output_path_label.fullText() == str(downloads)
        assert dialog.restore_output_dir_btn.isEnabled() is False
        assert events == ["changed", "changed"]
        dialog.close()


class TestPreviewSettings:
    """设置 → 预览配置：启用开关与预览浏览器选择（写入 ui.json，并回调主窗口）。"""

    def _prepare(self, tmp_path, monkeypatch):
        from wfp.platform import browsers as browser_module

        hs_dir = tmp_path / ".icewords"
        monkeypatch.setattr(config_store, "app_home_dir", lambda: hs_dir)
        monkeypatch.setattr(config_store, "ui_prefs_path", lambda: hs_dir / "ui.json")
        detected = [
            browser_module.Browser("chrome", "Google Chrome", "/Applications/Google Chrome.app"),
            browser_module.Browser("firefox", "Firefox", "/Applications/Firefox.app"),
        ]
        monkeypatch.setattr(browser_module, "detect_browsers", lambda: detected)
        monkeypatch.setattr(browser_module, "default_browser_id", lambda: "chrome")
        from wfp.ui import preview_dialog as preview_module

        monkeypatch.setattr(
            preview_module, "preview_support", lambda: preview_module.PreviewSupport(True)
        )
        return hs_dir

    def test_preview_disabled_by_default_and_toggle_persists(self, qapp, tpl_dir, tmp_path, monkeypatch):
        from wfp.ui import preview_dialog as preview_module

        # 面板内按需引用 preview_support，需保证 patch 生效
        monkeypatch.setattr(
            preview_module, "preview_support", lambda: preview_module.PreviewSupport(True)
        )
        hs_dir = self._prepare(tmp_path, monkeypatch)
        events, logs = [], []
        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
            log_callback=logs.append,
            on_preview_change=lambda enabled: events.append(("preview", enabled)),
            on_preview_browser_change=lambda bid: events.append(("browser", bid)),
        )
        dialog.show()
        assert dialog.preview_switch.isChecked() is False
        assert "系统默认浏览器（Google Chrome）" == dialog.preview_browser_combo.itemText(0)
        assert [
            dialog.preview_browser_combo.itemText(i)
            for i in range(dialog.preview_browser_combo.count())
        ] == ["系统默认浏览器（Google Chrome）", "Google Chrome", "Firefox"]
        assert dialog.preview_browser_combo.currentData() == "default"

        dialog.preview_switch.setChecked(True)
        assert config_store.load_preview_enabled() is True
        prefs = json.loads((hs_dir / "ui.json").read_text(encoding="utf-8"))
        assert prefs["preview_enabled"] is True
        assert events == [("preview", True)]
        assert any("开启" in line for line in logs)

        dialog.preview_switch.setChecked(False)
        assert config_store.load_preview_enabled() is False
        assert events[-1] == ("preview", False)

        # 选择浏览器：写入 ui.json 并回调浏览器 id；切回默认时清除配置
        dialog.preview_browser_combo.setCurrentIndex(
            dialog.preview_browser_combo.findData("firefox")
        )
        assert config_store.load_preview_browser() == "firefox"
        assert events[-1] == ("browser", "firefox")
        assert json.loads((hs_dir / "ui.json").read_text(encoding="utf-8"))["preview_browser"] == "firefox"
        dialog.preview_browser_combo.setCurrentIndex(0)
        assert config_store.load_preview_browser() == "default"
        assert events[-1] == ("browser", "default")
        assert "preview_browser" not in json.loads((hs_dir / "ui.json").read_text(encoding="utf-8"))
        dialog.close()

    def test_preview_settings_restore_saved_values(self, qapp, tpl_dir, tmp_path, monkeypatch):
        from wfp.ui import preview_dialog as preview_module

        monkeypatch.setattr(
            preview_module, "preview_support", lambda: preview_module.PreviewSupport(True)
        )
        self._prepare(tmp_path, monkeypatch)
        config_store.save_preview_enabled(True)
        config_store.save_preview_browser("firefox")
        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
        )
        dialog.show()
        assert dialog.preview_switch.isChecked() is True
        assert dialog.preview_browser_combo.currentData() == "firefox"
        dialog.close()


class TestAboutPage:
    def test_about_page_shows_version_info(self, qapp, tpl_dir):
        from wfp import version

        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
        )
        dialog.show()
        dialog.search_edit.setText("版本")
        assert _nav_labels(dialog, visible_only=True) == ["关于"]
        assert dialog.stack.currentIndex() == 7

        assert dialog.about_version_chip.text() == f"v{version.__version__}"
        assert dialog.about_info_labels["版本"].text() == f"v{version.__version__}"
        assert dialog.about_info_labels["运行平台"].text() == version.platform_label()
        assert dialog.about_info_labels["构建"].text() == version.build_info()
        assert dialog.about_info_labels["运行时"].text() == version.runtime_label()
        texts = [label.text() for label in dialog.about_page.findChildren(QLabel)]
        assert "MIT License" in texts
        assert version.PROJECT_URL in texts
        dialog.close()

    def test_copy_version_info_button_copies_text(self, qapp, tpl_dir):
        from wfp import version

        dialog = SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
        )
        dialog.show()
        dialog.nav_list.setCurrentRow(_nav_row(dialog, "关于"))
        dialog.copy_info_btn.click()
        clipboard_text = QApplication.clipboard().text()
        assert clipboard_text == version.about_info_text()
        assert f"Word Formatter Pro v{version.__version__}" in clipboard_text
        for caption in ("版本", "运行平台", "构建", "运行时"):
            assert f"{caption}：" in clipboard_text
        assert dialog.copy_info_btn.text() == "已复制"
        dialog.close()


class TestUpdateManagementUI:
    @pytest.fixture(autouse=True)
    def _isolated_ui_prefs(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config_store, "ui_prefs_path", lambda: tmp_path / "ui.json")
        monkeypatch.setattr(config_store, "app_home_dir", lambda: tmp_path)

    def _make_dialog(self, manager=None):
        return SettingsDialog(
            current_config_provider=lambda: dict(DEFAULT_CONFIG),
            apply_callback=lambda name: None,
            update_manager=manager,
        )

    @staticmethod
    def _empty_releases(*args, **kwargs):
        return ()

    def _open_updates_page(self, dialog):
        dialog.show()
        dialog.nav_list.setCurrentRow(_nav_row(dialog, "更新管理"))
        assert dialog.stack.currentIndex() == dialog._page_indices["updates"]

    def test_page_layout_switches_and_nav_search(self, qapp, tpl_dir, monkeypatch):
        from wfp.platform import updater
        from wfp.ui.widgets import ToggleSwitch

        monkeypatch.setattr(updater, "fetch_releases", self._empty_releases)
        dialog = self._make_dialog()
        self._open_updates_page(dialog)

        titles = dialog.updates_page.findChildren(QLabel, "SettingsPageTitle")
        assert [t.text() for t in titles] == ["更新管理"]
        chips = dialog.updates_page.findChildren(QLabel, "SettingValueChip")
        assert [c.text() for c in chips] == ["GitHub Releases"]
        texts = [label.text() for label in dialog.updates_page.findChildren(QLabel)]
        assert "自动检查" in texts
        assert "自动下载更新" in texts
        assert "检查更新" in texts
        assert "更新日志" in texts
        assert "启动 5 秒后及每小时检查一次更新；更新服务器能看到你的 IP 地址。" in texts

        assert isinstance(dialog.auto_check_switch, ToggleSwitch)
        assert isinstance(dialog.auto_download_switch, ToggleSwitch)
        assert dialog.auto_check_switch.isChecked() is True
        assert dialog.auto_download_switch.isChecked() is False
        assert dialog.update_now_btn.isEnabled() is False
        assert dialog.check_update_btn.isEnabled() is True
        assert dialog.update_progress.isHidden()

        dialog.auto_check_switch.click()
        assert dialog.auto_check_switch.isChecked() is False
        assert config_store.load_auto_check_updates() is False
        dialog.auto_download_switch.click()
        assert dialog.auto_download_switch.isChecked() is True
        assert config_store.load_auto_download_updates() is True
        prefs = json.loads(config_store.ui_prefs_path().read_text(encoding="utf-8"))
        assert prefs["auto_check_updates"] is False
        assert prefs["auto_download_updates"] is True

        opened = []
        dialog._open_url = opened.append
        dialog.open_releases_btn.click()
        assert opened == [updater.RELEASES_PAGE_URL]

        dialog.search_edit.setText("更新")
        visible = _nav_labels(dialog, visible_only=True)
        assert "更新管理" in visible
        assert "关于" not in visible
        dialog.close()

    def test_check_then_confirm_downloads_and_installs(self, qapp, tpl_dir, monkeypatch, tmp_path):
        import time

        from wfp.platform import updater
        from wfp.platform.updater import ReleaseAsset, UpdateCheckResult, UpdateInstallResult

        monkeypatch.setattr(updater, "fetch_releases", self._empty_releases)
        asset = ReleaseAsset(
            name="WordFormatterPro-Setup-9.9.9-win64.exe",
            download_url="https://example.test/Setup-9.9.9.exe",
            size=2048,
        )
        result = UpdateCheckResult(
            status="update_available",
            current_version="9.0.0",
            latest_version="9.9.9",
            release_url="https://example.test/releases/v9.9.9",
            release_notes="新增功能\n修复问题",
            message="发现新版本 v9.9.9（当前 v9.0.0）。",
            assets=(asset,),
            asset=asset,
        )
        monkeypatch.setattr(updater, "check_for_update", lambda *a, **k: result)
        download_calls = []
        install_calls = []
        downloaded_file = tmp_path / asset.name

        def fake_download(asset_arg, progress=None, **kwargs):
            download_calls.append(asset_arg)
            if progress:
                progress(512, 2048)
                progress(2048, 2048)
            downloaded_file.write_bytes(b"x" * 2048)
            return downloaded_file

        def fake_install(path, **kwargs):
            install_calls.append(path)
            return UpdateInstallResult(True, "更新已完成，软件正在重新启动…")

        monkeypatch.setattr(updater, "download_update", fake_download)
        monkeypatch.setattr(updater, "install_update", fake_install)
        questions = []

        def answer_yes(*args, **kwargs):
            questions.append(args)
            return QMessageBox.StandardButton.Yes

        monkeypatch.setattr(QMessageBox, "question", staticmethod(answer_yes))

        dialog = self._make_dialog()
        self._open_updates_page(dialog)
        dialog.check_update_btn.click()
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if "发现新版本 v9.9.9" in dialog.update_status_label.text():
                break
            time.sleep(0.01)
        assert "发现新版本 v9.9.9（当前 v9.0.0）" in dialog.update_status_label.text()
        assert dialog.update_status_label.property("state") == "success"
        assert dialog.update_now_btn.isEnabled() is True
        assert dialog.update_now_btn.text() == "更新"
        assert dialog.check_update_btn.isEnabled() is True

        dialog.update_now_btn.click()
        assert questions, "确认更新对话框应弹出"
        assert questions[0][1] == "确认更新"
        assert "是否立即下载并自动安装更新？" in questions[0][2]
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if "更新已完成" in dialog.update_status_label.text():
                break
            time.sleep(0.01)
        assert download_calls == [asset]
        assert install_calls == [downloaded_file]
        assert "更新已完成" in dialog.update_status_label.text()
        assert dialog.update_status_label.property("state") == "success"
        assert dialog.update_progress.isHidden()
        assert dialog.update_now_btn.isEnabled() is False
        dialog.close()

    def test_cancel_confirmation_does_not_download(self, qapp, tpl_dir, monkeypatch):
        import time

        from wfp.platform import updater
        from wfp.platform.updater import ReleaseAsset, UpdateCheckResult

        monkeypatch.setattr(updater, "fetch_releases", self._empty_releases)
        asset = ReleaseAsset("pkg.dmg", "https://example.test/pkg.dmg", 10)
        result = UpdateCheckResult(
            status="update_available",
            current_version="9.0.0",
            latest_version="9.9.9",
            message="发现新版本 v9.9.9（当前 v9.0.0）。",
            assets=(asset,),
            asset=asset,
        )
        monkeypatch.setattr(updater, "check_for_update", lambda *a, **k: result)
        download_calls = []
        monkeypatch.setattr(
            updater,
            "download_update",
            lambda *a, **k: download_calls.append(a) or None,
        )
        monkeypatch.setattr(
            QMessageBox,
            "question",
            staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
        )
        dialog = self._make_dialog()
        self._open_updates_page(dialog)
        dialog.check_update_btn.click()
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if dialog.update_now_btn.isEnabled():
                break
            time.sleep(0.01)
        dialog.update_now_btn.click()
        QApplication.processEvents()
        time.sleep(0.05)
        QApplication.processEvents()
        assert download_calls == []
        dialog.close()

    def test_auto_download_in_background_then_install(self, qapp, tpl_dir, monkeypatch, tmp_path):
        import time

        from wfp.platform import updater
        from wfp.platform.updater import ReleaseAsset, UpdateCheckResult, UpdateInstallResult

        monkeypatch.setattr(updater, "fetch_releases", self._empty_releases)
        asset = ReleaseAsset("pkg.dmg", "https://example.test/pkg.dmg", 10)
        result = UpdateCheckResult(
            status="update_available",
            current_version="9.0.0",
            latest_version="9.9.9",
            message="发现新版本 v9.9.9（当前 v9.0.0）。",
            assets=(asset,),
            asset=asset,
        )
        monkeypatch.setattr(updater, "check_for_update", lambda *a, **k: result)
        downloaded = tmp_path / "pkg.dmg"
        download_calls = []
        install_calls = []

        def fake_download(asset_arg, progress=None, **kwargs):
            download_calls.append(asset_arg)
            downloaded.write_bytes(b"payload")
            if progress:
                progress(10, 10)
            return downloaded

        def fake_install(path, **kwargs):
            install_calls.append(path)
            return UpdateInstallResult(True, "更新已完成，软件正在重新启动…")

        monkeypatch.setattr(updater, "download_update", fake_download)
        monkeypatch.setattr(updater, "install_update", fake_install)
        questions = []

        def answer_yes(*args, **kwargs):
            questions.append(args)
            return QMessageBox.StandardButton.Yes

        monkeypatch.setattr(QMessageBox, "question", staticmethod(answer_yes))

        dialog = self._make_dialog()
        self._open_updates_page(dialog)
        dialog.auto_download_switch.click()
        assert dialog.auto_download_switch.isChecked() is True
        dialog.check_update_btn.click()
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if "已下载，可以安装" in dialog.update_status_label.text():
                break
            time.sleep(0.01)
        assert "新版本 v9.9.9 已下载，可以安装。" in dialog.update_status_label.text()
        assert download_calls == [asset]
        assert install_calls == []

        dialog.update_now_btn.click()
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if "更新已完成" in dialog.update_status_label.text():
                break
            time.sleep(0.01)
        assert questions and questions[0][1] == "安装更新"
        assert "已下载" in questions[0][2]
        assert install_calls == [downloaded]
        dialog.close()

    def test_download_failure_shows_error_and_allows_retry(self, qapp, tpl_dir, monkeypatch):
        import time

        from wfp.platform import updater
        from wfp.platform.updater import ReleaseAsset, UpdateCheckResult, UpdateDownloadError

        monkeypatch.setattr(updater, "fetch_releases", self._empty_releases)
        asset = ReleaseAsset("pkg.dmg", "https://example.test/pkg.dmg", 10)
        result = UpdateCheckResult(
            status="update_available",
            current_version="9.0.0",
            latest_version="9.9.9",
            message="发现新版本 v9.9.9（当前 v9.0.0）。",
            assets=(asset,),
            asset=asset,
        )
        monkeypatch.setattr(updater, "check_for_update", lambda *a, **k: result)

        def fail_download(*args, **kwargs):
            raise UpdateDownloadError("下载失败（HTTP 500）。")

        monkeypatch.setattr(updater, "download_update", fail_download)
        monkeypatch.setattr(
            QMessageBox,
            "question",
            staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
        )
        dialog = self._make_dialog()
        self._open_updates_page(dialog)
        dialog.check_update_btn.click()
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if dialog.update_now_btn.isEnabled():
                break
            time.sleep(0.01)
        dialog.update_now_btn.click()
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if "下载失败" in dialog.update_status_label.text():
                break
            time.sleep(0.01)
        assert "下载失败（HTTP 500）。" in dialog.update_status_label.text()
        assert dialog.update_status_label.property("state") == "error"
        assert dialog.update_now_btn.isEnabled() is True
        assert dialog.check_update_btn.isEnabled() is True
        assert dialog.update_progress.isHidden()
        dialog.close()

    def test_release_log_rows_expand_and_load_more(self, qapp, tpl_dir, monkeypatch):
        import time

        from wfp.platform import updater
        from wfp.platform.updater import ReleaseInfo
        from wfp.ui import update_manager as update_manager_module

        monkeypatch.setattr(update_manager_module, "RELEASES_PAGE_SIZE", 8)
        page_requests = []

        def fake_fetch_releases(page=1, per_page=8, timeout=6.0):
            page_requests.append(page)
            if page == 1:
                return tuple(
                    ReleaseInfo(
                        tag=f"v9.{index}.0",
                        version=f"9.{index}.0",
                        name=f"v9.{index}.0",
                        url=f"https://example.test/releases/v9.{index}.0",
                        notes=f"第 {index} 个版本更新说明",
                        published_at="2026-12-30T15:33:25Z",
                    )
                    for index in range(8, 0, -1)
                )
            return (
                ReleaseInfo(
                    tag="v1.0.0",
                    version="1.0.0",
                    name="v1.0.0",
                    url="https://example.test/releases/v1.0.0",
                    notes="首个版本",
                    published_at="2026-12-01T00:00:00Z",
                ),
            )

        monkeypatch.setattr(updater, "fetch_releases", fake_fetch_releases)
        dialog = self._make_dialog()
        self._open_updates_page(dialog)
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if dialog._release_rows:
                break
            time.sleep(0.01)
        assert page_requests == [1]
        assert len(dialog._release_rows) == 8
        first = dialog._release_rows[0]
        assert first.version_chip.text() == "v9.8.0"
        assert first.new_badge is not None and first.new_badge.text() == "NEW"
        second = dialog._release_rows[1]
        assert second.version_chip.text() == "v9.7.0"
        assert second.new_badge is None
        dates = [
            label.text()
            for label in first.findChildren(QLabel, "ReleaseDate")
        ]
        assert dates == ["发布于 2026年12月30日"]
        assert first.details.isHidden() is True
        first.toggle_btn.click()
        assert first.details.isHidden() is False
        assert first.details.text() == "第 8 个版本更新说明"
        assert first.toggle_btn.text() == "⌃"
        first.toggle_btn.click()
        assert first.details.isHidden() is True

        assert dialog.load_more_releases_btn.isHidden() is False
        dialog.load_more_releases_btn.click()
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if len(dialog._release_rows) == 9:
                break
            time.sleep(0.01)
        assert page_requests == [1, 2]
        assert len(dialog._release_rows) == 9
        assert dialog._release_rows[-1].version_chip.text() == "v1.0.0"
        assert dialog.load_more_releases_btn.isHidden() is True
        dialog.close()

    def test_release_notes_render_markdown_lazily(self, qapp, tpl_dir, monkeypatch):
        import time

        from PySide6.QtGui import QTextTable

        from wfp.platform import updater
        from wfp.platform.updater import ReleaseInfo
        from wfp.ui.markdown_view import MarkdownView

        notes = (
            "## 更新内容\n\n"
            "- **修复**了 [文档链接](https://example.test/doc)\n"
            "- 详见 https://example.test/bare。\n\n"
            "| 功能 | 状态 |\n| --- | --- |\n| 标题 | 已支持 |"
        )

        def fake_fetch_releases(page=1, per_page=8, timeout=6.0):
            return (
                ReleaseInfo(
                    tag="v9.9.0",
                    version="9.9.0",
                    name="v9.9.0",
                    url="https://example.test/releases/v9.9.0",
                    notes=notes,
                    published_at="2026-12-30T15:33:25Z",
                ),
            )

        monkeypatch.setattr(updater, "fetch_releases", fake_fetch_releases)
        dialog = self._make_dialog()
        self._open_updates_page(dialog)
        deadline = time.time() + 3.0
        while time.time() < deadline:
            QApplication.processEvents()
            if dialog._release_rows:
                break
            time.sleep(0.01)
        assert len(dialog._release_rows) == 1
        row = dialog._release_rows[0]
        # 未展开时不创建 Markdown 渲染控件、不解析更新说明
        assert row.details.isHidden() is True
        assert row.findChildren(MarkdownView) == []

        row.toggle_btn.click()
        assert isinstance(row.details, MarkdownView)
        assert row.details.isHidden() is False
        assert "更新内容" in row.details.text()
        assert "修复" in row.details.text()
        doc = row.details.document()
        assert [f for f in doc.rootFrame().childFrames() if isinstance(f, QTextTable)]
        anchors = []
        block = doc.begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isAnchor():
                    anchors.append(fragment.charFormat().anchorHref())
                iterator += 1
            block = block.next()
        assert "https://example.test/doc" in anchors
        assert "https://example.test/bare" in anchors

        # 收起再展开复用同一视图，不重复创建/解析
        view = row.details
        row.toggle_btn.click()
        assert row.details.isHidden() is True
        row.toggle_btn.click()
        assert row.details is view
        assert row.details.isHidden() is False
        assert len(row.findChildren(MarkdownView)) == 1
        dialog.close()


class TestLanguageSettings:
    """设置 → 常规 → 语言：English / 简体中文 / 繁體中文 分段选择器与持久化。"""

    def _isolate(self, tmp_path, monkeypatch):
        home = tmp_path / ".icewords"
        monkeypatch.setattr(config_store, "app_home_dir", lambda: home)
        monkeypatch.setattr(config_store, "ui_prefs_path", lambda: home / "ui.json")
        return home

    def test_general_page_language_switcher_persists_and_applies(
        self, qapp, tpl_dir, tmp_path, monkeypatch
    ):
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtWidgets import QWidget

        from wfp import i18n

        home = self._isolate(tmp_path, monkeypatch)
        logs = []
        try:
            dialog = SettingsDialog(
                current_config_provider=lambda: dict(DEFAULT_CONFIG),
                apply_callback=lambda name: None,
                log_callback=logs.append,
            )
            dialog.show()
            switcher = dialog.language_switcher
            assert switcher.labels() == ["English", "简体中文", "繁體中文"]
            assert switcher.current_language() == "zh_CN"
            assert switcher.button("zh_CN").isChecked() is True
            # 语言卡片位于「常规」页最上方（在「外观」分组之前）
            general_content = dialog.general_page.findChild(QWidget, "SettingsPageContent")
            general_layout = general_content.layout()
            first_card = general_layout.itemAt(0).widget()
            assert first_card.objectName() == "SettingsCard"
            assert first_card.isAncestorOf(switcher)

            switcher.button("en").click()
            qapp.processEvents()
            assert config_store.load_language() == "en"
            assert json.loads((home / "ui.json").read_text(encoding="utf-8"))["language"] == "en"
            assert QCoreApplication.translate("MAC_APPLICATION_MENU", "Services") == "Services"
            assert any("English" in line for line in logs)
            dialog.close()

            # 重新打开设置时记住上次选择的语言
            again = SettingsDialog(
                current_config_provider=lambda: dict(DEFAULT_CONFIG),
                apply_callback=lambda name: None,
                log_callback=lambda message: None,
            )
            assert again.language_switcher.current_language() == "en"
            assert again.language_switcher.button("en").isChecked() is True
            again.language_switcher.button("zh_TW").click()
            qapp.processEvents()
            assert config_store.load_language() == "zh_TW"
            assert i18n.normalize_language("zh_TW") == "zh_TW"
            again.close()
        finally:
            i18n.apply_qt_language(qapp, "zh_CN")
