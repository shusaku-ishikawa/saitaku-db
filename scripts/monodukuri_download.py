"""ものづくり補助金の採択者一覧PDFと、回ごとの採択者数が載ったページを raw/monodukuri/ に取得する。

使い方: python3 -I scripts/monodukuri_download.py
入力: raw/monodukuri/urls.txt（PDFの一覧。./common/bunsho/<型>/<回>/<名前>.pdf）
出力: raw/monodukuri/saitaku.html と <型>__<回>__<名前>.pdf（既に正しいPDFがあれば取り直さない）
"""
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw" / "monodukuri"
BASE = "https://portal.monodukuri-hojo.jp/"
UA = {"User-Agent": "Mozilla/5.0"}


def fetch(url):
    # 第19〜23回はファイル名が日本語なので、パスを URL エンコードする
    with urllib.request.urlopen(urllib.request.Request(urllib.parse.quote(url, safe=":/"), headers=UA), timeout=60) as r:
        return r.read()


def main():
    (RAW / "saitaku.html").write_bytes(fetch(BASE + "saitaku.html"))
    failed = []
    for line in (RAW / "urls.txt").read_text(encoding="utf-8").split():
        rel = line.removeprefix("./")
        out = RAW / rel.removeprefix("common/bunsho/").replace("/", "__")
        if out.exists() and out.read_bytes()[:5] == b"%PDF-":
            continue
        body = fetch(BASE + rel)
        if body[:5] != b"%PDF-":
            failed.append(rel)
            continue
        out.write_bytes(body)
        time.sleep(1)
    print(f"done; not a PDF: {len(failed)}", *failed, sep="\n  ")


if __name__ == "__main__":
    main()
