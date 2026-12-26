"""로봇팔과 핑키가 상속해서 쓰는 작업 서버.

상태 발행, JSON 검사, 중복 명령 방지를 대신 처리한다. 담당자는 execute_task()만 만든다.
"""

import threading

from cafe_interfaces.action import JsonTask
from rclpy.action import ActionServer, CancelResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from std_msgs.msg import String

from cafe_common import messages, names
from cafe_common.errors import MessageError, TaskFailed


class TaskServerNode(Node):

    def __init__(self, node_name, action_name, status_topic, tasks):
        super().__init__(node_name)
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
        self._publish()

    def execute_task(self, goal, feedback, cancelled):
        """실제 동작. 끝까지 완료한 뒤에 돌아온다.

        goal: 검사가 끝난 dict (goal['task']로 구분)
        feedback(step, total): 진행 상황 전송
        cancelled(): True면 안전하게 멈추고 TaskFailed('CANCELLED')를 발생시킨다.
        돌려줄 값: 결과에 넣을 dict. MAKE는 {'used': [...]}, 나머지는 {}
        실패: raise TaskFailed('코드', '설명')
        """
        raise NotImplementedError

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

        error = None
        try:
            fields = self.execute_task(goal, feedback, lambda: handle.is_cancel_requested)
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


def spin(node):
    """작업 중에도 상태를 계속 보내려면 이 함수로 실행한다."""
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    try:
        executor.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        executor.shutdown(timeout_sec=1.0)
