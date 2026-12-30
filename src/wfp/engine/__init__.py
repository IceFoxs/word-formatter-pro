"""GUI-free formatting engine."""

from .core import (
    BLANK_LINE_MODE_DELETE_SINGLE,
    BLANK_LINE_MODE_KEEP_SINGLE,
    BLANK_LINE_MODE_OPTIONS,
    BLANK_LINE_MODE_PRESERVE,
    DEFAULT_BLANK_LINE_MODE,
    LARGE_FOLDER_FILE_CONFIRM_THRESHOLD,
    RE_ATTACHMENT,
    RE_HEADING_H1,
    RE_HEADING_H2,
    RE_HEADING_H3,
    RE_HEADING_H4,
    SUPPORTED_FILE_EXTENSIONS,
    WordProcessor,
)
from .legacy import (
    IS_WINDOWS,
    LegacyConversionUnavailable,
    SofficeConverter,
    WPSAppManager,
    com_available,
    initialize_com_for_thread,
    uninitialize_com_for_thread,
)

__all__ = [
    "WordProcessor",
    "LegacyConversionUnavailable",
    "SofficeConverter",
    "WPSAppManager",
    "IS_WINDOWS",
    "com_available",
    "initialize_com_for_thread",
    "uninitialize_com_for_thread",
    "BLANK_LINE_MODE_PRESERVE",
    "BLANK_LINE_MODE_DELETE_SINGLE",
    "BLANK_LINE_MODE_KEEP_SINGLE",
    "BLANK_LINE_MODE_OPTIONS",
    "DEFAULT_BLANK_LINE_MODE",
    "SUPPORTED_FILE_EXTENSIONS",
    "LARGE_FOLDER_FILE_CONFIRM_THRESHOLD",
    "RE_ATTACHMENT",
    "RE_HEADING_H1",
    "RE_HEADING_H2",
    "RE_HEADING_H3",
    "RE_HEADING_H4",
]
