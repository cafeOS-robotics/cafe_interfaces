"""가짜 로봇 공통 부분. 실제 장비는 움직이지 않는다."""

import time

from cafe_common.errors import TaskFailed
from cafe_common.task_server import TaskServerNode


class FakeRobot(TaskServerNode):

    def __init__(self, *args):
        super().__init__(*args)
        self.declare_parameter('step_sec', 1.0)    # 한 단계에 걸리는 시간
        self.declare_parameter('fail_task', '')    # 일부러 실패시킬 작업 (예: MAKE)

    def simulate(self, goal, feedback, cancelled, total):
        for step in range(1, total + 1):
            feedback(step, total)
            time.sleep(self.get_parameter('step_sec').value)
            if cancelled():
                raise TaskFailed('CANCELLED')
        if self.get_parameter('fail_task').value == goal['task']:
            raise TaskFailed('FAKE_FAILURE', '시험용 실패')
