"""Portable offline verification suite for DownBadBattleStats."""
import ast
import json
import py_compile
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import battle_stats  # noqa: E402


def verify_blueprint():
    bp_path = ROOT / 'client/res_mods/ForgeBlueprints/DownBadBattleStats.xml'
    bp = ET.parse(bp_path).getroot()
    assert bp.attrib['name'] == 'DownBadBattleStats'
    mount = bp.find('ubMountInBattle')
    assert mount is not None and mount.attrib['rootElementId'] == 'DBBS_Hud'
    reqs = [r.attrib.get('mods') for r in bp.findall('requires') if 'mods' in r.attrib]
    assert 'TTaroModUtils' in reqs
    print('[OK] Blueprint XML valid:', bp.attrib['version'], 'requires=', reqs)


def verify_schema():
    schema_path = ROOT / 'client/res_mods/ModSchemas/downbad-battle-stats.schema.json'
    schema = json.loads(schema_path.read_text(encoding='utf-8'))
    for field in ('schemaVersion', 'id', 'author', 'modName', 'slug', 'tree'):
        assert field in schema, f'Missing schema field: {field}'
    assert isinstance(schema['schemaVersion'], int) and schema['schemaVersion'] >= 4
    assert schema.get('migrationVersion', 0) == 0, 'migrationVersion must be 0'
    assert re.match(r'^[a-z][a-z0-9]*$', schema['author'])
    assert '.' not in schema['slug'] and schema['slug']

    stored_keys = set()
    group_keys = set()
    valid_controls = {'toggle', 'slider', 'dropdown', 'color', 'position', 'number', 'text', 'button'}

    def walk(nodes):
        for node in nodes:
            kind = node.get('kind')
            if kind == 'group':
                if node.get('key'):
                    group_keys.add(node['key'])
                walk(node.get('children') or [])
            elif kind == 'setting':
                ctrl = node.get('control')
                assert ctrl in valid_controls, f'Unknown control: {ctrl}'
                key = node.get('key')
                assert key and key not in stored_keys, f'Duplicate/missing key: {key}'
                stored_keys.add(key)
                if ctrl == 'position':
                    dp = node.get('defaultPosition')
                    assert isinstance(dp, dict) and 'x' in dp and 'y' in dp
                elif ctrl == 'color':
                    assert 0 <= node['default'] <= 0xFFFFFFFF
                elif ctrl == 'dropdown':
                    vals = [o['value'] for o in node['options']]
                    assert node['default'] in vals
                elif ctrl == 'slider':
                    assert node['min'] <= node['default'] <= node['max']

    walk(schema['tree'])
    for k in stored_keys:
        clashes = [o for o in stored_keys if o != k and o.startswith(k + '.')]
        assert not clashes, f'Prefix collision: {k} vs {clashes}'
    print(f'[OK] ModSchema valid ({len(stored_keys)} settings, {len(group_keys)} groups, 0 prefix collisions)')
    return schema, stored_keys


def verify_unbound(schema, stored_keys):
    ub_path = ROOT / 'client/res_mods/gui/unbound2/PnFMods/DownBadBattleStats.unbound'
    ub_text = ub_path.read_text(encoding='utf-8')
    for forbidden in ('vblock', 'TT_DefaultButton', 'TT_WindowCloseButton', 'contrast_panel'):
        assert forbidden not in ub_text, f'Forbidden token found: {forbidden}'

    author_prefix = schema['author'] + '.'
    for const_name, full_key in re.findall(r"\(def\s+constant\s+(DBBS_KEY_[A-Z0-9_]+)\s+'([^']+)'\)", ub_text):
        assert full_key.startswith(author_prefix), f'{const_name} missing author prefix: {full_key}'
        bare = full_key[len(author_prefix):]
        assert bare in stored_keys, f'{const_name} -> {bare} not found in schema!'
    print('[OK] All Unbound2 pref keys match downbad-battle-stats.schema.json')

    depth = 0
    in_str = None
    in_comment = False
    i = 0
    line = 1
    while i < len(ub_text):
        ch = ub_text[i]
        if ch == '\n':
            line += 1
            in_comment = False
            i += 1
            continue
        if in_comment:
            i += 1
            continue
        if in_str:
            if ch == '\\':
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
        elif ch == '#':
            in_comment = True
        elif ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            assert depth >= 0, f'Unbalanced ) at line {line}'
        i += 1
    assert in_str is None and depth == 0, f'Unclosed string/paren: str={in_str}, depth={depth}'
    print('[OK] Unbound2 parens & strings balanced')


def verify_battle_stats_and_main():
    main_src = (ROOT / 'client/res_mods/PnFMods/DownBadBattleStats/Main.py').read_text(encoding='utf-8')
    tree = ast.parse(main_src)
    for node in ast.walk(tree):
        assert not isinstance(node, (ast.JoinedStr, ast.AnnAssign)), f'Python 3-only syntax in Main.py: {type(node)}'
    print('[OK] Main.py Python 2.7 compatible AST verified')

    assert battle_stats.tier({'battles': 500, 'winrate': 56.5}, {'battles': 200, 'winrate': 35.0}) == '上等马'
    assert battle_stats.tier({'battles': 500, 'winrate': 53.0}, {'battles': 200, 'winrate': 80.0}) == '中等马'
    assert battle_stats.tier({'battles': 500, 'winrate': 50.5}, {'battles': 200, 'winrate': 80.0}) == '下等马'
    assert battle_stats.tier({'battles': 500, 'winrate': 49.5}, {'battles': 200, 'winrate': 80.0}) == '偏弱'
    assert battle_stats.tier({'battles': 50, 'winrate': 70.0}, {'battles': 50, 'winrate': 70.0}) == '未知'

    sample_roster = {
        'dateTime': '01.01.2026 12:00:00',
        'mapDisplayName': 'Synthetic Arena',
        'vehicles': [
            {'name': 'PlayerSelf', 'relation': 0, 'accountDBID': 1001, 'shipId': 4001},
            {'name': 'AllyMate', 'relation': 1, 'accountDBID': 1002, 'shipId': 4002},
            {'name': ':BotAlly:', 'relation': 1, 'accountDBID': 0, 'shipId': 4003},
            {'name': 'EnemyOne', 'relation': 2, 'accountDBID': 2001, 'shipId': 4004},
            {'name': 'EnemyHidden', 'relation': 2, 'accountDBID': 2002, 'shipId': 4005},
        ]
    }

    class FakeApi(battle_stats.PublicApi):
        def __init__(self):
            super().__init__('asia', 'test-app-id')
            self.calls = []

        def get(self, endpoint, **params):
            self.calls.append((endpoint, dict(params)))
            if endpoint == 'account/info':
                return {
                    '1001': {'hidden_profile': False, 'statistics': {'pvp': {'battles': 500, 'wins': 300, 'damage_dealt': 50000000}}},
                    '1002': {'hidden_profile': False, 'statistics': {'pvp': {'battles': 200, 'wins': 106, 'damage_dealt': 12000000}}},
                    '2001': {'hidden_profile': False, 'statistics': {'pvp': {'battles': 400, 'wins': 190, 'damage_dealt': 20000000}}},
                    '2002': {'hidden_profile': True},
                }
            if endpoint == 'ships/stats':
                aid = str(params['account_id'])
                sid = params['ship_id']
                return {aid: [{'ship_id': sid, 'pvp': {'battles': 100, 'wins': 55, 'damage_dealt': 11000000}}]}
            raise AssertionError(f'Unexpected endpoint: {endpoint}')

    api = FakeApi()
    partials = []
    res1 = battle_stats.snapshot(sample_roster, 'asia', api=api, on_partial=partials.append)
    assert len(partials) == 1 and partials[0]['complete'] is False
    assert res1['complete'] is True
    assert res1['players'][0]['account']['damage'] == 100000.0
    assert res1['players'][0]['ship']['damage'] == 110000.0
    # Team averages are battle-weighted: (300 + 106) / (500 + 200) = 58.0%, not the simple mean 56.5%
    assert abs(res1['teams']['ally']['average'] - 58.0) < 1e-9
    assert abs(res1['teams']['enemy']['average'] - 47.5) < 1e-9
    assert abs(res1['teams']['ally']['ship_average'] - 55.0) < 1e-9
    assert abs(res1['teams']['ally']['avg_damage'] - 62000000 / 700) < 1e-6
    assert battle_stats.weighted_winrate([]) is None
    assert next(p for p in res1['players'] if p['bot'])['tier'] == '电脑'
    first_calls = len(api.calls)
    battle_stats.snapshot(sample_roster, 'asia', api=api)
    assert len(api.calls) == first_calls
    print('[OK] battle_stats.py 100% account-WR tiering, averages, hydration & cache verified')

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        snap_xml = tmp_path / 'downbad-battle-stats.xml'
        battle_stats.write_snapshot(snap_xml, partials[0])

        scheduled, updates, logs, handlers = [], [], [], {}

        class MockEvents:
            def onBattleShown(self, fn): handlers['shown'] = fn
            def onBattleQuit(self, fn): handlers['quit'] = fn
            def onKeyEvent(self, fn): handlers['key'] = fn

        class MockCallbacks:
            def callback(self, delay, fn):
                token = len(scheduled) + 1
                scheduled.append((token, delay, fn))
                return token
            def cancel(self, token): pass

        class MockUi:
            def __init__(self): self.next_id = 42
            def createUiElement(self):
                eid = self.next_id
                self.next_id += 1
                return eid
            def addDataComponentWithId(self, eid, comp, data): updates.append(('add', eid, comp, data))
            def updateUiElementData(self, eid, data): updates.append(('update', eid, data))
            def deleteUiElement(self, eid): updates.append(('delete', eid))

        class MockUtils:
            def getModDir(self): return str(tmp_path)
            def isFile(self, p): return Path(p).is_file()
            def logInfo(self, m): logs.append(m)

        class MockShipInfo:
            def __init__(self, st): self.subtype = st

        class MockPlayerInfo:
            def __init__(self, name, st): self.name, self.shipInfo = name, MockShipInfo(st)

        live_roster = [('PlayerSelf', 'Battleship'), ('AllyMate', 'Cruiser')]

        class MockBattle:
            def getPlayersInfo(self):
                return dict((i, MockPlayerInfo(n, st)) for i, (n, st) in enumerate(live_roster))

        ns = {
            'events': MockEvents(),
            'callbacks': MockCallbacks(),
            'ui': MockUi(),
            'utils': MockUtils(),
            'battle': MockBattle(),
            'open': lambda p, mode='r': (tmp_path / p).open(mode),
        }
        exec(compile(main_src, 'Main.py', 'exec'), ns)
        handlers['shown']()
        prev_len = len(scheduled)
        battle_stats.write_snapshot(snap_xml, res1)
        scheduled[-1][2]()
        assert len(scheduled) == prev_len, 'Polling did not stop after complete snapshot!'
        vm = updates[-1][2]
        assert vm['allyCard']['acctWr'] == '58.00%'
        assert vm['allyCard']['acctDmg'] == '88,571'
        assert vm['playerMap']['player_EnemyOne']['tier'] == '偏弱'
        assert vm['playerMap']['player_:BotAlly:']['tier'] == '电脑'

        class SI:
            def __init__(self, **kw): self.__dict__.update(kw)
        detect = ns['detect_ship_subtype']
        assert detect(SI(shortName='PASB017_Montana')) == 'Battleship'
        assert detect(SI(shortName='Montana', name='PJSD012_Shimakaze')) == 'Destroyer'
        assert detect(SI(name='F. Sherman')) is None

        class MockKeyEv:
            def __init__(self, key, down=True, rep=False):
                self.key, self._down, self._rep = key, down, rep
            def isKeyDown(self): return self._down
            def isRepeatedEvent(self): return self._rep

        # Middle mouse (258) & grave (41) & Esc (1)
        handlers['key'](MockKeyEv(258, True, False))
        assert updates[-1][2]['heldKey'] == 258
        handlers['key'](MockKeyEv(258, False, False))
        assert updates[-1][2]['heldKey'] == 0
        handlers['key'](MockKeyEv(41, True, False))
        handlers['key'](MockKeyEv(1, True, False))
        assert updates[-1][2] == {'heldKey': 0, 'heldKeys': [], 'seq': 4, 'escSeq': 1}
        handlers['quit']()
        assert updates[-2] == ('delete', 42) and updates[-1] == ('delete', 43)

        # Next battle sharing only a division mate: the previous snapshot must be rejected
        live_roster[:] = [('PlayerSelf', 'Battleship'), ('AllyMate', 'Cruiser')] + [('New%d' % i, 'Destroyer') for i in range(10)]
        handlers['shown']()
        prev_len = len(scheduled)
        scheduled[-1][2]()
        assert len(scheduled) == prev_len + 1, 'Stale previous-match snapshot was accepted via division mate!'
        # Live roster not ready yet: the previous battle's settled match must still be rejected
        battle_stats.write_snapshot(snap_xml, res1)
        live_roster[:] = []
        prev_u = len(updates)
        scheduled[-1][2]()
        assert len(updates) == prev_u, 'Stale settled match shown while live roster was empty!'
        handlers['quit']()
    print('[OK] Main.py mock SDK lifecycle, middle-mouse/grave/Esc hotkeys & zero-idle polling verified')


def verify_companion_and_bat():
    for py_file in ('battle_stats.py', 'companion_daemon.py'):
        py_compile.compile(str(ROOT / py_file), doraise=True)
    for bat_name in ('启动战绩同步.bat', '1-Install.bat', '2-Uninstall.bat'):
        bat_bytes = (ROOT / bat_name).read_bytes()
        assert bat_bytes.isascii(), f'{bat_name} must be pure ASCII'
        assert b'\r\n' in bat_bytes and b'\n' not in bat_bytes.replace(b'\r\n', b''), f'{bat_name} must use strict CRLF'
    print('[OK] companion_daemon.py & pure-ASCII CRLF .bat launchers verified')


if __name__ == '__main__':
    verify_blueprint()
    schema, stored_keys = verify_schema()
    verify_unbound(schema, stored_keys)
    verify_battle_stats_and_main()
    verify_companion_and_bat()
    print('ALL CHECKS PASSED!')
