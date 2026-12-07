"""CGV 용산아이파크몰 IMAX 듄2 특별판 회차 감시 -> 텔레그램 알림.

GitHub Actions 에서 한 번 실행되면 RUN_MINUTES 동안 POLL_SECONDS 간격으로 확인하고
state.json 에 본 회차를 저장한 뒤 끝난다. 표준 라이브러리만 쓴다.

알림 종류
  - 새 회차 오픈: 감시 날짜에 처음 보는 회차가 생기면
  - 취소표: 잔여좌석 0 이던 회차에 자리가 다시 생기면
"""

import gzip
import http.client
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(HERE, "state.json")

SITE_NO = os.environ.get("SITE_NO", "0013")          # 용산아이파크몰
SCREEN_KEYWORDS = ("IMAX", "아이맥스")
MOVIE_KEYWORD = os.environ.get("MOVIE_KEYWORD", "듄")
MOVIE_EXTRA = os.environ.get("MOVIE_EXTRA", "파트 2")  # 듄3 와 구분
DATES = [d.strip() for d in os.environ.get(
    "WATCH_DATES", "20261210,20261213,20261214,20261215").split(",") if d.strip()]
POLL_SECONDS = int(os.environ.get("POLL_SECONDS", "40"))
RUN_MINUTES = int(os.environ.get("RUN_MINUTES", "50"))

TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")  # ntfy 앱에서 구독할 토픽 이름
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK_URL", "")  # 내 디스코드 채널 웹후크

HOST = "cgv.co.kr"
# Referer 가 없으면 CGV 앞단(Cloudflare)이 403 을 준다.
HEADERS = {
    "accept": "application/json",
    "accept-encoding": "gzip",
    "accept-language": "ko-KR",
    "referer": "https://cgv.co.kr/cnm/movieBook/cinema",
    "user-agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
                   "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"),
}
BOOK_URL = "https://cgv.co.kr/cnm/movieBook/cinema?siteNo=0013"


def log(msg):
    print(f"[{datetime.now(KST):%m-%d %H:%M:%S}] {msg}", flush=True)


def fetch_day(ymd):
    """그 날 용산 회차 원본 목록. HTTP/1.1 (http.client) 이어야 차단되지 않는다."""
    qs = f"coCd=A420&siteNo={SITE_NO}&scnYmd={ymd}&rtctlScopCd=01"
    conn = http.client.HTTPSConnection(HOST, timeout=20)
    try:
        conn.request("GET", f"/api/v1/booking/searchMovScnInfo?{qs}", headers=HEADERS)
        resp = conn.getresponse()
        raw = resp.read()
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status}")
        if resp.headers.get("content-encoding") == "gzip":
            raw = gzip.decompress(raw)
    finally:
        conn.close()
    data = json.loads(raw).get("data")
    return data or []


def pick(row, *names):
    """필드 이름 대소문자가 바뀌어도 찾도록."""
    low = {str(k).lower(): v for k, v in row.items()}
    for n in names:
        if n.lower() in low and low[n.lower()] not in (None, ""):
            return low[n.lower()]
    return None


def is_target(row):
    title = str(pick(row, "prodNm", "movNm") or "")
    screen = " ".join(str(pick(row, k) or "") for k in
                      ("scnsNm", "tcscnsGradNm", "sascnsGradNm"))
    is_imax = any(k in screen for k in SCREEN_KEYWORDS) or pick(row, "scnsNo") == "018"
    is_movie = MOVIE_KEYWORD in title and MOVIE_EXTRA.replace(" ", "") in title.replace(" ", "")
    return is_imax and is_movie


def seats_of(row):
    v = pick(row, "frSeatCnt", "remainSeatCnt", "remainingSeatCnt", "availableSeatCnt")
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def hhmm(t):
    t = str(t or "")
    return f"{t[:2]}:{t[2:4]}" if len(t) >= 4 else t


def sessions(ymd, rows):
    out = {}
    for row in rows:
        if not is_target(row):
            continue
        start = str(pick(row, "scnsrtTm") or "")
        end = str(pick(row, "scnendTm", "scnsEndTm") or "")
        out[f"{ymd}|{start}"] = {
            "date": ymd, "start": start, "end": end, "seats": seats_of(row),
            "title": str(pick(row, "prodNm", "movNm") or ""),
        }
    return out


def label(s):
    d = datetime.strptime(s["date"], "%Y%m%d")
    wd = "월화수목금토일"[d.weekday()]
    seats = "?" if s["seats"] is None else s["seats"]
    end = f"~{hhmm(s['end'])}" if s["end"] else ""
    return f"{d.month}/{d.day}({wd}) {hhmm(s['start'])}{end} · 잔여 {seats}석"


def _post(url, payload, what):
    # user-agent 가 없으면 Discord 앞단이 403(1010) 을 준다.
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"content-type": "application/json", "user-agent": "dune-alert/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
    except (urllib.error.URLError, OSError) as e:
        log(f"{what} 전송 실패: {e}")


def send(text):
    """디스코드 / ntfy / 텔레그램 중 설정된 곳으로 모두 보낸다."""
    if not (DISCORD_WEBHOOK or NTFY_TOPIC or (TOKEN and CHAT_ID)):
        log(f"(알림 채널 미설정) {text}")
        return
    if DISCORD_WEBHOOK:
        urgent = any(k in text.split("\n", 1)[0] for k in ("오픈", "취소표"))
        # @everyone 을 붙여야 폰에 소리 나는 푸시가 확실히 온다. flags 4 = 링크 미리보기 끔
        _post(DISCORD_WEBHOOK, {
            "content": ("@everyone " if urgent else "") + text, "flags": 4,
            "allowed_mentions": {"parse": ["everyone"]},
        }, "디스코드")
    if NTFY_TOPIC:
        title, _, body = text.partition("\n")
        _post("https://ntfy.sh/", {
            "topic": NTFY_TOPIC, "title": title, "message": body.strip() or title,
            "priority": 5 if ("오픈" in title or "취소표" in title) else 3,
            "click": BOOK_URL,
        }, "ntfy")
    if TOKEN and CHAT_ID:
        _post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
              {"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": True},
              "텔레그램")


def load_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"seen": {}, "baseline_done": False, "fail_alerted": False}


def save_state(state):
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)


def check(state):
    """한 바퀴 확인. 보낼 알림 문구 목록을 돌려준다."""
    today = datetime.now(KST).strftime("%Y%m%d")
    msgs, opened, refilled = [], [], []
    for ymd in DATES:
        if ymd < today:
            continue
        found = sessions(ymd, fetch_day(ymd))
        for key, s in found.items():
            old = state["seen"].get(key)
            if old is None:
                opened.append(s)
            elif (old.get("seats") == 0) and (s["seats"] or 0) > 0:
                refilled.append(s)
            state["seen"][key] = s
        time.sleep(1.5)  # 날짜 사이 간격 (요청 몰지 않게)
    if not state.get("baseline_done"):
        state["baseline_done"] = True
        cur = [s for s in state["seen"].values()]
        body = "\n".join(label(s) for s in sorted(cur, key=lambda x: (x["date"], x["start"])))
        msgs.append("✅ 듄2 용아맥 감시 시작\n감시 날짜: " + ", ".join(
            f"{d[4:6]}/{d[6:]}" for d in DATES) + "\n\n현재 열린 회차:\n" + (body or "아직 없음"))
        return msgs
    if opened:
        body = "\n".join(label(s) for s in sorted(opened, key=lambda x: (x["date"], x["start"])))
        msgs.append(f"🎬 듄2 용아맥 예매 오픈!\n{body}\n\n{BOOK_URL}")
    if refilled:
        body = "\n".join(label(s) for s in refilled)
        msgs.append(f"🎟 취소표 생김\n{body}\n\n{BOOK_URL}")
    return msgs


def main():
    if "--test" in sys.argv:
        send("🔔 테스트 알림: 듄2 용아맥 감시 봇 연결 완료")
        return
    state = load_state()
    deadline = time.monotonic() + RUN_MINUTES * 60
    fails = 0
    while True:
        try:
            for m in check(state):
                send(m)
            fails = 0
            if state.get("fail_alerted"):
                state["fail_alerted"] = False
                send("✅ CGV 확인 다시 정상")
            save_state(state)
        except Exception as e:  # noqa: BLE001 - 어떤 오류든 감시는 계속
            fails += 1
            log(f"확인 실패 {fails}회: {e}")
            if fails == 3 and not state.get("fail_alerted"):
                state["fail_alerted"] = True
                save_state(state)
                send(f"⚠️ CGV 확인이 3번 연속 실패했어요: {e}\n앱에서 직접 확인해 주세요.")
        if time.monotonic() + POLL_SECONDS > deadline:
            break
        time.sleep(POLL_SECONDS + random.uniform(-8, 8))
    log("이번 실행 종료")


if __name__ == "__main__":
    main()
