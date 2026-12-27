## 디스코드 음악봇 "Raccoon"

![다운로드](https://github.com/user-attachments/assets/d0f28f10-28d5-4baf-8a12-88a458aaf1a5)

### 제작 목적
- 최근 퍼블릭 음악봇들이 자주 고장나는 바람에 사람들이 불편을 호소함.
- 이로 인해 서버 고유의 음악봇을 의뢰 받아 제작하게 됨.

### 지원되는 기능
아래 명령어는 기본 접두사 `>` 기준입니다. `.env` 의 `COMMAND_PREFIX` 를 바꾸면 그 접두사를 사용합니다. (클라우드 예시 파일은 `!`)

- 입장 : >j 혹은 >p
- 퇴장 : >x
- 재생 : >p (Playlist 목록 추가 가능)
- 볼륨 조절 : >v 0 ~ 100
- 일시 중지 : >ps 혹은 Pause 버튼
- 다시 재생 : >rs 혹은 Resume 버튼
- 이전 재생 : >b 혹은 Back 버튼
- 예약 취소 : >e int
- 순서 변경 : >m int int (현재 위치, 이동할 위치)
- 셔플 : >sh 혹은 Shuffle 버튼
- 재생 목록 : >pl 혹은 Playlist 버튼
- 스킵 : >s 혹은 Skip 버튼
- 반복 : >r 혹은 Repeat 버튼
- 도움말 : >h 혹은 Help 버튼

### 실행 방법
Docker 와 Docker Compose 가 필요합니다. 집 서버와 클라우드는 `.env` 만 다르고 명령은 같습니다.

**1. 환경 파일 만들기**

| 실행 위치 | 명령 |
|---|---|
| 집 서버 | `cp .env.home.example .env` |
| 클라우드 (Linux) | `cp .env.cloud.example .env && mkdir -p secrets` |

`.env` 에 다음 값을 채웁니다.
- `DISCORD_TOKEN` : Discord Developer 에서 발급받은 봇 토큰. Developer Portal 에서 Message Content Intent 도 켜야 합니다.
- `BOT_CHANNEL_ID` : 봇 전용 채널의 ID (개발자 모드로 확인 가능)
- `COMMAND_PREFIX` : 명령어 접두사 (기본값 `>`)

> **주의:** 봇은 시작하거나 재접속할 때 `BOT_CHANNEL_ID` 채널의 메시지를 최대 100개 지웁니다. 반드시 봇 전용 채널을 지정하세요.

**2. 실행**
```
docker compose up -d --build
docker compose logs -f
```
설정값이 잘못되면 봇이 재시작을 반복합니다. 이때는 로그에 나온 안내에 따라 `.env` 를 고친 뒤 다시 실행하세요.

### 두 곳에서 동시에 실행할 때
같은 토큰으로 동시에 켜면 명령 하나에 봇 두 개가 반응합니다. Discord Developer 에서 봇을 두 개 만들고, 두 `.env` 의 토큰, 채널, 접두사를 모두 다르게 지정하세요. 한 번에 한 곳에서만 켠다면 같은 토큰을 써도 됩니다.

### YouTube 재생이 막힐 때
**1. yt-dlp 업데이트.** 가장 먼저 시도할 방법입니다.
```
docker compose build --pull --no-cache
docker compose up -d
```

**2. 쿠키 사용 (클라우드).** 로그에 `Sign in to confirm you’re not a bot` 이 계속 나올 때만 사용합니다. **계정이 정지될 수 있으니 본계정은 쓰지 마세요.** 쿠키를 써도 해결되지 않을 수 있습니다.
1. 부계정으로 로그인한 브라우저에서 뽑은 `cookies.txt` 를 `secrets/cookies.txt` 에 둡니다.
2. 컨테이너가 읽을 수 있게 권한을 맞춥니다: `sudo chown 1000 secrets/cookies.txt && sudo chmod 600 secrets/cookies.txt`
3. `.env` 의 `YTDLP_COOKIES_FILE` 줄에서 주석을 풀고 `docker compose up -d` 를 실행합니다.

클라우드 IP 는 가정용 회선보다 자주 막힙니다. 클라우드에서 계속 막히면 집 서버를 사용하세요.

### 알려진 문제
[#1](https://github.com/cheomuk/DiscordMusicBotRaccoon/issues/1) 에서 단계별로 고치고 있습니다.
- 반복, 이전 재생, 셔플, 예약 취소가 정상적으로 동작하지 않습니다.
- 여러 Discord 서버에서 함께 쓰면 재생 목록이 섞입니다. 봇 하나는 서버 한 곳에서만 사용하세요.
- 대기 중인 곡마다 메모리를 사용합니다. 클라우드는 메모리를 768MB 로 제한하므로, 20곡 이상 쌓아 두지 않는 것이 좋습니다.
