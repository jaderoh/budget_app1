"""업무 규칙: 검색, 요약, 카테고리, CSV 가져오기/내보내기."""
from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path
from typing import Iterator

from .models import (AppError, Transaction, parse_amount, parse_date, parse_name,
                     parse_tags, parse_type)
from .repository import BudgetStore, CategoryStore, TransactionRepository, atomic_write

CSV_FIELDS = ["date", "type", "category", "amount", "memo", "tags"]


class BudgetService:
    def __init__(self, data_dir: Path):
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
        except FileExistsError:
            raise AppError(f"저장 폴더를 만들 수 없습니다: {data_dir}",
                           "-data-dir 에는 파일이 아닌 폴더 경로를 지정하세요.") from None
        self.transactions = TransactionRepository(data_dir)
        self.categories = CategoryStore(data_dir)
        self.budgets = BudgetStore(data_dir)

    # 거래
    def check_category(self, name: str) -> str:
        name = name.strip()
        if name not in self.categories.all():
            raise AppError(f"존재하지 않는 카테고리: '{name}'",
                           f"등록된 카테고리: {', '.join(self.categories.all())} "
                           "(새로 만들려면 category add <이름>)")
        return name

    def add(self, tx: Transaction) -> None:
        self.transactions.merge([tx])

    def update(self, tx_id: str, changes: dict) -> None:
        tx = self.transactions.find(tx_id)
        for key, value in changes.items():
            setattr(tx, key, value)
        self.transactions.merge([tx], remove_id=tx_id)

    def delete(self, tx_id: str) -> None:
        self.transactions.find(tx_id)
        self.transactions.merge(remove_id=tx_id)

    def search(self, start=None, end=None, category=None, tx_type=None,
               keyword=None, tag=None) -> Iterator[Transaction]:
        """조건에 맞는 거래를 최신순으로 하나씩 돌려준다."""
        for tx in self.transactions.latest():
            if start and tx.date < start:
                break  # 날짜순이므로 이후는 모두 범위 밖
            if end and tx.date > end:
                continue
            if category and tx.category != category:
                continue
            if tx_type and tx.type != tx_type:
                continue
            if keyword and keyword.lower() not in tx.memo.lower():
                continue
            if tag and tag not in tx.tags:
                continue
            yield tx

    # 요약
    def summary(self, month: str, top: int) -> dict:
        income = expense = count = 0
        by_category: Counter = Counter()
        for tx in self.search(start=f"{month}-01", end=f"{month}-31"):
            count += 1
            if tx.type == "income":
                income += tx.amount
            else:
                expense += tx.amount
                by_category[tx.category] += tx.amount
        return {"count": count, "income": income, "expense": expense,
                "top": by_category.most_common(top), "budget": self.budgets.all().get(month)}

    # 카테고리
    def add_category(self, name: str) -> None:
        name = parse_name(name)
        names = self.categories.all()
        if name in names:
            raise AppError(f"이미 있는 카테고리: '{name}'", "category list로 확인하세요.")
        self.categories.save(names + [name])

    def remove_category(self, name: str, replacement: str | None = None) -> int:
        """삭제하고, 대체 카테고리로 옮긴 거래 수를 돌려준다."""
        self.check_category(name)
        names = self.categories.all()
        if len(names) == 1:
            raise AppError("마지막 카테고리는 삭제할 수 없습니다.", "다른 카테고리를 먼저 추가하세요.")
        used = sum(1 for _ in self.search(category=name))
        if used:
            if not replacement:
                raise AppError(f"'{name}' 카테고리를 사용하는 거래가 {used}건 있습니다.",
                               f"category remove {name} -replace <대체 카테고리>")
            self.check_category(replacement)
            if replacement == name:
                raise AppError("대체 카테고리가 삭제 대상과 같습니다.", "다른 카테고리를 지정하세요.")
            self.transactions.replace_category(name, replacement)
        self.categories.save([n for n in names if n != name])
        return used

    # CSV
    def import_csv(self, path: Path) -> int:
        """모든 행이 올바를 때만 저장한다(일부만 반영되는 일 방지)."""
        rows: list[Transaction] = []
        try:
            with path.open(encoding="utf-8-sig", newline="") as file:
                reader = csv.DictReader(file)
                missing = set(CSV_FIELDS[:4]) - set(reader.fieldnames or [])
                if missing:
                    raise AppError(f"CSV에 필수 열이 없습니다: {', '.join(sorted(missing))}",
                                   f"첫 줄 형식: {','.join(CSV_FIELDS)}")
                for row in reader:
                    try:
                        rows.append(Transaction(
                            date=parse_date(row["date"] or ""),
                            type=parse_type(row["type"] or ""),
                            category=self.check_category(row["category"] or ""),
                            amount=parse_amount(row["amount"] or ""),
                            memo=(row.get("memo") or "").strip(),
                            tags=parse_tags(row.get("tags") or "")))
                    except AppError as error:
                        raise AppError(f"CSV {reader.line_num}번째 줄: {error} (가져온 건수 0)",
                                       error.hint) from None
        except FileNotFoundError:
            raise AppError(f"파일이 없습니다: {path}", "-from 경로를 확인하세요.") from None
        except (UnicodeDecodeError, csv.Error):
            raise AppError(f"CSV를 읽을 수 없습니다: {path}",
                           "'CSV UTF-8' 형식으로 다시 저장하세요.") from None
        self.transactions.merge(rows)
        return len(rows)

    def export_csv(self, path: Path, start: str | None, end: str | None) -> int:
        if path.resolve().parent == self.transactions.path.resolve().parent \
                and path.suffix == ".jsonl":
            raise AppError("저장 파일을 덮어쓸 수 없습니다.", "-out 에 .csv 경로를 지정하세요.")
        path.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        with atomic_write(path, encoding="utf-8-sig") as file:  # 엑셀 한글 호환
            writer = csv.DictWriter(file, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            for tx in self.search(start=start, end=end):
                writer.writerow({**tx.to_dict(), "tags": ",".join(tx.tags)})
                count += 1
        return count
