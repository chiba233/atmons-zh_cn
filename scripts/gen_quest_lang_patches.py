#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# atmons-zh_cn — All the Mons 简体中文汉化补丁
# Copyright (C) 2026 星野夢華 (Hoshino Yumeka)
# SPDX-License-Identifier: GPL-3.0-or-later
"""任务书语言：把本包的覆盖打进 ATM 的章节文件，按原文件名出货。

`ftbquestslangsplitter` 1.0.5 的合并顺序不是文件名字母序：

    // lang/<locale>/ 这一层
    Files.list(dir).sorted(Comparator.comparingInt(p -> isDirectory(p) ? 1 : 0))
    // chapters/ 里面
    Files.list(chapters).forEach(...)            // ← 没有排序

第一层只保证文件排在目录前面，第二层不排序。`Files.list` 不保证顺序：NTFS / APFS 按名字返回，
ext4 按哈希序返回，所以同一个键在两个文件里时，Linux 上哪份生效是随机的，zz_ 前缀不起作用。

本包 1249 条覆盖里有 923 条与 ATM 自带的中文同键（分布在 62 个章节文件）。在服务器或客户端
第一次启动之前装包，两批文件都未合并，会有随机一批覆盖退回上游原文。启动过一次再装包看不到
这个问题：ATM 的文件已改名成 `.snbt_merged`。

所以一个键只放在一份文件里：把覆盖打进上游的章节文件，用原文件名出货，安装时覆盖 ATM 的同名文件。

  - 全新实例：上游那份被替换，目录里只有一份，直接生效。
  - 启动过的实例：上游那份是 `.snbt_merged`（不再读取），本包这份是唯一未合并的，后合并的生效。

上游没有的键（在任何上游文件里都找不到）放在 `chapters/hanhua_additions.snbt`，不与任何文件同键。

## 上游不带中文时，底本取上游的 en_us

底本一律取上游自己的字节：上游自带 zh_cn 时取它，没有时取 en_us。本包所在的整合包自带十种语言，
没有 zh_cn，走的是后一种。

底本决定「有哪些键、哪个文件持有它」。取上游的，这两件事就始终跟着上游走：上游加一章、挪一个键，
出货文件如实反映，键对不上时下面那几项自检会报出来。

取英文当底本，出货的是完整文件：有中文的填中文，没中文的留英文，没译到的键不会从文件里消失。

代价是「漏译一条」和「有意不译一条」在产物里看起来一样，上游新加的键会静默出现在玩家面前。所以每个
没被覆盖的键都要连同理由登记在 `versions/<版本>/quest_untranslated.json`，有差额就失败（见
load_untranslated）。

此时 `src/config/…/lang/zh_cn/` 是覆盖（优先级见 collect_delta），叠在英文底本上，不参与决定有哪些键。

走这条路之前要有正面证据证明上游确实不带 zh_cn：任务书 lang 目录在，且至少有一种别的语言。
上游开始自带中文任务书时这里会失败，底本要换回 zh_cn，`src/` 那边也要改回真正的 delta 形态。

用原文件名出货时必须写整份文件：只写本包那几条会覆盖掉上游同名文件的全部内容（只有 2 个键的
aether.snbt 覆盖过上游 167 个键）。所以写出的是「上游全文 + 本包覆盖」。

用法:
    python3 scripts/gen_quest_lang_patches.py <上游目录> <出货树> [整合包版本]
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths import ROOT                                              # noqa: E402

LANG = 'config/ftbquests/quests/lang/zh_cn'
DELTA_PREFIX = 'zz_hanhua_'
ADDITIONS = 'chapters/hanhua_additions.snbt'
# 上游文件的缩进不统一（同一个 chapters/ 里有 tab 也有 4 空格），所以按「行首空白 + 键 + 冒号」
# 匹配，缩进原样保留，只换值，不改排版。
KEY = re.compile(r'^[\t ]+([A-Za-z0-9_.]+):')


class SnbtShapeError(Exception):
    """delta 文件的块结构损坏。

    单独定义异常，让 check.py 复用同一个解析器：生成阶段遇到它就退出，校验阶段把它变成一条带规则号
    的报错继续检查。两份解析器结论不同时会漏判：按行 sort 把多行数组打散成 513 个游离的 `""`，
    按行正则匹配不上就放过。
    """


def blocks(path):
    """把一个 .snbt 语言文件切成 [(键, 该键占的原始行)]，多行数组整块保留。"""
    lines = path.read_text(encoding='utf-8').split('\n')
    if not (lines and lines[0] == '{' and lines[-2:] == ['}', '']):
        raise SnbtShapeError('%s 不是预期的 snbt 语言文件（首行 { 尾行 }）' % path)
    body, out, i = lines[1:-2], [], 0
    while i < len(body):
        if not body[i].strip():          # 空行归给上一个键，输出时原样带回去
            if out:
                out[-1][1].append(body[i])
                i += 1
                continue
            raise SnbtShapeError('%s 开头就是空行' % path)
        m = KEY.match(body[i])
        if not m:
            raise SnbtShapeError('%s 第 %d 行不属于任何键: %r'
                                 % (path, i + 2, body[i][:60]))
        blk = [body[i]]
        if body[i].rstrip().endswith('['):          # 多行数组：吃到单独的 ]
            start = i
            i += 1
            while i < len(body) and body[i].strip() != ']':
                blk.append(body[i])
                i += 1
            if i >= len(body):
                # 数组到文件尾都没闭合，报出是哪个键
                raise SnbtShapeError('%s 第 %d 行的键 %s 起了个多行数组，直到文件尾都没闭合'
                                     % (path, start + 2, m.group(1)))
            blk.append(body[i])
        i += 1
        out.append((m.group(1), blk))
    return out


def write(path, pairs):
    path.parent.mkdir(parents=True, exist_ok=True)
    body = '\n'.join('\n'.join(b) for _, b in pairs)
    path.write_text('{\n' + body + '\n}\n', encoding='utf-8')


def collect_delta(tree, mc):
    """本包的覆盖：出货树里的 zz_hanhua_*.snbt，外加该版专属覆盖（优先级最高）。

    源文件名与上游章节名**无关**，出货时一律发成 {} 空壳，内容按键并进上游那份
    章节文件。上游拆章、改名、删章因此都碰不到源文件——这一层正是本仓库从
    atm10 fork 过来要带的东西，别再以「本包上游不带 zh_cn 所以用不上」拿掉它
    （8d9495c 拿掉过一次，1.3.0 一进来就无解）。
    """
    srcs = sorted((tree / LANG).rglob(DELTA_PREFIX + '*.snbt'))
    if not srcs:
        raise SystemExit('❌ 出货树里一个 %s*.snbt 都没有，先运行 assemble.py' % DELTA_PREFIX)
    ver = ROOT / 'versions' / str(mc) / 'quest_overrides.snbt' if mc else None
    delta, owner = {}, {}
    for p in srcs + ([ver] if ver and ver.is_file() else []):
        per_version = ver is not None and p == ver
        for k, blk in blocks(p):
            if k in delta and not per_version:
                # 两个 delta 文件定义同一个键，又会依赖合并顺序，check.py 也检查这一条
                raise SystemExit('❌ 覆盖键 %s 在 %s 与 %s 里都定义了' % (k, owner[k], p.name))
            delta[k], owner[k] = blk, p.name
    return srcs, delta, ver


def load_untranslated(version, home, delta):
    """读该版的「有意不译」登记表，返回 (登记的键集合, 表的路径)。

    底本取上游 en_us 时，没被覆盖的键原样出英文，谁都不会报错——1.3.0 拆出
    creative 章、又给一条任务补了 title，两个新键因此在游戏里显示英文，是靠
    截图才发现的。所以「不译」必须是逐条登记过的决定，而不是漏掉的结果。

    登记只认写死的键名，不认通配：通配会把上游**以后**新加的同类键一起放过，
    那就又变回静默跳过了。
    """
    p = ROOT / 'versions' / str(version) / 'quest_untranslated.json'
    if not p.is_file():
        raise SystemExit(
            '❌ 找不到 %s。\n'
            '   底本是上游 en_us，没被覆盖的键会原样出英文，哪些键有意不译\n'
            '   必须逐条登记；表不在就等于这道闸没跑。' % p.relative_to(ROOT))
    doc = json.loads(p.read_text(encoding='utf-8'))
    groups = doc.get('groups')
    if not isinstance(groups, dict) or not groups:
        raise SystemExit('❌ %s 里没有 groups' % p.relative_to(ROOT))
    owner = {}
    for name, ent in groups.items():
        ent = ent or {}
        if not str(ent.get('why') or '').strip():
            raise SystemExit(
                '❌ %s 的分组「%s」没写 why。不译是个决定，下一版得有人能判断\n'
                '   这个决定还成不成立——没有理由的登记跟漏掉分不出来。'
                % (p.relative_to(ROOT), name))
        keys = ent.get('keys')
        if not (isinstance(keys, list) and keys and all(isinstance(k, str) for k in keys)):
            raise SystemExit('❌ %s 的分组「%s」的 keys 要是一个非空的键名列表'
                             % (p.relative_to(ROOT), name))
        for k in keys:
            if k in owner:
                raise SystemExit('❌ %s 里 %s 在「%s」与「%s」下登记了两遍'
                                 % (p.relative_to(ROOT), k, owner[k], name))
            if k not in home:
                raise SystemExit(
                    '❌ %s 登记了 %s，但该版底本里没有这个键。\n'
                    '   登记已经过期：上游删了它，把这一条去掉。'
                    % (p.relative_to(ROOT), k))
            if k in delta:
                raise SystemExit(
                    '❌ %s 登记 %s 不译，可本包已经译了它。\n'
                    '   登记已经过期：把这一条去掉，否则下次漏译时这一条会替它挡住闸。'
                    % (p.relative_to(ROOT), k))
            owner[k] = name
    return set(owner), p


def assert_no_upstream_zh(uproot):
    """确认「上游确实不带 zh_cn 任务书」，而不是包没取到 / 路径写错。

    「上游没有 zh_cn」与「压根没取到上游」在代码里长得一模一样，后者静默放过
    就会发出一个把上游中文整个丢掉的包。所以这里要求**正面证明**看到的是一个
    真实的整合包：任务书 lang 目录必须在，且里面至少有一种别的语言。
    """
    lang_root = uproot / LANG.rsplit('/', 1)[0]
    if not lang_root.is_dir():
        raise SystemExit('❌ 上游连 %s 都没有：%s\n'
                         '   多半是整合包没取到或路径写错，不是「上游不带中文」。'
                         % (LANG.rsplit('/', 1)[0], uproot))
    others = sorted(p.name for p in lang_root.iterdir()
                    if p.name != 'zh_cn' and (p.is_dir() or p.suffix == '.snbt'))
    if not others:
        raise SystemExit('❌ 上游 %s 下一种语言都没有：%s\n'
                         '   空目录不能当作「上游不带中文」的证据。'
                         % (LANG.rsplit('/', 1)[0], uproot))
    if (uproot / LANG).exists():
        raise SystemExit(
            '❌ 上游开始自带 zh_cn 任务书了：%s\n'
            '   本包的 src/config/…/lang/zh_cn/ 用的是上游章节名、整份出货，\n'
            '   照这样发下去会把上游那份**整个盖掉**（2026-07 只有 2 个键的\n'
            '   aether.snbt 盖掉上游同名文件 167 个键，就是这个）。\n'
            '   要改回 delta 机制：源文件加 %s 前缀，只留我们要改的键。'
            % (uproot / LANG, DELTA_PREFIX))
    print('   上游不带 zh_cn 任务书（另有 %d 种语言：%s）'
          % (len(others), '、'.join(others[:4])))


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__.strip().splitlines()[-1])
    uproot, tree = Path(sys.argv[1]), Path(sys.argv[2])
    mc = sys.argv[3] if len(sys.argv) > 3 else None

    upstream_dir = uproot / LANG
    base_dir = upstream_dir
    up_files = sorted(base_dir.glob('*.snbt')) + sorted((base_dir / 'chapters').glob('*.snbt'))
    fallback_en = not up_files

    srcs, delta, ver = collect_delta(tree, mc)
    # 树里躺着两个前缀都不带的中文文件 = 「按上游章节名整份出货」的老形态（8d9495c
    # 那一版），会把上游同名文件整个盖掉。delta 模型下不该再有这种文件。
    stray = [p for p in sorted((tree / LANG).rglob('*.snbt'))
             if not p.name.startswith(DELTA_PREFIX)
             and p.name != ADDITIONS.rsplit('/', 1)[-1]]
    if stray:
        raise SystemExit(
            '❌ 出货树里有 %d 份不带 %s 前缀的中文（如 %s）——那是按上游章节名整份\n'
            '   出货的老形态，会把上游同名文件整个盖掉（2026-07 只有 2 个键的\n'
            '   aether.snbt 盖掉上游同名文件 167 个键，就是这个）。\n'
            '   源文件一律带 %s 前缀，与上游章节名脱钩。'
            % (len(stray), DELTA_PREFIX, stray[0].name, DELTA_PREFIX))

    if not up_files:
        # 上游一条中文都没有 → **底本取上游的 en_us**（见本文件顶部）。
        # 不能拿我们自己那棵 zh_cn 当底：那等于把「我们译过什么」当成「有哪些键」，
        # 没译到的键就从出货文件里整个消失了。取英文当底，出去的是一份**完整**文件，
        # 有中文的填中文、没中文的**显式留英文**，缺口也随之变成可数的。
        assert_no_upstream_zh(uproot)
        base_dir = uproot / (LANG.rsplit('/', 1)[0] + '/en_us')
        up_files = sorted(base_dir.glob('*.snbt*')) + sorted((base_dir / 'chapters').glob('*.snbt*'))
        if not up_files:
            raise SystemExit('❌ 上游 %s 下一个 .snbt 都没有——判不了有哪些键' % base_dir)
        print('   底本取上游 en_us（%d 个文件）' % len(up_files))

    up_pairs, home = {}, {}
    for p in up_files:
        # splitter 进过一次游戏后会把 xxx.snbt 改名成 xxx.snbt_merged，而整合包**就是
        # 按 .snbt_merged 发的**。出货必须还原成 .snbt：splitter 的 isValidLangFile
        # 只认 .snbt 结尾，发成 .snbt_merged 等于这份文件永远不会被读。
        rel = p.relative_to(base_dir).as_posix().replace('.snbt_merged', '.snbt')
        up_pairs[rel] = blocks(p)
        for k, _ in up_pairs[rel]:
            if k in home:
                raise SystemExit('❌ 底本自己重键：%s 同时在 %s 与 %s' % (k, home[k], rel))
            home[k] = rel

    # 打补丁：底本全文加本包覆盖，位置不变。
    #
    # 一个覆盖都没命中的底本文件写不写，两种模式不同：
    #   底本是上游 zh_cn：不写。那份中文本来就在玩家那里，原样保留。
    #   底本是上游 en_us：要写。zh_cn 这一侧本来什么都没有，不写的话这些键就没有中文文件持有，
    #     等于把没译到的键从出货里抹掉。写出来才是完整的一份，没译的位置显式留英文。
    placed, touched = set(), []
    for rel, pairs in up_pairs.items():
        hits = [k for k, _ in pairs if k in delta]
        if not hits and not fallback_en:
            continue
        write(tree / LANG / rel, [(k, delta[k] if k in delta else blk) for k, blk in pairs])
        placed.update(hits)
        if hits:
            touched.append((rel, len(hits)))

    # 上游没有的键放进单独一个文件，不与任何文件同键
    extra = sorted(k for k in delta if k not in placed)
    if extra:
        write(tree / LANG / ADDITIONS, [(k, delta[k]) for k in extra])

    # 覆盖已经打进上游文件，delta 文件不能再带键出货，否则同一个键又有两份。安装器只覆盖不删除，
    # 老版本装过的 zz_hanhua_*.snbt 会留在玩家硬盘上，内容没变时 splitter 不改名，仍是未合并状态，
    # 会与新的上游文件争同一个键。所以按原名发一个空文件覆盖它。src/ 有保护清单（只增不删），
    # 这批文件名只会增加，空文件集合覆盖所有发过的文件名。
    for p in srcs:
        p.write_text('{\n}\n', encoding='utf-8')
        # r13 及更早用过 `_<章节名>.snbt` 这个命名，这些文件同样只覆盖不删除、可能未合并、会争键，
        # 而且名字与现在发的不同，不会被 payload 覆盖，所以同样发一个同名空文件。
        legacy = p.with_name('_' + p.name[len(DELTA_PREFIX):])
        if legacy.name != p.name:
            legacy.write_text('{\n}\n', encoding='utf-8')

    # ── 自检 ──────────────────────────────────────────────────────────────
    if len(placed) + len(extra) != len(delta):
        raise SystemExit('❌ 覆盖键 %d 条，落位 %d + %d 条，对不上'
                         % (len(delta), len(placed), len(extra)))
    seen = {}
    for p in sorted((tree / LANG).rglob('*.snbt')):
        rel = p.relative_to(tree / LANG).as_posix()
        got = [k for k, _ in blocks(p)]
        if len(got) != len(set(got)):
            raise SystemExit('❌ %s 内部有重复键' % rel)
        if rel in up_pairs and len(got) != len(up_pairs[rel]):
            raise SystemExit('❌ %s 的键数从 %d 变成了 %d，底本内容丢失了'
                             % (rel, len(up_pairs[rel]), len(got)))
        for k in got:
            if k in seen:
                raise SystemExit('❌ 出货树里 %s 同时出现在 %s 与 %s（又回到靠顺序了）'
                                 % (k, seen[k], rel))
            seen[k] = rel
    for k in delta:
        if k not in seen:
            raise SystemExit('❌ 覆盖键 %s 没出现在出货树里' % k)

    # 底本是英文时，没被覆盖的键就原样出英文。漏一条和有意不译一条，在产物里
    # 长得一模一样，所以后者必须逐条登记过，差额一律红。
    registered = set()
    if fallback_en:
        if not mc:
            raise SystemExit(
                '❌ 没传整合包版本，就找不到该版的 quest_untranslated.json——\n'
                '   少一个参数等于把整张登记表悄悄作废。')
        registered, regp = load_untranslated(mc, home, delta)
        stray = sorted(k for k in home if k not in delta and k not in registered)
        if stray:
            raise SystemExit(
                '❌ 上游有 %d 个键既没译、也没登记为不译（如 %s，在 %s）。\n'
                '   要么补译，要么连同 why 一起登记进 %s。\n'
                '   不管它的话，玩家在游戏里看到的就是这几条英文。'
                % (len(stray), stray[0], home[stray[0]], regp.relative_to(ROOT)))

    total = sum(len(v) for v in up_pairs.values())
    print('✅ 任务书语言：%d 条覆盖打进底本 %d 个文件%s，底本没有的 %d 条进 %s'
          % (len(placed), len(touched),
             '（含 %s 专属 %d 条）' % (mc, len(blocks(ver))) if ver and ver.is_file() else '',
             len(extra), ADDITIONS))
    if fallback_en:
        # 底本是英文，所以出货文件里没被覆盖到的都还是英文——这个数就是翻译缺口
        print('   底本 %d 键：中文 %d 条，登记为不译 %d 条'
              % (total, len(placed), len(registered)))


if __name__ == '__main__':
    try:
        main()
    except SnbtShapeError as e:
        # 生成阶段块结构损坏就退出，报一行说明，不打印堆栈。
        raise SystemExit('❌ %s' % e)
