"""공통 관심사: 예외 처리와 종료 코드."""
import functools
import os
import sys

from .models import AppError


def print_error(message: str, hint: str) -> None:
    print(f"[오류] {message}", file=sys.stderr)
    if hint:
        print(f"[힌트] {hint}", file=sys.stderr)


def handle_errors(func):
    """예외를 스택트레이스 대신 '원인 + 힌트'로 바꾸고 종료 코드를 돌려준다."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs) -> int:
        try:
            func(*args, **kwargs)
            return 0
        except AppError as error:
            print_error(str(error), error.hint)
        except (KeyboardInterrupt, EOFError):
            print_error("입력이 중단되었습니다.", "명령을 다시 실행해 끝까지 입력하세요.")
            return 130
        except BrokenPipeError:  # 출력을 head 등으로 끊은 경우는 오류가 아님
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            return 0
        except OSError as error:
            print_error(f"파일 처리 실패: {error.strerror} ({error.filename})",
                        "경로와 접근 권한을 확인하세요.")
        except Exception as error:  # 마지막 안전망
            print_error(f"예상하지 못한 오류: {type(error).__name__}: {error}",
                        "저장 파일의 형식을 확인한 뒤 다시 시도하세요.")
        return 1

    return wrapper
