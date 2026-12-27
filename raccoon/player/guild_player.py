import asyncio
import logging
from collections.abc import Awaitable, Callable

import discord

from raccoon.player.source import YTDLSource, fetch_stream_url
from raccoon.player.track_queue import Track, TrackQueue

log = logging.getLogger(__name__)


class GuildPlayer:
    """Discord 서버 한 곳의 재생을 담당한다.

    곡을 재생하는 곳은 _run 루프 하나뿐이다. 스킵 같은 명령은 대기열 위치를 먼저 바꾸고
    현재 곡을 멈추기만 하며, 다음에 무엇을 재생할지는 루프가 대기열을 보고 정한다.
    """

    def __init__(self, guild: discord.Guild, show_title: Callable[[str | None], Awaitable[None]]):
        self.guild = guild
        self.queue = TrackQueue()
        self.volume = 0.5
        self.session = 0  # 퇴장하거나 연결이 끊길 때마다 바뀐다. 그 전에 받은 요청을 가려낸다.
        self.add_lock = asyncio.Lock()  # 요청한 순서대로 곡을 추가한다.
        self.connection_lock = asyncio.Lock()  # 입장과 퇴장이 겹치지 않게 한다.
        self._show_title = show_title
        self._text_channel = None
        self._source: YTDLSource | None = None
        self._task: asyncio.Task | None = None
        self._interrupted = False  # 명령이 이미 대기열 위치를 옮겼다는 표시

    def enqueue(self, track: Track, text_channel):
        self._text_channel = text_channel
        self.queue.add(track)
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    def skip(self):
        self.queue.skip()
        self._interrupt()

    def previous(self) -> bool:
        if not self.queue.previous():
            return False
        self._interrupt()
        return True

    def remove(self, position: int) -> Track:
        removing_current = position == self.queue.index
        track = self.queue.remove(position)
        if removing_current:
            self._interrupt()
        return track

    def set_volume(self, volume: float):
        self.volume = volume
        if self._source is not None:
            self._source.volume = volume

    async def leave(self):
        """재생을 끝내고 대기열을 비운 뒤 음성 채널에서 나간다."""
        self.session += 1
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._source = None
        self.queue.clear()
        async with self.connection_lock:
            if self.guild.voice_client is not None:
                # force 가 없으면 연결이 잠시 끊긴 동안에는 퇴장 요청을 보내지 않는다.
                await self.guild.voice_client.disconnect(force=True)
        await self._update_panel(None)

    def _interrupt(self):
        self._interrupted = True
        if self.guild.voice_client is not None:
            self.guild.voice_client.stop()

    async def _run(self):
        while True:
            if self.queue.current is None:
                message = "플레이리스트가 모두 재생되었습니다."
            elif not await self._voice_ready():
                self.session += 1
                message = "음성 채널 연결이 끊겨 재생을 종료합니다."
            else:
                await self._play_current()
                continue

            self.queue.clear()
            await self._update_panel(None)
            await self._notify(message)
            # 안내를 보내는 사이에 새 곡이 추가됐으면 이어서 재생한다.
            if self.queue.current is None:
                return

    async def _voice_ready(self) -> bool:
        """일시적인 끊김이면 discord.py 가 다시 연결할 때까지 기다린다."""
        loop = asyncio.get_running_loop()
        started = loop.time()
        # 완전히 끊기면 discord.py 가 voice_client 를 없앤다. wait_until_connected 는
        # 재연결을 시도하는 도중에도 풀리므로 쓰지 않고 상태를 직접 확인한다.
        while (voice := self.guild.voice_client) is not None:
            if voice.is_connected():
                return True
            if loop.time() - started > voice.timeout:
                return False
            await asyncio.sleep(0.1)
        return False

    async def _play_current(self):
        self._interrupted = False
        track = self.queue.current
        if track is None:
            return

        loop = asyncio.get_running_loop()
        finished = asyncio.Event()
        errors = []

        def after(error):  # 재생 스레드에서 호출된다.
            if error:
                errors.append(error)
            loop.call_soon_threadsafe(finished.set)

        try:
            stream_url = await fetch_stream_url(track)
            voice = self.guild.voice_client
            # 주소를 가져오는 사이에 곡이 바뀌었거나 연결이 끊겼으면 _run 에서 다시 판단한다.
            if self._interrupted or voice is None or not voice.is_connected():
                return
            if voice.is_playing():
                voice.stop()  # 연결이 끊겨 중단된 재생은 discord.py 에 '재생 중'으로 남아 있다.
            source = YTDLSource.from_stream(stream_url, volume=self.volume)
            voice.play(source, after=after)
        except Exception as error:
            if not self._interrupted:
                await self._fail(track, error)
            return

        self._source = source
        await self._update_panel(track.title)
        await self._notify(f"Now playing: {track.title}", delete_after=5)
        await finished.wait()
        self._source = None

        voice = self.guild.voice_client
        if self._interrupted or voice is None or not voice.is_connected():
            return
        if voice.is_playing():
            return  # 곡이 끝난 것이 아니라 연결이 끊겨 중단됐다. 같은 곡을 다시 재생한다.
        if errors or not source.has_audio:
            await self._fail(track, errors[0] if errors else "받은 음원 데이터가 없습니다.")
        else:
            self.queue.advance()

    async def _fail(self, track: Track, error):
        """실패한 곡은 반복 모드여도 넘긴다. 그러지 않으면 YouTube 에 끝없이 재요청한다."""
        log.error("재생 실패: %s (%s): %s", track.title, track.url, error)
        track.stream_url = None
        self.queue.skip()
        await self._notify(f"'{track.title}' 을(를) 재생하지 못해 넘어갑니다.")

    # 메시지 전송이나 패널 갱신에 실패해도 음악은 계속 재생한다.
    async def _notify(self, text: str, delete_after: float = 10):
        try:
            await self._text_channel.send(text, delete_after=delete_after)
        except Exception:
            log.exception("안내 메시지를 보내지 못했습니다.")

    async def _update_panel(self, title: str | None):
        try:
            await self._show_title(title)
        except Exception:
            log.exception("재생 패널을 갱신하지 못했습니다.")
