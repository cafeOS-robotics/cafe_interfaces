"""가짜 키오스크. 주문 1건을 넣고 끝날 때까지 상태를 출력한다."""

import sys

import rclpy
from cafe_interfaces.srv import JsonCall
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import String

from cafe_common import messages, names
from cafe_common.errors import MessageError


class FakeKiosk(Node):

    def __init__(self):
        super().__init__('fake_kiosk')
        self.declare_parameter('menu', 'RCP-COLDBREW')
        self.declare_parameter('table', 'TABLE-01')
        self.declare_parameter('options', '')    # 예: OPT-EXTRA-SHOT:1,OPT-NO-ICE:1
        self.last = {}
        self.client = self.create_client(JsonCall, names.ORDER_SERVICE)
        self.create_subscription(String, names.ORDER_STATUS, self._on_status, 10)

    def _on_status(self, msg):
        data = messages.parse_order_status(msg.data)
        if self.last.get(data['order_id']) != data:
            self.last[data['order_id']] = data
            self.get_logger().info(msg.data)

    def order(self):
        """끝나면 True, 거절되거나 HOLD면 False."""
        options = []
        for item in filter(None, self.get_parameter('options').value.split(',')):
            code, _, count = item.partition(':')
            options.append({'code': code.strip(), 'count': int(count or 1)})
        text = messages.dumps({'menu': self.get_parameter('menu').value,
                               'table': self.get_parameter('table').value,
                               'options': options})
        if not self.client.wait_for_service(10.0):
            self.get_logger().error('CafeOS를 찾을 수 없습니다')
            return False
        self.get_logger().info(f'주문: {text}')
        future = self.client.call_async(JsonCall.Request(request=text))
        rclpy.spin_until_future_complete(self, future)
        self.get_logger().info(f'응답: {future.result().response}')
        response = messages.parse_order_response(future.result().response)
        if not response['accepted']:
            return False
        while True:
            state = self.last.get(response['order_id'], {}).get('state')
            if state in (names.DONE, names.HOLD):
                return state == names.DONE
            rclpy.spin_once(self)


def main():
    rclpy.init()
    success = False
    try:
        success = FakeKiosk().order()
    except MessageError as error:
        print(error, file=sys.stderr)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    rclpy.try_shutdown()
    sys.exit(0 if success else 1)
