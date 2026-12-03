from __future__ import annotations

import json
import threading
from pathlib import Path

from .config import validate_run_id
from .models import AnalysisRun, Report


class JsonStore:
    """基于 JSON 文件的轻量存储，避免额外数据库依赖。"""

    def __init__(self, root: Path):
        self.root = root
        self.runs_dir = root / "runs"
        self.reports_dir = root / "reports"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _target(self, directory: Path, run_id: str) -> Path | None:
        if not validate_run_id(run_id):
            return None
        return directory / f"{run_id}.json"

    def _write(self, path: Path, payload: dict) -> None:
        with self._lock:
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(path)

    @staticmethod
    def _read(path: Path) -> dict | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except (OSError, json.JSONDecodeError):
            return None

    def save_run(self, run: AnalysisRun) -> None:
        path = self._target(self.runs_dir, run.run_id)
        if path:
            self._write(path, run.model_dump(mode="json"))

    def get_run(self, run_id: str) -> AnalysisRun | None:
        path = self._target(self.runs_dir, run_id)
        if not path:
            return None
        data = self._read(path)
        if not data:
            return None
        try:
            return AnalysisRun.model_validate(data)
        except Exception:
            return None

    def list_runs(self, limit: int = 20) -> list[AnalysisRun]:
        items: list[AnalysisRun] = []
        files = sorted(
            self.runs_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        for path in files:
            data = self._read(path)
            if not data:
                continue
            try:
                items.append(AnalysisRun.model_validate(data))
            except Exception:
                continue
            if len(items) >= limit:
                break
        return items

    def save_report(self, report: Report) -> None:
        path = self._target(self.reports_dir, report.run_id)
        if path:
            self._write(path, report.model_dump(mode="json"))

    def get_report(self, run_id: str) -> Report | None:
        path = self._target(self.reports_dir, run_id)
        if not path:
            return None
        data = self._read(path)
        if not data:
            return None
        try:
            return Report.model_validate(data)
        except Exception:
            return None
