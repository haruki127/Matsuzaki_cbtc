"""TS-JAM-JP-02 報告書 (.docx) を標準ライブラリだけで生成する。

.docx は WordprocessingML の XML を集めた ZIP なので、外部ライブラリなしで作れる。
"""
import io
import os
import sys
import zipfile
from xml.sax.saxutils import escape

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

OUT = sys.argv[1] if len(sys.argv) > 1 else 'TS-JAM-JP-02_報告書.docx'

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
USABLE_WIDTH = 9000  # A4 縦 - 左右余白 (twip)

body = []


def esc(text):
    return escape(str(text))


def para(text='', style=None, bold=False, align=None, size=None):
    """段落を1つ足す。"""
    props = []
    if style:
        props.append('<w:pStyle w:val="%s"/>' % style)
    if align:
        props.append('<w:jc w:val="%s"/>' % align)
    ppr = '<w:pPr>%s</w:pPr>' % ''.join(props) if props else ''

    rprops = []
    if bold:
        rprops.append('<w:b/>')
    if size:
        rprops.append('<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (size, size))
    rpr = '<w:rPr>%s</w:rPr>' % ''.join(rprops) if rprops else ''

    run = '' if text == '' else '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, esc(text))
    body.append('<w:p>%s%s</w:p>' % (ppr, run))


def heading(text, level=1):
    para(text, style='Heading%d' % level)


def bullets(items):
    for item in items:
        body.append(
            '<w:p><w:pPr><w:pStyle w:val="ListParagraph"/>'
            '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
            '<w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % esc(item)
        )


def _cell(text, width, header=False, align='left'):
    shade = '<w:shd w:val="clear" w:color="auto" w:fill="EFEFEF"/>' if header else ''
    rpr = '<w:rPr><w:b/></w:rPr>' if header else ''
    return (
        '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s'
        '<w:vAlign w:val="center"/></w:tcPr>'
        '<w:p><w:pPr><w:jc w:val="%s"/><w:spacing w:before="20" w:after="20"/></w:pPr>'
        '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r></w:p></w:tc>'
        % (width, shade, align, rpr, esc(text))
    )


def table(headers, rows, widths, aligns=None):
    """表を1つ足す。widths は合計が USABLE_WIDTH になるようにする。"""
    if aligns is None:
        aligns = ['left'] + ['center'] * (len(headers) - 1)

    grid = ''.join('<w:gridCol w:w="%d"/>' % w for w in widths)
    borders = ''.join(
        '<w:%s w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>' % side
        for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV')
    )
    parts = [
        '<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/>'
        '<w:tblBorders>%s</w:tblBorders>'
        '<w:tblLayout w:type="fixed"/></w:tblPr>'
        '<w:tblGrid>%s</w:tblGrid>' % (USABLE_WIDTH, borders, grid)
    ]
    parts.append('<w:tr><w:trPr><w:tblHeader/></w:trPr>%s</w:tr>' % ''.join(
        _cell(h, widths[i], header=True, align='center') for i, h in enumerate(headers)))
    for row in rows:
        parts.append('<w:tr>%s</w:tr>' % ''.join(
            _cell(c, widths[i], align=aligns[i]) for i, c in enumerate(row)))
    parts.append('</w:tbl>')
    body.append(''.join(parts))
    para()  # 表の直後に空段落を置かないと次の表とくっつく


# =============================================================================
#  本文
# =============================================================================

para('TS-JAM-JP-02 実装・実験結果報告書', style='Title')
para('地方鉄道の単線区間における駅進入時ジャミングの TrainSec 評価', align='center')
para()

table(
    ['項目', '内容'],
    [
        ['対象', '共同研究者・指導教員への研究共有'],
        ['シナリオ', 'TS-JAM-JP-02（通信の疎密 × 妨害4パターン）'],
        ['実験規模', '8条件 × 30反復 = 240実行、各900秒'],
        ['作成日', '2026年9月30日'],
        ['状態', '実装・ビルド・一括実行・集計まで完了'],
    ],
    [2200, 6800],
    ['left', 'left'],
)

heading('1. 概要', 1)
para(
    '本報告書は、地方鉄道の単線区間を対象に、駅の地上局へのジャミングが列車の運行へ '
    'どのような影響を与えるかを TrainSec 上で評価した結果をまとめたものである。'
)
para(
    '先行する TS-JAM-JP-01 では、通信を遮断しても走行距離や所要時間に差が現れないという '
    '課題が残っていた。原因は、列車制御が最後に受信した走行許可を期限なく保持し続け、'
    '情報の失効を判定しないことにあった。本シナリオでは受信タイムアウトによる'
    'フェイルセーフを導入し、通信欠損から運行影響までの因果連鎖を成立させた。'
)
para(
    'さらに「地上設備を減らすと無線依存度が上がる」という地方鉄道固有の課題を扱うため、'
    '電波の到達範囲が狭く駅間に通信空白ができる条件（疎）と、全線が途切れなく覆われる'
    '条件（密）を比較した。'
)
para('得られた主な結論は次の3点である。')
bullets([
    '連続妨害を受けると列車は目的地へ到達できない。疎条件では全線の48%、密条件では30%の地点で非常停止した。',
    '通信が密なほうが約900m手前で早く停止する。検知が速いほど安全側に止まれるが、そのぶん運行影響は大きい。検知の速さと運行の安定性はトレードオフの関係にある。',
    '設備が疎だと妨害に気づきにくい。ランダム妨害に対し、密条件は平均19.4回の失効を検知したのに対し、疎条件は0.2回しか反応しなかった。',
])

heading('2. 研究の背景と位置づけ', 1)

heading('2.1 TS-JAM-JP-01 から引き継いだ課題', 2)
para(
    'TS-JAM-JP-01 では、駅の地上局からの走行許可メッセージ（WOM）を遮断する機能を '
    'TrainSec へ追加し、妨害パターンごとの遮断数を定量化した。しかし走行距離・所要時間・'
    '非常ブレーキ回数のいずれにも条件差が現れなかった。'
)
para(
    '調査の結果、列車制御が最後の有効な走行許可を無期限に保持し、情報が古くなっても'
    'それを使い続けていたことが原因と判明した。通信層では欠損を再現できていたが、'
    'それが運行層へ伝わる経路が存在しなかった。'
)

heading('2.2 本シナリオでの対応', 2)
para(
    '列車側に「最後に受信した走行許可が一定時間より古くなったら非常ブレーキをかける」'
    'という失効判定（フェイルセーフ）を追加した。これにより通信途絶が運行影響として'
    '観測できるようになった。'
)
para(
    'あわせて、地方鉄道の設備削減という文脈を扱うため、電波の到達範囲を変えた2条件を'
    '比較する設計とした。'
)

heading('3. シナリオ構成', 1)

heading('3.1 路線構成', 2)
para(
    '全長5,000mの単線。駅部（2,000〜3,000m）のみ複線化されており、方向ごとに線路が'
    '分かれる。それ以外の区間は1本の線路を両方向で共有する。'
)
table(
    ['位置', '駅名', '地上局', '役割'],
    [
        ['0 m', '西駅', 'wsu[0]', '目的地'],
        ['2,500 m', '中央駅', 'wsu[1]', '妨害対象'],
        ['5,000 m', '東駅', 'wsu[2]', '出発地'],
    ],
    [1600, 2000, 2000, 3400],
    ['center', 'center', 'center', 'left'],
)
para(
    '列車は東駅を出発し、中央駅を経由して西駅へ向かう。中央駅は経路の中央にあたるため、'
    'ここの地上局を妨害すると路線の真ん中で通信が途絶える。端の駅を妨害した場合は'
    '残る2駅の電波で走行を継続できてしまい、影響が小さくなる。'
)

heading('3.2 車両諸元', 2)
para('JR小海線のキハ110系を参考にした値を用いた。')
table(
    ['項目', '値', '備考'],
    [
        ['車体長', '20.0 m', ''],
        ['最高速度', '18.06 m/s（65 km/h）', '小海線の最高速度'],
        ['巡航速度', '15.0 m/s（54 km/h）', '制動余裕を確保するため最高速度より低く設定'],
        ['加速度', '0.6 m/s²', ''],
        ['常用ブレーキ', '0.7 m/s²', ''],
        ['非常ブレーキ', '2.0 m/s²', ''],
    ],
    [2400, 2800, 3800],
    ['left', 'center', 'left'],
)
para(
    '巡航速度は最高速度より十分低くする必要がある。減速開始の判定距離は最高速度を基準に'
    '計算される一方、実際の制動距離は現在速度で決まるため、両者を近づけると余裕が消え、'
    '停止指示が間に合わなくなる。本設定では判定距離233mに対し制動距離161mで、'
    '72mの余裕がある。'
)

heading('3.3 通信条件', 2)
para(
    '地上局は3駅に設置されており、間隔は2,500mである。電波の到達範囲を変えることで'
    '2つの条件を作った。'
)
table(
    ['条件', '電波到達', '通信空白', '失効判定', '基準時の情報の古さ'],
    [
        ['疎（地方鉄道）', '500 m', '1,500 m × 2箇所', '120 秒', '101.1 秒'],
        ['密（理想形）', '1,250 m', 'なし', '10 秒', '1.1 秒'],
    ],
    [2000, 1500, 1900, 1600, 2000],
    ['left', 'center', 'center', 'center', 'center'],
)
para(
    '疎条件では各駅の前後500mしか電波が届かないため、駅間に1,500mの通信空白ができる。'
    '巡航15m/sでここを通過するのに約100秒かかり、実測した情報の古さの最悪値は101.1秒'
    'であった。失効判定はこれを上回る必要があるため120秒とした（余裕18.5秒）。'
)
para(
    '密条件では地上局の間隔2,500mに対し電波が1,250m届くため、隣同士の範囲がちょうど'
    '繋がり全線が途切れなく覆われる。情報の古さの最悪値は1.1秒であり、失効判定は'
    '10秒で足りる。'
)
para(
    'この設計には重要な含意がある。設備が疎になるほど通信空白が長くなり、'
    '失効判定を鈍くせざるを得ない。つまり異常検知が構造的に遅くなる。'
)

heading('3.4 妨害モデル', 2)
para(
    '中央駅の地上局から送信されるメッセージを、アプリケーション境界で確率的に'
    '消失させる抽象化を用いた。妨害波形や送信電力を直接生成するものではない。'
)
para(
    '電波の到達範囲を絞ることで「中央駅付近だけの妨害」が自動的に成立するため、'
    '位置による妨害範囲の判定処理は実装していない。伝搬モデルが妨害ゾーンを決めている。'
)
table(
    ['パターン', '動作', '狙い'],
    [
        ['なし', '遮断しない', '正常時の基準'],
        ['連続', '常時遮断', '持続的妨害の上限側'],
        ['周期', '5秒ON / 5秒OFF', '規則的な断続妨害'],
        ['ランダム', '5秒スロット単位でON/OFFを抽選（ON確率0.5）', '不規則な断続妨害'],
    ],
    [1600, 4200, 3200],
    ['left', 'left', 'left'],
)

heading('3.5 フェイルセーフ', 2)
para(
    '列車は、最後に受信した有効な走行許可が失効判定時間より古くなると、'
    '既存の非常ブレーキ機構を作動させる。'
)
para(
    '実装上の注意点として、保持された古い走行許可が「巡航速度に戻せ」と命令し続けて'
    '非常ブレーキを打ち消す問題があったため、失効中は古い情報による速度指示を'
    '無視するようにしている。期限切れの情報で列車を走らせないという安全側の考え方に'
    '合致する。'
)

heading('4. 実験方法', 1)
table(
    ['項目', '内容'],
    [
        ['シミュレータ', 'OMNeT++ 5.6.2 / SUMO 1.9.2 / Veins 5.1 ベース TrainSec'],
        ['ホスト環境', 'Windows 11（MinGW シェル）'],
        ['実験条件', '通信の疎密2種 × 妨害4パターン = 8条件'],
        ['反復数', '各条件30回、計240実行'],
        ['1実行あたり', '900秒（打ち切り時間）'],
        ['乱数', 'seed-set = repetition（同一反復番号を条件間比較に利用）'],
        ['列車編成', '単独1本（東駅 → 西駅）'],
        ['実行結果', '240実行すべて正常終了、失敗0件、所要約7分'],
    ],
    [2400, 6600],
    ['left', 'left'],
)
para(
    '打ち切り時間900秒は、正常時の所要時間441秒の約2倍にあたる。列車が妨害で停止した'
    '場合に「止まったまま動かない」ことを確認するための余裕である。'
)

heading('5. 結果', 1)

heading('5.1 列車の走行結果', 2)
para('全線は4,998m。走行距離がこれに満たないものは目的地へ到達していない。')
table(
    ['条件', '走行距離', '所要時間', '情報の古さ 最悪', '失効回数', '判定'],
    [
        ['疎 - なし', '4,998 m', '441 秒', '101.1 秒', '0', '完走'],
        ['疎 - 連続', '2,397 m', '899 秒', '852.6 秒', '1', '未到達'],
        ['疎 - 周期', '4,998 m', '441 秒', '101.1 秒', '0', '完走'],
        ['疎 - ランダム', '4,962 m', '487 秒', '144.9 秒', '0.2', 'ほぼ完走'],
        ['密 - なし', '4,998 m', '441 秒', '1.1 秒', '0', '完走'],
        ['密 - 連続', '1,504 m', '899 秒', '802.6 秒', '1', '未到達'],
        ['密 - 周期', '4,998 m', '441 秒', '5.4 秒', '0', '完走'],
        ['密 - ランダム', '3,742 m', '875 秒', '33.4 秒', '19.4', '不安定'],
    ],
    [1800, 1400, 1300, 1700, 1100, 1700],
    ['left', 'center', 'center', 'center', 'center', 'center'],
)
para(
    'ばらつきが大きい条件の標準偏差は次のとおり。疎-ランダムは走行距離 ±136 m、'
    '密-ランダムは走行距離 ±837 m、失効回数 ±4.7回である。'
    'それ以外の条件は反復間のばらつきがほとんどない。'
)

heading('5.2 妨害の効き方', 2)
table(
    ['条件', '中央駅の送信メッセージ数', '遮断数', '列車の受信数'],
    [
        ['疎 - なし', '122', '0', '241'],
        ['疎 - 連続', '752', '752', '46'],
        ['疎 - 周期', '122', '60', '181'],
        ['疎 - ランダム', '132', '66', '186'],
        ['密 - なし', '222', '0', '441'],
        ['密 - 連続', '802', '802', '96'],
        ['密 - 周期', '222', '110', '331'],
        ['密 - ランダム', '746', '377', '497'],
    ],
    [2000, 3000, 2000, 2000],
    ['left', 'center', 'center', 'center'],
)
para(
    '連続妨害で送信メッセージ数が増えているのは、列車が中央駅付近で停止したまま'
    '打ち切り時刻まで残り、地上局が送り続けるためである。'
    'したがって遮断数の絶対値を条件間で直接比較することはできない。'
    '比較には走行距離・情報の古さ・失効回数を用いる。'
)

heading('5.3 主要な発見', 2)

heading('発見1: 連続妨害だけが確実に列車を止める', 3)
para(
    '連続妨害では両条件とも目的地へ到達できなかった。一方、周期妨害（5秒ON/5秒OFF）'
    'では両条件とも完走した。OFF期間に受信できるため情報が失効に至らないからである。'
    '情報の古さの最悪値は疎101.1秒・密5.4秒で、いずれも失効判定を下回っている。'
)

heading('発見2: 通信が密なほうが早く止まる', 3)
para(
    '停止位置は密1,504m・疎2,397mで、密のほうが約900m手前である。'
    'これは失効判定の差によるもので、数値は物理的に整合している。'
)
bullets([
    '密: 東駅の電波が3,750m地点で切れ、失効判定10秒で検知 → 108秒で非常停止',
    '疎: 東駅の電波が4,500m地点で切れ、失効判定120秒を待つ → 168秒で非常停止',
])
para(
    '検知が速いほど安全側に早く止まれるが、そのぶん運行への影響は大きくなる。'
    '検知の速さと運行の安定性はトレードオフの関係にある。'
)

heading('発見3: 設備が疎だと妨害に気づきにくい', 3)
para(
    'ランダム妨害に対する反応が両条件で大きく異なった。密条件は平均19.4回の失効を'
    '検知し、走行距離の標準偏差は837mと全条件で最大だった。一方、疎条件は同じ妨害でも'
    '0.2回しか反応せず、ほぼ影響を受けなかった。'
)
para(
    'これは発見2の裏返しである。疎条件は失効判定が120秒と鈍いため、断続的な妨害を'
    '異常として認識できない。一見すると「疎のほうが妨害に強い」ように見えるが、'
    '実際には異常検知能力が低いことを意味する。'
)

heading('6. 考察', 1)
para(
    '本実験から、地方鉄道における設備削減と安全性の関係について次の構造が示された。'
)
para(
    '地上設備を減らすと電波の到達範囲に空白が生まれる。列車は正常時でも一定時間'
    '通信できない状態を経験するため、失効判定をその空白時間より長く設定せざるを得ない。'
    '結果として、妨害を受けても長時間走り続けてしまい、異常検知が遅れる。'
)
para(
    '逆に通信を密にすれば短い失効判定が使えるため素早く検知できるが、'
    'わずかな通信断でも列車が停止するため、運行の安定性は下がる。'
)
para(
    'この関係は、国土交通省の検討会が示す理想形が公衆網（常時接続）を前提としている'
    '理由の説明にもなる。設備を減らしつつ安全性を保つには、通信の空白を作らない'
    '仕組みが必要である。'
)
para(
    'なお、列車が停止したのは衝突や暴走によるものではなく、'
    '「最新の走行許可が確認できないので安全側に止まる」という正しい動作の結果である。'
    '安全は保たれており、影響は運行の可用性に現れる。'
)
para(
    'また、実際に妨害が効いていたのは通信途絶から失効判定までの区間のみである。'
    '一度停止させてしまえば、妨害をやめても列車は止まったままであり、'
    '復旧には人手を要する。運転本数の少ない地方鉄道では、1本の停止が線区全体の'
    '回復時間に影響する。'
)

heading('7. 限界と注意点', 1)
bullets([
    '妨害はアプリケーション境界での確率的なメッセージ消失として抽象化しており、妨害電力・周波数・SNR・BER などの物理過程は扱っていない。',
    '列車は1本のみである。後続列車への波及は本実験の対象外とした。',
    '対向2列車の編成は使用できない。単線区間で正面衝突するため、列車を駅部で待たせる仕組み（信号または走行許可の制御）が必要だが未実装である。',
    '遮断数の絶対値は条件間で比較できない。列車の停止により分母が変動するためである。',
    '路線構成・車両諸元は JR小海線を運用モデルとして参考にしたが、同線に実際に導入されている信号方式・通信方式の具体仕様には準拠していない。特定事業者の実データは使用していない。',
    '高速化のため時系列データは記録していない。情報の古さの推移をグラフ化する場合は条件を絞って再実行する必要がある。',
    '本結果は TrainSec 内の研究用シミュレーションに限定され、実路線・実車両・実無線設備への適合性を保証するものではない。',
])

heading('8. 今後の課題', 1)
table(
    ['優先度', '項目', '研究上の意味'],
    [
        ['1', '失効判定時間の感度分析', '検知の速さと運行安定性のトレードオフを定量化する'],
        ['2', '後続列車への波及の評価', '1本の停止が線区全体へ与える影響を測る'],
        ['3', '単線での対向運転の実現', '駅部での待避制御を実装し、行き違いの失敗を評価する'],
        ['4', '通信の冗長化', '公衆網と専用無線の二重系による可用性向上を評価する'],
        ['5', '物理層との対応付け', '抽象化した遮断率を実際の無線条件と結びつける'],
    ],
    [1000, 3200, 4800],
    ['center', 'left', 'left'],
)

heading('付録A. 再現手順', 1)
para('デーモンを起動する（別シェルで開いたままにする）。')
para('cd /c/sim/veins-TrainSec/cbtc-simulations/ts-jam-jp-01', style='Code')
para('bash daemon.sh', style='Code')
para()
para('単発で実行する場合。')
para('cd /c/sim/veins-TrainSec/cbtc-simulations/ts-jam-jp-02', style='Code')
para('bash run.sh Sparse-Continuous west', style='Code')
para()
para('画面で動きを見る場合は第3引数に gui を付ける。')
para('bash run.sh Sparse-Continuous west gui', style='Code')
para()
para('8条件 × 30反復の一括実行と集計。')
para('for CFG in Sparse-Baseline Sparse-Continuous Sparse-Periodic Sparse-Random \\', style='Code')
para('           Dense-Baseline Dense-Continuous Dense-Periodic Dense-Random; do', style='Code')
para('  for r in $(seq 0 29); do', style='Code')
para('    opp_run_release -l ../../src/veins -n "../../src/veins;../../examples/veins;." \\', style='Code')
para('      --image-path=../../images -u Cmdenv -c "$CFG" -r "$r" \\', style='Code')
para("      --repeat=30 --seed-set='${repetition}' \\", style='Code')
para('      --*.manager.launchConfig=\'xmldoc("ts-jam-jp-02-west.launchd.xml")\' \\', style='Code')
para('      --result-dir=results --vector-recording=false omnetpp.ini', style='Code')
para('  done', style='Code')
para('done', style='Code')
para('python summarize_ts_jam_jp_02.py results', style='Code')
para()
para(
    'omnetpp.ini の repeat はコメントアウトされているため、'
    '反復実行にはコマンドラインでの指定が必要である。'
)

heading('付録B. 成果物', 1)
table(
    ['成果物', '内容'],
    [
        ['ts-jam-jp-02/omnetpp.ini', '実験条件8種の定義'],
        ['ts-jam-jp-02/TSJamJP02.ned', 'ネットワーク構成'],
        ['ts-jam-jp-02/*.net.xml ほか', '線路の定義（SUMO）'],
        ['ts-jam-jp-02/*-west.rou.xml ほか', '列車編成の定義'],
        ['ts-jam-jp-02/run.sh', '実行スクリプト'],
        ['ts-jam-jp-02/summarize_ts_jam_jp_02.py', '集計スクリプト'],
        ['ts-jam-jp-02/results/', '実験結果（240実行分）'],
        ['改修ログ.md', '全変更履歴と検証結果'],
        ['起動手順メモ.md', '起動手順'],
    ],
    [3600, 5400],
    ['left', 'left'],
)
para(
    'ソースコードの変更履歴は Git で管理されている。'
    '各変更の理由・影響・検証結果はコミットメッセージと改修ログに記録してある。'
)


# =============================================================================
#  XML 組み立て
# =============================================================================

def xml_document():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="%s">'
        '<w:body>%s'
        '<w:sectPr>'
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
        'w:header="720" w:footer="720" w:gutter="0"/>'
        '</w:sectPr>'
        '</w:body></w:document>' % (W, ''.join(body))
    )


def style_def(sid, name, size, bold, before, after, outline=None, color=None, code=False):
    fonts = ('<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:eastAsia="MS Gothic"/>'
             if code else
             '<w:rFonts w:ascii="Yu Gothic" w:hAnsi="Yu Gothic" w:eastAsia="Yu Gothic"/>')
    out = '<w:outlineLvl w:val="%d"/>' % outline if outline is not None else ''
    col = '<w:color w:val="%s"/>' % color if color else ''
    return (
        '<w:style w:type="paragraph" w:styleId="%s"><w:name w:val="%s"/>'
        '<w:basedOn w:val="Normal"/><w:qFormat/>'
        '<w:pPr><w:spacing w:before="%d" w:after="%d" w:line="288" w:lineRule="auto"/>%s</w:pPr>'
        '<w:rPr>%s%s%s<w:sz w:val="%d"/><w:szCs w:val="%d"/></w:rPr>'
        '</w:style>' % (sid, name, before, after, out, fonts,
                        '<w:b/>' if bold else '', col, size, size)
    )


def xml_styles():
    styles = [
        '<w:docDefaults><w:rPrDefault><w:rPr>'
        '<w:rFonts w:ascii="Yu Gothic" w:hAnsi="Yu Gothic" w:eastAsia="Yu Gothic"/>'
        '<w:sz w:val="21"/><w:szCs w:val="21"/>'
        '</w:rPr></w:rPrDefault>'
        '<w:pPrDefault><w:pPr>'
        '<w:spacing w:after="120" w:line="288" w:lineRule="auto"/>'
        '</w:pPr></w:pPrDefault></w:docDefaults>',
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:qFormat/></w:style>',
        style_def('Title', 'Title', 36, True, 0, 240),
        style_def('Heading1', 'heading 1', 30, True, 360, 160, outline=0, color='1F3864'),
        style_def('Heading2', 'heading 2', 25, True, 280, 120, outline=1, color='2E5496'),
        style_def('Heading3', 'heading 3', 22, True, 220, 100, outline=2, color='404040'),
        style_def('Code', 'Code', 19, False, 0, 0, code=True),
        '<w:style w:type="paragraph" w:styleId="ListParagraph">'
        '<w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        '<w:pPr><w:ind w:left="420"/></w:pPr></w:style>',
    ]
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:styles xmlns:w="%s">%s</w:styles>' % (W, ''.join(styles)))


def xml_numbering():
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:numbering xmlns:w="%s">'
        '<w:abstractNum w:abstractNumId="0">'
        '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/>'
        '<w:lvlText w:val="・"/><w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="420" w:hanging="210"/></w:pPr>'
        '</w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        '</w:numbering>' % W
    )


CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    '</Types>'
)

ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
    '</Relationships>'
)

DOC_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>'
    '</Relationships>'
)

CORE = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<cp:coreProperties '
    'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:dcterms="http://purl.org/dc/terms/" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
    '<dc:title>TS-JAM-JP-02 実装・実験結果報告書</dc:title>'
    '<dc:subject>地方鉄道の単線区間における駅進入時ジャミングの TrainSec 評価</dc:subject>'
    '<dcterms:created xsi:type="dcterms:W3CDTF">2026-09-30T00:00:00Z</dcterms:created>'
    '</cp:coreProperties>'
)

with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED) as z:
    z.writestr('[Content_Types].xml', CONTENT_TYPES)
    z.writestr('_rels/.rels', ROOT_RELS)
    z.writestr('docProps/core.xml', CORE)
    z.writestr('word/document.xml', xml_document())
    z.writestr('word/styles.xml', xml_styles())
    z.writestr('word/numbering.xml', xml_numbering())
    z.writestr('word/_rels/document.xml.rels', DOC_RELS)

print('作成: %s (%.1f KB)' % (OUT, os.path.getsize(OUT) / 1024))
