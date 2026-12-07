# 듄2 용아맥 오픈 알림 봇

CGV 용산아이파크몰 IMAX관에 **듄-파트 2 특별판** 회차가 새로 열리거나 취소표가 생기면 알려줍니다 (내 디스코드 채널, ntfy 앱, 텔레그램 중 설정한 곳).

- 감시 날짜: 12/10, 12/13, 12/14, 12/15 (`watch.py`의 `WATCH_DATES`)
- 확인 주기: 약 40초 (GitHub Actions가 10분마다 깨우고, 한 번 돌면 50분 동안 반복)
- 12/15이 지나면 자동으로 멈춤
- 자동 예매나 로그인은 하지 않고 알림만 보냄

## 설정 (휴대폰으로 가능)

### 내 디스코드 채널로 받기
1. 디스코드 앱에서 내 서버 만들기 (+ → 서버 만들기 → 직접 만들기)
2. 알림 받을 채널 → 채널 설정 → 연동(Integrations) → 웹후크 → 새 웹후크 → **웹후크 URL 복사**
3. 이 저장소 → Settings → Secrets and variables → Actions → New repository secret
   - `DISCORD_WEBHOOK_URL` = 2번 URL
4. 디스코드 서버 알림 설정을 "모든 메시지"로 (오픈/취소표 알림엔 @everyone 이 붙어서 소리 남)

### 폰 푸시로 받기 (ntfy, 선택)
1. 앱스토어에서 **ntfy** 앱 설치 → 알림 허용
2. 앱에서 `+` → 토픽 이름 입력 (남이 못 맞히게 길게, 예: `bonggu-dune2-x7k2q9`) → Subscribe
3. 이 저장소 → Settings → Secrets and variables → Actions → New repository secret
   - `NTFY_TOPIC` = 2번 토픽 이름

### 텔레그램으로도 받기 (선택)
- `@BotFather` → `/newbot` → 토큰을 `TELEGRAM_TOKEN` 시크릿으로
- `@userinfobot`이 알려주는 Id 숫자를 `TELEGRAM_CHAT_ID` 시크릿으로

### 실행
- Actions 탭 → 워크플로 사용 허용 → `dune2-yongsan-imax` → Run workflow
  - `테스트 알림만 보내기` 체크하고 실행 → 폰에 테스트 알림이 오면 연결 완료
  - 체크 없이 한 번 더 실행 → "감시 시작" 메시지와 현재 열린 회차 목록이 옴

## 끄기

Actions 탭 → `dune2-yongsan-imax` → 오른쪽 위 `···` → Disable workflow
