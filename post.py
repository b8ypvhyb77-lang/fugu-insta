#!/usr/bin/env python3
"""フグ練習会インスタ 自動投稿（クロコ作）

posts.csv の「日付」が今日(日本時間)で、「承認」が OK、「投稿済み」が空の行を投稿する。
ファイルが .jpg/.jpeg ならフィード画像、.mp4/.mov ならリール。
必要な環境変数:
  IG_USER_ID      Instagramビジネスアカウントの数字ID
  IG_TOKEN        Facebookページのアクセストークン（期限なし）
  MEDIA_BASE_URL  images/ が公開されているURL（例 https://raw.githubusercontent.com/ユーザー/リポジトリ/main/images）
使い方: python3 post.py            本番
        python3 post.py --dry-run  投稿せず確認だけ
"""
import csv, json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

API = "https://graph.facebook.com/v21.0"
HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, "posts.csv")
JST = timezone(timedelta(hours=9))
DRY = "--dry-run" in sys.argv
POST_HOUR = 20  # この時刻(日本時間)より後の実行でだけ投稿する


def fail(msg):
    # ::error:: を付けると、ログインしなくても GitHub の Annotations に理由が出る
    print(f"::error::{msg}")
    sys.exit(1)


def api(method, path, **params):
    data = urllib.parse.urlencode(params).encode()
    url = f"{API}/{path}"
    if method == "GET":
        req = urllib.request.Request(f"{url}?{data.decode()}")
    else:
        req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        fail(f"APIエラー {e.code}: {e.read().decode()}")


def fname_hint(cid, token):
    try:
        return api("GET", cid, fields="status", access_token=token).get("status", "")
    except SystemExit:
        return ""


def wait_ready(cid, token):
    for _ in range(60):  # 最大10分
        st = api("GET", cid, fields="status_code", access_token=token).get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            fail(f"メディア処理失敗: {st} {fname_hint(cid, token)}")
        time.sleep(10)
    fail("メディア処理がタイムアウト")


def publish(row, uid, token, base):
    fname = row["ファイル"].strip()
    url = f"{base.rstrip('/')}/{urllib.parse.quote(fname)}"
    caption = row["キャプション"]
    if fname.lower().endswith((".mp4", ".mov")):
        params = dict(media_type="REELS", video_url=url, caption=caption, share_to_feed="true")
    else:
        params = dict(image_url=url, caption=caption)
    cid = api("POST", f"{uid}/media", access_token=token, **params)["id"]
    wait_ready(cid, token)
    return api("POST", f"{uid}/media_publish", creation_id=cid, access_token=token)["id"]


def main():
    now = datetime.now(JST)
    today = now.strftime("%Y-%m-%d")
    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
        fields = list(rows[0].keys()) if rows else []
    targets = [r for r in rows if r["日付"].strip() == today
               and r["承認"].strip().upper() == "OK" and not r["投稿済み"].strip()]
    # 投稿されずに日付が過ぎた行は自動では出さず、知らせるだけ
    for r in rows:
        if (r["日付"].strip() < today and r["承認"].strip().upper() == "OK"
                and not r["投稿済み"].strip()):
            print(f"::warning::未投稿のまま日付が過ぎています: {r['日付']} {r['ファイル']}")
    # GitHub の予約実行は何時間も遅れることがあるので、毎時動かして20時以降だけ投稿する
    if targets and now.hour < POST_HOUR and "--now" not in sys.argv:
        print(f"{today}: {POST_HOUR}時前なので待ちます（{now:%H:%M}）")
        return
    if not targets:
        print(f"{today}: 投稿するものはありません")
        if not DRY and os.environ.get("IG_TOKEN"):
            me = api("GET", os.environ["IG_USER_ID"], fields="username", access_token=os.environ["IG_TOKEN"])
            print(f"接続確認OK: @{me.get('username')}")
        return
    for r in targets:
        if not os.path.exists(os.path.join(HERE, "images", r["ファイル"].strip())):
            fail(f"画像がありません: images/{r['ファイル']}")
        if DRY:
            print(f"[確認のみ] {today} {r['ファイル']}\n{r['キャプション']}\n")
            continue
        mid = publish(r, os.environ["IG_USER_ID"], os.environ["IG_TOKEN"], os.environ["MEDIA_BASE_URL"])
        r["投稿済み"] = datetime.now(JST).strftime("%Y-%m-%d %H:%M") + f" id={mid}"
        print(f"投稿しました: {r['ファイル']} ({mid})")
    if not DRY:
        with open(CSV_PATH, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
