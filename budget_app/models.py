"""데이터 모델과 입력 검증."""
from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime

TYPES = ("income", "expense")


class AppError(Exception):
    """사용자에게 원인과 해결 힌트를 보여 주는 오류."""

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.hint = hint


def parse_date(text: str) -> str:
    text = text.strip()
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise AppError(f"잘못된 날짜: '{text}'", "YYYY-MM-DD 형식의 실제 날짜를 입력하세요.") from None
    return text


def parse_month(text: str) -> str:
    text = text.strip()
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", text):
        raise AppError(f"잘못된 월: '{text}'", "YYYY-MM 형식으로 입력하세요. 예: 2026-12")
    return text


def parse_amount(text: str) -> int:
    cleaned = str(text).strip().replace(",", "")
    if not re.fullmatch(r"[0-9]+", cleaned) or int(cleaned) <= 0:
        raise AppError(f"잘못된 금액: '{text}'", "0보다 큰 정수(원)를 입력하세요.")
    return int(cleaned)


def parse_type(text: str) -> str:
    value = text.strip().lower()
    if value not in TYPES:
        raise AppError(f"허용되지 않은 type: '{text}'", "income 또는 expense 중 하나를 입력하세요.")
    return value


def parse_name(text: str) -> str:
    name = text.strip()
    if not name:
        raise AppError("카테고리 이름이 비어 있습니다.", "한 글자 이상 입력하세요.")
    return name


def parse_tags(text: str) -> list[str]:
    """쉼표로 구분한 문자열을 중복 없는 태그 목록으로 바꾼다."""
    return list(dict.fromkeys(t.strip() for t in text.split(",") if t.strip()))


@dataclass
class Transaction:
    type: str
    date: str
    amount: int
    category: str
    memo: str = ""
    tags: list[str] = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @property
    def sort_key(self) -> tuple[str, str]:
        return (self.date, self.id)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Transaction":
        return cls(**data)
