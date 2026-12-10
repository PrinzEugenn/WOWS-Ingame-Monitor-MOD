# -*- coding: utf-8 -*-
"""Feed the HUD with the local companion's current snapshot."""
import time
from xml.dom import minidom

API_VERSION = 'API_v1.0'
MOD_NAME = 'DownBadBattleStats'
COMPONENT = 'DownBadBattleStats.roster'
HOTKEY_COMPONENT = 'DownBadBattleStats.hotkey'
SNAPSHOT = 'downbad-battle-stats.xml'
POLL_ACTIVE = 2.0
MAX_POLLS = 60
SNAPSHOT_MAX_AGE = 600.0
KEY_ESCAPE = 1
ALLOWED_HOTKEYS = frozenset((
    258,  # Middle Mouse Button (KEY_MIDDLEMOUSE)
    41,   # ` / · (KEY_GRAVE)
    66, 67,  # F8, F9
    199,     # Home
))
TIERS = (u'上等马', u'中等马', u'下等马', u'偏弱')
TIER_KEYS = {
    u'上等马': u'top',
    u'中等马': u'mid',
    u'下等马': u'low',
    u'偏弱': u'bad',
    u'未知': u'unknown',
    u'电脑': u'unknown',
}
TIER_COLORS = {
    u'上等马': 0xFF00D4FF,
    u'中等马': 0xFF22C55E,
    u'下等马': 0xFFEAB308,
    u'偏弱': 0xFFDC2626,
    u'未知': 0xFF475569,
    u'电脑': 0xFF475569,
}
SHORTNAME_CLASS_MAP = {
    'A': 'AirCarrier',
    'B': 'Battleship',
    'C': 'Cruiser',
    'D': 'Destroyer',
    'S': 'Submarine',
}
SHIP_CLASS_ORDER = ('AirCarrier', 'Battleship', 'Cruiser', 'Destroyer', 'Submarine')
SHIP_CLASS_LABELS = {
    'AirCarrier': u'航空母舰',
    'Battleship': u'战列舰',
    'Cruiser': u'巡洋舰',
    'Destroyer': u'驱逐舰',
    'Submarine': u'潜艇',
}
STATUS = {
    'hidden': u'档案隐藏',
    'not_queried': u'查询中',
    'unavailable': u'暂无战绩',
    'error': u'查询失败',
    'bot': u'电脑玩家',
}


def opt_float(value):
    if value is None or value == '':
        return None
    try:
        return float(value)
    except Exception:
        return None


def opt_int(value):
    if value is None or value == '':
        return 0
    try:
        return int(value)
    except Exception:
        return 0


def normalize_tier(label):
    return label or u''


def parse_snapshot(raw):
    root = minidom.parseString(raw).documentElement
    complete_attr = root.getAttribute('complete')
    snapshot = {
        'match_id': root.getAttribute('match_id'),
        'generated_at': float(root.getAttribute('generated_at')),
        'complete': complete_attr != '0',
        'map_name': root.getAttribute('map_name') or u'',
        'date_time': root.getAttribute('date_time') or u'',
        'teams': {},
        'players': [],
    }
    for side in ('ally', 'enemy'):
        nodes = root.getElementsByTagName(side)
        if nodes:
            node = nodes[0]
            snapshot['teams'][side] = {
                'average': opt_float(node.getAttribute('average')),
                'avg_battles': opt_float(node.getAttribute('avg_battles')),
                'avg_damage': opt_float(node.getAttribute('avg_damage')),
                'known': opt_int(node.getAttribute('known')),
                'total': opt_int(node.getAttribute('total')),
                'ship_known': opt_int(node.getAttribute('ship_known')),
                'ship_average': opt_float(node.getAttribute('ship_average')),
                'ship_avg_battles': opt_float(node.getAttribute('ship_avg_battles')),
                'ship_avg_damage': opt_float(node.getAttribute('ship_avg_damage')),
                'tiers': {normalize_tier(t.getAttribute('label')): opt_int(t.getAttribute('count'))
                          for t in node.getElementsByTagName('tier')},
            }
    for node in root.getElementsByTagName('player'):
        player = {key: node.getAttribute(key) for key in ('name', 'team', 'status', 'tier')}
        player['tier'] = normalize_tier(player['tier'])
        player['self'] = node.getAttribute('self') == '1'
        player['ship_id'] = opt_int(node.getAttribute('ship_id'))
        player['ship_query_error'] = node.getAttribute('ship_error') == '1'
        for category in ('account', 'ship'):
            nodes = node.getElementsByTagName(category)
            if nodes:
                rec = nodes[0]
                player[category] = {
                    'winrate': opt_float(rec.getAttribute('winrate')),
                    'battles': opt_int(rec.getAttribute('battles')),
                    'damage': opt_float(rec.getAttribute('damage')),
                }
            else:
                player[category] = None
        snapshot['players'].append(player)
    return snapshot


def percentage(value):
    return u'%.2f%%' % value if value is not None else u'—'


def format_int(value):
    if value is None:
        return u'—'
    return u'{:,}'.format(int(round(value)))


def wr_color(value):
    if value is None:
        return 0xFF94A3B8
    if value >= 60.0:
        return 0xFFCE6BFF
    if value >= 56.0:
        return 0xFF2DD4BF
    if value >= 52.0:
        return 0xFF4ADE80
    if value >= 49.0:
        return 0xFFFACC15
    if value >= 46.0:
        return 0xFFFB923C
    return 0xFFF87171


def wr_pill_bg(value):
    if value is None:
        return 0xCC475569
    if value >= 60.0:
        return 0xDD9333EA
    if value >= 56.0:
        return 0xDD0D9488
    if value >= 52.0:
        return 0xDD16A34A
    if value >= 49.0:
        return 0xDDCA8A04
    if value >= 46.0:
        return 0xDDEA580C
    return 0xDDDC2626


def battles_color(value):
    if value is None:
        return 0xFF94A3B8
    if value >= 5000:
        return 0xFFE2E8F0
    if value >= 1500:
        return 0xFFCBD5E1
    if value >= 300:
        return 0xFFFDE68A
    return 0xFFFCA5A5


def describe(value):
    if not value:
        return u'—'
    parts = [percentage(value.get('winrate')), u'%s 场' % format_int(value.get('battles'))]
    if value.get('damage') is not None:
        parts.append(u'均伤 %s' % format_int(value.get('damage')))
    return u' · '.join(parts)


def is_snapshot_settled(data):
    players = data.get('players') or []
    if not players or not data.get('match_id') or not data.get('complete', True):
        return False
    return not any(p.get('status') == 'not_queried' for p in players)


def detect_ship_subtype(ship_info):
    if not ship_info:
        return None
    for attr in ('subtype', 'species', 'type', 'shipType', 'className'):
        val = getattr(ship_info, attr, None)
        if val:
            text = str(val)
            if text in SHIP_CLASS_LABELS:
                return text
    # Ship index codes look like 'PASB017': P + nation + 'S' + class letter.
    # Only trust that pattern, so display names such as 'F. Sherman' are never misread.
    for attr in ('shortName', 'name'):
        value = getattr(ship_info, attr, None)
        if not value:
            continue
        code = str(value)
        if len(code) >= 4 and code[0] == 'P' and code[2] == 'S' and code[3] in SHORTNAME_CLASS_MAP:
            return SHORTNAME_CLASS_MAP[code[3]]
    return None


def collect_battle_players():
    ship_types = {}
    live_names = set()
    try:
        players_info = battle.getPlayersInfo()
        if players_info:
            for info in players_info.values():
                name = getattr(info, 'name', None)
                if name:
                    live_names.add(name)
                    ship_info = getattr(info, 'shipInfo', None)
                    subtype = detect_ship_subtype(ship_info)
                    if subtype:
                        ship_types[name] = subtype
    except Exception:
        pass
    return live_names, ship_types


def is_snapshot_relevant(data, entered_at, live_names, stale_match_id=None):
    match_id = data.get('match_id')
    if not match_id:
        return True
    if live_names:
        # Require a majority of the live roster, so a division mate alone cannot
        # make the previous battle's snapshot look current.
        snap_names = set(p['name'] for p in (data.get('players') or []) if p.get('name'))
        needed = max(2, (len(live_names) + 1) // 2) if len(live_names) >= 2 else 1
        return len(snap_names & live_names) >= needed
    if stale_match_id and match_id == stale_match_id:
        return False
    return data.get('generated_at', 0.0) >= entered_at - SNAPSHOT_MAX_AGE


def build_team_card(team):
    if not team:
        return {
            'acctWr': u'—', 'acctWrColor': 0xFF94A3B8, 'acctWrBg': 0xCC475569,
            'acctBattles': u'—', 'acctDmg': u'—',
            'shipWr': u'—', 'shipWrColor': 0xFF94A3B8,
            'shipBattles': u'—', 'shipDmg': u'—',
            'knownText': u'0/0',
        }
    return {
        'acctWr': percentage(team.get('average')),
        'acctWrColor': wr_color(team.get('average')),
        'acctWrBg': wr_pill_bg(team.get('average')),
        'acctBattles': format_int(team.get('avg_battles')),
        'acctDmg': format_int(team.get('avg_damage')),
        'shipWr': percentage(team.get('ship_average')),
        'shipWrColor': wr_color(team.get('ship_average')),
        'shipBattles': format_int(team.get('ship_avg_battles')),
        'shipDmg': format_int(team.get('ship_avg_damage')),
        'knownText': u'%d/%d' % (team.get('known', 0), team.get('total', 0)),
    }


def empty_view_model():
    return {
        'start': u'等待战绩同步...',
        'headerMeta': u'',
        'ally': [],
        'enemy': [],
        'allySummary': u'',
        'enemySummary': u'',
        'difference': u'',
        'allyCard': build_team_card(None),
        'enemyCard': build_team_card(None),
        'playerStats': {},
        'playerMap': {},
        'sidebar': {'counts': [], 'tierGroups': [], 'matchups': []},
    }


def view_model(snapshot, ship_types=None):
    teams = snapshot.get('teams') or {}
    if not teams:
        return empty_view_model()
    ship_types = ship_types or {}
    meta_parts = []
    if snapshot.get('map_name'):
        meta_parts.append(snapshot['map_name'])
    if snapshot.get('date_time'):
        meta_parts.append(snapshot['date_time'])
    if not snapshot.get('complete', True):
        meta_parts.append(u'单舰数据加载中...')
    result = {
        'start': u'',
        'headerMeta': u' · '.join(meta_parts),
        'ally': [],
        'enemy': [],
        'allyCard': build_team_card(teams.get('ally')),
        'enemyCard': build_team_card(teams.get('enemy')),
        'playerStats': {},
        'playerMap': {},
        'sidebar': {'counts': [], 'tierGroups': [], 'matchups': []},
    }
    for side in ('ally', 'enemy'):
        team = teams[side]
        result[side + 'Summary'] = u'%s · 已查到 %d/%d\n%s' % (
            percentage(team['average']), team['known'], team['total'],
            u'  '.join(u'%s %d' % (t, team['tiers'].get(t, 0)) for t in TIERS))
    result['difference'] = u'我方 − 敌方  ' + u'  '.join(
        u'%s %+d' % (t, teams['ally']['tiers'].get(t, 0) - teams['enemy']['tiers'].get(t, 0))
        for t in TIERS)

    tier_buckets = {t: {'ally': [], 'enemy': []} for t in TIERS}
    top_by_class = {}

    for player in snapshot['players']:
        status_code = player['status']
        status_text = STATUS.get(status_code, u'')
        account = player.get('account')
        ship = player.get('ship')
        is_ready = status_code == 'ready' and account is not None
        tier_label = player['tier']
        tier_key = TIER_KEYS.get(tier_label, u'unknown')
        label = status_text or (percentage(account['winrate']) if account else u'—')
        title = u'%s%s  |  %s  |  %s' % (
            player['name'], u'（你）' if player['self'] else u'', label, tier_label)
        ship_desc = u'查询失败' if player.get('ship_query_error') else describe(ship)
        description = u'账号历史  %s\n单舰历史  %s' % (status_text or describe(account), ship_desc)

        row = {
            'name': player['name'],
            'team': player['team'],
            'status': status_code,
            'statusText': status_text,
            'isReady': is_ready,
            'isSelf': bool(player['self']),
            'isBot': status_code == 'bot',
            'tier': tier_label,
            'tierKey': tier_key,
            'shipId': player.get('ship_id', 0),
            'acctWr': percentage(account['winrate']) if account else u'—',
            'acctWrColor': wr_color(account['winrate']) if account else 0xFF94A3B8,
            'shipWr': percentage(ship['winrate']) if ship else (u'失败' if player.get('ship_query_error') else u'—'),
            'shipWrColor': wr_color(ship['winrate']) if ship else 0xFF94A3B8,
            'acctBattles': format_int(account['battles']) if account else u'—',
            'acctBattlesColor': battles_color(account['battles']) if account else 0xFF94A3B8,
            'shipBattles': format_int(ship['battles']) if ship else u'—',
            'shipBattlesColor': battles_color(ship['battles']) if ship else 0xFF94A3B8,
            'acctDmg': format_int(account.get('damage')) if account else u'—',
            'shipDmg': format_int(ship.get('damage')) if ship else u'—',
            'title': title,
            'description': description,
            'color': TIER_COLORS.get(tier_label, 0xFFFFFFFF),
        }
        result[player['team']].append(row)
        key = u'player_' + player['name']
        result['playerMap'][key] = row
        result['playerStats'][key] = u'%s\n%s' % (tier_label, description)

        if tier_label in tier_buckets and status_code != 'bot':
            item = {'name': player['name'], 'shipId': player.get('ship_id', 0)}
            tier_buckets[tier_label][player['team']].append(item)
            if tier_label == u'上等马':
                subtype = ship_types.get(player['name'], '')
                top_by_class.setdefault(subtype, {'ally': [], 'enemy': []})[player['team']].append(item)

    for t in TIERS:
        ally_cnt = teams['ally']['tiers'].get(t, 0)
        enemy_cnt = teams['enemy']['tiers'].get(t, 0)
        diff = ally_cnt - enemy_cnt
        diff_text = u'%+d' % diff if diff != 0 else u'0'
        if t in (u'上等马', u'中等马'):
            diff_color = 0xFF4ADE80 if diff > 0 else (0xFFF87171 if diff < 0 else 0xFFCBD5E1)
        elif t == u'偏弱':
            diff_color = 0xFFF87171 if diff > 0 else (0xFF4ADE80 if diff < 0 else 0xFFCBD5E1)
        else:
            diff_color = 0xFFFACC15 if diff != 0 else 0xFFCBD5E1
        result['sidebar']['counts'].append({
            'label': t,
            'tierKey': TIER_KEYS[t],
            'allyCount': str(ally_cnt),
            'enemyCount': str(enemy_cnt),
            'diffText': diff_text,
            'diffColor': diff_color,
        })
        result['sidebar']['tierGroups'].append({
            'label': t,
            'tierKey': TIER_KEYS[t],
            'allyList': tier_buckets[t]['ally'],
            'enemyList': tier_buckets[t]['enemy'],
            'hasAny': bool(tier_buckets[t]['ally'] or tier_buckets[t]['enemy']),
        })

    matchups = []
    for subtype in SHIP_CLASS_ORDER:
        bucket = top_by_class.pop(subtype, None)
        if bucket and (bucket['ally'] or bucket['enemy']):
            matchups.append({
                'classLabel': SHIP_CLASS_LABELS.get(subtype, subtype),
                'allyList': bucket['ally'],
                'enemyList': bucket['enemy'],
            })
    for subtype, bucket in top_by_class.items():
        if bucket and (bucket['ally'] or bucket['enemy']):
            matchups.append({
                'classLabel': SHIP_CLASS_LABELS.get(subtype, u'未知'),
                'allyList': bucket['ally'],
                'enemyList': bucket['enemy'],
            })
    result['sidebar']['matchups'] = matchups
    return result


class BattleStats:
    def __init__(self):
        self.entity = None
        self.hotkey_entity = None
        self.hotkey_seq = 0
        self.esc_seq = 0
        self.held_keys = set()
        self.timer = None
        self.last = None
        self.read_error = None
        self.settled = False
        self.poll_count = 0
        self.last_settled_match = None
        self.stale_match = None
        self.snapshot_path = utils.getModDir() + '/' + SNAPSHOT
        events.onBattleShown(self.start)
        events.onBattleQuit(self.stop)
        try:
            events.onKeyEvent(self.on_key_event)
        except Exception:
            pass

    def on_key_event(self, event=None, *args):
        if self.hotkey_entity is None or event is None:
            return
        try:
            key = int(event.key)
            if key == KEY_ESCAPE:
                if not event.isKeyDown():
                    return
                if hasattr(event, 'isRepeatedEvent') and event.isRepeatedEvent():
                    return
                self.held_keys.clear()
                self.esc_seq += 1
                self.hotkey_seq += 1
                ui.updateUiElementData(self.hotkey_entity, {
                    'heldKey': 0,
                    'heldKeys': [],
                    'seq': self.hotkey_seq,
                    'escSeq': self.esc_seq,
                })
                return
            if key not in ALLOWED_HOTKEYS:
                return
            if event.isKeyDown():
                if hasattr(event, 'isRepeatedEvent') and event.isRepeatedEvent():
                    return
                if key in self.held_keys:
                    return
                self.held_keys.add(key)
            else:
                if key not in self.held_keys:
                    return
                self.held_keys.discard(key)
            self.hotkey_seq += 1
            held = sorted(self.held_keys)
            ui.updateUiElementData(self.hotkey_entity, {
                'heldKey': held[-1] if held else 0,
                'heldKeys': held,
                'seq': self.hotkey_seq,
                'escSeq': self.esc_seq,
            })
        except Exception:
            pass

    def start(self, *args):
        self.stop()
        self.entered = time.time()
        self.stale_match = self.last_settled_match
        self.settled = False
        self.poll_count = 0
        self.hotkey_seq = 0
        self.esc_seq = 0
        self.held_keys = set()
        self.entity = ui.createUiElement()
        ui.addDataComponentWithId(self.entity, COMPONENT, empty_view_model())
        self.hotkey_entity = ui.createUiElement()
        ui.addDataComponentWithId(self.hotkey_entity, HOTKEY_COMPONENT, {
            'heldKey': 0, 'heldKeys': [], 'seq': 0, 'escSeq': 0,
        })
        utils.logInfo('[DownBadBattleStats] Battle HUD initialized')
        self.refresh()

    def refresh(self):
        self.timer = None
        if self.entity is None:
            return
        self.poll_count += 1
        if utils.isFile(self.snapshot_path):
            try:
                with open(SNAPSHOT, 'rb') as file_handle:
                    raw = file_handle.read()
                if raw and raw != self.last:
                    data = parse_snapshot(raw)
                    live_names, ship_types = collect_battle_players()
                    if is_snapshot_relevant(data, self.entered, live_names, self.stale_match):
                        ui.updateUiElementData(self.entity, view_model(data, ship_types))
                        # Without a live roster the match cannot be confirmed yet: show it,
                        # but re-check on the next poll instead of settling on it.
                        confirmed = bool(live_names) or not data.get('match_id')
                        self.settled = confirmed and is_snapshot_settled(data)
                        if confirmed:
                            self.last = raw
                        if self.settled:
                            self.last_settled_match = data['match_id']
                        utils.logInfo('[DownBadBattleStats] HUD snapshot loaded (%d players, settled=%s)' % (
                            len(data['players']), self.settled))
                self.read_error = None
            except Exception as error:
                message = str(error)
                if message != self.read_error:
                    utils.logInfo('[DownBadBattleStats] Snapshot read failed: ' + message)
                    self.read_error = message
        if not self.settled and self.poll_count < MAX_POLLS:
            self.timer = callbacks.callback(POLL_ACTIVE, self.refresh)

    def stop(self, *args):
        if self.timer is not None:
            try:
                callbacks.cancel(self.timer)
            except Exception:
                pass
            self.timer = None
        if self.entity is not None:
            try:
                ui.deleteUiElement(self.entity)
            except Exception:
                pass
            self.entity = None
        if self.hotkey_entity is not None:
            try:
                ui.deleteUiElement(self.hotkey_entity)
            except Exception:
                pass
            self.hotkey_entity = None
        self.last = None
        self.settled = False
        self.poll_count = 0
        self.hotkey_seq = 0
        self.esc_seq = 0
        self.held_keys = set()


mod = BattleStats()
utils.logInfo('[DownBadBattleStats] Mod initialized')
