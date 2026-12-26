"""가짜 OMX. 얼음 투입과 장식을 맡는 로봇팔 보조."""

import rclpy

from cafe_common import names
from cafe_common.fake.robot import FakeRobot
from cafe_common.task_server import spin


class FakeOmx(FakeRobot):

    def __init__(self):
        super().__init__(
            'fake_omx', names.OMX_TASK, names.OMX_STATUS, names.OMX_TASKS, names.OMX)

    def execute_task(self, goal, feedback, cancelled):
        if goal['task'] in (names.ADD, names.DECORATE):
            self.request(names.ARM, names.BRING, names.CUP, goal['location'])
        if goal['task'] == names.ADD:
            self.simulate(goal, feedback, cancelled, len(goal['steps']))
            return {'used': goal['steps']}
        self.simulate(goal, feedback, cancelled, 1)    # DECORATE, BRING, CLEAR
        return {}


def main():
    rclpy.init()
    spin(FakeOmx())
    rclpy.try_shutdown()
