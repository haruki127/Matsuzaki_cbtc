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

print_table('中央駅 の地上局 (妨害対象)', WSU_METRICS,
            lambda key: 'TSJamJP02.' + key[0])

for node in NODES:
    print_table('列車 node[{}]'.format(node), TRAIN_METRICS,
                lambda key, n=node: 'TSJamJP02.node[{}].{}'.format(n, key[0]))
