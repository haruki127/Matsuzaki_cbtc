#!/usr/bin/env python3
"""TS-JAM-JP-02 の実行結果 (.sca) を集計して表にする。

使い方:
    python summarize_ts_jam_jp_02.py [結果ディレクトリ] [列車のノード番号...]

例:
    python summarize_ts_jam_jp_02.py results            # 単独編成 (node[0])
    python summarize_ts_jam_jp_02.py results 0 1        # 2列車編成

結果ディレクトリを省略すると ./results を読む。
"""
import glob
import io
import os
import re
import statistics
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

RESULT_DIR = sys.argv[1] if len(sys.argv) > 1 else 'results'
NODES = [int(a) for a in sys.argv[2:]] or [0]

CONFIGS = [
    ('Sparse-Baseline', '疎-なし'),
    ('Sparse-Continuous', '疎-連続'),
    ('Sparse-Periodic', '疎-周期'),
    ('Sparse-Random', '疎-乱'),
    ('Dense-Baseline', '密-なし'),
    ('Dense-Continuous', '密-連続'),
    ('Dense-Periodic', '密-周期'),
    ('Dense-Random', '密-乱'),
]

# (モジュール接尾辞, スカラー名, 表示名, 小数桁)
TRAIN_METRICS = [
    ('veinsmobility', 'totalDistance', '走行距離(m)', 0),
    ('veinsmobility', 'totalTime', '所要時間(s)', 0),
    ('veinsmobility', 'totalCO2Emission', 'CO2', 0),
    ('appl', 'receivedWOMs', '受信WOM', 0),
    ('appl', 'maxWOMStaleness', '鮮度最悪(s)', 1),
    ('appl', 'womTimeoutEvents', 'タイムアウト回数', 1),
    ('appl', 'firstWOMTimeoutTime', '初回TO時刻(s)', 0),
]

# 妨害を受ける中央駅の地上局
WSU_METRICS = [
    ('wsu[1].appl', 'generatedWOMs', '中央駅送信WOM', 0),
    ('wsu[1].appl', 'jammedMessages', '中央駅遮断数', 0),
]


def read_scalars(path):
    """1つの .sca から (モジュール, 名前) -> 値 を読む。"""
    values = {}
    with open(path, 'r', encoding='utf-8', errors='replace') as handle:
        for line in handle:
            if not line.startswith('scalar '):
                continue
            parts = line.split()
            if len(parts) < 4:
                continue
            try:
                values[(parts[1], parts[2])] = float(parts[3])
            except ValueError:
                pass
    return values


def files_for(config):
    pattern = os.path.join(RESULT_DIR, config + '-#*.sca')
    return sorted(glob.glob(pattern),
                  key=lambda p: int(re.search(r'-#(\d+)\.sca$', p).group(1)))


def collect(config, module_of):
    """指標ごとに全反復の値を集める。module_of は指標キーからモジュール名を作る関数。"""
    series = {}
    count = 0
    for path in files_for(config):
        count += 1
        values = read_scalars(path)
        for key in series_keys:
            hit = values.get((module_of(key), key[1]))
            if hit is not None:
                series.setdefault(key, []).append(hit)
    return series, count


def describe(values, decimals):
    if not values:
        return '-'
    mean = statistics.mean(values)
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    fmt = '{:.' + str(decimals) + 'f}'
    return (fmt + ' ± ' + fmt).format(mean, sd)


def print_table(title, metrics, module_of):
    global series_keys
    series_keys = metrics
    print('### ' + title)
    print()
    print('| 指標 | ' + ' | '.join(label for _, label in CONFIGS) + ' |')
    print('|' + '---|' * (len(CONFIGS) + 1))
    collected = {}
    for config, _ in CONFIGS:
        collected[config] = collect(config, module_of)
    for key in metrics:
        _, _, display, decimals = key
        cells = [describe(collected[c][0].get(key, []), decimals) for c, _ in CONFIGS]
        print('| ' + display + ' | ' + ' | '.join(cells) + ' |')
    print()
    counts = ', '.join('{}={}'.format(label, collected[c][1]) for c, label in CONFIGS)
    print('実行数: ' + counts)
    print()


series_keys = []


def print_wsu_table():
    """中央駅(wsu[1])の送信WOM・遮断数に加え、到達率(%)を出す。

    到達率 = (送信WOM - 遮断数) / 送信WOM × 100。
    これは列車側の受信ではなく「中央駅が妨害で送れなかったWOMの割合」から出すので、
    電波圏外・列車の動きの影響を含まない“妨害だけ”の指標になり、実機のパターン別
    復号率とそのまま並べて比較できる（軸B：シミュ vs 実機）。反復(-#*.sca)がある場合は
    反復ごとに率を出して平均±SDにする。
    """
    gen_mod = 'TSJamJP02.wsu[1].appl'
    print('### 中央駅 の地上局 (妨害対象)')
    print()
    print('| 指標 | ' + ' | '.join(label for _, label in CONFIGS) + ' |')
    print('|' + '---|' * (len(CONFIGS) + 1))

    gen_cells, jam_cells, rate_cells, counts = [], [], [], []
    for config, _ in CONFIGS:
        gens, jams, rates = [], [], []
        n = 0
        for path in files_for(config):
            n += 1
            vals = read_scalars(path)
            g = vals.get((gen_mod, 'generatedWOMs'))
            j = vals.get((gen_mod, 'jammedMessages'))
            if g is not None:
                gens.append(g)
            if j is not None:
                jams.append(j)
            if g is not None and j is not None and g > 0:
                rates.append(100.0 * (g - j) / g)
        gen_cells.append(describe(gens, 0))
        jam_cells.append(describe(jams, 0))
        rate_cells.append(describe(rates, 1))
        counts.append(n)

    print('| 中央駅送信WOM | ' + ' | '.join(gen_cells) + ' |')
    print('| 中央駅遮断数 | ' + ' | '.join(jam_cells) + ' |')
    print('| **WOM到達率(%)** | ' + ' | '.join(rate_cells) + ' |')
    print()
    print('実行数: ' + ', '.join('{}={}'.format(label, c)
                                  for (_, label), c in zip(CONFIGS, counts)))
    print()


print_wsu_table()

ARRIVE_DIST = 4900.0  # これ未満の走行距離は「目的地に到達できていない」(run.sh と同基準)


def print_train_impact_rates(node):
    """反復のうち列車が止まった割合を出す。確率的な被害(特にランダム妨害)を一目で示す。

    未到達率(%)      = totalDistance < 4900 だった反復の割合（最後まで走れず停止）
    非常停止発生率(%) = womTimeoutEvents >= 1 だった反復の割合
                       （通信途絶で一度でも非常ブレーキに入った。その後 recovery して
                         完走しても計上されるので、未到達率より高く出ることがある）
    """
    dist_mod = 'TSJamJP02.node[{}].veinsmobility'.format(node)
    appl_mod = 'TSJamJP02.node[{}].appl'.format(node)
    print('### 列車 node[{}] の停止発生（反復に占める割合）'.format(node))
    print()
    print('| 指標 | ' + ' | '.join(label for _, label in CONFIGS) + ' |')
    print('|' + '---|' * (len(CONFIGS) + 1))

    noarr_cells, stop_cells = [], []
    for config, _ in CONFIGS:
        n = noarr = stopped = 0
        for path in files_for(config):
            vals = read_scalars(path)
            d = vals.get((dist_mod, 'totalDistance'))
            to = vals.get((appl_mod, 'womTimeoutEvents'))
            if d is None:
                continue
            n += 1
            if d < ARRIVE_DIST:
                noarr += 1
            if to is not None and to >= 1:
                stopped += 1
        noarr_cells.append('{:.0f}%'.format(100.0 * noarr / n) if n else '-')
        stop_cells.append('{:.0f}%'.format(100.0 * stopped / n) if n else '-')

    print('| **未到達率(%)** | ' + ' | '.join(noarr_cells) + ' |')
    print('| **非常停止発生率(%)** | ' + ' | '.join(stop_cells) + ' |')
    print()


for node in NODES:
    print_table('列車 node[{}]'.format(node), TRAIN_METRICS,
                lambda key, n=node: 'TSJamJP02.node[{}].{}'.format(n, key[0]))
    print_train_impact_rates(node)
