"""명령행 해석, 대화형 입력, 출력."""
from __future__ import annotations

import argparse
from itertools import islice
from pathlib import Path

from .decorators import handle_errors, print_error
from .models import (TYPES, AppError, Transaction, parse_amount, parse_date, parse_month,
                     parse_name, parse_tags, parse_type)
from .services import BudgetService


class Parser(argparse.ArgumentParser):
    """-help 를 지원하고, 인자 오류도 '원인 + 힌트'로 출력한다."""

    def __init__(self, *args, **kwargs):
        kwargs.update(add_help=False, allow_abbrev=False)
        super().__init__(*args, **kwargs)
        self.add_argument("-help", "--help", action="help", help="사용 방법 출력")
        self.add_argument("-data-dir", "--data-dir", default=argparse.SUPPRESS,
                          help="저장 폴더 (기본: ./data)")

    def error(self, message):
        print_error(f"잘못된 명령 또는 옵션: {message}", f"{self.prog} -help 를 확인하세요.")
        raise SystemExit(2)


def positive_int(text: str) -> int:
    if not text.isdecimal() or int(text) <= 0:
        raise argparse.ArgumentTypeError("1 이상의 정수여야 합니다")
    return int(text)


def option(parser, name: str, **kwargs) -> None:
    """-name 과 --name 을 모두 허용한다."""
    parser.add_argument(f"-{name}", f"--{name}", **kwargs)


def build_parser() -> Parser:
    parser = Parser(prog="python -m budget_app", description="파일 기반 가계부")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser,
                                     metavar="<command>")

    def command(name, text, group=commands):
        return group.add_parser(name, help=text, description=text)

    command("add", "거래 추가 (대화형)")

    p = command("list", "최신순 거래 목록")
    option(p, "limit", type=positive_int, default=10, help="출력 개수 (기본 10)")

    p = command("search", "거래 검색 (최신순)")
    option(p, "from", dest="start", help="시작일 YYYY-MM-DD")
    option(p, "to", dest="end", help="종료일 YYYY-MM-DD")
    option(p, "category", help="카테고리")
    option(p, "type", choices=TYPES, help="거래 타입")
    p.add_argument("-q", "--q", help="메모 키워드")
    option(p, "tag", help="태그")

    p = command("summary", "월별 요약")
    option(p, "month", required=True, help="YYYY-MM")
    option(p, "top", type=positive_int, default=3, help="지출 상위 카테고리 수 (기본 3)")

    budget = command("budget", "예산 설정/조회").add_subparsers(
        dest="action", required=True, parser_class=Parser)
    p = command("set", "월 예산 저장", budget)
    option(p, "month", required=True, help="YYYY-MM")
    option(p, "amount", required=True, help="예산 금액(원)")
    p = command("list", "예산 조회", budget)
    option(p, "month", help="YYYY-MM (생략하면 전체)")

    category = command("category", "카테고리 관리").add_subparsers(
        dest="action", required=True, parser_class=Parser)
    command("list", "목록", category)
    command("add", "추가", category).add_argument("name", help="카테고리 이름")
    p = command("remove", "삭제", category)
    p.add_argument("name", help="카테고리 이름")
    option(p, "replace", help="사용 중일 때 거래를 옮길 카테고리")

    p = command("update", "거래 수정 (옵션 방식)")
    option(p, "id", required=True, help="거래 id")
    for name in ("date", "type", "category", "amount", "memo", "tags"):
        option(p, name, help=f"새 {name}")

    p = command("delete", "거래 삭제")
    option(p, "id", required=True, help="거래 id")

    p = command("import", "CSV 가져오기")
    option(p, "from", dest="source", required=True, help="CSV 파일 경로")

    p = command("export", "CSV 내보내기")
    option(p, "out", required=True, help="저장할 CSV 경로")
    option(p, "month", help="YYYY-MM")
    option(p, "from", dest="start", help="시작일 YYYY-MM-DD")
    option(p, "to", dest="end", help="종료일 YYYY-MM-DD")
    return parser


def ask(prompt: str, parse):
    """올바른 값이 입력될 때까지 다시 묻는다."""
    while True:
        try:
            return parse(input(prompt))
        except AppError as error:
            print_error(str(error), error.hint)


def ask_category(service: BudgetService) -> str:
    while True:
        names = service.categories.all()
        name = input(f"카테고리 ({', '.join(names)}): ").strip()
        if name in names:
            return name
        print_error(f"존재하지 않는 카테고리: '{name}'", "목록에서 고르거나 새로 등록하세요.")
        if name and input(f"'{name}'을(를) 등록할까요? (y/N): ").strip().lower() == "y":
            service.add_category(name)
            return name


def show(transactions) -> None:
    count = 0
    for count, tx in enumerate(transactions, 1):
        tags = " ".join(f"#{tag}" for tag in tx.tags)
        print(f"{tx.id}  {tx.date}  {tx.type:<7}  {tx.amount:>12,}원  "
              f"{tx.category}  {tx.memo}  {tags}".rstrip())
    print(f"총 {count}건" if count else "데이터 없음")


def date_range(start: str | None, end: str | None):
    start = parse_date(start) if start is not None else None
    end = parse_date(end) if end is not None else None
    if start and end and start > end:
        raise AppError("시작일이 종료일보다 늦습니다.", "-from 과 -to 를 확인하세요.")
    return start, end


def show_summary(month: str, data: dict) -> None:
    print(f"== {month} 요약 ==")
    if not data["count"]:
        print("데이터 없음")
    else:
        print(f"총 수입: {data['income']:,}원")
        print(f"총 지출: {data['expense']:,}원")
        print(f"잔액: {data['income'] - data['expense']:,}원")
        if data["top"]:
            print("-- 지출 상위 카테고리 --")
            for rank, (name, amount) in enumerate(data["top"], 1):
                print(f"{rank}. {name}: {amount:,}원")
    budget = data["budget"]
    if budget:
        print(f"예산: {budget:,}원 / 사용률: {data['expense'] / budget * 100:.1f}%")
        if data["expense"] > budget:
            print(f"[경고] 예산을 {data['expense'] - budget:,}원 초과했습니다!")
        else:
            print(f"남은 예산: {budget - data['expense']:,}원")


@handle_errors
def run(args: argparse.Namespace) -> None:
    service = BudgetService(Path(getattr(args, "data_dir", "data")))
    name = args.command

    if name == "add":
        tx = Transaction(
            date=ask("날짜 (YYYY-MM-DD): ", parse_date),
            type=ask("타입 (income/expense): ", parse_type),
            category=ask_category(service),
            amount=ask("금액: ", parse_amount),
            memo=input("메모 (선택): ").strip(),
            tags=parse_tags(input("태그 (선택, 쉼표 구분): ")))
        service.add(tx)
        print(f"저장 완료: id={tx.id}")
    elif name == "list":
        show(islice(service.transactions.latest(), args.limit))
    elif name == "search":
        start, end = date_range(args.start, args.end)
        show(service.search(start, end, args.category, args.type, args.q, args.tag))
    elif name == "summary":
        month = parse_month(args.month)
        show_summary(month, service.summary(month, args.top))
    elif name == "budget":
        if args.action == "set":
            month, amount = parse_month(args.month), parse_amount(args.amount)
            service.budgets.set(month, amount)
            print(f"예산 저장 완료: {month} {amount:,}원")
        else:
            budgets = service.budgets.all()
            if args.month is not None:
                month = parse_month(args.month)
                budgets = {month: budgets[month]} if month in budgets else {}
            for month, amount in sorted(budgets.items()):
                print(f"{month}: {amount:,}원")
            if not budgets:
                print("데이터 없음")
    elif name == "category":
        if args.action == "list":
            print("\n".join(service.categories.all()))
        elif args.action == "add":
            service.add_category(args.name)
            print(f"카테고리 추가: {parse_name(args.name)}")
        else:
            moved = service.remove_category(args.name, args.replace)
            print(f"카테고리 삭제: {args.name}" + (f" (거래 {moved}건 이동)" if moved else ""))
    elif name == "update":
        parsers = {"date": parse_date, "type": parse_type, "category": service.check_category,
                   "amount": parse_amount, "memo": str.strip, "tags": parse_tags}
        changes = {key: parse(getattr(args, key)) for key, parse in parsers.items()
                   if getattr(args, key) is not None}
        if not changes:
            raise AppError("수정할 항목이 없습니다.", "예: update -id <id> -amount 5000")
        service.update(args.id, changes)
        print(f"수정 완료: id={args.id}")
    elif name == "delete":
        service.delete(args.id)
        print(f"삭제 완료: id={args.id}")
    elif name == "import":
        print(f"가져오기 완료: {service.import_csv(Path(args.source))}건")
    elif name == "export":
        if args.month is None and args.start is None and args.end is None:
            raise AppError("내보낼 기간 조건이 없습니다.", "-month 또는 -from/-to 를 지정하세요.")
        start, end = date_range(args.start, args.end)
        if args.month is not None:
            month = parse_month(args.month)
            # 함께 지정하면 두 조건의 교집합
            start = max(start or "", f"{month}-01")
            end = min(end or "9999-12-31", f"{month}-31")
        count = service.export_csv(Path(args.out), start, end)
        print(f"내보내기 완료: {count}건 -> {args.out}")


def main(argv: list[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))
