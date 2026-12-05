#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# atmons-zh_cn — All the Mons 简体中文汉化补丁
# Copyright (C) 2026 星野夢華 (Hoshino Yumeka)
# SPDX-License-Identifier: GPL-3.0-or-later
"""神谕目录的书有两套目录约定，放错路径的译文不会被读取。

Oracle Index 按书里的 `sinytra-wiki.json` 选择解析器（`DocsIndexer.detectDocsFormat` 读 `schema` 字段，
`equals("1")` 才用 V1）：

    V1DocsFormat      content/      translated/       ← 不带点
    LegacyDocsFormat  .content/     .translated/      ← 带点

两套路径几乎一样，放错了不报错、不留日志，书照常显示，只是显示英文。本仓库两套路径下都有文件：正确
路径下的生效，另一条路径下是保留的旧文件。这里只拦译文放错位置导致显示英文的情况，旧文件只报告数量。

各版本的 mod 版本和 schema 声明可能不同，所以逐版本判断：出货树里每个 `assets/oracle_index/books/<书>/`
下的译文目录，必须与该版本 mod jar 里这本书声明的 schema 相符，不符就报出来，并写明应该移到哪里。

mods 目录不在、书在 jar 里找不到、sinytra-wiki.json 读不出来、出货树里一本书都没有，都按失败处理。

用法:
    python3 scripts/compliance/check_oracle_index_paths.py <mods 目录> <出货树>
"""
import json
import sys
import zipfile
from pathlib import Path

BOOKS = 'resourcepacks/ATMons汉化包/assets/oracle_index/books'
IN_JAR = 'assets/oracle_index/books/%s/sinytra-wiki.json'


def die(msg):
    print('❌ %s' % msg)
    sys.exit(1)


def schema_of(mods, book):
    """从整合包的 jar 里读取这本书声明的 schema，找不到就失败。"""
    want = IN_JAR % book
    if not list(Path(mods).glob('*.jar')):
        die('%s 下一个 jar 都没有——判不了哪本书在这一版整合包里，不许放行' % mods)
    found = []
    for jar in sorted(Path(mods).glob('*.jar')):
        try:
            with zipfile.ZipFile(jar) as z:
                if want in z.namelist():
                    found.append((jar.name, json.loads(z.read(want))))
        except Exception:
            continue
    if not found:
        # 「这本书不在这一版整合包里」和「书在、但声明文件缺了」在这里看起来一样。后者放过的话，
        # 译文会放到永远不会被读的路径上，而且不报错。所以要有正面证据：全包没有任何 jar 提供这本书
        # 目录下的任何文件，才算书不在。
        prefix = 'assets/oracle_index/books/%s/' % book
        for jar in sorted(Path(mods).glob('*.jar')):
            try:
                with zipfile.ZipFile(jar) as z:
                    if any(n.startswith(prefix) for n in z.namelist()):
                        die('%s 提供了 %s 下的文件，却没有 %s：声明缺失，'
                            '无法判断就失败' % (jar.name, prefix, want))
            except Exception:
                continue
        # 全包没有这本书的任何文件。跳过前必须在 absent.py 登记
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from absent import allow_skip
        allow_skip('oracle_index/books/%s' % book, 'check_oracle_index_paths.py', mods, False)
        return None, None
    if len({json.dumps(m, sort_keys=True) for _, m in found}) > 1:
        die('%s 被多个 jar 提供且内容不一致：%s' % (want, [n for n, _ in found]))
    return str(found[0][1].get('schema', '')), found[0][0]


def content_rels(base):
    """一本书的正文相对路径（只看 content/docs 这两个目录，忽略其他文件）。"""
    out = set()
    if not base.is_dir():
        return out
    for p in base.rglob('*'):
        if not p.is_file():
            continue
        rel = p.relative_to(base)
        if rel.parts and rel.parts[0].lstrip('.') in ('content', 'docs'):
            out.add(rel.as_posix())
    return out


def main(argv):
    if len(argv) != 3:
        die('用法: check_oracle_index_paths.py <mods 目录> <出货树>')
    mods, tree = argv[1], Path(argv[2])
    root = tree / BOOKS
    if not root.is_dir():
        die('%s 不存在，资源包没有组装出来，无法检查' % root)
    books = sorted(p.name for p in root.iterdir() if p.is_dir())
    if not books:
        die('%s 下一本书都没有' % root)

    bad = []
    skipped = []
    for b in books:
        schema, jar = schema_of(mods, b)
        if jar is None:
            # 这本书对应的模组不在这一版整合包里：译文留着不碍事（永远不会被读），
            # 但这一版没法核它的目录约定，如实说明并跳过，不算通过也不算失败。
            skipped.append(b)
            print('ℹ️ 《%s》本整合包不带这本书，跳过（译文留着，不影响）' % b)
            continue
        right = 'translated' if schema == '1' else '.translated'
        wrong = '.translated' if schema == '1' else 'translated'
        for lang in sorted({d.name for d in (root / b / wrong).glob('*') if d.is_dir()} |
                           {d.name for d in (root / b / right).glob('*') if d.is_dir()}):
            miss = content_rels(root / b / wrong / lang) - content_rels(root / b / right / lang)
            if miss:
                bad.append((b, jar, schema, wrong, right, lang, sorted(miss)))
        stale = sum(1 for p in (root / b / wrong).rglob('*') if p.is_file())
        n = sum(1 for p in (root / b / right).rglob('*') if p.is_file())
        print('%s 《%s》%s → 只读 %s/（%d 个文件）%s'
              % ('❌' if any(x[0] == b for x in bad) else '✅', b, 
                 'schema=%s' % (schema or '无'), right, n,
                 '，%s/ 下另有 %d 个不生效的旧文件（有意保留，不影响）' % (wrong, stale) if stale else ''))

    if bad:
        print()
        print('❌ 这些译文放在本版不会被读取的路径上，等于没翻：')
        for b, jar, schema, wrong, right, lang, miss in bad:
            print('   《%s》%s 声明 schema=%s，%s/%s/ 下有 %d 个正文文件在 %s/%s/ 里找不到'
                  % (b, jar, schema or '无', wrong, lang, len(miss), right, lang))
            for m in miss[:5]:
                print('      %s' % m)
            if len(miss) > 5:
                print('      …… 还有 %d 个' % (len(miss) - 5))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
