"""Create a private, verified SQLite backup without overwriting a previous one."""

import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


def backup_orders(source, destination):
    source = source.resolve(strict=True)
    destination = destination.parent.resolve(strict=True) / destination.name
    if destination.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("備份應存於專案外的私有目錄")
    if destination.exists():
        raise FileExistsError("請選擇新的備份檔名")
    with tempfile.NamedTemporaryFile(dir=destination.parent) as temporary:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(temporary.name)) as copy:
                original.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("備份完整性檢查未通過")
                count, = copy.execute("SELECT COUNT(*) FROM orders").fetchone()
        os.link(temporary.name, destination)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(f"備份已驗證，共 {backup_orders(args.source, args.destination)} 筆訂單")
