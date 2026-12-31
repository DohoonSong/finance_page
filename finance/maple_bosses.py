"""Personal weekly boss checklist stored in the existing settings sheet."""

import json
from collections import Counter
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from .schema import AppError
from .services import MAPLE_BOSS_PREFIX, now
from .store import operation


CHARACTERS = {
    'captain': '캡틴', 'lete': '레테', 'lara': '라라', 'fire-poison': '불독', 'marksman': '신궁',
    'blaster': '블래스터', 'flame-wizard': '플레임위자드', 'night-lord': '나이트로드',
    'angelic-buster': '엔젤릭버스터',
}
GUILD_POINTS_SOURCE = 'https://maplestory.nexon.com/Guide/N23GameInformation/Articles/391'
BOSS_CATALOG = (
    ('zakum', '자쿰', (('카오스', 10),)),
    ('magnus', '매그너스', (('하드', 20),)),
    ('papulatus', '파풀라투스', (('카오스', 30),)),
    ('crimson-queen', '블러디퀸', (('카오스', 10),)),
    ('von-bon', '반반', (('카오스', 10),)),
    ('pierre', '피에르', (('카오스', 10),)),
    ('vellum', '벨룸', (('카오스', 20),)),
    ('lotus', '스우', (('노말', 30), ('하드', 60))),
    ('damien', '데미안', (('노말', 30), ('하드', 60))),
    ('slime', '가디언엔젤슬라임', (('노말', 30), ('카오스', 65))),
    ('lucid', '루시드', (('이지', 30), ('노말', 40), ('하드', 60))),
    ('will', '윌', (('이지', 30), ('노말', 40), ('하드', 60))),
    ('gloom', '더스크', (('노말', 40), ('카오스', 70))),
    ('verus-hilla', '진힐라', (('노말', 60), ('하드', 70))),
    ('darknell', '듄켈', (('노말', 40), ('하드', 70))),
    ('seren', '세렌', (('노말', 70), ('하드', 80))),
    ('kalos', '칼로스', (('이지', 80), ('노말', 80))),
    ('adversary', '대적자', (('이지', 80), ('노말', 80))),
)
DIFFICULTY_IDS = {'이지': 'easy', '노말': 'normal', '하드': 'hard', '카오스': 'chaos'}
BOSSES = tuple(
    {'name': name, 'variants': [
        {'id': boss_id if len(modes) == 1 else f'{boss_id}-{DIFFICULTY_IDS[mode]}',
         'difficulty': mode, 'boss_points': points}
        for mode, points in modes
    ]}
    for boss_id, name, modes in BOSS_CATALOG
)
BOSS_BY_VARIANT = {variant['id']: index for index, boss in enumerate(BOSSES) for variant in boss['variants']}
CHARACTER_LIMIT = 12
SERVER_LIMIT = 6
SERVER_WEEK_LIMIT = 90
WEEK_PREFIX = MAPLE_BOSS_PREFIX + 'weekly/'


PLAN_PREFIX = MAPLE_BOSS_PREFIX + 'plan/'
INITIAL_PLAN = (
    'adversary-easy', 'kalos-easy', 'seren-normal', 'darknell-hard', 'verus-hilla-hard',
    'gloom-chaos', 'will-hard', 'lucid-hard', 'slime-chaos', 'lotus-hard', 'damien-hard', 'papulatus',
)


def valid_variants(variants):
    return isinstance(variants, list) and all(
        isinstance(variant, str) and variant in BOSS_BY_VARIANT for variant in variants)


def character_plans(data):
    plans = {character: list(INITIAL_PLAN) if character in ('captain', 'lete') else []
             for character in CHARACTERS}
    for row in data['settings']:
        if not row['key'].startswith(PLAN_PREFIX):
            continue
        character = row['key'][len(PLAN_PREFIX):]
        if character not in plans:
            continue
        try:
            variants = json.loads(row['value'])
            if not valid_variants(variants):
                raise ValueError('invalid boss plan')
            plans[character] = variants
        except (TypeError, ValueError) as exc:
            raise AppError('메이플 보스 계획의 형식을 확인하세요.', 503) from exc
    return plans


def save_character_plan(repo, request_id, character, variants):
    if not isinstance(character, str) or character not in CHARACTERS or not valid_variants(variants):
        raise AppError('캐릭터와 보스 목록을 확인하세요.', 422)
    if len(variants) > CHARACTER_LIMIT:
        raise AppError('주간 보스는 캐릭터당 최대 12마리까지 저장할 수 있습니다.', 422)
    if len({BOSS_BY_VARIANT[variant] for variant in variants}) != len(variants):
        raise AppError('같은 보스는 난이도 하나만 선택하세요.', 422)

    def plan(raw, data):
        key = PLAN_PREFIX + character
        write = setting_update(raw, key, json.dumps(variants, separators=(',', ':')))
        return [[write]], {'character': character, 'plan': variants}

    return repo.mutate(request_id, ['maple_boss_plan', character, variants], plan, tabs=('settings',))


def weekly_clears(data, week):
    prefix = f'{WEEK_PREFIX}{week}/'
    result = {character: set() for character in CHARACTERS}
    for row in data['settings']:
        key = row['key']
        if not key.startswith(prefix):
            continue
        character = key[len(prefix):]
        if character not in result:
            continue
        try:
            variants = json.loads(row['value'])
            if not valid_variants(variants):
                raise ValueError('invalid boss entries')
            result[character] = set(variants)
        except (TypeError, ValueError) as exc:
            raise AppError('메이플 보스 주간 기록의 형식을 확인하세요.', 503) from exc
    return result


def monthly_boss_count(data, week):
    key = f'{WEEK_PREFIX}{week}/monthly-count'
    value = next((row['value'] for row in data['settings'] if row['key'] == key), '0')
    try:
        count = int(value)
        if not 0 <= count <= SERVER_WEEK_LIMIT:
            raise ValueError('invalid count')
        return count
    except (ValueError, TypeError) as exc:
        raise AppError('월간 보스의 주간 집계값을 확인하세요.', 503) from exc


def crystal_price_table(data):
    key = MAPLE_BOSS_PREFIX + 'crystal_prices'
    value = next((row['value'] for row in data['settings'] if row['key'] == key), None)
    if value is None:
        return None
    try:
        snapshot = json.loads(value)
        if not isinstance(snapshot, dict):
            raise ValueError('invalid crystal price record')
        as_of, source, prices = snapshot['as_of'], snapshot['source_url'], snapshot['prices']
        if not isinstance(as_of, str) or datetime.strptime(as_of, '%Y-%m-%d').date().isoformat() != as_of:
            raise ValueError('invalid price date')
        if not isinstance(source, str) or not source.startswith('https://') or not isinstance(prices, dict):
            raise ValueError('invalid crystal price source')
        if any(type(price) is not int or not 0 < price <= 9_000_000_000_000 for price in prices.values()):
            raise ValueError('invalid crystal prices')
        return {'as_of': as_of, 'source_url': source,
                'prices': {boss_id: prices[boss_id] for boss_id in BOSS_BY_VARIANT if boss_id in prices}}
    except (TypeError, ValueError, KeyError):
        return None


FLAG_LIMIT = 10
DEFAULT_SEWER_POINTS = 19


def guild_activity(data, week):
    key = f'{WEEK_PREFIX}{week}/guild-activity'
    value = next((row['value'] for row in data['settings'] if row['key'] == key), None)
    if value is None:
        return {'flagged': [], 'sewer_points': DEFAULT_SEWER_POINTS, 'hunting_points': {}}
    try:
        activity = json.loads(value)
        return {**activity, 'hunting_points': activity.get('hunting_points', {})}
    except (TypeError, ValueError) as exc:
        raise AppError('길드 주간 활동 기록의 형식을 확인하세요.', 503) from exc


def weekly_checklist(data, week):
    cleared = weekly_clears(data, week)
    plans = character_plans(data)
    counts = Counter(variant for variants in cleared.values() for variant in variants)
    monthly = monthly_boss_count(data, week)
    return {
        **checklist(data, week), 'bosses': BOSSES, 'guild_points_source': GUILD_POINTS_SOURCE, 'crystal_prices': crystal_price_table(data),
        'characters': [{'id': character, 'name': name, 'plan': plans[character], 'cleared': sorted(cleared[character])}
                       for character, name in CHARACTERS.items()],
        'server_counts': counts, 'character_limit': CHARACTER_LIMIT, 'server_limit': SERVER_LIMIT,
        'guild_activity': guild_activity(data, week), 'flag_limit': FLAG_LIMIT,
        'monthly_count': monthly, 'weekly_total': sum(counts.values()) + monthly, 'weekly_limit': SERVER_WEEK_LIMIT,
    }


def set_weekly_boss_batch(repo, request_id, week, changes, monthly_count=None, guild=None):
    if (not isinstance(week, str) or not isinstance(changes, list)
            or len(changes) > len(CHARACTERS) * CHARACTER_LIMIT * 2 or not changes and monthly_count is None and guild is None):
        raise AppError('주차와 변경할 보스 목록을 확인하세요.', 422)
    if monthly_count is not None and (type(monthly_count) is not int or not 0 <= monthly_count <= SERVER_WEEK_LIMIT):
        raise AppError('이번 주에 잡은 월간 보스 수를 0~90 사이 정수로 입력하세요.', 422)
    if guild is not None:
        if not isinstance(guild, dict) or not guild or set(guild) - {'flags', 'sewer_points', 'hunting_points'}:
            raise AppError('길드 주간 활동 입력을 확인하세요.', 422)
        flags = guild.get('flags', {})
        if not isinstance(flags, dict) or any(key not in CHARACTERS or type(value) is not bool
                                             for key, value in flags.items()):
            raise AppError('플래그 레이스 참여 캐릭터를 확인하세요.', 422)
        hunting = guild.get('hunting_points', {})
        if not isinstance(hunting, dict) or any(
                key not in CHARACTERS or type(value) is not int or not 0 <= value <= 2**53 - 1
                for key, value in hunting.items()):
            raise AppError('캐릭터별 사냥 주간포인트를 0 이상의 정수로 입력하세요.', 422)
        if 'sewer_points' in guild and (type(guild['sewer_points']) is not int
                                      or not 0 <= guild['sewer_points'] <= 2**53 - 1):
            raise AppError('지하 수로 스킬 포인트를 0 이상의 정수로 입력하세요.', 422)
    seen = set()
    for change in changes:
        if not isinstance(change, dict) or set(change) != {'character', 'id', 'cleared'}:
            raise AppError('캐릭터, 보스 난이도와 완료 여부를 확인하세요.', 422)
        character, variant, cleared = change['character'], change['id'], change['cleared']
        if (not isinstance(character, str) or character not in CHARACTERS or not isinstance(variant, str)
                or variant not in BOSS_BY_VARIANT or type(cleared) is not bool or (character, variant) in seen):
            raise AppError('캐릭터, 보스 난이도와 완료 여부를 확인하세요.', 422)
        seen.add((character, variant))

    def plan(raw, data):
        if week != current_week():
            raise AppError('보스 체크 주차가 바뀌었습니다. 새로고침 후 다시 시도하세요.', 409)
        original = weekly_clears(data, week)
        roster = {character: entries.copy() for character, entries in original.items()}
        for change in changes:
            entries = roster[change['character']]
            if change['cleared']:
                entries.add(change['id'])
            else:
                entries.discard(change['id'])
        plans = character_plans(data)
        counts = Counter(variant for entries in roster.values() for variant in entries)
        old_monthly = monthly_boss_count(data, week)
        new_monthly = old_monthly if monthly_count is None else monthly_count
        total = sum(counts.values()) + new_monthly
        if total > SERVER_WEEK_LIMIT:
            raise AppError(f'주간·월간 보스 합계가 {total}마리로 주당 서버 한도 {SERVER_WEEK_LIMIT}마리를 초과했습니다.',
                           409, 'maple_weekly_total_limit')
        rows = {row[0]: index for index, row in enumerate(raw['settings'][1:], 2) if row}
        next_row = len(raw['settings']) + 1
        writes = []
        for character, entries in roster.items():
            if entries == original[character]:
                continue
            if len({BOSS_BY_VARIANT[variant] for variant in entries}) != len(entries):
                raise AppError('이 캐릭터는 같은 보스의 다른 난이도를 이미 완료했습니다.', 409, 'maple_boss_duplicate')
            if len(entries) > CHARACTER_LIMIT:
                raise AppError('이 캐릭터의 주간 보스 한도 12마리에 도달했습니다.', 409, 'maple_character_limit')
            for variant in entries - original[character]:
                if variant not in plans[character]:
                    raise AppError('이 보스를 캐릭터의 주간 목록에 먼저 저장하세요.', 409, 'maple_boss_not_planned')
                if counts[variant] > SERVER_LIMIT:
                    raise AppError('이 보스·난이도의 서버 보상 한도 6회에 도달했습니다.', 409, 'maple_server_limit')
            key = f'{WEEK_PREFIX}{week}/{character}'
            index = rows.get(key)
            if index is None:
                index = next_row
                next_row += 1
            writes.append(setting_update(raw, key, json.dumps(sorted(entries), separators=(',', ':')), index))
        if new_monthly != old_monthly:
            key = f'{WEEK_PREFIX}{week}/monthly-count'
            writes.append(setting_update(raw, key, str(new_monthly), rows.get(key, next_row)))
            if key not in rows:
                next_row += 1
        if guild is not None:
            previous = guild_activity(data, week)
            flagged = set(previous['flagged'])
            for character, participated in flags.items():
                (flagged.add if participated else flagged.discard)(character)
            if len(flagged) > FLAG_LIMIT:
                raise AppError('플래그 레이스 참여는 최대 10명까지 저장할 수 있습니다.', 409)
            activity = {
                'flagged': sorted(flagged), 'sewer_points': guild.get('sewer_points', previous['sewer_points']),
                'hunting_points': {**previous['hunting_points'], **hunting},
            }
            if activity != previous:
                key = f'{WEEK_PREFIX}{week}/guild-activity'
                writes.append(setting_update(raw, key, json.dumps(activity), rows.get(key, next_row)))
        return ([writes] if writes else []), {'week': week, 'changes': changes, 'weekly_total': total}

    signature = ['maple_weekly_boss_batch', week, changes]
    if monthly_count is not None:
        signature.append(monthly_count)
    if guild is not None:
        signature.append(guild)
    return repo.mutate(request_id, signature, plan)


def set_weekly_boss(repo, request_id, character, variant, week, cleared):
    change = {'character': character, 'id': variant, 'cleared': cleared}
    return set_weekly_boss_batch(repo, request_id, week, [change])['changes'][0]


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


def setting_update(raw, key, value, index=None):
    if index is None:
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
