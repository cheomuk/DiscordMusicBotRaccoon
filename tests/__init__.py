import os

# raccoon.config 는 import 할 때 환경 변수를 검사한다.
os.environ["DISCORD_TOKEN"] = "test"
os.environ["BOT_CHANNEL_ID"] = "1"
os.environ["YTDLP_COOKIES_FILE"] = ""
