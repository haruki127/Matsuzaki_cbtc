#!/usr/bin/env python3
"""卒研成果物(static HTML)をHTTPSで配信する小さなサーバ。

- 配信するのは ../public だけ(このフォルダの server.key は配信しない)。
- 使い方: python serve_https.py [ポート]
    既定ポートは 443。443など1024未満は管理者/root権限が必要。
    例) 管理者で:  python serve_https.py 443
        一般権限で: python serve_https.py 8443
"""
import http.server
import ssl
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
WEBROOT = os.path.join(HERE, "..", "public")
CERT = os.path.join(HERE, "server.crt")
KEY = os.path.join(HERE, "server.key")
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 443


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=WEBROOT, **kwargs)


def main():
    if not (os.path.exists(CERT) and os.path.exists(KEY)):
        sys.exit("証明書が見つかりません。先に make_cert を実行してください。")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=CERT, keyfile=KEY)
    httpd = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    print("配信元: " + os.path.abspath(WEBROOT))
    print("URL   : https://0.0.0.0:%d/  (Ctrl+C で停止)" % PORT)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n停止しました。")


if __name__ == "__main__":
    main()
