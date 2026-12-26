"""가짜 노드로 주문부터 서빙까지 실제 ROS 2 통신을 시험한다."""

import threading
import time

import pytest
import rclpy
from cafe_interfaces.action import JsonTask
from cafe_interfaces.srv import JsonCall
from rclpy.action import ActionClient
from rclpy.executors import MultiThreadedExecutor
from rclpy.parameter import Parameter
from std_msgs.msg import String

from cafe_common import messages, names
from cafe_common.fake.arm import FakeArm
from cafe_common.fake.cafeos import FakeCafeOS
from cafe_common.fake.serving import FakeServing


class System:
    domain = 80

    def __init__(self):
        System.domain += 1    # 시험끼리 섞이지 않게 분리
        rclpy.init(domain_id=System.domain)
        self.arm, self.serving, self.cafeos = FakeArm(), FakeServing(), FakeCafeOS()
        for robot in (self.arm, self.serving):
            robot.set_parameters([Parameter('step_sec', value=0.05)])
        self.calls = []
        for robot in (self.arm, self.serving):
            self._record(robot)
        self.client = rclpy.create_node('test_client')
        self.states = []
        self.client.create_subscription(String, names.ORDER_STATUS, self._on_status, 10)
        self.order_client = self.client.create_client(JsonCall, names.ORDER_SERVICE)
        self.arm_client = ActionClient(self.client, JsonTask, names.ARM_TASK)
        self.executor = MultiThreadedExecutor(8)
        self.nodes = [self.arm, self.serving, self.cafeos, self.client]
        for node in self.nodes:
            self.executor.add_node(node)
        self.thread = threading.Thread(target=self.executor.spin, daemon=True)
        self.thread.start()
        assert self.order_client.wait_for_service(10)
        assert self.arm_client.wait_for_server(10)

    def _record(self, robot):
        original = robot.execute_task

        def execute(goal, feedback, cancelled):
            self.calls.append(goal)
            return original(goal, feedback, cancelled)
        robot.execute_task = execute

    def _on_status(self, msg):
        state = messages.parse_order_status(msg.data)
        if state not in self.states:
            self.states.append(state)

    @staticmethod
    def wait(future):
        end = time.time() + 10
        while not future.done():
            assert time.time() < end
            time.sleep(0.01)
        return future.result()

    def order(self, text):
        response = self.wait(self.order_client.call_async(JsonCall.Request(request=text)))
        return messages.parse_order_response(response.response)

    def finish(self, order_id):
        end = time.time() + 20
        while time.time() < end:
            for item in list(self.states):
                if item['order_id'] == order_id and item['state'] in (names.DONE, names.HOLD):
                    return item
            time.sleep(0.02)
        pytest.fail(f'끝나지 않음: {self.states}')

    def make(self, text):
        handle = self.wait(self.arm_client.send_goal_async(JsonTask.Goal(goal=text)))
        return messages.parse_result(self.wait(handle.get_result_async()).result.result)

    def close(self):
        self.executor.shutdown()
        self.thread.join(5)
        for node in self.nodes:
            node.destroy_node()
        rclpy.try_shutdown()


@pytest.fixture
def system():
    item = System()
    try:
        yield item
    finally:
        item.close()


def test_order_to_serving(system):
    options = [{'code': 'OPT-EXTRA-SHOT', 'count': 1}, {'code': 'OPT-NO-ICE', 'count': 1}]
    first = system.order(messages.make_order('RCP-COLDBREW', 'TABLE-01', options))
    second = system.order(messages.make_order('RCP-LEMON-ADE', 'TABLE-02'))
    assert first['order_id'] != second['order_id']
    for order in (first, second):
        assert system.finish(order['order_id'])['state'] == names.DONE
        assert [s['state'] for s in system.states if s['order_id'] == order['order_id']] == [
            names.RECEIVED, names.MAKING, names.READY, names.SERVING, names.DONE]
    assert [c['task'] for c in system.calls] == [
        names.MAKE, names.GO_PICKUP, names.LOAD, names.DELIVER] * 2
    assert system.calls[0]['steps'] == [
        {'material': 'MAT-001', 'qty': 90, 'unit': 'ml'},
        {'material': 'MAT-002', 'qty': 110, 'unit': 'ml'}]


def test_rejects_bad_order(system):
    response = system.order(messages.dumps(
        {'menu': 'RCP-LEMON-ADE', 'table': 'TABLE-01',
         'options': [{'code': 'OPT-EXTRA-SHOT', 'count': 1}]}))
    assert response['reason'] == 'OPTION_NOT_ALLOWED'
    assert not system.calls


@pytest.mark.parametrize('robot, task, expected', [
    ('arm', names.MAKE, [names.MAKE]),
    ('serving', names.GO_PICKUP, [names.MAKE, names.GO_PICKUP]),
])
def test_failure_holds(system, robot, task, expected):
    getattr(system, robot).set_parameters([Parameter('fail_task', value=task)])
    order = system.order(messages.make_order('RCP-COLDBREW', 'TABLE-01'))
    status = system.finish(order['order_id'])
    assert (status['state'], status['error']) == (names.HOLD, 'FAKE_FAILURE')
    assert [c['task'] for c in system.calls] == expected
    again = system.order(messages.make_order('RCP-COLDBREW', 'TABLE-01'))
    assert again['reason'] == 'SYSTEM_HOLD'


def test_same_task_runs_once(system):
    steps = [{'material': 'MAT-002', 'qty': 10, 'unit': 'ml'}]
    text = messages.make_task('ORD-X', names.MAKE, steps=steps)
    assert system.make(text) == system.make(text)
    assert len(system.calls) == 1
    changed = messages.make_task('ORD-X', names.MAKE, steps=[{**steps[0], 'qty': 20}])
    assert system.make(changed)['error'] == 'TASK_ID_CONFLICT'
    assert system.make('{}')['error'] == 'INVALID_FIELD'
    assert len(system.calls) == 1


def test_lost_robot_holds(system, monkeypatch):
    monkeypatch.setattr(names, 'STATUS_TIMEOUT_SEC', 0.5)
    system.arm.set_parameters([Parameter('step_sec', value=2.0)])
    monkeypatch.setattr(system.arm, '_publish', lambda: None)
    order = system.order(messages.make_order('RCP-COLDBREW', 'TABLE-01'))
    assert system.finish(order['order_id'])['error'] == 'ROBOT_LOST'
