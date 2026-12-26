"""이름과 상태값. 코드에 문자열을 직접 쓰지 말고 여기 값을 불러와 쓴다."""

# 서비스
ORDER_SERVICE = '/cafe/order'

# 액션
ARM_TASK = '/cafe/arm/task'
SERVING_TASK = '/cafe/serving/task'

# 토픽 (std_msgs/String, QoS는 기본값 = 깊이 10)
ORDER_STATUS = '/cafe/order_status'
ARM_STATUS = '/cafe/arm/status'
SERVING_STATUS = '/cafe/serving/status'

# 작업 종류
MAKE = 'MAKE'
LOAD = 'LOAD'
GO_PICKUP = 'GO_PICKUP'
DELIVER = 'DELIVER'
ARM_TASKS = (MAKE, LOAD)
SERVING_TASKS = (GO_PICKUP, DELIVER)

# 로봇 상태
IDLE = 'IDLE'
BUSY = 'BUSY'
ERROR = 'ERROR'
ROBOT_STATES = (IDLE, BUSY, ERROR)

# 주문 상태
RECEIVED = 'RECEIVED'
MAKING = 'MAKING'
READY = 'READY'
SERVING = 'SERVING'
DONE = 'DONE'
HOLD = 'HOLD'
ORDER_STATES = (RECEIVED, MAKING, READY, SERVING, DONE, HOLD)

STATUS_PERIOD_SEC = 1.0    # 상태 발행 주기
STATUS_TIMEOUT_SEC = 3.0   # 이 시간 동안 상태가 없으면 연결 끊김으로 본다
