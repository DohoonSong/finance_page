"""Read the latest MapleStory character profile from Nexon Open API."""

import json

import requests
from flask import current_app, g

from .maple_bosses import CHARACTERS
from .schema import AppError

BASE_URL = 'https://open.api.nexon.com/maplestory/v1'


def nexon_error(endpoint, code, message, status, upstream_status=None, nexon_code=None):
    current_app.logger.warning(
        'Nexon profile lookup failed request_id=%s endpoint=%s code=%s upstream_status=%s nexon_code=%s',
        getattr(g, 'request_id', ''), endpoint, code, upstream_status, nexon_code,
    )
    return AppError(message, status, code)


def nexon_get(endpoint, key, params):
    try:
        response = requests.get(f'{BASE_URL}/{endpoint}', params=params,
                                headers={'x-nxopen-api-key': key}, timeout=(3, 6),
                                allow_redirects=False)
    except requests.exceptions.ProxyError:
        raise nexon_error(endpoint, 'maple_api_proxy',
                          '서버 프록시가 Nexon 연결을 거부했습니다. PythonAnywhere의 외부 API 허용 설정을 확인하세요.', 502) from None
    except requests.Timeout:
        raise nexon_error(endpoint, 'maple_api_timeout', 'Nexon API 응답 시간이 초과되었습니다.', 504) from None
    except requests.RequestException:
        raise nexon_error(endpoint, 'maple_api_connection', '서버에서 Nexon API에 연결할 수 없습니다.', 502) from None

    try:
        data = response.json()
    except ValueError:
        data = None
    status = response.status_code
    error = data.get('error') if isinstance(data, dict) else None
    raw_code = error.get('name') if isinstance(error, dict) else None
    known_codes = {f'OPENAPI{index:05}' for index in range(1, 13)}
    code = raw_code if isinstance(raw_code, str) and raw_code in known_codes else None
    def fail(error_code, message, http):
        return nexon_error(endpoint, error_code, message, http, status, code)

    if code == 'OPENAPI00005' or status == 401:
        raise fail('maple_api_key', 'Nexon API가 키를 거부했습니다. 서버 .env의 NEXON_API_KEY를 확인하세요.', 502)
    if code == 'OPENAPI00002':
        raise fail('maple_api_permission', 'Nexon API 키에 메이플스토리 조회 권한이 있는지 확인하세요.', 502)
    if status == 403:
        raise fail('maple_api_proxy', 'Nexon 연결이 HTTP 403으로 차단됐습니다. PythonAnywhere의 외부 API 허용 설정을 확인하세요.', 502)
    if status == 429 or code == 'OPENAPI00007':
        raise fail('maple_api_limit', 'Nexon API 호출 한도에 도달했습니다. 잠시 뒤 다시 조회하세요.', 503)
    if code in ('OPENAPI00009', 'OPENAPI00010', 'OPENAPI00011'):
        raise fail('maple_api_unavailable', 'Nexon 데이터 준비 또는 점검 중입니다. 잠시 뒤 다시 조회하세요.', 503)
    if status == 404 or (endpoint == 'id' and code in ('OPENAPI00003', 'OPENAPI00004')):
        raise fail('maple_profile_not_found', 'Nexon에서 캐릭터 정보를 찾을 수 없습니다. 등록한 닉네임을 확인하세요.', 404)
    if status != 200 or error is not None:
        raise fail('maple_api_response', f'Nexon 조회 단계 {endpoint}에서 오류가 발생했습니다 (HTTP {status}).', 502)
    if not isinstance(data, dict):
        raise fail('maple_api_response', 'Nexon이 JSON 형식의 캐릭터 정보를 반환하지 않았습니다.', 502)
    return data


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
