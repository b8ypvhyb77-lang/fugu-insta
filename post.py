#!/usr/bin/env python3
"""フグ練習会インスタ 自動投稿（クロコ作）

posts.csv の「承認」が OK で「投稿済み」が空の行のうち、今日(日本時間, 朝6時以降)の分と
出し損ねたここ3日の分を投稿する。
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
POST_HOUR = 6  # 今日の分はこの時刻(日本時間)以降の最初の実行で投稿する（深夜0〜6時は避ける）
CATCHUP_DAYS = 3  # 出し損ねた分はこの日数前まで、次の実行で出す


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
    def ready(r):
        return r["承認"].strip().upper() == "OK" and not r["投稿済み"].strip()
    catchup_from = (now - timedelta(days=CATCHUP_DAYS)).strftime("%Y-%m-%d")
    # 出し損ねた分（ここ数日）は時刻に関係なく次の実行で出す
    late = [r for r in rows if ready(r) and catchup_from <= r["日付"].strip() < today]
    for r in rows:
        if ready(r) and r["日付"].strip() < catchup_from:
            print(f"::warning::日付が過ぎたので出していません: {r['日付']} {r['ファイル']}")
    # 今日の分は朝6時以降の最初の実行で出す（GitHub の予約実行は1日数回・時刻バラバラなので、時刻より日付を守る）
    todays = [r for r in rows if ready(r) and r["日付"].strip() == today]
    if todays and now.hour < POST_HOUR and "--now" not in sys.argv:
        print(f"{today}: {POST_HOUR}時前なので今日の分は待ちます（{now:%H:%M}）")
        todays = []
    targets = late + todays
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
        # 1件ごとに記録（あとの投稿が失敗しても、出した分を二重に出さないように）
        with open(CSV_PATH, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
