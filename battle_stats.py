"""Read a WoWs roster and assemble public historical battle statistics."""
import argparse
import hashlib
import json
import os
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from xml.etree.ElementTree import Element, SubElement, tostring

REGIONS = {'asia': 'asia', 'eu': 'eu', 'na': 'com'}
BATCH_SIZE = 100
CACHE_TTL = 600.0
ROSTER_LOG_MARKER = b'[BattleReplay] current battle arena info: '
BATTLE_END_MARKERS = (b'[BattleLogic] ', b'onLeaveWorld()')


@contextmanager
def single_instance(name):
    if os.name != 'nt':
        yield True
        return

    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    ctypes.set_last_error(0)
    mutex = kernel.CreateMutexW(None, False, 'Local\\DownBadBattleStats.' + name)
    error = ctypes.get_last_error()
    if not mutex:
        raise ctypes.WinError(error)
    try:
        yield error != 183  # ERROR_ALREADY_EXISTS
    finally:
        kernel.CloseHandle(mutex)


def read_roster(path):
    if path.suffix.lower() == '.json':
        return json.loads(path.read_text(encoding='utf-8-sig'))
    with path.open('rb') as stream:
        header = stream.read(12)
        if len(header) != 12:
            raise ValueError('录像头尚未写完')
        magic, blocks, size = struct.unpack('<III', header)
        if magic != 0x11343212 or blocks < 1 or not 0 < size <= 2_000_000:
            raise ValueError('录像头格式不受支持')
        return json.loads(stream.read(size))


def positive_id(value):
    if isinstance(value, (int, str)) and str(value).isascii() and str(value).isdigit():
        return int(value) or None
    return None


def normalize(data):
    players = []
    for row in data['vehicles']:
        name = row['name'].strip()
        relation = row.get('relation')
        if relation not in (0, 1, 2) or not name:
            continue
        bot = name.startswith(':') or row.get('isBot') is True
        players.append({
            'name': name, 'team': 'enemy' if relation == 2 else 'ally',
            'self': relation == 0, 'bot': bot,
            'account_id': positive_id(row.get('accountDBID')),
            'ship_id': positive_id(row.get('shipId')),
        })
    if not any(p['self'] for p in players) or not any(p['team'] == 'enemy' for p in players):
        raise ValueError('名单尚未包含本人与敌方队伍')
    return players


class ApiError(Exception):
    pass


class PublicApi:
    def __init__(self, region, application_id):
        self.region = region
        self.host = 'api.worldofwarships.' + REGIONS[region]
        self.application_id = application_id
        self.lock = Lock()
        self.next_request = 0.0
        self.cache = {}

    def cache_get(self, key):
        with self.lock:
            entry = self.cache.get(key)
            if not entry:
                return None
            expires, value = entry
            if time.monotonic() >= expires:
                self.cache.pop(key, None)
                return None
            return value

    def cache_set(self, key, value, ttl=CACHE_TTL):
        with self.lock:
            self.cache[key] = (time.monotonic() + ttl, value)

    def get(self, endpoint, **params):
        query = urlencode(dict(params, application_id=self.application_id))
        url = f'https://{self.host}/wows/{endpoint}/?{query}'
        for attempt in range(3):
            with self.lock:
                time.sleep(max(0, self.next_request - time.monotonic()))
                self.next_request = time.monotonic() + 0.25
            try:
                with urlopen(url, timeout=8) as response:
                    body = json.load(response)
                if body.get('status') == 'ok':
                    return body['data']
                error = body.get('error', {}).get('message', 'API_ERROR')
                if error not in ('REQUEST_LIMIT_EXCEEDED', 'SOURCE_NOT_AVAILABLE'):
                    raise ApiError(error)
            except HTTPError as exc:
                error = f'HTTP_{exc.code}'
                if exc.code not in (429, 500, 502, 503, 504):
                    raise ApiError(error) from None
            except (URLError, TimeoutError, ValueError):
                error = 'REQUEST_FAILED'
            if attempt < 2:
                time.sleep(1 + attempt * 2)
        raise ApiError(error)


def stats(record):
    if not record or not record.get('battles'):
        return None
    battles = record['battles']
    result = {'battles': battles, 'winrate': 100 * record['wins'] / battles}
    damage = record.get('damage_dealt')
    if isinstance(damage, (int, float)) and damage >= 0:
        result['damage'] = damage / battles
    return result


def tier(account, ship=None):
    if not account or account['battles'] < 100:
        return '未知'
    score = account['winrate']
    if score >= 56:
        return '上等马'
    if score >= 52:
        return '中等马'
    return '下等马' if score >= 50 else '偏弱'


def mean(values):
    return sum(values) / len(values) if values else None


def weighted_mean(rows, key):
    """Battle-weighted mean of a per-battle stat, e.g. total wins / total battles."""
    rows = [r for r in rows if r.get(key) is not None]
    battles = sum(r['battles'] for r in rows)
    return sum(r[key] * r['battles'] for r in rows) / battles if battles else None


def weighted_winrate(rows):
    return weighted_mean(rows, 'winrate')


def build_result(data, region, players, complete=True):
    for p in players:
        p['tier'] = '电脑' if p['bot'] else tier(p['account'], p['ship'])
    teams = {}
    for team in ('ally', 'enemy'):
        rows = [p for p in players if p['team'] == team and not p['bot']]
        acct_rows = [p['account'] for p in rows if p['account']]
        ship_rows = [p['ship'] for p in rows if p['ship']]
        teams[team] = {
            'known': len(acct_rows),
            'total': len(rows),
            'average': weighted_winrate(acct_rows),
            'avg_battles': mean([a['battles'] for a in acct_rows]),
            'avg_damage': weighted_mean(acct_rows, 'damage'),
            'ship_known': len(ship_rows),
            'ship_average': weighted_winrate(ship_rows),
            'ship_avg_battles': mean([s['battles'] for s in ship_rows]),
            'ship_avg_damage': weighted_mean(ship_rows, 'damage'),
            'tiers': {t: sum(p['tier'] == t for p in rows)
                      for t in ('上等马', '中等马', '下等马', '偏弱', '未知')},
        }
    stamp = json.dumps([data.get('dateTime'), data['vehicles']], sort_keys=True)
    return {'match_id': hashlib.sha256(stamp.encode()).hexdigest()[:20],
            'region': region, 'complete': complete,
            'map_name': str(data.get('mapDisplayName') or data.get('mapName') or ''),
            'date_time': str(data.get('dateTime') or ''),
            'players': [dict(p) for p in players], 'teams': teams}


def hydrate(players, api, on_accounts=None):
    def call(endpoint, **params):
        try:
            return api.get(endpoint, **params), None
        except ApiError as exc:
            return None, str(exc)

    def resolve(name):
        cache_key = ('resolve', api.region, name.casefold())
        cached = api.cache_get(cache_key)
        if cached is not None:
            return cached, None
        rows, error = call('account/list', search=name, type='exact', fields='account_id,nickname')
        account = next((r['account_id'] for r in rows or [] if r['nickname'].casefold() == name.casefold()), None)
        if not error and account is not None:
            api.cache_set(cache_key, account)
        return account, error

    with ThreadPoolExecutor(max_workers=3) as pool:
        names = dict.fromkeys(p['name'] for p in players if not p['bot'] and not p['account_id'])
        resolved = dict(zip(names, pool.map(resolve, names)))
        for player in players:
            if player['name'] in resolved and not player['bot'] and not player['account_id']:
                player['account_id'], player['query_error'] = resolved[player['name']]
        ids = list(dict.fromkeys(p['account_id'] for p in players if not p['bot'] and p['account_id']))
        accounts, errors, missing_ids = {}, {}, []
        for aid in ids:
            cached = api.cache_get(('account', api.region, aid))
            if cached is not None:
                accounts[str(aid)] = cached
            else:
                missing_ids.append(aid)
        for start in range(0, len(missing_ids), BATCH_SIZE):
            batch = missing_ids[start:start + BATCH_SIZE]
            values, error = call('account/info', account_id=','.join(map(str, batch)),
                                 fields='hidden_profile,statistics.pvp.battles,statistics.pvp.wins,statistics.pvp.damage_dealt')
            if values:
                for key, value in values.items():
                    if value is not None:
                        accounts[key] = value
                        api.cache_set(('account', api.region, int(key)), value)
            if error:
                errors.update(dict.fromkeys(batch, error))
        for player in players:
            aid = player['account_id']
            record = accounts.get(str(aid)) or {}
            player['account'] = None if record.get('hidden_profile') else stats(
                (record.get('statistics') or {}).get('pvp'))
            player['ship'] = None
            player['ship_query_error'] = None
            player['status'] = (
                'bot' if player['bot'] else 'error' if player.get('query_error') or aid in errors
                else 'hidden' if record.get('hidden_profile')
                else 'ready' if player['account'] else 'unavailable'
            )
        if on_accounts:
            on_accounts(players)

        def fetch_ship(key):
            aid, sid = key
            cache_key = ('ship', api.region, aid, sid)
            cached = api.cache_get(cache_key)
            if cached is not None:
                return cached, None
            data, error = call('ships/stats', account_id=aid, ship_id=sid,
                               fields='ship_id,pvp.battles,pvp.wins,pvp.damage_dealt')
            records = data.get(str(aid)) if data else None
            record = next((r for r in records or [] if r['ship_id'] == sid), {})
            result = stats(record.get('pvp'))
            if not error:
                api.cache_set(cache_key, result)
            return result, error

        ship_keys = dict.fromkeys((p['account_id'], p['ship_id']) for p in players
                                  if p['status'] == 'ready' and p['ship_id'])
        ships = dict(zip(ship_keys, pool.map(fetch_ship, ship_keys)))
        for player in players:
            player['ship'], player['ship_query_error'] = ships.get(
                (player['account_id'], player['ship_id']), (None, None))


def snapshot(data, region, api=None, on_partial=None):
    players = normalize(data)
    if api:
        callback = (lambda ps: on_partial(build_result(data, region, ps, complete=False))) if on_partial else None
        hydrate(players, api, on_accounts=callback)
        return build_result(data, region, players, complete=True)
    for p in players:
        p.update(account=None, ship=None, status='bot' if p['bot'] else 'not_queried')
    return build_result(data, region, players, complete=False)


def write_snapshot(path, result):
    temporary = path.with_suffix(path.suffix + '.tmp')
    payload = dict(result, generated_at=time.time())
    if path.suffix == '.xml':
        def opt_str(val):
            return '' if val is None else str(val)

        root = Element('battle', match_id=payload['match_id'] or '',
                       generated_at=str(payload['generated_at']),
                       complete=str(int(bool(payload.get('complete', True)))),
                       map_name=str(payload.get('map_name') or ''),
                       date_time=str(payload.get('date_time') or ''))
        for side, team in payload['teams'].items():
            node = SubElement(root, side, known=str(team['known']), total=str(team['total']),
                              average=opt_str(team.get('average')),
                              avg_battles=opt_str(team.get('avg_battles')),
                              avg_damage=opt_str(team.get('avg_damage')),
                              ship_known=str(team.get('ship_known', 0)),
                              ship_average=opt_str(team.get('ship_average')),
                              ship_avg_battles=opt_str(team.get('ship_avg_battles')),
                              ship_avg_damage=opt_str(team.get('ship_avg_damage')))
            for label, count in team['tiers'].items():
                SubElement(node, 'tier', label=label, count=str(count))
        for player in payload['players']:
            node = SubElement(root, 'player', name=player['name'], team=player['team'],
                              status=player['status'], tier=player['tier'],
                              self=str(int(player['self'])),
                              ship_id=opt_str(player.get('ship_id')),
                              ship_error=str(int(bool(player.get('ship_query_error')))))
            for category in ('account', 'ship'):
                if player[category]:
                    SubElement(node, category, **{key: str(value) for key, value in player[category].items()})
        temporary.write_bytes(tostring(root, encoding='utf-8'))
    else:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for attempt in range(6):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.1)


def live_roster(directory):
    candidates = []
    for pattern in ('**/tempArenaInfo.json', '**/temp.wowsreplay'):
        for path in directory.glob(pattern):
            try:
                candidates.append((path.stat().st_mtime, path))
            except FileNotFoundError:
                continue
    if not candidates:
        return None, False
    _, path = max(candidates)
    try:
        data = read_roster(path)
        normalize(data)
        return data, True
    except (OSError, ValueError, KeyError, TypeError):
        return None, True


class BattleLog:
    TAIL_SCAN_BYTES = 262144

    def __init__(self, path):
        self.path = path
        self.identity = None
        self.offset = 0
        self.roster = None
        try:
            with path.open('rb') as stream:
                stat = os.fstat(stream.fileno())
                self.identity = stat.st_ino
                start = max(0, stat.st_size - self.TAIL_SCAN_BYTES)
                stream.seek(start)
                if start > 0:
                    stream.readline()  # align to next full line
                for line in stream:
                    if not line.endswith(b'\n'):
                        break
                    self._consume_line(line)
                self.offset = stream.tell()
        except OSError:
            pass

    def _consume_line(self, line):
        if BATTLE_END_MARKERS[0] in line and BATTLE_END_MARKERS[1] in line:
            self.roster = None
            return
        _, marker, payload = line.partition(ROSTER_LOG_MARKER)
        if not marker:
            return
        try:
            roster, _ = json.JSONDecoder().raw_decode(payload.decode('utf-8'))
            normalize(roster)
            self.roster = roster
        except (ValueError, KeyError, TypeError):
            return

    def poll(self):
        try:
            with self.path.open('rb') as stream:
                stat = os.fstat(stream.fileno())
                if stat.st_ino != self.identity or stat.st_size < self.offset:
                    self.identity, self.offset, self.roster = stat.st_ino, 0, None
                stream.seek(self.offset)
                for line in stream:
                    if not line.endswith(b'\n'):
                        break
                    self.offset += len(line)
                    self._consume_line(line)
        except OSError:
            pass
        return self.roster


def watch(directory, output, region, api, log=None):
    def get_roster():
        data = log.poll() if log else None
        return (data, True) if data else live_roster(directory)

    previous = None
    while True:
        data, pending = get_roster()
        result = snapshot(data, region) if data else None
        if result is None and previous is not None and not pending:
            write_snapshot(output, {'match_id': None, 'region': region, 'players': [], 'teams': {}})
            previous = None
        elif result and result['match_id'] != previous:
            previous = result['match_id']
            write_snapshot(output, result)
            if api:
                def publish_if_active(partial):
                    active, _ = get_roster()
                    if active and snapshot(active, region)['match_id'] == previous:
                        write_snapshot(output, partial)

                enriched = snapshot(data, region, api, on_partial=publish_if_active)
                publish_if_active(enriched)
        time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('roster', type=Path, help='tempArenaInfo.json or a readable .wowsreplay')
    parser.add_argument('--region', choices=REGIONS, default='asia')
    parser.add_argument('--query', action='store_true', help='Use WG Public API with WOWS_APPLICATION_ID')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--watch', action='store_true', help='Watch temporary roster files under a replay directory')
    parser.add_argument('--game-log', type=Path, help='Also watch new battle rosters written to the local client log')
    args = parser.parse_args()
    app = os.getenv('WOWS_APPLICATION_ID')
    local_key = Path(__file__).with_name('application-id.local')
    if args.query and not app and local_key.is_file():
        app = local_key.read_text(encoding='utf-8').strip()
    if args.query and not app:
        parser.error('Set WOWS_APPLICATION_ID or create application-id.local before using --query')
    api = PublicApi(args.region, app) if args.query else None
    if args.watch:
        if not args.roster.is_dir() or not args.output:
            parser.error('--watch requires a replay directory and --output')
        with single_instance('Watch') as acquired:
            if not acquired:
                parser.exit(3, 'A battle stats watcher is already running.\n')
            write_snapshot(args.output, {'match_id': None, 'region': args.region, 'players': [], 'teams': {}})
            try:
                watch(args.roster, args.output, args.region, api, BattleLog(args.game_log) if args.game_log else None)
            except KeyboardInterrupt:
                return
        return
    try:
        result = snapshot(read_roster(args.roster), args.region, api)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f'无法读取名单：{exc}\n')
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        write_snapshot(args.output, result)
    else:
        print(output)


if __name__ == '__main__':
    main()
