"""실제 discord.py 재생 스레드로 GuildPlayer 를 검증한다. 네트워크 연결은 사용하지 않는다."""
import asyncio
import time
import types
import unittest
from unittest import mock

import discord

from raccoon.player import guild_player, source
from raccoon.player.guild_player import GuildPlayer
from raccoon.player.track_queue import Track

FRAME = b"\x01" * discord.opus.Encoder.FRAME_SIZE


class Clip(discord.AudioSource):
    """frames 만큼 소리를 내는 가짜 음원. 주소는 '제목:프레임 수' 형식이다."""

    def __init__(self, stream_url):
        self.title, frames = stream_url.split(":")
        self.frames = int(frames)

    def read(self):
        if self.frames == 0:
            return b""
        self.frames -= 1
        return FRAME


class StubVoice(discord.VoiceClient):
    """play, stop, pause 와 재생 스레드는 discord.py 것을 그대로 쓰고 전송만 막는다."""

    def __init__(self, guild):
        self._guild = guild
        self._player = None
        self.client = types.SimpleNamespace(loop=asyncio.get_running_loop())
        self.connected = True
        self.heard = []  # 소리가 실제로 나간 곡을 순서대로 기록

    guild = property(lambda self: self._guild)
    timeout = property(lambda self: 1)
    ws = property(lambda self: types.SimpleNamespace(speak=mock.AsyncMock()))

    def is_connected(self):
        return self.connected

    def wait_until_connected(self, timeout=None):
        return self.connected

    def send_audio_packet(self, data, *, encode=True):
        player = self._player
        if encode and player is not None:
            clip = player.source.original
            if not self.heard or self.heard[-1] is not clip:
                self.heard.append(clip)

    async def disconnect(self, *, force=False):
        self.connected = False
        self.stop()
        self._guild.voice_client = None

    @property
    def titles(self):
        return "".join(clip.title for clip in self.heard)


class GuildPlayerTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.extracted = []
        self.extract_delay = 0
        for patcher in (
            mock.patch.object(source, "_extract", self._extract),
            mock.patch.object(discord, "FFmpegPCMAudio", lambda url, **_: Clip(url)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    async def _extract(self, url):
        self.extracted.append(url)
        await asyncio.sleep(self.extract_delay)
        if url.startswith("bad"):
            raise RuntimeError("blocked")
        return {"url": url}

    def make_player(self):
        guild = types.SimpleNamespace()
        guild.voice_client = StubVoice(guild)
        channel = types.SimpleNamespace(send=mock.AsyncMock())
        player = GuildPlayer(guild, mock.AsyncMock())
        return player, guild.voice_client, channel

    def add(self, player, channel, *urls):
        for url in urls:
            player.enqueue(Track(url.split(":")[0], url), channel)

    async def until(self, condition, timeout=5):
        async with asyncio.timeout(timeout):
            while not condition():
                await asyncio.sleep(0.005)

    def messages(self, channel):
        return [call.args[0] for call in channel.send.await_args_list]

    async def test_plays_in_order_and_resets(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:3", "B:3", "C:3")
        await asyncio.wait_for(player._task, 5)
        self.assertEqual(voice.titles, "ABC")
        self.assertEqual(len(player.queue), 0)
        self.assertEqual(self.messages(channel)[-1], "플레이리스트가 모두 재생되었습니다.")
        self.add(player, channel, "D:3")
        await asyncio.wait_for(player._task, 5)
        self.assertEqual(voice.titles, "ABCD")

    async def test_repeat_has_audio_every_time_without_new_requests(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:3", "B:3")
        player.queue.repeat = True
        await self.until(lambda: len(voice.heard) >= 4)
        self.assertEqual(voice.titles[:4], "AAAA")
        self.assertEqual(self.extracted, ["A:3"])
        player.skip()
        await self.until(lambda: voice.titles.endswith("B"))

    async def test_previous_while_playing(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:3", "B:500")
        await self.until(lambda: voice.titles == "AB")
        self.assertTrue(player.previous())
        await self.until(lambda: voice.titles == "ABAB")

    async def test_skip_while_playing_and_paused(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:500", "B:500", "C:3")
        await self.until(lambda: voice.titles == "A")
        player.skip()
        await self.until(lambda: voice.titles == "AB")
        voice.pause()
        player.skip()
        await asyncio.wait_for(player._task, 5)
        self.assertEqual(voice.titles, "ABC")

    async def test_commands_while_resolving(self):
        self.extract_delay = 0.1
        for command in (GuildPlayer.skip, lambda player: player.remove(0)):
            with self.subTest(command=command):
                player, voice, channel = self.make_player()
                self.add(player, channel, "A:3", "B:3")
                await asyncio.sleep(0.02)
                command(player)
                await asyncio.wait_for(player._task, 5)
                self.assertEqual(voice.titles, "B")

    async def test_remove_current_plays_following_track(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:500", "B:3", "C:3")
        await self.until(lambda: voice.titles == "A")
        player.remove(0)
        await asyncio.wait_for(player._task, 5)
        self.assertEqual(voice.titles, "ABC")

    async def test_remove_current_last_track_ends(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:500")
        await self.until(lambda: voice.titles == "A")
        player.remove(0)
        await asyncio.wait_for(player._task, 5)
        self.assertFalse(voice.is_playing())

    async def test_failed_tracks_are_skipped_even_on_repeat(self):
        for broken in ("bad:1", "X:0"):  # 주소를 못 가져온 곡, 소리 없이 끝나는 곡
            with self.subTest(broken=broken):
                self.extracted.clear()
                player, voice, channel = self.make_player()
                self.add(player, channel, broken, "B:3")
                player.queue.repeat = True
                await self.until(lambda: "BB" in voice.titles)
                self.assertEqual(self.extracted.count(broken), 1)
                self.assertTrue(any("재생하지 못해" in text for text in self.messages(channel)))
                await player.leave()

    async def test_leave_while_playing_and_resolving(self):
        for delay in (0, 0.1):
            with self.subTest(delay=delay):
                self.extract_delay = delay
                player, voice, channel = self.make_player()
                self.add(player, channel, "A:500", "B:3")
                await asyncio.sleep(0.05)
                await player.leave()
                heard = voice.titles
                channel.send.reset_mock()
                await asyncio.sleep(0.2)
                self.assertEqual(voice.titles, heard)
                self.assertFalse(voice.is_playing())
                self.assertEqual(len(player.queue), 0)
                self.assertEqual(self.messages(channel), [])

    async def test_voice_reconnect_replays_current_track(self):
        for downtime in (0, 0.3):
            with self.subTest(downtime=downtime):
                player, voice, channel = self.make_player()
                self.add(player, channel, "A:30", "B:3")
                await self.until(lambda: voice.titles == "A")
                voice.connected = False
                # 재생 스레드가 재연결을 포기하면 discord.py 는 재생 중 상태로 남는다.
                await self.until(lambda: not voice._player.is_alive())
                self.assertTrue(voice.is_playing())
                await asyncio.sleep(downtime)
                voice.connected = True
                await asyncio.wait_for(player._task, 5)
                self.assertEqual(voice.titles, "AAB")
                self.assertFalse(any("못해" in text for text in self.messages(channel)))

    async def test_voice_reconnects_right_after_player_gave_up(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:30", "B:3")
        await self.until(lambda: voice.titles == "A")

        def give_up(timeout=None):
            voice.connected = True
            return False

        voice.wait_until_connected = give_up
        voice.connected = False
        await asyncio.wait_for(player._task, 5)
        self.assertEqual(voice.titles, "AAB")

    async def test_voice_never_reconnects(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:500")
        await self.until(lambda: voice.titles == "A")
        voice.connected = False
        await asyncio.wait_for(player._task, 5)
        self.assertEqual(len(player.queue), 0)
        voice.connected = True
        self.add(player, channel, "B:3")
        await asyncio.wait_for(player._task, 5)
        self.assertEqual(voice.titles, "AB")

    async def test_expired_stream_url_is_fetched_again(self):
        for age, requests in ((source.STREAM_URL_TTL - 60, 0), (source.STREAM_URL_TTL + 60, 1)):
            with self.subTest(age=age):
                self.extracted.clear()
                track = Track("A", "new", "old", time.monotonic() - age)
                url = await source.fetch_stream_url(track)
                self.assertEqual(url, "new" if requests else "old")
                self.assertEqual(len(self.extracted), requests)

    async def test_waits_until_stream_url_is_available(self):
        for cached in (True, False):
            with self.subTest(cached=cached):
                available_at = time.time() + 0.3
                extracted = {"url": "new", "available_at": available_at}
                track = Track("A", "page", "old" if cached else None, time.monotonic(), available_at if cached else 0)
                with mock.patch.object(source, "_extract", mock.AsyncMock(return_value=extracted)):
                    await source.fetch_stream_url(track)
                self.assertGreaterEqual(time.time(), available_at - 0.02)

    async def test_kicked_from_voice_clears_queue(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:500", "B:3")
        await self.until(lambda: voice.titles == "A")
        await voice.disconnect()
        await asyncio.wait_for(player._task, 5)
        self.assertEqual(voice.titles, "A")
        self.assertEqual(len(player.queue), 0)

    async def test_track_added_during_finish_message_is_played(self):
        player, voice, channel = self.make_player()

        async def send(text, **_):
            if "모두 재생" in text and voice.titles == "A":
                self.add(player, channel, "B:3")

        channel.send = send
        self.add(player, channel, "A:3")
        await asyncio.wait_for(player._task, 5)
        self.assertEqual(voice.titles, "AB")

    async def test_message_and_panel_errors_do_not_stop_music(self):
        player, voice, channel = self.make_player()
        channel.send.side_effect = RuntimeError("deleted")
        player._show_title.side_effect = RuntimeError("deleted")
        self.add(player, channel, "A:3", "B:3")
        with self.assertLogs(guild_player.log, "ERROR"):
            await asyncio.wait_for(player._task, 5)
        self.assertEqual(voice.titles, "AB")

    async def test_volume_carries_over_to_next_track(self):
        player, voice, channel = self.make_player()
        self.add(player, channel, "A:500", "B:500")
        await self.until(lambda: voice.titles == "A" and player._source is not None)
        player.set_volume(0.2)
        self.assertEqual(voice.source.volume, 0.2)
        player.skip()
        await self.until(lambda: voice.titles == "AB")
        self.assertEqual(voice.source.volume, 0.2)

    async def test_guilds_are_independent(self):
        first, first_voice, first_channel = self.make_player()
        second, second_voice, second_channel = self.make_player()
        self.add(first, first_channel, "A:500", "B:3")
        self.add(second, second_channel, "X:500", "Y:3")
        await self.until(lambda: first_voice.titles == "A" and second_voice.titles == "X")
        first.skip()
        await asyncio.wait_for(first._task, 5)
        self.assertEqual(first_voice.titles, "AB")
        self.assertEqual(second_voice.titles, "X")
        self.assertTrue(second_voice.is_playing())
