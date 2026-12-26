"""공용 예외."""


class CafeError(Exception):
    """오류 코드(code)와 설명(detail)을 가진 예외."""

    def __init__(self, code, detail=''):
        super().__init__(f'{code}: {detail}' if detail else code)
        self.code = code
        self.detail = detail


class MessageError(CafeError):
    """메시지 형식이나 값이 약속과 다르다."""


class TaskFailed(CafeError):
    """로봇이 작업을 끝내지 못했다. execute_task()에서 발생시킨다."""
