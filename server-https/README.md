# server-https — 成果物のHTTPS配信ひな形

`../public`(卒研成果物の静的HTML)を自己署名証明書でHTTPS配信するための一式。

## ファイル
| ファイル | 役割 |
|---|---|
| `serve_https.py` | `../public` をHTTPSで配信する小さなサーバ |
| `cert.cnf` | 証明書の設定(配信サーバのIPを列挙) |
| `server.crt` / `server.key` | 自己署名証明書と秘密鍵(`make_cert`で生成) |

**重要:** `server.key`(秘密鍵)は `public/` には絶対に置かないこと(配信されると鍵が漏れる)。このフォルダに置き、Gitにもコミットしない(`.gitignore`済み)。

## 証明書の作り方(初回・IP変更時)
配信サーバのIPが `cert.cnf` の `[alt]` と違う場合は、先に `cert.cnf` を編集する。

```
cd server-https
openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout server.key -out server.crt -days 825 -config cert.cnf
```

## 起動
```
# 管理者権限(標準の443番で配信)
python serve_https.py 443

# 一般権限で試すとき(8443番)
python serve_https.py 8443
```

閲覧(A氏)側は `https://<サーバのIP>/` を開く。

## 自己署名証明書の注意
- ブラウザに「安全ではない/この接続ではプライバシーが保護されません」と警告が出る。
  実験用途なので「詳細設定 → アクセスする」で進めてよい。
- 警告を消したい場合は、閲覧PCに `server.crt` を「信頼されたルート証明機関」として取り込む。
- `cert.cnf` に配信サーバのIPを入れてあるので、IPでアクセスしても証明書が一致する。
