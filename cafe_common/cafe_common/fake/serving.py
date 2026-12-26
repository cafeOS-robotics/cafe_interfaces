"""가짜 핑키."""

import rclpy

from cafe_common import names
from cafe_common.fake.robot import FakeRobot
from cafe_common.task_server import spin


class FakeServing(FakeRobot):

    def __init__(self):
        super().__init__(
            'fake_serving', names.SERVING_TASK, names.SERVING_STATUS, names.SERVING_TASKS)

    def execute_task(self, goal, feedback, cancelled):
        self.simulate(goal, feedback, cancelled, 2)
        return {}


def main():
    rclpy.init()
    spin(FakeServing())
    rclpy.try_shutdown()
