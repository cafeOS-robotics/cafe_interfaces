# cafe_interfaces

cafeOS 팀원들이 각자 만든 노드를 연결할 때 쓰는 공용 통신 패키지입니다.
**내부 구현은 담당자 자유**이고, 다른 사람의 노드와 주고받을 때만 이 약속을 지키면 됩니다.

> 현재 `v0.2` 초안입니다. [아직 정하지 않은 것](#아직-정하지-않은-것)은 임시값이며, 팀 의견을 받아 바꿉니다.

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

CafeOS가 가운데에서 중계합니다. 로봇끼리 주고받는 요청도 CafeOS를 거칩니다.
OMX는 로봇팔을 도와 얼음 투입과 장식을 맡습니다.

```mermaid
sequenceDiagram
    participant K as 키오스크
    participant O as CafeOS
    participant A as 로봇팔
    participant X as OMX
    participant S as 핑키
    K->>O: 서비스 /cafe/order
    O-->>K: 주문 번호 또는 거절 이유
    Note over O: 옵션 적용, OMX와 로봇팔 몫 나누기
    rect rgba(128, 128, 128, 0.15)
        Note over O,X: 얼음이 있는 주문만
        O->>X: /cafe/omx/task ADD
        X->>O: /cafe/request "컵 갖다줘" (BRING)
        O->>A: /cafe/arm/task BRING
        A-->>O: 컵을 놓고 비켜남
        O-->>X: 요청 완료
        X-->>O: 얼음 투입 완료
    end
    O->>A: /cafe/arm/task MAKE
    A->>O: /cafe/request "컵 가져갈게" (CLEAR)
    O->>X: /cafe/omx/task CLEAR
    X-->>O: 컵에서 비켜남
    O-->>A: 요청 완료
    A-->>O: 제조 완료 (실제 사용량)
    Note over O: 투입량 판정
    O->>S: /cafe/serving/task GO_PICKUP
    S-->>O: 픽업 위치 도착, 정지
    O->>A: /cafe/arm/task LOAD
    A-->>O: 컵을 싣고 비켜남
    O->>S: /cafe/serving/task DELIVER
    S-->>O: 서빙 완료
    O-->>K: 토픽 /cafe/order_status DONE
```

- 얼음을 뺀 주문은 OMX 단계와 `CLEAR` 요청 없이 바로 `MAKE`로 갑니다.
- 장식이 있는 메뉴는 `MAKE` 뒤에 OMX의 `DECORATE`가 들어갑니다. 이때도 OMX가 컵을 요청하고, 로봇팔은 `LOAD` 때 컵을 가져갑니다.

## 통신 목록

| 종류 | 이름 | 타입 | 제공 → 사용 |
|---|---|---|---|
| 서비스 | `/cafe/order` | `cafe_interfaces/srv/JsonCall` | CafeOS → 키오스크 |
| 액션 | `/cafe/arm/task` | `cafe_interfaces/action/JsonTask` | 로봇팔 → CafeOS |
| 액션 | `/cafe/omx/task` | `cafe_interfaces/action/JsonTask` | OMX → CafeOS |
| 액션 | `/cafe/request` | `cafe_interfaces/action/JsonTask` | CafeOS → 로봇팔, OMX |
| 액션 | `/cafe/serving/task` | `cafe_interfaces/action/JsonTask` | 핑키 → CafeOS |
| 토픽 | `/cafe/order_status` | `std_msgs/String` | CafeOS → 키오스크 |
| 토픽 | `/cafe/arm/status` | `std_msgs/String` | 로봇팔 → CafeOS |
| 토픽 | `/cafe/omx/status` | `std_msgs/String` | OMX → CafeOS |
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
 "steps": [{"material": "MAT-001", "qty": 90, "unit": "ml"}, {"material": "MAT-002", "qty": 110, "unit": "ml"}],
 "cup_location": "LOC-ASSIST-01"}
```
```json
{"task_id": "ORD-20261226-090000-001-LOAD", "order_id": "ORD-20261226-090000-001", "task": "LOAD", "location": "LOC-HANDOFF-01", "cup_location": null}
```

- `steps`는 옵션까지 계산된 최종 양이며, 위에서부터 순서대로 투입합니다. OMX가 넣는 재료는 빠져 있습니다.
- `cup_location`에 위치가 있으면 컵이 OMX 쪽에 있다는 뜻입니다. **`CLEAR` 요청이 끝난 뒤에** 가져갑니다. `null`이면 컵 보관대나 들고 있던 컵을 씁니다.

### OMX `/cafe/omx/task`

```json
{"task_id": "ORD-20261226-090000-001-ADD", "order_id": "ORD-20261226-090000-001", "task": "ADD",
 "steps": [{"material": "MAT-010", "qty": 100, "unit": "g"}], "location": "LOC-ASSIST-01"}
{"task_id": "ORD-20261226-090000-001-DECORATE", "order_id": "ORD-20261226-090000-001", "task": "DECORATE",
 "decoration": "DECO-LEMON-SLICE", "location": "LOC-ASSIST-01"}
```

OMX가 넣을 재료는 [`materials.yaml`](cafe_common/config/materials.yaml)의 `by: OMX`로 정합니다. 지금은 얼음만입니다.

### 로봇 간 요청 `/cafe/request`

로봇팔과 OMX가 **작업 도중에** 상대에게 하는 부탁입니다. 양쪽 모두 두 가지를 요청할 수 있습니다.

| 요청 | 뜻 | 받은 쪽이 할 일 |
|---|---|---|
| `BRING` | "여기로 갖다줘" | 물건을 `location`에 놓고 비켜난다 |
| `CLEAR` | "내가 가져갈게" | 물건을 놓고 `location`에서 비켜난다 |

```json
{"request_id": "ORD-20261226-090000-001-ADD-R1", "parent_task_id": "ORD-20261226-090000-001-ADD",
 "order_id": "ORD-20261226-090000-001", "from": "OMX", "to": "ARM",
 "task": "BRING", "item": "CUP", "location": "LOC-ASSIST-01"}
```

CafeOS는 지금 진행 중인 작업의 요청인지 확인하고, 상대 로봇에게 아래 작업으로 바꿔 보냅니다.

```json
{"task_id": "ORD-20261226-090000-001-ADD-R1", "order_id": "ORD-20261226-090000-001",
 "task": "BRING", "item": "CUP", "location": "LOC-ASSIST-01"}
```

`item`은 `CUP` 또는 재료 코드(`MAT-xxx`)입니다. 상대가 일하는 중이면 `ROBOT_BUSY`로 실패합니다.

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

`used`(실제 사용량)는 `MAKE`와 `ADD`에만 넣습니다. 진행 상황은 `{"step": 2, "total": 3}`입니다.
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
   `BRING`과 `CLEAR`도 비켜난 뒤에 보내고, 다음 작업을 받을 때까지 그 위치에 다시 들어가지 않습니다.
2. 같은 `task_id`가 다시 오면 **움직이지 않고** 이전 결과만 돌려줍니다. (음료를 두 번 따르는 사고 방지)
3. 실패도 반드시 보냅니다. CafeOS는 실패하거나 응답이 끊기면 `HOLD`로 멈추고, **자동으로 다시 시도하지 않습니다.**
4. 로봇 상태는 바뀔 때와 1초마다 보냅니다. 3초 동안 없으면 연결이 끊긴 것으로 봅니다.
5. 메뉴, 재료, 옵션, 자리는 [`cafe_common/config`](cafe_common/config)에 있는 코드만 씁니다.

비상정지와 충돌 방지는 이 패키지가 해 주지 않습니다. 각 장비에서 따로 갖춰야 합니다.
특히 로봇팔과 OMX는 작업 공간이 겹치므로, `BRING`과 `CLEAR` 순서와 별도로 충돌 방지를 준비해야 합니다.

## 담당별 사용법

### 로봇팔, OMX, 핑키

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

로봇팔과 OMX는 `execute_task()` 안에서 상대에게 요청할 수 있습니다. 끝날 때까지 기다렸다가 다음 줄로 넘어갑니다.

```python
class Omx(TaskServerNode):
    def __init__(self):
        super().__init__('omx', names.OMX_TASK, names.OMX_STATUS, names.OMX_TASKS, names.OMX)

    def execute_task(self, goal, feedback, cancelled):
        if goal['task'] == names.ADD:
            self.request(names.ARM, names.BRING, names.CUP, goal['location'])
            return {'used': self.add_ice(goal['steps'])}    # 직접 구현
        if goal['task'] == names.DECORATE:
            self.request(names.ARM, names.BRING, names.CUP, goal['location'])
            self.decorate(goal['decoration'])               # 직접 구현
        if goal['task'] == names.BRING:
            self.bring(goal['item'], goal['location'])      # 직접 구현
        if goal['task'] == names.CLEAR:
            self.move_away(goal['location'])                # 직접 구현
        return {}
```

로봇팔은 `MAKE`와 `LOAD`를 시작할 때 이렇게 합니다.

```python
if goal.get('cup_location'):
    self.request(names.OMX, names.CLEAR, names.CUP, goal['cup_location'])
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
ros2 launch cafe_common fake.launch.py omx:=false        # OMX 담당
ros2 launch cafe_common fake.launch.py cafeos:=false     # CafeOS 담당
ros2 launch cafe_common fake.launch.py use_omx:=false omx:=false    # OMX 없이 로봇팔이 전부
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
| OMX가 맡을 재료 | 얼음만 |
| 장식 | `DECO-LEMON-SLICE` 코드만 있고, 쓰는 메뉴는 없음 |
| 로봇팔과 OMX가 만나는 위치 | `LOC-ASSIST-01` 한 곳 |
| 재료 투입 순서 | 얼음 → 시럽·베이스·원액 → 물·우유·탄산수 |
| 투입 오차 허용 | ±10% (가짜 CafeOS에만 적용) |
| 자리 수 | `TABLE-01`~`TABLE-03` |
| 서빙 완료 기준 | 핑키 담당이 결정 (컵 감지, 버튼, 대기 시간 등) |
| 저울, 카메라 | 로봇팔에 포함 |
| 라이선스 | 미정 |
