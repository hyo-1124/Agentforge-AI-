import argparse
import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = ROOT / "data"
DEFAULT_OUTPUT = ROOT / "backups"


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _sqlite_copy(source: Path, target: Path) -> None:
    source_conn = sqlite3.connect(str(source))
    target_conn = sqlite3.connect(str(target))
    try:
        source_conn.backup(target_conn)
    finally:
        target_conn.close()
        source_conn.close()


def backup(data_dir: Path, output_dir: Path) -> Path:
    db_path = data_dir / "agentforge.db"
    if not db_path.exists():
        raise SystemExit(f"数据库不存在：{db_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    archive = output_dir / f"agentforge-backup-{_timestamp()}.zip"
    with tempfile.TemporaryDirectory(prefix="agentforge-backup-") as temp:
        temp_db = Path(temp) / "agentforge.db"
        _sqlite_copy(db_path, temp_db)
        entries = []
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(temp_db, "agentforge.db")
            entries.append({"path": "agentforge.db", "size": temp_db.stat().st_size})
            for folder in ("chroma", "uploads"):
                base = data_dir / folder
                if not base.exists():
                    continue
                for path in base.rglob("*"):
                    if not path.is_file() or path.name.endswith(("-wal", "-shm")):
                        continue
                    arcname = path.relative_to(data_dir).as_posix()
                    zf.write(path, arcname)
                    entries.append({"path": arcname, "size": path.stat().st_size})
            manifest = {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "source": str(data_dir),
                "entries": entries,
            }
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return archive


def restore(archive: Path, data_dir: Path, assume_yes: bool) -> Path | None:
    if not archive.exists():
        raise SystemExit(f"备份文件不存在：{archive}")
    if not assume_yes:
        raise SystemExit("恢复会覆盖 data 目录，请加 --yes 确认")
    with tempfile.TemporaryDirectory(prefix="agentforge-restore-") as temp:
        work = Path(temp) / "payload"
        work.mkdir()
        with zipfile.ZipFile(archive) as zf:
            bad = [name for name in zf.namelist() if name.startswith("/") or ".." in Path(name).parts]
            if bad:
                raise SystemExit(f"备份包含非法路径：{bad[:3]}")
            zf.extractall(work)
        db_path = work / "agentforge.db"
        if not db_path.exists():
            raise SystemExit("备份中缺少 agentforge.db，无法恢复")
        manifest = work / "manifest.json"
        if manifest.exists():
            manifest.unlink()
        previous = None
        if data_dir.exists():
            previous = data_dir.with_name(f"{data_dir.name}.pre-restore-{_timestamp()}")
            if previous.exists():
                raise SystemExit(f"备份目录已存在：{previous}")
            data_dir.rename(previous)
        shutil.move(str(work), str(data_dir))
    return previous


def main() -> None:
    parser = argparse.ArgumentParser(description="AgentForge 数据备份/恢复")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA))
    sub = parser.add_subparsers(dest="command", required=True)

    backup_parser = sub.add_parser("backup", help="打包 SQLite + Chroma + 上传文件")
    backup_parser.add_argument("--output", default=str(DEFAULT_OUTPUT))

    restore_parser = sub.add_parser("restore", help="从备份包恢复 data 目录")
    restore_parser.add_argument("archive")
    restore_parser.add_argument("--yes", action="store_true")

    args = parser.parse_args()
    data_dir = Path(args.data_dir)
    if args.command == "backup":
        archive = backup(data_dir, Path(args.output))
        print(f"BACKUP_OK {archive}")
    else:
        previous = restore(Path(args.archive), data_dir, args.yes)
        if previous:
            print(f"RESTORE_OK 旧数据已移动到 {previous}")
        else:
            print("RESTORE_OK")


if __name__ == "__main__":
    main()
