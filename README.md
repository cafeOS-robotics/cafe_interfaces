# cafe_interfaces

cafeOS 팀원들이 각자 만든 노드를 연결할 때 쓰는 공용 통신 패키지입니다.
**내부 구현은 담당자 자유**이고, 다른 사람의 노드와 주고받을 때만 이 약속을 지키면 됩니다.

> 현재 `v0.1` 초안입니다. [아직 정하지 않은 것](#아직-정하지-않은-것)은 임시값이며, 팀 의견을 받아 바꿉니다.

| 패키지 | 내용 |
|---|---|
| `cafe_interfaces` | 서비스와 액션 형식 (`JsonCall`, `JsonTask`) |
| `cafe_common` | 이름, 메시지 검사, 재료·레시피·옵션 표, 가짜 노드 |

## 설치

Ubuntu 24.04, ROS 2 Jazzy 기준입니다.

```bash
cd ~/ros2_ws/src
git clone https://github.com/cafeOS-robotics/cafe_interfaces.git
cd ~/ros2_ws
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src/cafe_interfaces --ignore-src -y
colcon build --symlink-install --packages-select cafe_interfaces cafe_common
source install/setup.bash
```

바로 확인하기 (실제 장비는 움직이지 않습니다):

```bash
# 터미널 1
ros2 launch cafe_common fake.launch.py
# 터미널 2
ros2 run cafe_common fake_kiosk --ros-args -p menu:=RCP-COLDBREW -p options:=OPT-EXTRA-SHOT:1,OPT-NO-ICE:1
```

주문이 `DONE`까지 가면 정상입니다.

## 전체 흐름

CafeOS가 가운데에서 중계합니다. 키오스크, 로봇팔, 핑키는 서로 직접 통신하지 않습니다.

```mermaid
sequenceDiagram
    participant K as 키오스크
    participant O as CafeOS
    participant A as 로봇팔
    participant S as 핑키
    K->>O: 서비스 /cafe/order (메뉴, 자리, 옵션)
    O-->>K: 주문 번호 또는 거절 이유
    Note over O: 레시피에 옵션 적용
    O->>A: 액션 /cafe/arm/task MAKE
    A-->>O: 완료 (실제 사용량)
    Note over O: 투입량 판정
    O->>S: 액션 /cafe/serving/task GO_PICKUP
    S-->>O: 픽업 위치 도착, 정지
    O->>A: 액션 /cafe/arm/task LOAD
    A-->>O: 컵을 싣고 팔이 비켜남
    O->>S: 액션 /cafe/serving/task DELIVER
    S-->>O: 서빙 완료
    O-->>K: 토픽 /cafe/order_status DONE
```

## 통신 목록

| 종류 | 이름 | 타입 | 제공 → 사용 |
|---|---|---|---|
| 서비스 | `/cafe/order` | `cafe_interfaces/srv/JsonCall` | CafeOS → 키오스크 |
| 액션 | `/cafe/arm/task` | `cafe_interfaces/action/JsonTask` | 로봇팔 → CafeOS |
| 액션 | `/cafe/serving/task` | `cafe_interfaces/action/JsonTask` | 핑키 → CafeOS |
| 토픽 | `/cafe/order_status` | `std_msgs/String` | CafeOS → 키오스크 |
| 토픽 | `/cafe/arm/status` | `std_msgs/String` | 로봇팔 → CafeOS |
| 토픽 | `/cafe/serving/status` | `std_msgs/String` | 핑키 → CafeOS |

내용은 모두 JSON 문자열입니다. 토픽 QoS는 기본값(깊이 10)을 씁니다.

## 데이터 형식

### 주문 `/cafe/order`

```json
{"menu": "RCP-COLDBREW", "table": "TABLE-01",
 "options": [{"code": "OPT-EXTRA-SHOT", "count": 1}, {"code": "OPT-NO-ICE", "count": 1}]}
```
```json
{"accepted": true, "order_id": "ORD-20261226-090000-001", "reason": null, "detail": ""}
{"accepted": false, "order_id": null, "reason": "OPTION_NOT_ALLOWED", "detail": "RCP-LEMON-ADE / OPT-EXTRA-SHOT"}
```

옵션이 없으면 `"options": []`입니다. 1잔이 주문 1건입니다.
`order_id`는 **CafeOS를 다시 켜도 겹치면 안 됩니다.** 겹치면 로봇이 이미 끝낸 작업으로 보고 움직이지 않습니다.

### 로봇팔 `/cafe/arm/task`

```json
{"task_id": "ORD-20261226-090000-001-MAKE", "order_id": "ORD-20261226-090000-001", "task": "MAKE",
 "steps": [{"material": "MAT-001", "qty": 90, "unit": "ml"}, {"material": "MAT-002", "qty": 110, "unit": "ml"}]}
```
```json
{"task_id": "ORD-20261226-090000-001-LOAD", "order_id": "ORD-20261226-090000-001", "task": "LOAD", "location": "LOC-HANDOFF-01"}
```

`steps`는 옵션까지 계산된 최종 양이며, 위에서부터 순서대로 투입합니다.

### 핑키 `/cafe/serving/task`

```json
{"task_id": "ORD-20261226-090000-001-PICKUP", "order_id": "ORD-20261226-090000-001", "task": "GO_PICKUP", "location": "LOC-HANDOFF-01"}
{"task_id": "ORD-20261226-090000-001-DELIVER", "order_id": "ORD-20261226-090000-001", "task": "DELIVER", "table": "TABLE-01"}
```

### 액션 결과와 진행 상황

```json
{"task_id": "ORD-20261226-090000-001-MAKE", "success": true,
 "used": [{"material": "MAT-001", "qty": 91, "unit": "ml"}, {"material": "MAT-002", "qty": 108, "unit": "ml"}],
 "error": null, "detail": ""}
{"task_id": "ORD-20261226-090000-001-MAKE", "success": false, "error": "CUP_NOT_FOUND", "detail": "컵 없음"}
```

`used`(실제 사용량)는 `MAKE`에만 넣습니다. 진행 상황은 `{"step": 2, "total": 3}`입니다.
성공 여부는 액션 상태가 아니라 `success` 값으로 판단합니다.

### 상태 토픽

```json
{"state": "BUSY", "task_id": "ORD-20261226-090000-001-MAKE", "error": null}
{"order_id": "ORD-20261226-090000-001", "state": "MAKING", "error": null}
```

- 로봇: `IDLE`, `BUSY`, `ERROR`
- 주문: `RECEIVED` → `MAKING` → `READY` → `SERVING` → `DONE`, 문제가 생기면 `HOLD`

## 꼭 지킬 약속

1. **작업이 실제로 끝난 뒤에 성공을 보냅니다.** `GO_PICKUP`은 도착해서 멈춘 뒤, `LOAD`는 컵을 놓고 팔이 비켜난 뒤입니다.
2. 같은 `task_id`가 다시 오면 **움직이지 않고** 이전 결과만 돌려줍니다. (음료를 두 번 따르는 사고 방지)
3. 실패도 반드시 보냅니다. CafeOS는 실패하거나 응답이 끊기면 `HOLD`로 멈추고, **자동으로 다시 시도하지 않습니다.**
4. 로봇 상태는 바뀔 때와 1초마다 보냅니다. 3초 동안 없으면 연결이 끊긴 것으로 봅니다.
5. 메뉴, 재료, 옵션, 자리는 [`cafe_common/config`](cafe_common/config)에 있는 코드만 씁니다.

비상정지와 충돌 방지는 이 패키지가 해 주지 않습니다. 각 장비에서 따로 갖춰야 합니다.

## 담당별 사용법

### 로봇팔, 핑키

`TaskServerNode`를 상속하고 `execute_task()`만 만들면 됩니다. 약속 2~4번은 자동으로 처리됩니다.

```python
import rclpy
from cafe_common import names
from cafe_common.errors import TaskFailed
from cafe_common.task_server import TaskServerNode, spin


class Pinky(TaskServerNode):
    def __init__(self):
        super().__init__('pinky', names.SERVING_TASK, names.SERVING_STATUS, names.SERVING_TASKS)

    def execute_task(self, goal, feedback, cancelled):
        if goal['task'] == names.GO_PICKUP:
            arrived = self.drive_to(goal['location'], cancelled)   # 직접 구현
        else:
            arrived = self.drive_to(goal['table'], cancelled)      # 직접 구현
        if not arrived:
            raise TaskFailed('NAV_FAILED', '목적지에 도착하지 못함')
        return {}    # 로봇팔의 MAKE는 {'used': [...]} 를 돌려준다


rclpy.init()
spin(Pinky())
```

- 실패하면 `ERROR` 상태가 되어 새 작업을 받지 않습니다. 사람이 확인한 뒤 `clear_error()`를 부르거나 노드를 다시 켭니다.
- 처리한 `task_id` 기록은 노드를 다시 켜면 지워집니다.
- 이미 만든 노드가 있다면 상속하지 않고 위 형식만 직접 맞춰도 됩니다. C++도 같은 방식입니다.

### 키오스크, CafeOS

```python
from cafe_common import messages

request = messages.make_order('RCP-COLDBREW', 'TABLE-01', [{'code': 'OPT-NO-ICE', 'count': 1}])
order = messages.parse_order(request)    # 형식이 틀리면 MessageError
```

키오스크가 웹이나 앱이라 ROS 2를 직접 쓰기 어렵다면, 같은 주문 JSON을 CafeOS의 REST API로 보내는 방법을 CafeOS 담당과 정합니다. (이 패키지에는 REST 기능이 없습니다)

### 혼자 시험하기

자기 담당만 끄고 실제 노드를 켭니다. 나머지는 가짜 노드가 대신합니다.

```bash
ros2 launch cafe_common fake.launch.py serving:=false    # 핑키 담당
ros2 launch cafe_common fake.launch.py arm:=false        # 로봇팔 담당
ros2 launch cafe_common fake.launch.py cafeos:=false     # CafeOS 담당
```

**주의:** 가짜 CafeOS도 실제 명령을 보냅니다. 실제 로봇을 연결할 때는 작업 구역과 비상정지를 먼저 확인하세요.
같은 네트워크에서 여러 명이 시험하면 서로 섞이므로, 각자 다른 `ROS_DOMAIN_ID`를 쓰세요.

실패했을 때도 시험할 수 있습니다.

```bash
ros2 run cafe_common fake_arm --ros-args -p fail_task:=MAKE
```

자동 시험: `colcon test --packages-select cafe_common && colcon test-result --verbose`

## 수정 규칙

- 형식, 이름, 표는 이 레포에서만 고치고, 각자 레포에 복사하지 않습니다.
- 바꾸고 싶으면 이슈나 PR을 올립니다. 바뀌면 `v0.2`처럼 태그를 달고 팀에 알립니다.

## 아직 정하지 않은 것

| 항목 | 지금 임시값 |
|---|---|
| 샷 추가 | 1회에 원액 +30ml, 물이나 우유 -30ml, 최대 2회 |
| 재료 투입 순서 | 얼음 → 시럽·베이스·원액 → 물·우유·탄산수 |
| 투입 오차 허용 | ±10% (가짜 CafeOS에만 적용) |
| 자리 수 | `TABLE-01`~`TABLE-03` |
| 서빙 완료 기준 | 핑키 담당이 결정 (컵 감지, 버튼, 대기 시간 등) |
| 저울, 카메라 | 로봇팔에 포함 |
| 라이선스 | 미정 |
