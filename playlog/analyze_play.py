"""플레이 기록 분석

사용법
  python analyze_play.py 기록파일 [기록파일 ...] [-o 결과.md]

받는 파일
  - 게임에서 '플레이 기록 내보내기'로 받은 .json
"""
import json
import sys
from collections import Counter, defaultdict
from statistics import mean, median


def load(paths):
    runs = []
    for p in paths:
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
            runs += d if isinstance(d, list) else [d]
    seen, out = {}, []
    for r in runs:  # 같은 런은 마지막 것만
        seen[r.get('id')] = r
    for r in seen.values():
        out.append(r)
    return out


def pct(a, b):
    return f"{a * 100 / b:.0f}%" if b else '-'


def reach(r):
    e = r.get('end') or {}
    if e.get('stage'):
        return e['stage']
    nodes = r.get('nodes') or []
    return nodes[-1]['st'] if nodes else 1


def table(head, rows):
    s = '| ' + ' | '.join(head) + ' |\n|' + '---|' * len(head) + '\n'
    for row in rows:
        s += '| ' + ' | '.join(str(x) for x in row) + ' |\n'
    return s


def report(runs):
    md = []
    done = [r for r in runs if r.get('status') in ('clear', 'lose')]
    players = Counter(r.get('pid') for r in runs)
    st = Counter(r.get('status') for r in runs)
    md.append('# 플레이 기록 분석\n')
    md.append(f"- 런 {len(runs)}개, 플레이어 {len(players)}명, 버전 {', '.join(sorted(set(r.get('ver', '?') for r in runs)))}")
    md.append(f"- 결과 : 클리어 {st['clear']}, 실패 {st['lose']}, 포기 {st['quit']}, 진행 중에 끝남 {st['ongoing']}")
    mob = sum(1 for r in runs if (r.get('dev') or {}).get('mobile'))
    md.append(f"- 모바일 {mob}, PC {len(runs) - mob}")
    mins = [r['mins'] for r in done if r.get('mins')]
    if mins:
        md.append(f"- 끝까지 간 런 시간 : 중간값 {median(mins):.0f}분, 평균 {mean(mins):.0f}분")
    cl = [r['mins'] for r in runs if r.get('status') == 'clear' and r.get('mins')]
    if cl:
        md.append(f"- 클리어한 런 시간 : 중간값 {median(cl):.0f}분")
    md.append('')

    # 스테이지 도달
    md.append('## 스테이지 도달\n')
    rows = []
    for s in range(1, 6):
        n = sum(1 for r in runs if reach(r) >= s)
        rows.append([f'{s}스테이지', n, pct(n, len(runs))])
    rows.append(['클리어', st['clear'], pct(st['clear'], len(runs))])
    md.append(table(['', '런', '비율'], rows))

    # 첫 런 (처음 하는 사람이 어디까지 가는지)
    first = {}
    for r in sorted(runs, key=lambda r: r.get('t0', '')):
        first.setdefault(r.get('pid'), r)
    if first:
        fr = list(first.values())
        md.append('## 플레이어별 첫 런\n')
        md.append(f"- {len(fr)}명 중 1스테이지 보스까지 간 사람 {sum(1 for r in fr if any(n['t'] == 'boss' for n in r.get('nodes', [])))}명")
        md.append(f"- 첫 런 평균 진행 : {mean(reach(r) for r in fr):.1f}스테이지, 평균 {mean(r.get('mins') or 0 for r in fr):.0f}분")
        md.append(f"- 첫 런에서 그만둔 사람 (포기·진행 중 종료) : {sum(1 for r in fr if r.get('status') in ('quit', 'ongoing'))}명\n")

    # 전투별
    md.append('## 전투별 결과\n')
    enc = defaultdict(list)
    for r in runs:
        for b in r.get('battles', []):
            if 'res' in b:
                enc[(b['st'], b['t'], b['enc'])].append(b)
    rows = []
    for (s, t, name), bs in sorted(enc.items(), key=lambda x: (x[0][0], x[0][1] != 'battle', x[0][2])):
        lose = sum(1 for b in bs if b['res'] == 'lose')
        rows.append([s, {'battle': '일반', 'elite': '정예', 'boss': '보스', 'event': '이벤트'}.get(t, t), name, len(bs), pct(lose, len(bs)),
                     f"{mean(b['turns'] for b in bs):.1f}", f"{mean(b['hp0'] - b['hp1'] for b in bs):.1f}",
                     f"{mean(b.get('err', 0) for b in bs):.1f}"])
    md.append(table(['스테이지', '종류', '전투', '횟수', '패배율', '평균 턴', '잃은 HP', '안 되는 조합 시도'], rows))

    # 어디서 죽고 어디서 그만두는지
    md.append('## 런이 끝난 곳\n')
    dead = Counter()
    for r in runs:
        if r.get('status') == 'lose':
            bs = [b for b in r.get('battles', []) if 'res' in b]
            dead[bs[-1]['enc'] if bs else '?'] += 1
    md.append(table(['패배한 전투', '런'], dead.most_common(12)))
    quit_at = Counter()
    for r in runs:
        if r.get('status') in ('quit', 'ongoing'):
            nodes = r.get('nodes') or [{}]
            last = nodes[-1]
            quit_at[f"{last.get('st', '?')}스테이지 {last.get('s', '?')}구간 ({last.get('t', '?')})"] += 1
    if quit_at:
        md.append(table(['그만둔 곳', '런'], quit_at.most_common(10)))

    # 조합
    md.append('## 조합 사용\n')
    combos, tiers = Counter(), [0, 0, 0]
    for r in runs:
        for b in r.get('battles', []):
            combos.update(b.get('combos', {}))
            for i, n in enumerate(b.get('tiers', [0, 0, 0])):
                tiers[i] += n
    tot = sum(tiers) or 1
    md.append(f"- 단일 {pct(tiers[0], tot)}, 이중 {pct(tiers[1], tot)}, 삼중 {pct(tiers[2], tot)}")
    md.append(f"- 한 번이라도 쓴 조합 {len(combos)}종")
    md.append('- 많이 쓴 조합 : ' + ', '.join(f'{k} {v}' for k, v in combos.most_common(15)))
    md.append('')

    # 고른 것들
    md.append('## 선택\n')
    arts_hold = defaultdict(lambda: [0, 0])
    for r in done:
        for a in (r.get('end') or {}).get('arts', []):
            arts_hold[a][0] += 1
            arts_hold[a][1] += r['status'] == 'clear'
    if arts_hold:
        rows = sorted(([a, n, pct(w, n)] for a, (n, w) in arts_hold.items()), key=lambda x: -x[1])
        md.append('끝까지 가지고 있던 아티팩트와 그 런의 클리어율\n')
        md.append(table(['아티팩트', '런', '클리어율'], rows[:25]))
    tal = defaultdict(lambda: [0, 0])
    for r in done:
        k = r.get('pact') and '계약:' + r['pact'] or r.get('talent') or '없음'
        tal[k][0] += 1
        tal[k][1] += r['status'] == 'clear'
    md.append(table(['재능·계약', '런', '클리어율'], sorted(([k, n, pct(w, n)] for k, (n, w) in tal.items()), key=lambda x: -x[1])))
    asc = defaultdict(lambda: [0, 0])
    for r in done:
        asc[r.get('asc', 0)][0] += 1
        asc[r.get('asc', 0)][1] += r['status'] == 'clear'
    if len(asc) > 1:
        md.append(table(['도전 단계', '런', '클리어율'], [[k, n, pct(w, n)] for k, (n, w) in sorted(asc.items())]))
    scr = defaultdict(Counter)
    for r in runs:
        for p in r.get('picks', []):
            if p.get('scr') in ('승리', '정예 처치') or p.get('scr', '').endswith('처치'):
                scr[p['scr']][p['pick'].split(' / ')[0]] += 1
    skip = sum(c['받지 않기 (골드 +10)'] for c in scr.values())
    if scr:
        md.append(f"- 보상 보석을 받지 않은 횟수 : {skip}")

    # 헷갈림 지표
    md.append('\n## 헷갈림 지표\n')
    nb = sum(len(r.get('battles', [])) for r in runs) or 1
    err = sum(b.get('err', 0) for r in runs for b in r.get('battles', []))
    md.append(f"- 안 되는 조합을 만든 횟수 : 전투당 {err / nb:.2f}번")
    ui = Counter()
    for r in runs:
        ui.update(r.get('ui', {}))
    md.append(f"- 런 하나당 게임 방법 {ui['rules'] / max(1, len(runs)):.1f}번, 덱 보기 {ui['deck'] / max(1, len(runs)):.1f}번, 전체 기록 {ui['log'] / max(1, len(runs)):.1f}번 열어 봄")
    sec = [b['sec'] for r in runs for b in r.get('battles', []) if b.get('sec') and b.get('turns')]
    trn = [b['sec'] / b['turns'] for r in runs for b in r.get('battles', []) if b.get('sec') and b.get('turns')]
    if trn:
        md.append(f"- 턴당 걸린 시간 중간값 {median(trn):.0f}초, 전투 하나 중간값 {median(sec):.0f}초")
    return '\n'.join(md) + '\n'


if __name__ == '__main__':
    args = sys.argv[1:]
    out = None
    if '-o' in args:
        i = args.index('-o')
        out = args[i + 1]
        args = args[:i] + args[i + 2:]
    if not args:
        print(__doc__)
        sys.exit(1)
    text = report(load(args))
    if out:
        open(out, 'w', encoding='utf-8').write(text)
    print(text)
