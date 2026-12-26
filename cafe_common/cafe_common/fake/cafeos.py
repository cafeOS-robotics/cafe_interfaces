"""가짜 CafeOS. 주문을 한 건씩 처리한다. 재고 관리와 DB는 없다.

문제가 생기면 HOLD로 멈추고 새 주문도 받지 않는다. 확인 후 노드를 다시 켠다.
"""

import queue
import threading
import time

import rclpy
from cafe_interfaces.action import JsonTask
from cafe_interfaces.srv import JsonCall
from rclpy.action import ActionClient, ActionServer, CancelResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.node import Node
from std_msgs.msg import String

from cafe_common import messages, names
from cafe_common.errors import CafeError, MessageError, TaskFailed
from cafe_common.recipes import build_steps, load, split_steps
from cafe_common.task_server import call_task, spin


class FakeCafeOS(Node):

    def __init__(self):
        super().__init__('fake_cafeos')
        self.declare_parameter('task_timeout_sec', 120.0)
        self.declare_parameter('used_tolerance', 0.1)    # 투입 오차 허용 비율 (임시값)
        self.declare_parameter('use_omx', True)          # False면 로봇팔이 전부 한다
        group = ReentrantCallbackGroup()
        # 다시 켜도 번호가 겹치지 않게 시작 시각을 넣는다. 겹치면 로봇이 이전 결과를 돌려준다.
        self._prefix = time.strftime('ORD-%Y%m%d-%H%M%S')
        self._count = 0
        self._orders = queue.Queue()
        self._lock = threading.Lock()
        self._current = None
        self._held = False
        self._seen = {}
        self._pub = self.create_publisher(String, names.ORDER_STATUS, 10)
        self._active = {}    # 액션 이름 -> 진행 중인 task_id
        self._robots = {
            names.ARM_TASK: names.ARM_STATUS, names.OMX_TASK: names.OMX_STATUS,
            names.SERVING_TASK: names.SERVING_STATUS}
        self._task_clients = {
            name: ActionClient(self, JsonTask, name, callback_group=group)
            for name in self._robots}
        for topic in self._robots.values():
            self.create_subscription(
                String, topic, lambda msg, t=topic: self._on_status(t, msg), 10,
                callback_group=group)
        self.create_service(
            JsonCall, names.ORDER_SERVICE, self._on_order, callback_group=group)
        self._request_server = ActionServer(
            self, JsonTask, names.REQUEST, self._on_request, callback_group=group,
            cancel_callback=lambda _: CancelResponse.ACCEPT)
        self.create_timer(names.STATUS_PERIOD_SEC, self._repeat, callback_group=group)
        threading.Thread(target=self._work, daemon=True).start()

    # ---------- 수신 ----------

    def _on_order(self, request, response):
        try:
            order = messages.parse_order(request.request)
        except MessageError as error:
            response.response = messages.make_order_response(
                reason=error.code, detail=error.detail)
            return response
        with self._lock:
            if self._held:
                response.response = messages.make_order_response(reason='SYSTEM_HOLD')
                return response
            self._count += 1
            order['order_id'] = f'{self._prefix}-{self._count:03d}'
        self._publish(order['order_id'], names.RECEIVED)
        self._orders.put(order)
        response.response = messages.make_order_response(order['order_id'])
        return response

    def _on_request(self, handle):
        """로봇의 요청을 확인하고 상대 로봇에게 전달한다."""
        actions = {names.ARM: names.ARM_TASK, names.OMX: names.OMX_TASK}
        request_id = None
        try:
            request = messages.parse_request(handle.request.goal)
            request_id = request['request_id']
            if self._active.get(actions[request['from']]) != request['parent_task_id']:
                raise TaskFailed('REQUEST_NOT_ALLOWED', '진행 중인 작업의 요청이 아닙니다')
            self.get_logger().info(
                f'요청 전달 {request["from"]} -> {request["to"]}: '
                f'{request["task"]} {request["item"]}')
            self._call(actions[request['to']], messages.request_to_task(request),
                       lambda: handle.is_cancel_requested)
            text = messages.make_result(request_id)
        except CafeError as error:
            text = messages.make_result(request_id, error.code, error.detail)
        if messages.parse_result(text)['success']:
            handle.succeed()
        elif handle.is_cancel_requested:
            handle.canceled()
        else:
            handle.abort()
        return JsonTask.Result(result=text)

    def _on_status(self, topic, msg):
        try:
            messages.parse_robot_status(msg.data)
        except MessageError as error:
            self.get_logger().error(f'{topic}: {error}')
            return
        self._seen[topic] = time.monotonic()

    # ---------- 주문 상태 ----------

    def _publish(self, order_id, state, error=None):
        self._pub.publish(String(data=messages.make_order_status(order_id, state, error)))

    def _set(self, order_id, state, error=None):
        self._current = (order_id, state, error)
        self._publish(*self._current)
        self.get_logger().info(f'{order_id}: {state} {error or ""}')

    def _repeat(self):
        if self._current:
            self._publish(*self._current)

    # ---------- 처리 ----------

    def _work(self):
        while not self._held:
            order = self._orders.get()
            order_id = order['order_id']
            try:
                self._process(order)
            except CafeError as error:
                self._held = True
                self.get_logger().error(f'{order_id}: {error}')
                self._set(order_id, names.HOLD, error.code)
            except Exception as error:
                self._held = True
                self.get_logger().error(f'{order_id}: {error!r}')
                self._set(order_id, names.HOLD, 'INTERNAL_ERROR')

    def _process(self, order):
        order_id = order['order_id']
        steps = build_steps(order['menu'], order['options'])
        decoration = load('recipes')[order['menu']].get('decoration')
        pickup, assist = load('locations')['pickup'], load('locations')['assist']
        use_omx = self.get_parameter('use_omx').value

        def run(action, task, **fields):
            return self._call(action, messages.make_task(order_id, task, **fields))

        self._set(order_id, names.MAKING)
        omx_steps, arm_steps = split_steps(steps) if use_omx else ([], steps)
        used, cup = [], None    # cup: OMX 쪽에 컵이 있으면 그 위치
        if omx_steps:
            used += run(names.OMX_TASK, names.ADD, steps=omx_steps, location=assist)['used']
            cup = assist
        used += run(names.ARM_TASK, names.MAKE, steps=arm_steps, cup_location=cup)['used']
        self._check_used(steps, used)
        cup = None
        if decoration and use_omx:
            run(names.OMX_TASK, names.DECORATE, decoration=decoration, location=assist)
            cup = assist
        self._set(order_id, names.READY)
        run(names.SERVING_TASK, names.GO_PICKUP, location=pickup)
        run(names.ARM_TASK, names.LOAD, location=pickup, cup_location=cup)
        self._set(order_id, names.SERVING)
        run(names.SERVING_TASK, names.DELIVER, table=order['table'])
        self._set(order_id, names.DONE)

    def _check_used(self, steps, used):
        """옵션이 적용된 양을 기준으로 판정한다."""
        tolerance = self.get_parameter('used_tolerance').value
        actual = {}
        for item in used:
            actual[item['material']] = actual.get(item['material'], 0) + item['qty']
        target = {step['material']: step['qty'] for step in steps}
        if set(actual) != set(target) or any(
                abs(actual[m] - qty) > qty * tolerance for m, qty in target.items()):
            raise TaskFailed('AMOUNT_OUT_OF_RANGE', str(actual))

    def _call(self, action, text, cancelled=lambda: False):
        """작업을 보내고 결과를 기다린다. 자동 재시도는 하지 않는다."""
        client, topic = self._task_clients[action], self._robots[action]
        goal = messages.parse_task(text)
        if not client.wait_for_server(10.0):
            raise TaskFailed('ROBOT_NOT_FOUND', action)
        start = time.monotonic()
        limit = self.get_parameter('task_timeout_sec').value

        def check(waited):
            if cancelled():
                raise TaskFailed('CANCELLED')
            if self._held:
                raise TaskFailed('SYSTEM_HOLD')
            silent = time.monotonic() - max(self._seen.get(topic, 0), start)
            if silent > names.STATUS_TIMEOUT_SEC:
                raise TaskFailed('ROBOT_LOST', action)
            if waited > limit:
                raise TaskFailed('TIMEOUT', goal['task_id'])

        previous = self._active.get(action)
        self._active[action] = goal['task_id']
        try:
            result = messages.parse_result(call_task(client, text, check), goal['task'])
        finally:
            self._active[action] = previous    # 바쁜 로봇이 거절한 경우 원래 작업으로 되돌린다
        if not result['success']:
            raise TaskFailed(result['error'], result.get('detail') or goal['task_id'])
        if result['task_id'] != goal['task_id']:
            raise TaskFailed('TASK_ID_MISMATCH', goal['task_id'])
        return result


def main():
    rclpy.init()
    spin(FakeCafeOS())
    rclpy.try_shutdown()
