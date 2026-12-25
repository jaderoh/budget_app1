"""JSONL 파일 저장소.

transactions.jsonl 은 항상 (날짜, id) 오름차순으로 저장한다.
따라서 파일을 끝에서부터 읽으면 전체를 메모리에 올리지 않고 최신순 조회가 된다.
"""
from __future__ import annotations

import heapq
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, Iterator

from .models import AppError, Transaction

DEFAULT_CATEGORIES = ("food", "transport", "rent", "salary", "etc")


@contextmanager
def atomic_write(path: Path, encoding: str = "utf-8"):
    """임시 파일에 모두 쓴 뒤 원자적으로 교체한다. 실패하면 원본이 유지된다."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as file:
            yield file
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def reverse_lines(path: Path, block_size: int = 8192) -> Iterator[bytes]:
    """파일을 블록 단위로 뒤에서부터 읽어 한 줄씩 돌려준다."""
    with path.open("rb") as file:
        position = file.seek(0, os.SEEK_END)
        rest = b""
        while position > 0:
            size = min(block_size, position)
            position -= size
            file.seek(position)
            lines = (file.read(size) + rest).split(b"\n")
            rest = lines.pop(0)  # 앞 블록과 이어질 수 있는 조각
            for line in reversed(lines):
                if line.strip():
                    yield line
        if rest.strip():
            yield rest


def decode(line: bytes | str, path: Path) -> dict:
    try:
        return json.loads(line)
    except ValueError:
        raise AppError(f"저장 파일이 손상되었습니다: {path}",
                       "JSON 형식이 깨진 줄을 고치거나 백업에서 복원하세요.") from None


def write_jsonl(path: Path, rows: Iterable[dict]) -> None:
    with atomic_write(path) as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")


class TransactionRepository:
    def __init__(self, data_dir: Path):
        self.path = data_dir / "transactions.jsonl"
        if not self.path.exists():
            self.path.touch()

    def _ascending(self) -> Iterator[Transaction]:
        with self.path.open("rb") as file:
            for line in file:
                if line.strip():
                    yield Transaction.from_dict(decode(line, self.path))

    def latest(self) -> Iterator[Transaction]:
        for line in reverse_lines(self.path):
            yield Transaction.from_dict(decode(line, self.path))

    def find(self, tx_id: str) -> Transaction:
        for tx in self._ascending():
            if tx.id == tx_id:
                return tx
        raise AppError(f"없는 데이터입니다: id={tx_id}", "list 명령으로 id를 확인하세요.")

    def merge(self, new: Iterable[Transaction] = (), remove_id: str | None = None) -> None:
        """기존 내역에서 remove_id를 빼고 new를 날짜 순서에 맞게 끼워 다시 쓴다."""
        kept = (tx for tx in self._ascending() if tx.id != remove_id)
        added = sorted(new, key=lambda tx: tx.sort_key)
        merged = heapq.merge(kept, added, key=lambda tx: tx.sort_key)
        write_jsonl(self.path, (tx.to_dict() for tx in merged))

    def replace_category(self, old: str, new: str) -> None:
        def rows():
            for tx in self._ascending():
                if tx.category == old:
                    tx.category = new
                yield tx.to_dict()

        write_jsonl(self.path, rows())


class CategoryStore:
    def __init__(self, data_dir: Path):
        self.path = data_dir / "categories.jsonl"
        # 파일이 없거나 비어 있으면 기본 카테고리를 만든다.
        if not self.path.exists() or not self.path.read_text(encoding="utf-8").strip():
            self.save(list(DEFAULT_CATEGORIES))

    def all(self) -> list[str]:
        with self.path.open(encoding="utf-8") as file:
            return [decode(line, self.path)["name"] for line in file if line.strip()]

    def save(self, names: list[str]) -> None:
        write_jsonl(self.path, ({"name": name} for name in names))


class BudgetStore:
    def __init__(self, data_dir: Path):
        self.path = data_dir / "budgets.jsonl"
        if not self.path.exists():
            self.path.touch()

    def all(self) -> dict[str, int]:
        with self.path.open(encoding="utf-8") as file:
            rows = [decode(line, self.path) for line in file if line.strip()]
        return {row["month"]: row["amount"] for row in rows}

    def set(self, month: str, amount: int) -> None:
        budgets = self.all()
        budgets[month] = amount
        write_jsonl(self.path, ({"month": m, "amount": a} for m, a in sorted(budgets.items())))
