import pytest

from cafe_common import messages, names
from cafe_common.errors import MessageError
from cafe_common.recipes import build_steps, load, split_steps


def amounts(menu, *options):
    steps = build_steps(menu, [{'code': c, 'count': n} for c, n in options])
    return {step['material']: step['qty'] for step in steps}


def test_every_recipe_is_valid():
    for menu in load('recipes'):
        messages.make_task('ORD-1', names.MAKE, steps=build_steps(menu))
        liquid = sum(q for m, q in amounts(menu).items() if m != 'MAT-010')
        assert liquid == 200


def test_options_change_recipe():
    assert amounts('RCP-COLDBREW', ('OPT-EXTRA-SHOT', 1), ('OPT-NO-ICE', 1)) == {
        'MAT-001': 90, 'MAT-002': 110}
    assert amounts('RCP-VANILLA-COLDBREW-LATTE', ('OPT-EXTRA-SHOT', 2)) == {
        'MAT-010': 100, 'MAT-005': 20, 'MAT-001': 120, 'MAT-003': 60}
    assert amounts('RCP-STRAWBERRY-LATTE', ('OPT-LESS-ICE', 1))['MAT-010'] == 40
    assert amounts('RCP-COLDBREW')['MAT-001'] == 60


@pytest.mark.parametrize('menu, options, code', [
    ('RCP-NOPE', [], 'UNKNOWN_MENU'),
    ('RCP-COLDBREW', [('OPT-NOPE', 1)], 'UNKNOWN_OPTION'),
    ('RCP-LEMON-ADE', [('OPT-EXTRA-SHOT', 1)], 'OPTION_NOT_ALLOWED'),
    ('RCP-COLDBREW', [('OPT-EXTRA-SHOT', 3)], 'INVALID_OPTION_COUNT'),
    ('RCP-COLDBREW', [('OPT-NO-ICE', 1), ('OPT-LESS-ICE', 1)], 'OPTION_CONFLICT'),
])
def test_bad_orders(menu, options, code):
    with pytest.raises(MessageError) as error:
        messages.make_order(
            menu, 'TABLE-01', [{'code': c, 'count': n} for c, n in options])
    assert error.value.code == code


@pytest.mark.parametrize('text', [
    '', '[]', '{"menu": "RCP-COLDBREW"}',
    '{"menu": ["RCP-COLDBREW"], "table": "TABLE-01"}',
    '{"menu": "RCP-COLDBREW", "table": "TABLE-99"}',
    '{"menu": "RCP-COLDBREW", "table": "TABLE-01", '
    '"options": [{"code": "OPT-NO-ICE", "count": true}]}',
])
def test_malformed_order(text):
    with pytest.raises(MessageError):
        messages.parse_order(text)


@pytest.mark.parametrize('qty', ['0', '-1', 'NaN', 'true', '"60"'])
def test_malformed_amount(qty):
    text = ('{"task_id": "T", "order_id": "O", "task": "MAKE", "steps": '
            f'[{{"material": "MAT-001", "qty": {qty}, "unit": "ml"}}]}}')
    with pytest.raises(MessageError):
        messages.parse_task(text)


def test_make_result_needs_used():
    with pytest.raises(MessageError):
        messages.parse_result(messages.make_result('T'), names.MAKE)
    messages.parse_result(messages.make_result('T'), names.LOAD)
    with pytest.raises(MessageError):
        messages.parse_result(messages.make_result('T'), names.ADD)


def test_omx_steps_come_first():
    for menu in load('recipes'):
        steps = build_steps(menu)
        omx, arm = split_steps(steps)
        assert omx + arm == steps and arm


@pytest.mark.parametrize('to, item, location', [
    (names.OMX, names.CUP, 'LOC-ASSIST-01'),
    (names.ARM, 'SPOON', 'LOC-ASSIST-01'),
    (names.ARM, names.CUP, 'LOC-NOPE'),
])
def test_bad_request(to, item, location):
    parent = {'task_id': 'T', 'order_id': 'O'}
    with pytest.raises(MessageError):
        messages.make_request(parent, 1, names.OMX, to, names.BRING, item, location)
