import asyncio
import time

import discord
import yt_dlp as youtube_dl

from raccoon.config import COOKIE_FILE
from raccoon.player.track_queue import Track

# YouTube 스트림 주소는 약 6시간 뒤 만료된다. 긴 곡도 끝까지 재생되도록 여유를 둔다.
STREAM_URL_TTL = 60 * 60


class YTDLSource(discord.PCMVolumeTransformer):
    def __init__(self, source, *, volume=0.5):
        super().__init__(source, volume)
        self.has_audio = False  # 주소가 막히면 오류 없이 바로 끝나므로 직접 확인한다.

    @classmethod
    def from_stream(cls, stream_url, *, volume):
        return cls(discord.FFmpegPCMAudio(stream_url, **ffmpeg_options), volume=volume)

    def read(self):
        data = super().read()
        if data:
            self.has_audio = True
        return data


async def fetch_track(query: str) -> Track:
    """링크나 검색어로 곡 정보를 찾는다."""
    data = await _extract(query)
    return Track(
        title=data.get('title') or query,
        url=data.get('webpage_url') or query,
        stream_url=data['url'],
        stream_fetched_at=time.monotonic(),
        stream_available_at=data.get('available_at') or 0,
    )


async def fetch_stream_url(track: Track) -> str:
    """재생할 스트림 주소를 돌려준다.

    받아 둔 주소가 오래됐으면 새로 가져오고, 아직 열리지 않은 주소면 열릴 때까지 기다린다.
    """
    if track.stream_url is None or time.monotonic() - track.stream_fetched_at > STREAM_URL_TTL:
        data = await _extract(track.url)
        track.stream_url = data['url']
        track.stream_fetched_at = time.monotonic()
        track.stream_available_at = data.get('available_at') or 0
    await asyncio.sleep(max(0, track.stream_available_at - time.time()))
    return track.stream_url


async def _extract(query: str) -> dict:
    loop = asyncio.get_running_loop()
    data = await loop.run_in_executor(None, lambda: ytdl.extract_info(query, download=False))
    if 'entries' in data:
        # 검색 결과나 재생 목록이면 첫 번째 항목을 사용한다.
        entries = list(data['entries'])
        if not entries:
            raise LookupError('검색 결과가 없습니다.')
        data = entries[0]
    return data


ytdl_format_options = {
    'format': 'bestaudio/best',
    'noplaylist': True,
    'nocheckcertificate': True,
    'ignoreerrors': False,
    'logtostderr': False,
    'quiet': True,
    'no_warnings': True,
    'default_search': 'auto',
    'source_address': '0.0.0.0',  # ipv6 사용 중이라면 필요 없을 수 있습니다.
    'cookiefile': COOKIE_FILE,
}

ffmpeg_options = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn -b:a 192k',
}

ytdl = youtube_dl.YoutubeDL(ytdl_format_options)
