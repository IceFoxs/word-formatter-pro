"""版本号同步工具测试（自造版本号，不依赖真实发布信息）。"""

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import set_version  # noqa: E402

SYNCED_FILES = (
    "src/wfp/version.py",
    "pyproject.toml",
    "packaging/windows/version_info.txt",
    "packaging/windows/installer.iss",
    "README.md",
)


def _copy_tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for relative in SYNCED_FILES:
        source = ROOT / relative
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return root


class TestVersionParsing:
    def test_normalize_strips_v_prefix_and_whitespace(self):
        assert set_version.normalize_version("v3.0.1") == "3.0.1"
        assert set_version.normalize_version(" 3.1.0 ") == "3.1.0"
        assert set_version.normalize_version("3.1.0-rc.1") == "3.1.0-rc.1"

    @pytest.mark.parametrize("bad", ["", "3.0", "abc", "3.0.0.0", "v", "03.1.0"])
    def test_normalize_rejects_invalid_versions(self, bad):
        with pytest.raises(ValueError):
            set_version.normalize_version(bad)

    def test_pep440_conversion(self):
        assert set_version.pep440_version("3.0.1") == "3.0.1"
        assert set_version.pep440_version("3.1.0-alpha.2") == "3.1.0a2"
        assert set_version.pep440_version("3.1.0-beta.2") == "3.1.0b2"
        assert set_version.pep440_version("3.1.0-rc.1") == "3.1.0rc1"
        assert set_version.pep440_version("3.1.0+custom") == "3.1.0"

    def test_numeric_version(self):
        assert set_version.numeric_version("4.2.1") == "4.2.1"
        assert set_version.numeric_version("4.2.1-rc.1") == "4.2.1"
        assert set_version.numeric_parts("4.2.1-rc.1") == (4, 2, 1)


class TestVersionApplyAndCheck:
    def test_repository_version_files_are_in_sync(self):
        assert set_version.check_version(ROOT) == []

    def test_apply_updates_all_derived_files(self, tmp_path):
        root = _copy_tree(tmp_path)
        assert set_version.apply_version("v4.2.1", root) == "4.2.1"

        assert set_version.read_version(root) == "4.2.1"
        assert '__version__ = "4.2.1"' in (root / "src/wfp/version.py").read_text(encoding="utf-8")
        assert 'version = "4.2.1"' in (root / "pyproject.toml").read_text(encoding="utf-8")

        info = (root / "packaging/windows/version_info.txt").read_text(encoding="utf-8")
        assert "filevers=(4, 2, 1, 0)" in info
        assert "prodvers=(4, 2, 1, 0)" in info
        assert "StringStruct('FileVersion', '4.2.1')" in info
        assert "StringStruct('ProductVersion', '4.2.1')" in info

        iss = (root / "packaging/windows/installer.iss").read_text(encoding="utf-8")
        assert '#define MyAppVersion "4.2.1"' in iss

        readme = (root / "README.md").read_text(encoding="utf-8")
        assert "4.2.1" in readme
        assert set_version.check_version(root) == []

    def test_apply_prerelease_uses_numeric_windows_versions(self, tmp_path):
        root = _copy_tree(tmp_path)
        set_version.apply_version("5.0.0-rc.2", root)

        assert set_version.read_version(root) == "5.0.0-rc.2"
        assert 'version = "5.0.0rc2"' in (root / "pyproject.toml").read_text(encoding="utf-8")
        info = (root / "packaging/windows/version_info.txt").read_text(encoding="utf-8")
        assert "filevers=(5, 0, 0, 0)" in info
        assert "StringStruct('FileVersion', '5.0.0-rc.2')" in info
        iss = (root / "packaging/windows/installer.iss").read_text(encoding="utf-8")
        assert '#define MyAppVersion "5.0.0"' in iss
        assert set_version.check_version(root) == []

    def test_check_reports_drift(self, tmp_path):
        root = _copy_tree(tmp_path)
        set_version.apply_version("4.2.1", root)
        iss_path = root / "packaging/windows/installer.iss"
        iss_path.write_text(
            iss_path.read_text(encoding="utf-8").replace('"4.2.1"', '"1.0.0"'),
            encoding="utf-8",
        )
        problems = set_version.check_version(root)
        assert any("installer.iss" in problem for problem in problems)

    def test_cli_check_and_apply(self, tmp_path, monkeypatch, capsys):
        root = _copy_tree(tmp_path)
        monkeypatch.setattr(set_version, "ROOT", root)

        assert set_version.main(["--check"]) == 0
        assert "版本号一致" in capsys.readouterr().out

        assert set_version.main(["v4.3.0"]) == 0
        assert set_version.read_version(root) == "4.3.0"
        capsys.readouterr()

        assert set_version.main(["--show"]) == 0
        assert capsys.readouterr().out.strip() == "4.3.0"

        assert set_version.main(["bad"]) == 1
        assert "无效版本号" in capsys.readouterr().err
