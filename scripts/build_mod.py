"""
Compile, validate, install, and package the Simplified Chinese Mod for The Hand of Merlin.

Reads:
  - ChsMod/corpus/master_enu.json
  - ChsMod/translations/*.json   (supports key->zh dicts and optional __by_text__ en->zh dicts)
  - ChsMod/proxy/msimg32.dll     (5 KB runtime 3-byte IsPrintableWChar hotfix)
  - ChsMod/custom_fonts/*.fnt    (optional custom signed fonts, if built via build_fonts.py)

Validates:
  - XML/markup tags (<special>, <buff>, <br/>, <img .../>, etc.) match English source
  - Format placeholders (%1, %2, {Damage}, etc.) match English source
  - No raw newlines inside single-line Key=Value entries
  - Glyph coverage against official 00_All.gro FallbackChs.fnt (warns on any uncovered char)

Outputs:
  - Installs directly into game directory:
      Content/Merlin/Scripts/Startup/00_Chs.lua
      Content/Merlin/Locales/chs/Language.nfo
      Content/Merlin/Locales/chs/translation_All.txt
      Bin/x64/msimg32.dll
  - Packages distributables in ChsMod/dist/:
      ChsMod/dist/zzMerlinChs.gro                (Steam Workshop / Moddable .gro package)
      ChsMod/dist/TheHandOfMerlin_ChsMod.zip     (Full retail + Workshop install bundle)
"""
import argparse
import glob
import json
import os
import re
import shutil
import struct
import sys
import zipfile
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
MOD_DIR = os.path.join(ROOT, 'ChsMod')
MASTER_JSON = os.path.join(MOD_DIR, 'corpus', 'master_enu.json')
TRANS_DIR = os.path.join(MOD_DIR, 'translations')
PROXY_DLL = os.path.join(MOD_DIR, 'proxy', 'msimg32.dll')
CUSTOM_FONTS_DIR = os.path.join(MOD_DIR, 'custom_fonts')
DIST_DIR = os.path.join(MOD_DIR, 'dist')
GRO_BASE = os.path.join(ROOT, 'Content', 'Merlin', '00_All.gro')

TAG_RE = re.compile(r'<[^>]+>')
PH_RE = re.compile(r'(?:%\d+|\{[A-Za-z0-9_.:+-]+\})')

LANGUAGE_NFO = (
    'NATIVE_NAME="简体中文"\r\n'
    'TRANSLATED_NAME="简体中文"\r\n'
)

STARTUP_LUA = (
    '-- The Hand of Merlin Simplified Chinese Localization Mod\n'
    'strSetCurrentLocale("chs");\n'
)


def load_fallback_chs_codepoints():
    """Return set of BMP codepoints covered by official 00_All.gro FallbackChs.fnt."""
    if not os.path.isfile(GRO_BASE):
        return None
    with zipfile.ZipFile(GRO_BASE) as z:
        b = z.read('Content/Merlin/Locales/enu/Fonts/FallbackChs.fnt')
    pos = 0
    ttf = None
    for _ in range(5):
        i = b.find(b'SSAR', pos)
        if i == -1:
            break
        cnt = struct.unpack_from('<I', b, i + 4)[0]
        if cnt > 100000:
            ttf = b[i + 8:i + 8 + cnt]
            break
        pos = i + 4
    if not ttf:
        return None
    covered = set()
    num_tables = struct.unpack_from('>H', ttf, 4)[0]
    for k in range(num_tables):
        tag, cs, off, length = struct.unpack_from('>4sIII', ttf, 12 + k * 16)
        if tag == b'cmap':
            ver, nsub = struct.unpack_from('>HH', ttf, off)
            for j in range(nsub):
                pid, eid, soff = struct.unpack_from('>HHI', ttf, off + 4 + j * 8)
                fmt = struct.unpack_from('>H', ttf, off + soff)[0]
                if fmt == 4 and pid == 3 and eid == 1:
                    base = off + soff
                    segCount = struct.unpack_from('>H', ttf, base + 6)[0] // 2
                    endCodes = struct.unpack_from(f'>{segCount}H', ttf, base + 14)
                    startCodes = struct.unpack_from(f'>{segCount}H', ttf, base + 16 + segCount * 2)
                    for s in range(segCount):
                        if startCodes[s] == 0xFFFF:
                            continue
                        for cp in range(startCodes[s], endCodes[s] + 1):
                            covered.add(cp)
                    return covered
    return None


def validate_entry(key, en, zh, covered_cps=None):
    errors = []
    if '\n' in zh or '\r' in zh:
        errors.append('contains raw newline (use \\n literal)')
    en_tags = Counter(TAG_RE.findall(en))
    zh_tags = Counter(TAG_RE.findall(zh))
    if en_tags != zh_tags:
        errors.append(f'tag mismatch: en={dict(en_tags)} zh={dict(zh_tags)}')
    en_ph = Counter(PH_RE.findall(en))
    zh_ph = Counter(PH_RE.findall(zh))
    if en_ph != zh_ph:
        errors.append(f'placeholder mismatch: en={dict(en_ph)} zh={dict(zh_ph)}')
    if covered_cps is not None:
        missing = sorted({ch for ch in zh if ord(ch) >= 0x2000 and ord(ch) not in covered_cps})
        if missing:
            errors.append(f'uncovered glyphs in FallbackChs.fnt: {"".join(missing)}')
    return errors


def load_translations():
    by_key = {}
    by_text = {}
    os.makedirs(TRANS_DIR, exist_ok=True)
    for path in sorted(glob.glob(os.path.join(TRANS_DIR, '*.json'))):
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            continue
        if '__by_text__' in data and isinstance(data['__by_text__'], dict):
            for en, zh in data['__by_text__'].items():
                if isinstance(zh, str) and zh.strip():
                    by_text[en] = zh
        for k, v in data.items():
            if k.startswith('__') or not isinstance(v, str) or not v.strip():
                continue
            by_key[k] = v
    return by_key, by_text


def main():
    ap = argparse.ArgumentParser(description='Compile, validate, install, and package The Hand of Merlin Chinese Mod')
    ap.add_argument('--no-install', action='store_true', help='Only build dist/ without installing to game folder')
    ap.add_argument('--include-custom-fonts', action='store_true', help='Include ChsMod/custom_fonts/*.fnt in .gro')
    ap.add_argument('--strict', action='store_true', help='Abort on any validation error (default: fall back to English for invalid entries)')
    args = ap.parse_args()

    if not os.path.isfile(MASTER_JSON):
        sys.exit(f'ERROR: {MASTER_JSON} not found. Run ChsMod/extract_corpus.py first.')

    with open(MASTER_JSON, 'r', encoding='utf-8') as f:
        master = json.load(f)

    by_key, by_text = load_translations()
    covered_cps = load_fallback_chs_codepoints()

    compiled = {}
    tier_total = Counter()
    tier_done = Counter()
    validation_errors = []

    for k, meta in master.items():
        en = meta['en']
        tier = meta['tier']
        tier_total[tier] += 1

        zh = by_key.get(k) or by_text.get(en)
        if zh is not None:
            zh_clean = zh.replace('\r\n', '\\n').replace('\n', '\\n')
            errs = validate_entry(k, en, zh_clean, covered_cps)
            if errs:
                validation_errors.append((k, errs))
                if not args.strict:
                    compiled[k] = en
                    continue
            compiled[k] = zh_clean
            tier_done[tier] += 1
        else:
            compiled[k] = en

    if validation_errors:
        print(f'[WARN] {len(validation_errors)} validation issue(s):')
        for k, errs in validation_errors[:25]:
            print(f'  {k}: {"; ".join(errs)}')
        if args.strict:
            sys.exit('Aborting due to --strict validation failure.')

    # Build translation_All.txt (UTF-8 BOM, CRLF, exact count on line 1)
    sorted_keys = sorted(compiled.keys())
    lines = [str(len(sorted_keys))]
    for k in sorted_keys:
        lines.append(f'{k}={compiled[k]}')
    trans_bytes = b'\xef\xbb\xbf' + ('\r\n'.join(lines) + '\r\n').encode('utf-8')
    nfo_bytes = b'\xef\xbb\xbf' + LANGUAGE_NFO.encode('utf-8')
    lua_bytes = STARTUP_LUA.encode('utf-8')

    # Print progress summary
    print('=== Build Summary ===')
    print(f'Total entries written to translation_All.txt: {len(sorted_keys):,}')
    for t in ('tier1_ui', 'tier2_gameplay', 'tier3_story', 'tier4_legacy_engine'):
        tot = tier_total[t]
        done = tier_done[t]
        pct = (100.0 * done / tot) if tot else 0.0
        print(f'  {t:22s}: {done:6,d} / {tot:6,d} ({pct:5.1f}%)')

    # 1. Install into live game directory (zero modification to official files)
    if not args.no_install:
        dst_lua = os.path.join(ROOT, 'Content', 'Merlin', 'Scripts', 'Startup', '00_Chs.lua')
        dst_nfo = os.path.join(ROOT, 'Content', 'Merlin', 'Locales', 'chs', 'Language.nfo')
        dst_txt = os.path.join(ROOT, 'Content', 'Merlin', 'Locales', 'chs', 'translation_All.txt')
        dst_dll = os.path.join(ROOT, 'Bin', 'x64', 'msimg32.dll')

        for p, content in [(dst_lua, lua_bytes), (dst_nfo, nfo_bytes), (dst_txt, trans_bytes)]:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, 'wb') as f:
                f.write(content)
        if os.path.isfile(PROXY_DLL):
            shutil.copy2(PROXY_DLL, dst_dll)
        print(f'Installed live files into game directory ({len(trans_bytes):,} bytes translation_All.txt).')

    # 2. Package distributables in ChsMod/dist/
    os.makedirs(DIST_DIR, exist_ok=True)
    gro_path = os.path.join(DIST_DIR, 'zzMerlinChs.gro')
    with zipfile.ZipFile(gro_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr('Content/Merlin/Scripts/Startup/00_Chs.lua', lua_bytes)
        z.writestr('Content/Merlin/Locales/chs/Language.nfo', nfo_bytes)
        z.writestr('Content/Merlin/Locales/chs/translation_All.txt', trans_bytes)
        if args.include_custom_fonts and os.path.isdir(CUSTOM_FONTS_DIR):
            for fn in sorted(os.listdir(CUSTOM_FONTS_DIR)):
                if fn.endswith('.fnt'):
                    z.write(os.path.join(CUSTOM_FONTS_DIR, fn), f'Content/Merlin/Fonts/{fn}')

    readme = (
        'The Hand of Merlin (梅林之手) 简体中文汉化补丁 / Mod 安装说明\r\n'
        '==============================================================\r\n\r\n'
        '【推荐方式：正版直装（完全保留 Steam 成就，不修改任何原版文件）】\r\n'
        '将本压缩包内以下 4 个文件解压覆盖到游戏根目录（与 Bin\\、Content\\ 同级）：\r\n'
        '  1. Bin\\x64\\msimg32.dll\r\n'
        '     （仅 5 KB 的透明代理 DLL，在内存中修复引擎 IsPrintableWChar 拦截 CJK 字符的 3 字节缺陷）\r\n'
        '  2. Content\\Merlin\\Scripts\\Startup\\00_Chs.lua\r\n'
        '  3. Content\\Merlin\\Locales\\chs\\Language.nfo\r\n'
        '  4. Content\\Merlin\\Locales\\chs\\translation_All.txt\r\n'
        '之后直接通过 Steam 正常启动游戏即可（无需切换 Moddable 版本）。\r\n\r\n'
        '【卸载方法】\r\n'
        '删除上述 4 个新增文件即可 100% 恢复原版。\r\n\r\n'
        '【Steam 创意工坊打包说明】\r\n'
        '包内附带 zzMerlinChs.gro（含脚本与中文词库），可用于 SeriousEditor 发布创意工坊。\r\n'
        '注意：因原版引擎 CFormattedText::Layout 的 IsPrintableWChar 写死了 U+2000..U+206F 白名单，\r\n'
        '无论正版还是创意工坊模式，均需配合 Bin\\x64\\msimg32.dll 才能正常显示全部中文界面。\r\n'
    ).encode('utf-8-sig')

    zip_path = os.path.join(DIST_DIR, 'TheHandOfMerlin_ChsMod.zip')
    with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr('README_安装说明.txt', readme)
        if os.path.isfile(PROXY_DLL):
            z.write(PROXY_DLL, 'Bin/x64/msimg32.dll')
        z.writestr('Content/Merlin/Scripts/Startup/00_Chs.lua', lua_bytes)
        z.writestr('Content/Merlin/Locales/chs/Language.nfo', nfo_bytes)
        z.writestr('Content/Merlin/Locales/chs/translation_All.txt', trans_bytes)
        z.write(gro_path, 'Workshop_Optional/zzMerlinChs.gro')

    print(f'Packaged Workshop .gro -> {gro_path} ({os.path.getsize(gro_path):,} bytes)')
    print(f'Packaged Release  .zip -> {zip_path} ({os.path.getsize(zip_path):,} bytes)')


if __name__ == '__main__':
    main()
