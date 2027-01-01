"""Themed dialog for renaming a configuration template (inline validation, no nested popups)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from ..i18n import tr
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..platform import templates as template_store


class TemplateRenameDialog(QDialog):
    """Prompt for a new template name and validate it in place."""

    def __init__(self, parent: Optional[QWidget], old_name: str):
        super().__init__(parent)
        self.setObjectName("TemplateRenameDialog")
        self.setWindowTitle(tr("重命名模板"))
        self.setModal(True)
        self.setMinimumWidth(360)

        self._old_name = old_name
        self._new_name: Optional[str] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)

        prompt = QLabel(tr("模板名称"), self)
        prompt.setObjectName("RenamePrompt")
        layout.addWidget(prompt)

        self.name_edit = QLineEdit(self)
        self.name_edit.setObjectName("RenameInput")
        self.name_edit.setMinimumHeight(34)
        self.name_edit.setText(old_name)
        self.name_edit.setPlaceholderText(tr("输入新的模板名称"))
        self.name_edit.selectAll()
        self.name_edit.returnPressed.connect(self._try_accept)
        self.name_edit.textChanged.connect(self._clear_error)
        layout.addWidget(self.name_edit)

        self.error_label = QLabel(self)
        self.error_label.setObjectName("RenameError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 6, 0, 0)
        buttons.setSpacing(8)
        buttons.addStretch(1)

        self.cancel_btn = QPushButton(tr("取消"), self)
        self.cancel_btn.setObjectName("GhostButton")
        self.cancel_btn.setMinimumHeight(30)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(self.cancel_btn)

        self.ok_btn = QPushButton(tr("确定"), self)
        self.ok_btn.setObjectName("DetailPrimary")
        self.ok_btn.setMinimumHeight(30)
        self.ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self._try_accept)
        buttons.addWidget(self.ok_btn)
        layout.addLayout(buttons)

    @property
    def old_name(self) -> str:
        return self._old_name

    @property
    def new_name(self) -> Optional[str]:
        return self._new_name

    def _clear_error(self, _text: str) -> None:
        if self.error_label.isVisible():
            self.error_label.hide()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

    def _try_accept(self) -> None:
        text = self.name_edit.text().strip()
        if text == self._old_name:
            self.reject()
            return
        ok, message = template_store.validate_template_name(text)
        if not ok:
            self._show_error(tr(message))
            return
        if template_store.template_exists(text):
            self._show_error(tr("已存在名为“{}”的模板，请换一个名称。").format(text))
            return
        self._new_name = text
        self.accept()
