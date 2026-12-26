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
from cafe_common.fake.omx import FakeOmx
from cafe_common.fake.serving import FakeServing
from cafe_common.recipes import load


class System:
    domain = 80

    def __init__(self):
        System.domain += 1    # 시험끼리 섞이지 않게 분리
        rclpy.init(domain_id=System.domain)
        self.arm, self.omx, self.serving = FakeArm(), FakeOmx(), FakeServing()
        self.cafeos = FakeCafeOS()
        for robot in (self.arm, self.omx, self.serving):
            robot.set_parameters([Parameter('step_sec', value=0.05)])
        self.calls = []
        for robot in (self.arm, self.omx, self.serving):
            self._record(robot)
        self.client = rclpy.create_node('test_client')
        self.states = []
        self.client.create_subscription(String, names.ORDER_STATUS, self._on_status, 10)
        self.order_client = self.client.create_client(JsonCall, names.ORDER_SERVICE)
        self.arm_client = ActionClient(self.client, JsonTask, names.ARM_TASK)
        self.request_client = ActionClient(self.client, JsonTask, names.REQUEST)
        self.executor = MultiThreadedExecutor(8)
        self.nodes = [self.arm, self.omx, self.serving, self.cafeos, self.client]
        for node in self.nodes:
            self.executor.add_node(node)
        self.thread = threading.Thread(target=self.executor.spin, daemon=True)
        self.thread.start()
        assert self.order_client.wait_for_service(10)
        assert self.arm_client.wait_for_server(10)
        assert self.request_client.wait_for_server(10)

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

    def make(self, text, client=None):
        handle = self.wait((client or self.arm_client).send_goal_async(JsonTask.Goal(goal=text)))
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
    without_ice = [names.MAKE, names.GO_PICKUP, names.LOAD, names.DELIVER]
    with_ice = [names.ADD, names.BRING, names.MAKE, names.CLEAR,
                names.GO_PICKUP, names.LOAD, names.DELIVER]
    assert [c['task'] for c in system.calls] == without_ice + with_ice
    assert system.calls[0]['cup_location'] is None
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
    ('omx', names.ADD, [names.ADD, names.BRING]),
    ('arm', names.BRING, [names.ADD, names.BRING]),
    ('omx', names.CLEAR, [names.ADD, names.BRING, names.MAKE, names.CLEAR]),
    ('serving', names.GO_PICKUP,
     [names.ADD, names.BRING, names.MAKE, names.CLEAR, names.GO_PICKUP]),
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


def test_decoration(system, monkeypatch):
    monkeypatch.setitem(load('recipes')['RCP-LEMON-ADE'], 'decoration', 'DECO-LEMON-SLICE')
    order = system.order(messages.make_order('RCP-LEMON-ADE', 'TABLE-01'))
    assert system.finish(order['order_id'])['state'] == names.DONE
    assert [c['task'] for c in system.calls] == [
        names.ADD, names.BRING, names.MAKE, names.CLEAR, names.DECORATE, names.BRING,
        names.GO_PICKUP, names.LOAD, names.CLEAR, names.DELIVER]


def test_without_omx(system):
    system.cafeos.set_parameters([Parameter('use_omx', value=False)])
    order = system.order(messages.make_order('RCP-COLDBREW', 'TABLE-01'))
    assert system.finish(order['order_id'])['state'] == names.DONE
    assert [c['task'] for c in system.calls] == [
        names.MAKE, names.GO_PICKUP, names.LOAD, names.DELIVER]
    assert len(system.calls[0]['steps']) == 3


def test_request_needs_active_task(system):
    parent = {'task_id': 'OLD', 'order_id': 'OLD'}
    text = messages.make_request(
        parent, 1, names.OMX, names.ARM, names.BRING, names.CUP, 'LOC-ASSIST-01')
    assert system.make(text, system.request_client)['error'] == 'REQUEST_NOT_ALLOWED'
    assert not system.calls


def test_request_to_busy_robot_fails(system):
    """서로 동시에 기다려도 멈춰 서지 않고 HOLD로 끝난다."""
    original = system.arm.execute_task

    def execute(goal, feedback, cancelled):
        if goal['task'] == names.BRING:
            system.arm.request(names.OMX, names.CLEAR, names.CUP, goal['location'])
        return original(goal, feedback, cancelled)
    system.arm.execute_task = execute
    order = system.order(messages.make_order('RCP-COLDBREW', 'TABLE-01'))
    assert system.finish(order['order_id'])['error'] == 'ROBOT_BUSY'


def test_cancel_reaches_requested_robot(system):
    """OMX 작업이 시간 초과되면 OMX가 요청한 로봇팔 동작도 취소된다."""
    system.arm.set_parameters([Parameter('step_sec', value=2.0)])
    system.cafeos.set_parameters([Parameter('task_timeout_sec', value=1.0)])
    order = system.order(messages.make_order('RCP-COLDBREW', 'TABLE-01'))
    assert system.finish(order['order_id'])['state'] == names.HOLD
    end = time.time() + 5
    while system.arm._error is None and time.time() < end:
        time.sleep(0.05)
    assert system.arm._error == 'CANCELLED'
