"""로봇팔, OMX, 핑키가 상속해서 쓰는 작업 서버.

상태 발행, JSON 검사, 중복 명령 방지를 대신 처리한다. 담당자는 execute_task()만 만든다.
"""

import threading
import time

from cafe_interfaces.action import JsonTask
from rclpy.action import ActionClient, ActionServer, CancelResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from std_msgs.msg import String

from cafe_common import messages, names
from cafe_common.errors import MessageError, TaskFailed


class TaskServerNode(Node):

    def __init__(self, node_name, action_name, status_topic, tasks, robot=None):
        """robot은 다른 로봇에게 요청할 때만 필요하다. (names.ARM 또는 names.OMX)"""
        super().__init__(node_name)
        self._robot = robot
        self._running = None    # (goal, cancelled, 요청 횟수)
        self._tasks = tasks
        self._lock = threading.Lock()
        self._state, self._task_id, self._error = names.IDLE, None, None
        self._history = {}    # task_id -> (goal, result). 노드를 다시 켜면 지워진다.
        group = ReentrantCallbackGroup()
        self._status_pub = self.create_publisher(String, status_topic, 10)
        self.create_timer(names.STATUS_PERIOD_SEC, self._publish, callback_group=group)
        self._server = ActionServer(
            self, JsonTask, action_name, self._on_goal, callback_group=group,
            cancel_callback=lambda _: CancelResponse.ACCEPT)
        self._request_client = ActionClient(
            self, JsonTask, names.REQUEST, callback_group=group)
        self._publish()

    def execute_task(self, goal, feedback, cancelled):
        """실제 동작. 끝까지 완료한 뒤에 돌아온다.

        goal: 검사가 끝난 dict (goal['task']로 구분)
        feedback(step, total): 진행 상황 전송
        cancelled(): True면 안전하게 멈추고 TaskFailed('CANCELLED')를 발생시킨다.
        돌려줄 값: 결과에 넣을 dict. MAKE와 ADD는 {'used': [...]}, 나머지는 {}
        실패: raise TaskFailed('코드', '설명')
        """
        raise NotImplementedError

    def request(self, to, task, item, location, timeout_sec=120.0):
        """execute_task() 안에서 다른 로봇에게 요청하고, 끝날 때까지 기다린다.

        예: self.request(names.ARM, names.BRING, names.CUP, 'LOC-ASSIST-01')
        실패하면 TaskFailed가 발생한다. 잡지 말고 두면 주문이 HOLD로 멈춘다.
        """
        goal, cancelled, count = self._running
        self._running = (goal, cancelled, count + 1)
        text = messages.make_request(goal, count + 1, self._robot, to, task, item, location)
        if not self._request_client.wait_for_server(10.0):
            raise TaskFailed('CAFEOS_NOT_FOUND')
        self.get_logger().info(f'{to}에게 요청: {task} {item} {location}')

        def check(waited):
            if cancelled():
                raise TaskFailed('CANCELLED')
            if waited > timeout_sec:
                raise TaskFailed('REQUEST_TIMEOUT', task)

        result = messages.parse_result(
            call_task(self._request_client, text, check))
        if not result['success']:
            raise TaskFailed(result['error'], f'{to} {task}: {result.get("detail", "")}')

    def clear_error(self):
        """사람이 로봇 상태를 확인한 뒤에만 부른다."""
        with self._lock:
            if self._state == names.ERROR:
                self._state, self._task_id, self._error = names.IDLE, None, None
        self._publish()

    def _publish(self):
        with self._lock:
            text = messages.make_robot_status(self._state, self._task_id, self._error)
        self._status_pub.publish(String(data=text))

    def _on_goal(self, handle):
        text = self._run(handle)
        success = messages.parse_result(text)['success']
        if success:
            handle.succeed()
        elif handle.is_cancel_requested:
            handle.canceled()
        else:
            handle.abort()
        return JsonTask.Result(result=text)

    def _run(self, handle):
        try:
            goal = messages.parse_task(handle.request.goal, self._tasks)
        except MessageError as error:
            return messages.make_result(None, error.code, error.detail)
        task_id = goal['task_id']

        with self._lock:
            if task_id in self._history:
                old_goal, old_result = self._history[task_id]
                if old_goal != goal:
                    return messages.make_result(task_id, 'TASK_ID_CONFLICT')
                self.get_logger().warning(f'{task_id}: 이미 처리함, 이전 결과를 돌려줍니다')
                return old_result
            if self._state != names.IDLE:
                return messages.make_result(task_id, f'ROBOT_{self._state}')
            self._state, self._task_id = names.BUSY, task_id
        self._publish()
        self.get_logger().info(f'{task_id}: 시작')

        def feedback(step, total):
            handle.publish_feedback(JsonTask.Feedback(
                feedback=messages.dumps({'step': step, 'total': total})))

        def cancelled():
            return handle.is_cancel_requested

        self._running = (goal, cancelled, 0)
        error = None
        try:
            fields = self.execute_task(goal, feedback, cancelled)
            result = messages.make_result(task_id, **(fields or {}))
            messages.parse_result(result, goal['task'])
        except (TaskFailed, MessageError) as failure:
            error = failure.code
            result = messages.make_result(task_id, failure.code, failure.detail)
        except Exception as failure:  # 어떤 오류든 결과를 돌려줘야 CafeOS가 멈춰 서지 않는다
            error = 'INTERNAL_ERROR'
            result = messages.make_result(task_id, error, repr(failure))

        with self._lock:
            self._history[task_id] = (goal, result)
            if error:
                self._state, self._error = names.ERROR, error
            else:
                self._state, self._task_id = names.IDLE, None
        self._publish()
        self.get_logger().info(f'{task_id}: {error or "완료"}')
        return result


def call_task(client, text, check):
    """작업을 한 번만 보내고 결과 JSON을 기다린다. 콜백 안에서는 spin()과 함께 쓴다.

    check(기다린 시간)는 0.1초마다 불린다. 예외를 발생시키면 작업을 취소하고 멈춘다.
    """
    start = time.monotonic()

    def wait(future, on_error):
        done = threading.Event()
        future.add_done_callback(lambda _: done.set())
        while not done.wait(0.1):
            try:
                check(time.monotonic() - start)
            except Exception:
                on_error()
                raise
        return future.result()

    sent = client.send_goal_async(JsonTask.Goal(goal=text))

    def cancel_when_accepted():
        # 수락 응답을 기다리던 중이면, 늦게 수락되더라도 바로 취소한다.
        sent.add_done_callback(
            lambda future: future.result().accepted and future.result().cancel_goal_async())

    handle = wait(sent, cancel_when_accepted)
    if not handle.accepted:
        raise TaskFailed('GOAL_REJECTED')
    return wait(handle.get_result_async(), handle.cancel_goal_async).result.result


def spin(node):
    """작업 중에도 상태를 계속 보내려면 이 함수로 실행한다."""
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    try:
        executor.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        executor.shutdown(timeout_sec=1.0)
