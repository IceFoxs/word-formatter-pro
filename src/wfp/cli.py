"""Command line interface for the formatting engine."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from .config import DEFAULT_CONFIG, SHIPPED_DEFAULT_CONFIG
from .engine.core import (
    SUPPORTED_FILE_EXTENSIONS,
    LegacyConversionUnavailable,
    WordProcessor,
)
from .platform.config_store import normalize_loaded_config
from .platform.paths import formatted_output_stem, unique_output_path
from .version import APP_NAME, APP_TITLE, __version__


def _configure_stdio() -> None:
    """Windows 控制台默认代码页（如 cp1252）无法编码中文，统一改为 UTF-8 输出。"""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - 测试替身或已关闭的流忽略
            pass


def _collect_inputs(paths: Sequence[str], recursive: bool) -> List[Path]:
    files: List[Path] = []
    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_dir():
            pattern = "**/*" if recursive else "*"
            for candidate in sorted(p.glob(pattern)):
                if candidate.is_file() and candidate.suffix.lower() in SUPPORTED_FILE_EXTENSIONS:
                    files.append(candidate.resolve())
        else:
            files.append(p.resolve())
    return files


def _load_config(path: Optional[str]) -> dict:
    if not path:
        return dict(SHIPPED_DEFAULT_CONFIG)
    with open(path, "r", encoding="utf-8") as f:
        return normalize_loaded_config(json.load(f), base=DEFAULT_CONFIG)


def _cmd_format(args: argparse.Namespace) -> int:
    inputs = _collect_inputs(args.inputs, args.recursive)
    if not inputs:
        print("未找到可处理的文件。", file=sys.stderr)
        return 2
    config = _load_config(args.config)
    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    success = skipped = failed = 0
    for idx, source in enumerate(inputs, start=1):
        target = unique_output_path(out_dir, formatted_output_stem(source.stem))
        print(f"[{idx}/{len(inputs)}] {source.name}")
        processor = WordProcessor(config, log_callback=print)
        try:
            processor.format_document(str(source), str(target))
            print(f"  -> 已保存: {target}")
            success += 1
        except LegacyConversionUnavailable as exc:
            print(f"  -> 跳过: {exc}")
            skipped += 1
        except Exception as exc:
            print(f"  -> 失败: {exc}", file=sys.stderr)
            failed += 1
        finally:
            processor._cleanup_temp_files()
            processor.quit_com_app()
    print(f"完成：成功 {success}，跳过 {skipped}，失败 {failed}")
    return 0 if failed == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wfp",
        description=f"{APP_TITLE} ({APP_NAME}) v{__version__}",
    )
    parser.add_argument("--version", action="store_true", help="显示版本号")
    sub = parser.add_subparsers(dest="command")
    fmt = sub.add_parser("format", help="排版一个或多个文件")
    fmt.add_argument("inputs", nargs="+", help="输入文件或目录")
    fmt.add_argument("-o", "--output-dir", required=True, help="输出目录")
    fmt.add_argument("--config", help="配置文件路径 (JSON)")
    fmt.add_argument("-r", "--recursive", action="store_true", help="递归扫描目录")
    fmt.set_defaults(func=_cmd_format)
    sub.add_parser("gui", help="启动图形界面")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    _configure_stdio()
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if not argv:
        argv = ["gui"]
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if args.command == "gui":
        from .ui.app import main as gui_main

        return gui_main()
    if hasattr(args, "func"):
        return int(args.func(args))
    parser.print_help()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
