"""Read the latest MapleStory character profile from Nexon Open API."""

import json

import requests
from flask import current_app

from .maple_bosses import CHARACTERS
from .schema import AppError

BASE_URL = 'https://open.api.nexon.com/maplestory/v1'


def nexon_get(endpoint, key, params):
    try:
        response = requests.get(f'{BASE_URL}/{endpoint}', params=params,
                                headers={'x-nxopen-api-key': key}, timeout=(3, 6),
                                allow_redirects=False)
        if response.status_code in (401, 403):
            raise AppError('Nexon API 키와 메이플스토리 조회 권한을 확인하세요.', 502, 'maple_api_key')
        if response.status_code == 429:
            raise AppError('Nexon API 호출 한도에 도달했습니다. 잠시 뒤 다시 조회하세요.', 503, 'maple_api_limit')
        if response.status_code == 404 or (endpoint == 'id' and response.status_code == 400):
            raise AppError('Nexon에서 캐릭터 정보를 찾을 수 없습니다. 등록한 닉네임을 확인하세요.',
                           404, 'maple_profile_not_found')
        if response.status_code != 200:
            raise AppError('Nexon에서 캐릭터 정보를 불러오지 못했습니다.', 502, 'maple_api')
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError('invalid Nexon response')
        return data
    except (requests.RequestException, ValueError) as exc:
        raise AppError('Nexon에서 캐릭터 정보를 불러오지 못했습니다.', 502, 'maple_api') from None


def character_profile(character):
    if character not in CHARACTERS:
        raise AppError('등록된 캐릭터를 선택하세요.', 404, 'maple_character')
    key = current_app.config['NEXON_API_KEY'].strip()
    if not key:
        raise AppError('서버 .env에 NEXON_API_KEY를 지정하세요.', 503, 'maple_key_unconfigured')
    try:
        names = json.loads(current_app.config['NEXON_MAPLE_CHARACTERS'])
        if not isinstance(names, dict):
            raise ValueError('invalid nickname mapping')
    except (TypeError, ValueError):
        raise AppError('서버 .env의 NEXON_MAPLE_CHARACTERS JSON을 확인하세요.',
                       503, 'maple_names_unconfigured') from None
    name = names.get(character)
    if not isinstance(name, str) or not name.strip():
        raise AppError(f'{CHARACTERS[character]}의 실제 게임 닉네임을 서버 .env에 등록하세요.',
                       503, 'maple_name_unconfigured')
    identity = nexon_get('id', key, {'character_name': name.strip()})
    ocid = identity.get('ocid')
    if not isinstance(ocid, str) or not ocid:
        raise AppError('Nexon에서 캐릭터를 찾을 수 없습니다.', 404, 'maple_profile_not_found')
    params = {'ocid': ocid}
    basic = nexon_get('character/basic', key, params)
    stats = nexon_get('character/stat', key, params)
    equipment = nexon_get('character/item-equipment', key, params)
    return {
        'profile': {field: basic.get(field) for field in ('character_name', 'world_name', 'character_class',
                                                          'character_level', 'character_image', 'date')},
        'stats': stats.get('final_stat', []),
        'stats_as_of': stats.get('date'),
        'equipment': equipment.get('item_equipment', []),
        'equipment_as_of': equipment.get('date'),
        'preset_no': equipment.get('preset_no'),
        'title': equipment.get('title'),
    }
