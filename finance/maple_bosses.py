"""Personal weekly boss checklist stored in the existing settings sheet."""

from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from .schema import AppError
from .services import MAPLE_BOSS_PREFIX, now
from .store import operation


def current_week():
    today = datetime.now(ZoneInfo('Asia/Seoul')).date()
    return (today - timedelta(days=(today.weekday() - 3) % 7)).isoformat()


def checklist(data, week):
    names, cleared = {}, set()
    for row in data['settings']:
        key = row['key']
        if not key.startswith(MAPLE_BOSS_PREFIX):
            continue
        boss_id, separator, cleared_week = key[len(MAPLE_BOSS_PREFIX):].partition('/')
        if not separator:
            names[boss_id] = row['value']
        elif cleared_week == week and row['value'] == 'cleared':
            cleared.add(boss_id)
    return {'week': week, 'items': [{'id': boss_id, 'name': name, 'cleared': boss_id in cleared}
                                    for boss_id, name in names.items()]}


def setting_update(raw, key, value):
    index = next((i for i, row in enumerate(raw['settings'][1:], 2) if row and row[0] == key),
                 len(raw['settings']) + 1)
    return operation('settings', index, {'key': key, 'value': value, 'value_type': 'string',
                                         'description': '메이플 보스 체크', 'updated_at': now()})


def add_boss(repo, request_id, name):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
        raise AppError('보스 이름을 1~100자로 입력하세요.', 422)
    name = name.strip()

    def plan(raw, data):
        week = current_week()
        if any(row['name'].casefold() == name.casefold() for row in checklist(data, week)['items']):
            raise AppError('같은 이름의 보스가 이미 있습니다.', 409)
        boss = {'id': uuid4().hex, 'name': name, 'cleared': False}
        return [[setting_update(raw, MAPLE_BOSS_PREFIX + boss['id'], name)]], boss

    return repo.mutate(request_id, ['maple_boss_add', name], plan)


def set_cleared(repo, request_id, boss_id, week, cleared):
    if not isinstance(boss_id, str) or type(cleared) is not bool:
        raise AppError('보스 항목과 완료 여부를 확인하세요.', 422)

    def plan(raw, data):
        if week != current_week():
            raise AppError('보스 체크 주차가 바뀌었습니다. 새로고침 후 다시 시도하세요.', 409)
        row = next((row for row in checklist(data, week)['items'] if row['id'] == boss_id), None)
        if row is None:
            raise AppError('보스 항목을 찾지 못했습니다.', 404)
        if row['cleared'] == cleared:
            return [], row
        key = f'{MAPLE_BOSS_PREFIX}{boss_id}/{week}'
        write = setting_update(raw, key, 'cleared' if cleared else 'open')
        return [[write]], {**row, 'cleared': cleared}

    return repo.mutate(request_id, ['maple_boss_clear', boss_id, week, cleared], plan)
