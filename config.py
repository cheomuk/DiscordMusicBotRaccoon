import os


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"환경 변수 {name} 이(가) 비어 있습니다. .env 파일을 확인해주세요.")
    return value


def _channel_id() -> int:
    value = _required("BOT_CHANNEL_ID")
    if not value.isdecimal():
        raise SystemExit("BOT_CHANNEL_ID 는 숫자로 된 채널 ID 여야 합니다.")
    return int(value)


def _cookie_file() -> str | None:
    path = os.getenv("YTDLP_COOKIES_FILE", "").strip()
    if not path:
        return None
    if not (os.path.isfile(path) and os.access(path, os.R_OK)):
        raise SystemExit(f"YTDLP_COOKIES_FILE 을 읽을 수 없습니다: {path}")
    return path


TOKEN = _required("DISCORD_TOKEN")
CHANNEL_ID = _channel_id()
COMMAND_PREFIX = os.getenv("COMMAND_PREFIX", "").strip() or ">"
COOKIE_FILE = _cookie_file()
