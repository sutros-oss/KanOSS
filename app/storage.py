import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .models import InsertAnalysis

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "analyses.json"


class JSONStorage:
    """Replaces Postgres/Drizzle with a single JSON file. Guarded by an
    asyncio.Lock since FastAPI can interleave concurrent requests within
    one process."""

    def __init__(self, path: Path = DATA_FILE):
        self._path = path
        self._lock = asyncio.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            self._path.write_text("[]")

    def _read(self) -> list[dict[str, Any]]:
        raw = self._path.read_text().strip()
        return json.loads(raw) if raw else []

    def _write(self, rows: list[dict[str, Any]]) -> None:
        self._path.write_text(json.dumps(rows, indent=2))

    async def create_analysis(self, data: InsertAnalysis) -> dict[str, Any]:
        async with self._lock:
            rows = self._read()
            next_id = max((r["id"] for r in rows), default=0) + 1
            row = {
                "id": next_id,
                "createdAt": datetime.now(timezone.utc).isoformat(),
                **data.model_dump(),
            }
            rows.append(row)
            self._write(rows)
            return row

    async def get_analysis(self, analysis_id: int) -> Optional[dict[str, Any]]:
        async with self._lock:
            rows = self._read()
        return next((r for r in rows if r["id"] == analysis_id), None)

    async def get_all_analyses(self) -> list[dict[str, Any]]:
        async with self._lock:
            rows = self._read()
        return sorted(rows, key=lambda r: r["createdAt"], reverse=True)

    async def update_analysis(self, analysis_id: int, data: dict[str, Any]) -> Optional[dict[str, Any]]:
        async with self._lock:
            rows = self._read()
            for row in rows:
                if row["id"] == analysis_id:
                    row.update(data)
                    self._write(rows)
                    return row
            return None

    async def delete_analysis(self, analysis_id: int) -> None:
        async with self._lock:
            rows = [r for r in self._read() if r["id"] != analysis_id]
            self._write(rows)


storage = JSONStorage()
