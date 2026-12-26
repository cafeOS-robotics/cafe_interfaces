"""JSON 메시지를 만들고 검사한다. 형식이 틀리면 MessageError가 발생한다."""

import json
import math

from cafe_common import names
from cafe_common.errors import MessageError
from cafe_common.recipes import build_steps, load

ALL_TASKS = tuple(dict.fromkeys(
    names.ARM_TASKS + names.OMX_TASKS + names.SERVING_TASKS))


def dumps(data):
    return json.dumps(data, ensure_ascii=False)


def _loads(text):
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as error:
        raise MessageError('INVALID_JSON', str(error)) from error
    if not isinstance(data, dict):
        raise MessageError('INVALID_JSON', '최상위는 {} 이어야 합니다')
    return data


def _text(data, key):
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise MessageError('INVALID_FIELD', f'{key}: 비어 있지 않은 문자열이어야 합니다')
    return value


def _choice(data, key, choices):
    value = _text(data, key)
    if value not in choices:
        raise MessageError('INVALID_FIELD', f'{key}: {value} (가능: {", ".join(choices)})')
    return value


def _optional_text(data, key):
    if data.get(key) is not None:
        _text(data, key)


def _amounts(data, key, allow_zero):
    items = data.get(key)
    if not isinstance(items, list) or not items:
        raise MessageError('INVALID_FIELD', f'{key}: 비어 있지 않은 목록이어야 합니다')
    materials = load('materials')
    for item in items:
        if not isinstance(item, dict):
            raise MessageError('INVALID_FIELD', key)
        material = _choice(item, 'material', materials)
        _choice(item, 'unit', (materials[material]['unit'],))
        qty = item.get('qty')
        if (isinstance(qty, bool) or not isinstance(qty, (int, float))
                or not math.isfinite(qty) or qty < 0 or (qty == 0 and not allow_zero)):
            raise MessageError('INVALID_FIELD', f'{material} qty: {qty}')


# ---------- 주문 (서비스) ----------

def make_order(menu, table, options=()):
    """키오스크용. options 예: [{'code': 'OPT-NO-ICE', 'count': 1}]"""
    text = dumps({'menu': menu, 'table': table, 'options': list(options)})
    parse_order(text)
    return text


def parse_order(text):
    """CafeOS용. 메뉴, 자리, 옵션까지 검사한다."""
    data = _loads(text)
    _choice(data, 'table', load('locations')['tables'])
    options = data.setdefault('options', [])
    if not isinstance(options, list):
        raise MessageError('INVALID_FIELD', 'options: 목록이어야 합니다')
    for option in options:
        if not isinstance(option, dict):
            raise MessageError('INVALID_FIELD', 'options')
        _text(option, 'code')
        if type(option.get('count')) is not int:
            raise MessageError('INVALID_FIELD', 'count: 정수여야 합니다')
    build_steps(_text(data, 'menu'), options)
    return data


def make_order_response(order_id=None, reason=None, detail=''):
    """접수하면 order_id를, 거절하면 reason을 넣는다."""
    return dumps({'accepted': reason is None, 'order_id': order_id,
                  'reason': reason, 'detail': detail})


def parse_order_response(text):
    data = _loads(text)
    if not isinstance(data.get('accepted'), bool):
        raise MessageError('INVALID_FIELD', 'accepted')
    _text(data, 'order_id' if data['accepted'] else 'reason')
    return data


# ---------- 작업 (액션) ----------

def make_task(order_id, task, **fields):
    """CafeOS용. 작업별 필요한 항목은 README 참고."""
    suffix = {names.GO_PICKUP: 'PICKUP'}.get(task, task)
    text = dumps({'task_id': f'{order_id}-{suffix}', 'order_id': order_id,
                  'task': task, **fields})
    parse_task(text)
    return text


def parse_task(text, allowed=ALL_TASKS):
    data = _loads(text)
    _text(data, 'task_id')
    _text(data, 'order_id')
    task = _choice(data, 'task', allowed)
    places = load('locations')
    if task in (names.MAKE, names.ADD):
        _amounts(data, 'steps', allow_zero=False)
    if task == names.DELIVER:
        _choice(data, 'table', places['tables'])
    elif task in (names.LOAD, names.GO_PICKUP):
        _choice(data, 'location', (places['pickup'],))
    elif task in (names.ADD, names.DECORATE, names.BRING, names.CLEAR):
        _choice(data, 'location', (places['assist'],))
    if task == names.DECORATE:
        _choice(data, 'decoration', load('decorations'))
    if task in names.REQUEST_TASKS:
        _choice(data, 'item', (names.CUP, *load('materials')))
    if data.get('cup_location') is not None:
        _choice(data, 'cup_location', (places['assist'],))
    return data


# ---------- 로봇 간 요청 (액션) ----------

def make_request(parent, number, sender, to, task, item, location):
    """로봇용. parent는 지금 하고 있는 작업(goal)이다."""
    text = dumps({'request_id': f'{parent["task_id"]}-R{number}',
                  'parent_task_id': parent['task_id'], 'order_id': parent['order_id'],
                  'from': sender, 'to': to, 'task': task,
                  'item': item, 'location': location})
    parse_request(text)
    return text


def parse_request(text):
    data = _loads(text)
    for key in ('request_id', 'parent_task_id', 'order_id'):
        _text(data, key)
    if _choice(data, 'from', names.ROBOTS) == _choice(data, 'to', names.ROBOTS):
        raise MessageError('INVALID_FIELD', 'from과 to가 같습니다')
    parse_task(request_to_task(data), names.REQUEST_TASKS)
    return data


def request_to_task(request):
    """CafeOS용. 요청을 받을 로봇에게 보낼 작업으로 바꾼다."""
    return dumps({'task_id': request['request_id'], 'order_id': request['order_id'],
                  'task': request.get('task'), 'item': request.get('item'),
                  'location': request.get('location')})


def make_result(task_id, error=None, detail='', **fields):
    """성공이면 error를 비운다. MAKE와 ADD 성공이면 used(실제 사용량)를 넣는다."""
    return dumps({'task_id': task_id, 'success': error is None, **fields,
                  'error': error, 'detail': detail})


def parse_result(text, task=None):
    """task에 MAKE나 ADD를 넣으면 used까지 검사한다."""
    data = _loads(text)
    if not isinstance(data.get('success'), bool):
        raise MessageError('INVALID_FIELD', 'success')
    if data['success']:
        _text(data, 'task_id')
        if data.get('error') is not None:
            raise MessageError('INVALID_FIELD', '성공인데 error가 있습니다')
        if task in (names.MAKE, names.ADD):
            _amounts(data, 'used', allow_zero=True)
    else:
        _text(data, 'error')
    return data


# ---------- 상태 (토픽) ----------

def make_robot_status(state, task_id=None, error=None):
    text = dumps({'state': state, 'task_id': task_id, 'error': error})
    parse_robot_status(text)
    return text


def parse_robot_status(text):
    data = _loads(text)
    _choice(data, 'state', names.ROBOT_STATES)
    _optional_text(data, 'task_id')
    _optional_text(data, 'error')
    return data


def make_order_status(order_id, state, error=None):
    text = dumps({'order_id': order_id, 'state': state, 'error': error})
    parse_order_status(text)
    return text


def parse_order_status(text):
    data = _loads(text)
    _text(data, 'order_id')
    _choice(data, 'state', names.ORDER_STATES)
    _optional_text(data, 'error')
    return data
