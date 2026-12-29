# budget_app: 파일 기반 가계부 CLI

Python 3.10 이상, 표준 라이브러리만 사용합니다.

## 실행 방법
`budget_app` 폴더가 있는 위치에서 실행합니다.

    py -m budget_app <command> [options]
    py -m budget_app -help
    py -m budget_app search -help

옵션은 `-month` 형식이며 `--month`도 허용합니다. 금액은 원 단위 정수입니다.

## 주요 명령 예시

    py -m budget_app add
    py -m budget_app list -limit 5
    py -m budget_app search -from 2026-12-01 -to 2026-12-31 -category food -q 점심 -tag 회사
    py -m budget_app summary -month 2026-12 -top 3
    py -m budget_app budget set -month 2026-12 -amount 500000
    py -m budget_app budget list -month 2026-12
    py -m budget_app category list
    py -m budget_app category add cafe
    py -m budget_app category remove cafe -replace food
    py -m budget_app update -id <id> -amount 9000 -memo "저녁"
    py -m budget_app delete -id <id>
    py -m budget_app import -from input.csv
    py -m budget_app export -out out.csv -month 2026-12
    py -m budget_app export -out out.csv -from 2026-12-01 -to 2026-12-15

## 동작 규칙
- **update는 옵션 방식으로 고정**합니다. 지정한 항목만 바뀌며, `-memo ""`, `-tags ""`는 값을 지웁니다.
- 카테고리 파일이 없거나 비어 있으면 `food, transport, rent, salary, etc`를 자동 생성합니다.
- 사용 중인 카테고리는 `-replace`로 대체 카테고리를 지정해야 삭제됩니다.
- import는 한 행이라도 잘못되면 전체를 저장하지 않습니다. 같은 파일을 다시 가져오면 중복 저장됩니다.
- export에서 `-month`와 `-from/-to`를 함께 쓰면 두 조건을 모두 적용합니다.
- 종료 코드: 정상 0, 처리 오류 1, 명령/옵션 오류 2, 입력 중단 130
- 동시에 여러 프로세스가 쓰는 상황은 지원하지 않습니다.

## CRUD 기능
- 파일 기반 영구 저장과 CRUD

| 기능 | 명령 | 파일에서 하는 일 |
|---|---|---|
| 생성(Create) | add | 날짜 순서에 맞게 끼워 넣기 |
| 조회(Read) | list, search, summary | 읽으면서 고르거나 합산 |
| 수정(Update) | update | 해당 거래를 바꿔 다시 쓰기 |
| 삭제(Delete) | delete | 해당 거래를 빼고 다시 쓰기 |

## 저장 파일
기본 위치는 현재 작업 폴더의 `./data`이며 `-data-dir <경로>`로 바꿉니다. 처음 실행하면 자동 생성됩니다. 형식은 UTF-8 JSONL(한 줄에 JSON 1개)입니다.

| 파일 | 예시 |
|---|---|
| transactions.jsonl | `{"type":"expense","date":"2026-12-25","amount":8000,"category":"food","memo":"점심","tags":["회사"],"id":"a1b2c3d4e5f6"}` |
| categories.jsonl | `{"name":"food"}` |
| budgets.jsonl | `{"month":"2026-12","amount":500000}` |

## CSV 스키마 (import/export 공통)
UTF-8(BOM 허용), 첫 줄은 헤더입니다.

| 열 | 필수 | 설명 |
|---|---|---|
| date | O | YYYY-MM-DD |
| type | O | income / expense |
| category | O | 등록된 카테고리 |
| amount | O | 양의 정수 |
| memo |  | 자유 문자열 |
| tags |  | 쉼표 구분 (CSV에서는 따옴표로 감쌈) |

    date,type,category,amount,memo,tags
    2026-12-25,expense,food,8000,점심,"회사,외식"

## 구조
| 모듈 | 계층 | 책임 | 담당 | 비유(식당) |
|---|---|---|---|---|
| cli.py | CLI | 명령 해석, 입력, 출력 | 입력받고 출력하기 | 홀 직원 |
| services.py | 서비스 | BudgetService: 업무 규칙, CSV | 검색, 요약 같은 규칙 | 요리사 |
| repository.py | 저장소 | TransactionRepository, CategoryStore, BudgetStore | 파일 읽고 쓰기 | 창고 담당 |
| models.py | 모델 | Transaction(dataclass), 입력 검증 | 데이터 모양과 검증 | 주문서 양식 |
| decorators.py | 데코레이터 | `@handle_errors`: 예외 처리와 종료 코드 (cli.run에 적용) | _ | _ |

## 설계 메모
거래 파일은 날짜순으로 정렬해 저장합니다. list/search는 제너레이터로 파일을 끝에서부터 블록 단위로 읽어, 전체를 메모리에 올리지 않고 최신순으로 출력합니다. 추가/수정/삭제는 임시 파일에 스트리밍으로 다시 쓴 뒤 `os.replace`로 원자적으로 교체합니다. 저장 파일을 직접 편집할 때는 날짜순을 유지해야 합니다.

## 실행 증거
<img width="602" height="524" alt="image" src="https://github.com/user-attachments/assets/e7b093b2-b50e-4ba0-9b76-4aeabef3f208" />

