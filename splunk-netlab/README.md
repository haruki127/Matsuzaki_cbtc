# splunk-netlab — 演習ネットワークの監視(C氏)

スイッチ(Catalyst 2960)のsyslogをSplunkで受け取り、**VLANホッピング攻撃を検知**するための設定一式。
Splunk機(VLAN 20・IP **192.168.20.100**・Windows)で取り込む。

## 中身
`netlab_monitoring/` が Splunk アプリ本体。

| ファイル | 役割 |
|---|---|
| `default/inputs.conf` | UDP 514 でスイッチのsyslogを受信(index=netlab) |
| `default/indexes.conf` | 演習用インデックス `netlab` を作成 |
| `default/props.conf` | 受信時刻で記録(スイッチの時計ずれ対策) |
| `default/savedsearches.conf` | 攻撃検知の保存済み検索4種 |
| `default/data/ui/views/netlab_overview.xml` | ダッシュボード「演習ネットワーク監視」 |
| `default/app.conf` | アプリ定義 |

## 導入手順(Splunk機で)

### 1. ネットワーク
- Splunk機をスイッチの **5番 or 6番ポート(VLAN 20)** に挿す。
- NICを**固定IP**にする: IP `192.168.20.100` / サブネット `255.255.255.0` / ゲートウェイ `192.168.20.254`。
  (スイッチは logging 192.168.20.100 宛に送るので、この番号である必要がある)

### 2. Splunk Enterprise を入れる
- [splunk.com](https://www.splunk.com/ja_jp/download/splunk-enterprise.html) から Windows 64bit版をダウンロードして実行(無料アカウントが必要。アカウント作成とライセンス同意はご自身で)。
- 無料の Free ライセンスで 1日500MBまで。演習なら十分。
- 既定で管理画面は `http://localhost:8000`(初回に管理者ユーザーを作成)。

### 3. ファイアウォールを開ける(管理者PowerShell)
```powershell
New-NetFirewallRule -DisplayName "Splunk syslog UDP514" -Direction Inbound -Protocol UDP -LocalPort 514 -Action Allow
```

### 4. アプリを置く
`netlab_monitoring` フォルダごと、Splunkのアプリ置き場へコピーする:
```
C:\Program Files\Splunk\etc\apps\netlab_monitoring\
```

### 5. Splunkを再起動
```powershell
& "C:\Program Files\Splunk\bin\splunk.exe" restart
```

## 動作確認
1. Splunk管理画面で検索: `index=netlab`  → スイッチのログが出れば受信成功。
2. 出ない場合の確認:
   - スイッチ⇔Splunk機が同じVLAN 20でつながっているか
   - Splunk機のIPが 192.168.20.100 か
   - UDP514のファイアウォールを開けたか
   - わざとログを出す: スイッチのポートに何か抜き挿しする(LINK-UPDOWNログが出る)
3. アプリ「Netlab Monitoring」→ ダッシュボード **「演習ネットワーク監視」** を開く。

## 攻撃が起きたときに見えるもの
| 画面 | 何が見えるか |
|---|---|
| 🚨 VLANホッピング検知 | 攻撃ポートが勝手にトランク化した瞬間(`TRUNKPORTON`)=侵入成功の決定的証拠 |
| ACL拒否の件数 | 攻撃者がサーバへ正面から入ろうとして弾かれた記録(予兆) |
| 拒否の送信元→宛先 | どのIPがどのサーバを狙ったか |

## 注意
- UDP514直受けは簡易構成(実運用はsyslog専用受信を挟むのが定石)。演習では十分。
- スイッチの時計は電源断で1993年に戻る。`props.conf` で受信時刻記録にしてあるので時刻は崩れないが、実機時刻を使いたいなら起動時に `clock set` を。
