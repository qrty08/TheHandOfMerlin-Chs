"""
Extract & merge the complete localization corpus for The Hand of Merlin.

Sources merged (in priority order):
  1. Content/Merlin/50_679085_00_All.gro -> Content/Merlin/Locales/enu/translation_All.txt (latest patch)
  2. Content/Merlin/00_All.gro           -> Content/Merlin/Locales/enu/translation_All.txt (base fallback)
  3. Bin/x64/Merlin.exe                  -> ETRS=<Key>=<Default>
  4. 00_All.gro & 50_679085_00_All.gro   -> binary DTRS & TTRS resource strings

Outputs:
  - ChsMod/corpus/master_enu.json        (full merged dictionary with tier & metadata)
  - ChsMod/corpus/chunks/<tier>_<nn>.json (translation-ready chunks for Merlin tiers 1-3)
  - ChsMod/corpus/stats.txt              (summary report)
"""
import json
import os
import re
import struct
import zipfile
from collections import Counter, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
GRO_BASE = os.path.join(ROOT, 'Content', 'Merlin', '00_All.gro')
GRO_PATCH = os.path.join(ROOT, 'Content', 'Merlin', '50_679085_00_All.gro')
EXE_PATH = os.path.join(ROOT, 'Bin', 'x64', 'Merlin.exe')
OUT_DIR = os.path.join(ROOT, 'ChsMod', 'corpus')
CHUNK_DIR = os.path.join(OUT_DIR, 'chunks')

TAG_RE = re.compile(r'<[^>]+>')
PH_RE = re.compile(r'(?:%\d+|\{[A-Za-z0-9_.:+-]+\}|\\n)')


def parse_translation_txt(raw_bytes):
    text = raw_bytes.decode('utf-8-sig')
    lines = text.splitlines()
    entries = {}
    if not lines:
        return entries
    start = 1 if lines[0].strip().isdigit() else 0
    for line in lines[start:]:
        if '=' not in line:
            continue
        k, v = line.split('=', 1)
        if not k or k == '%1':  # drop bogus %1=%2 header entry
            continue
        entries[k] = v
    return entries


def extract_exe_etrs(exe_path):
    with open(exe_path, 'rb') as f:
        data = f.read()
    # Pattern: ETRS=<Key>=<Default>\0
    out = {}
    for m in re.finditer(rb'ETRS=([A-Za-z0-9_.\-/]+)=([^\x00]{1,4000})\x00', data):
        try:
            k = m.group(1).decode('ascii')
            v = m.group(2).decode('utf-8')
        except UnicodeDecodeError:
            continue
        if k and k not in out:
            out[k] = v
    return out


def extract_gro_dtrs(gro_path):
    out = {}
    with zipfile.ZipFile(gro_path) as z:
        for name in z.namelist():
            if not name.endswith(('.rsc', '.wld', '.nfo', '.ep', '.tss', '.dat')):
                continue
            info = z.getinfo(name)
            if info.file_size > 10_000_000:
                continue
            b = z.read(name)
            if b'DTRS' not in b:
                continue
            pos = 0
            while True:
                i = b.find(b'DTRS', pos)
                if i == -1:
                    break
                pos = i + 4
                if i + 8 > len(b):
                    break
                klen = struct.unpack_from('<I', b, i + 4)[0]
                if 2 <= klen <= 200 and i + 8 + klen + 4 <= len(b):
                    kbytes = b[i + 8:i + 8 + klen]
                    if all(0x21 <= c < 0x7f for c in kbytes):
                        vlen = struct.unpack_from('<I', b, i + 8 + klen)[0]
                        if 0 < vlen <= 8000 and i + 12 + klen + vlen <= len(b):
                            vbytes = b[i + 12 + klen:i + 12 + klen + vlen]
                            try:
                                k = kbytes.decode('ascii')
                                v = vbytes.decode('utf-8')
                                if k.startswith(('HOM.', 'HoM.', 'NodeTooltip.', 'Menu.', 'Version.')) and 'DontTranslate' not in k:
                                    v_esc = v.replace('\r\n', '\\n').replace('\n', '\\n')
                                    if k not in out:
                                        out[k] = v_esc
                            except UnicodeDecodeError:
                                pass
    return out


def classify_tier(key, val):
    kl = key.lower()
    if 'donttranslate' in kl or key.startswith(('Editor.', 'SeriousEditor.', 'Tool.', 'Test.', 'Debug.', 'Dev.')):
        return 'tier4_legacy_engine'

    # NodeTooltip.* is Merlin overworld UI
    if key.startswith('NodeTooltip.'):
        return 'tier1_ui'

    # Non-HOM/HoM keys: keep Merlin-relevant Menu/Version/Input/Error/Common keys in tier1, rest in tier4
    if not kl.startswith('hom.'):
        merlin_core_prefixes = (
            'Menu.', 'Version.', 'Controls.', 'Input.', 'Options.', 'Audio.', 'Graphics.',
            'Confirm.', 'Dialog.', 'Save.', 'Load.', 'Loading.', 'Common.', 'Message.', 'Error.',
            'Steam.', 'Workshop.', 'Gamepad.', 'Key.', 'Mouse.',
        )
        # Filter out obvious Serious Sam / Talos Principle strings
        legacy_keywords = (
            'sam', 'talos', 'mental', 'netricsa', 'kleer', 'sirian', 'egypt', 'babilon',
            'babylon', 'elohim', 'sigil', 'tetromino', 'vr', 'splitscreen', 'deathmatch',
            'coop', 'co-op', 'frag', 'rocket', 'minigun', 'cannon', 'chainsaw', 'sniper',
            'shotgun', 'c4', 'lasergun', 'devastator', 'gnaar', 'kamikaze', 'biomechanoid',
            'werebull', 'arachnoid', 'khnum', 'alcor', 'croteam_vr', 'headset', 'vive', 'oculus',
            'leaderboard', 'versus', 'beast', 'survival', 'multiplayer', 'server', 'lobby_mp',
            'join game', 'host game', 'vote kick', 'ban player', 'ping', 'spectator',
        )
        vl = val.lower()
        if any(kw in kl or kw in vl for kw in legacy_keywords):
            return 'tier4_legacy_engine'
        if key.startswith(merlin_core_prefixes):
            return 'tier1_ui'
        return 'tier4_legacy_engine'

    # HOM.* classification
    parts = key.split('.')
    sub = parts[1] if len(parts) > 1 else ''
    subl = sub.lower()

    # Tier 3: Narrative / Encounters / Events / Dialogue / Story / Lore / Cutscenes
    story_subs = (
        'encounter', 'encounters', 'event', 'events', 'story', 'dialogue', 'dialog',
        'cutscene', 'intro', 'outro', 'lore', 'codexlore', 'quest', 'quests',
        'conversation', 'narrative', 'epilogue', 'prologue', 'choice', 'choices',
        'node', 'nodes', 'zone', 'zones', 'region', 'regions', 'world', 'biomes',
        'vo', 'voiceover', 'subtitles', 'subtitle', 'banter', 'quote', 'quotes',
        'chronicle', 'chronicles', 'journal', 'ending', 'endings', 'act',
    )
    if any(subl == s or subl.startswith(s) for s in story_subs) or '.encounter' in kl or '.dialogue' in kl or '.choice' in kl or '.outcome' in kl or '.intro' in kl or '.outro' in kl or 'story' in kl:
        return 'tier3_story'

    # Tier 2: Gameplay mechanics (Skills, Spells, Relics, Units, Enemies, Heroes, Items, Modifiers, Feats, Codex)
    gameplay_subs = (
        'skill', 'skills', 'spell', 'spells', 'ability', 'abilities', 'relic', 'relics',
        'item', 'items', 'hero', 'heroes', 'unit', 'units', 'enemy', 'enemies', 'boss',
        'status', 'statuseffect', 'effect', 'effects', 'buff', 'debuff', 'modifier', 'modifiers',
        'core', 'cores', 'guardian', 'feat', 'feats', 'achievement', 'achievements',
        'codex', 'trait', 'traits', 'perk', 'perks', 'upgrade', 'upgrades', 'weapon',
        'armor', 'shield', 'damage', 'stat', 'stats', 'class', 'classes', 'faction',
        'difficulty', 'mutator', 'skirmish', 'shop', 'merchant', 'tavern', 'shrine',
        'talent', 'passive', 'active', 'tooltip', 'itemtooltip', 'abilitytooltip',
        'spelltooltip', 'relictooltip', 'hint', 'hints', 'tutorial', 'tutorials',
    )
    if any(subl == s or subl.startswith(s) for s in gameplay_subs):
        return 'tier2_gameplay'

    # Tier 1: Core UI (DefaultLobby, Menu, HUD, LobbyFooter, Message, Combat UI, MapState, PastRuns, ScoreView, Options, etc.)
    return 'tier1_ui'


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(CHUNK_DIR, exist_ok=True)

    merged = {}
    sources = {}

    with zipfile.ZipFile(GRO_BASE) as z:
        base_map = parse_translation_txt(z.read('Content/Merlin/Locales/enu/translation_All.txt'))
    for k, v in base_map.items():
        merged[k] = v
        sources[k] = '00_All.gro'

    with zipfile.ZipFile(GRO_PATCH) as z:
        patch_map = parse_translation_txt(z.read('Content/Merlin/Locales/enu/translation_All.txt'))
    for k, v in patch_map.items():
        merged[k] = v
        sources[k] = '50_679085_00_All.gro'

    etrs_map = extract_exe_etrs(EXE_PATH)
    added_etrs = 0
    for k, v in etrs_map.items():
        if k not in merged:
            merged[k] = v
            sources[k] = 'Merlin.exe:ETRS'
            added_etrs += 1

    added_dtrs = 0
    for label, gro in [('00_All.gro:DTRS', GRO_BASE), ('50_679085_00_All.gro:DTRS', GRO_PATCH)]:
        dtrs_map = extract_gro_dtrs(gro)
        for k, v in dtrs_map.items():
            if k not in merged:
                merged[k] = v
                sources[k] = label
                added_dtrs += 1

    master = {}
    tier_counts = Counter()
    tier_words = Counter()
    hom_prefix_counts = Counter()

    for k in sorted(merged.keys()):
        v = merged[k]
        tier = classify_tier(k, v)
        parts = k.split('.')
        prefix = '.'.join(parts[:2]) if len(parts) >= 2 else parts[0]
        master[k] = {
            'en': v,
            'tier': tier,
            'prefix': prefix,
            'source': sources[k],
            'tags': TAG_RE.findall(v),
            'placeholders': PH_RE.findall(v),
        }
        tier_counts[tier] += 1
        tier_words[tier] += len(v.split())
        if k.startswith('HOM.'):
            hom_prefix_counts[(tier, prefix)] += 1

    with open(os.path.join(OUT_DIR, 'master_enu.json'), 'w', encoding='utf-8') as f:
        json.dump(master, f, ensure_ascii=False, indent=2)

    # Clear old chunks & emit clean translation chunks for tiers 1-3
    for fn in os.listdir(CHUNK_DIR):
        if fn.endswith('.json'):
            os.remove(os.path.join(CHUNK_DIR, fn))

    chunk_summary = []
    for tier in ('tier1_ui', 'tier2_gameplay', 'tier3_story'):
        items = [(k, master[k]['en']) for k in sorted(master.keys()) if master[k]['tier'] == tier]
        # Chunk by ~200 entries or ~35KB English text so each chunk fits cleanly in translation workflows
        cur = {}
        cur_chars = 0
        idx = 1
        for k, v in items:
            if cur and (len(cur) >= 200 or cur_chars + len(v) > 35000):
                cname = f'{tier}_{idx:02d}.json'
                with open(os.path.join(CHUNK_DIR, cname), 'w', encoding='utf-8') as f:
                    json.dump(cur, f, ensure_ascii=False, indent=2)
                chunk_summary.append((cname, len(cur), cur_chars))
                cur = {}
                cur_chars = 0
                idx += 1
            cur[k] = v
            cur_chars += len(v)
        if cur:
            cname = f'{tier}_{idx:02d}.json'
            with open(os.path.join(CHUNK_DIR, cname), 'w', encoding='utf-8') as f:
                json.dump(cur, f, ensure_ascii=False, indent=2)
            chunk_summary.append((cname, len(cur), cur_chars))

    report_lines = [
        '=== The Hand of Merlin Full Text Corpus Report ===',
        f'Total merged entries: {len(master):,}',
        f'  From 50_679085_00_All.gro: {len(patch_map):,}',
        f'  Added from Merlin.exe ETRS: {added_etrs}',
        f'  Added from GRO DTRS:        {added_dtrs}',
        '',
        '=== Breakdown by Tier ===',
    ]
    for tier in ('tier1_ui', 'tier2_gameplay', 'tier3_story', 'tier4_legacy_engine'):
        report_lines.append(f'  {tier:22s}: {tier_counts[tier]:6,d} keys  ({tier_words[tier]:8,d} words)')
    report_lines.append('')
    report_lines.append('=== Top HOM.* Prefixes ===')
    for (tier, pref), cnt in hom_prefix_counts.most_common(45):
        report_lines.append(f'  [{tier:14s}] {pref:35s}: {cnt:5d}')
    report_lines.append('')
    report_lines.append(f'=== Generated Translation Chunks ({len(chunk_summary)} files in ChsMod/corpus/chunks/) ===')
    for cname, cnt, chars in chunk_summary:
        report_lines.append(f'  {cname:24s}: {cnt:4d} keys ({chars:6,d} chars)')

    report = '\n'.join(report_lines) + '\n'
    with open(os.path.join(OUT_DIR, 'stats.txt'), 'w', encoding='utf-8') as f:
        f.write(report)
    print(report)


if __name__ == '__main__':
    main()
