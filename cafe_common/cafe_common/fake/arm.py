"""가짜 로봇팔."""

import rclpy

from cafe_common import names
from cafe_common.fake.robot import FakeRobot
from cafe_common.task_server import spin


class FakeArm(FakeRobot):

    def __init__(self):
        super().__init__(
            'fake_arm', names.ARM_TASK, names.ARM_STATUS, names.ARM_TASKS, names.ARM)

    def execute_task(self, goal, feedback, cancelled):
        if goal.get('cup_location'):
            # 컵이 OMX 쪽에 있으면 "가져간다"고 알리고, OMX가 비켜난 뒤에 움직인다.
            self.request(names.OMX, names.CLEAR, names.CUP, goal['cup_location'])
        if goal['task'] == names.MAKE:
            self.simulate(goal, feedback, cancelled, len(goal['steps']))
            return {'used': goal['steps']}
        self.simulate(goal, feedback, cancelled, 1)    # LOAD, BRING, CLEAR
        return {}


def main():
    rclpy.init()
    spin(FakeArm())
    rclpy.try_shutdown()
