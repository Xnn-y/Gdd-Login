"""安全文件写入工具。"""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path


PRIVATE_FILE_MODE = stat.S_IRUSR | stat.S_IWUSR
PRIVATE_DIR_MODE = stat.S_IRWXU


def ensure_private_directory(path: Path) -> None:
    """创建仅 owner 可访问的目录，并尽力收紧已有目录权限。"""
    path.mkdir(parents=True, exist_ok=True, mode=PRIVATE_DIR_MODE)
    try:
        path.chmod(PRIVATE_DIR_MODE)
    except OSError:
        # Windows ACL 不完全遵循 POSIX mode；Linux 部署时会正确生效。
        pass


def atomic_write_private_text(path: Path, text: str) -> None:
    """以 0600 权限原子写入 UTF-8 文本。"""
    ensure_private_directory(path.parent)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())

        temp_path.chmod(PRIVATE_FILE_MODE)
        os.replace(temp_path, path)
        path.chmod(PRIVATE_FILE_MODE)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink(missing_ok=True)
