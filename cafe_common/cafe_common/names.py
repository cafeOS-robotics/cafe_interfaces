"""이름과 상태값. 코드에 문자열을 직접 쓰지 말고 여기 값을 불러와 쓴다."""

# 서비스
ORDER_SERVICE = '/cafe/order'

# 액션
ARM_TASK = '/cafe/arm/task'
OMX_TASK = '/cafe/omx/task'
SERVING_TASK = '/cafe/serving/task'
REQUEST = '/cafe/request'    # 로봇이 다른 로봇에게 하는 요청. CafeOS가 받아 전달한다.

# 토픽 (std_msgs/String, QoS는 기본값 = 깊이 10)
ORDER_STATUS = '/cafe/order_status'
ARM_STATUS = '/cafe/arm/status'
OMX_STATUS = '/cafe/omx/status'
SERVING_STATUS = '/cafe/serving/status'

# 서로 요청할 수 있는 로봇
ARM = 'ARM'
OMX = 'OMX'
ROBOTS = (ARM, OMX)

# 작업 종류
MAKE = 'MAKE'
LOAD = 'LOAD'
GO_PICKUP = 'GO_PICKUP'
DELIVER = 'DELIVER'
ADD = 'ADD'              # OMX가 재료를 넣는다
DECORATE = 'DECORATE'    # OMX가 장식한다
BRING = 'BRING'          # 물건을 지정 위치에 놓고 비켜난다
CLEAR = 'CLEAR'          # 물건을 놓고 지정 위치에서 비켜난다 (상대가 가져간다)
REQUEST_TASKS = (BRING, CLEAR)
ARM_TASKS = (MAKE, LOAD) + REQUEST_TASKS
OMX_TASKS = (ADD, DECORATE) + REQUEST_TASKS
SERVING_TASKS = (GO_PICKUP, DELIVER)

# 로봇 상태
IDLE = 'IDLE'
BUSY = 'BUSY'
ERROR = 'ERROR'
ROBOT_STATES = (IDLE, BUSY, ERROR)

CUP = 'CUP'    # 요청할 물건: 컵 또는 재료 코드(MAT-xxx)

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
