"""재료, 레시피, 옵션 표를 읽고 옵션이 적용된 투입량을 계산한다."""

from functools import lru_cache
from pathlib import Path

import yaml

from cafe_common.errors import MessageError


def _config_dir():
    source = Path(__file__).resolve().parent.parent / 'config'
    if source.is_dir():
        return source
    from ament_index_python.packages import get_package_share_directory
    return Path(get_package_share_directory('cafe_common')) / 'config'


@lru_cache(maxsize=None)
def load(name):
    """config/<name>.yaml 내용을 돌려준다. 예: load('materials')"""
    with open(_config_dir() / f'{name}.yaml', encoding='utf-8') as file:
        return yaml.safe_load(file)


def build_steps(menu, options=()):
    """메뉴와 옵션으로 최종 투입 단계를 만든다. 잘못된 주문이면 MessageError."""
    recipes = load('recipes')
    if not isinstance(menu, str) or menu not in recipes:
        raise MessageError('UNKNOWN_MENU', str(menu))
    amounts = {step['material']: step['qty'] for step in recipes[menu]['steps']}

    used_codes, used_groups = set(), set()
    for option in options:
        code, count = option['code'], option['count']
        spec = load('options').get(code)
        if spec is None:
            raise MessageError('UNKNOWN_OPTION', code)
        if spec['menus'] != 'all' and menu not in spec['menus']:
            raise MessageError('OPTION_NOT_ALLOWED', f'{menu} / {code}')
        if not 1 <= count <= spec['max_count']:
            raise MessageError('INVALID_OPTION_COUNT', f'{code}: 1~{spec["max_count"]}')
        group = spec.get('group')
        if code in used_codes or (group and group in used_groups):
            raise MessageError('OPTION_CONFLICT', code)
        used_codes.add(code)
        used_groups.add(group)

        for change in spec['changes']:
            targets = change['material']
            targets = targets if isinstance(targets, list) else [targets]
            target = next((m for m in targets if m in amounts), None)
            if target is None:
                raise MessageError('OPTION_NOT_ALLOWED', f'{menu} / {code}')
            amounts[target] = (
                amounts[target] * change.get('scale', 1) + change.get('add', 0) * count)
            if amounts[target] < 0:
                raise MessageError('INVALID_OPTION_COUNT', code)

    materials = load('materials')
    return [
        {'material': m, 'qty': qty, 'unit': materials[m]['unit']}
        for m, qty in amounts.items() if qty > 0
    ]


def split_steps(steps):
    """투입 단계를 (OMX 몫, 로봇팔 몫)으로 나눈다."""
    materials = load('materials')
    omx = [s for s in steps if materials[s['material']].get('by') == 'OMX']
    arm = [s for s in steps if s not in omx]
    return omx, arm
