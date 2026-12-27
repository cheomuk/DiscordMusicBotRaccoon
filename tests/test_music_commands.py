import asyncio
import types
import unittest
from unittest import mock

import discord

from raccoon.cogs import music
from raccoon.cogs.music import Music
from raccoon.player.track_queue import Track
from tests.test_guild_player import Clip, StubVoice


class PlayCommandTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        for patcher in (
            mock.patch.object(music, "fetch_track", self._fetch_track),
            mock.patch.object(discord, "FFmpegPCMAudio", lambda url, **_: Clip(url)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.cog = Music(mock.MagicMock(get_cog=lambda name: None))
        self.guild = types.SimpleNamespace(id=1, voice_client=None)
        self.voices = []
        self.sent = []

    async def _fetch_track(self, url):
        await asyncio.sleep(0.2 if url[0] == "A" else 0.05)  # 먼저 요청한 곡이 더 오래 걸린다.
        return Track(url[0], url, url, float("inf"))

    async def _connect(self):
        self.guild.voice_client = StubVoice(self.guild)
        self.voices.append(self.guild.voice_client)

    async def _send(self, text, **_):
        self.sent.append(text)

    def run_command(self, command, **kwargs):
        ctx = mock.MagicMock(guild=self.guild, send=self._send)
        type(ctx).voice_client = property(lambda _: self.guild.voice_client)
        ctx.author.voice.channel.connect = self._connect
        ctx.channel.send = self._send
        return asyncio.create_task(command.callback(self.cog, ctx, **kwargs))

    async def test_simultaneous_requests_connect_once_and_keep_order(self):
        await asyncio.gather(*(self.run_command(Music.play, url=f"{name}:500") for name in "ABC"))
        queue = self.cog.get_player(self.guild).queue
        self.assertEqual([track.title for track in queue.tracks], ["A", "B", "C"])
        self.assertEqual(len(self.voices), 1)
        await self.run_command(Music.exit)

    async def test_requests_made_before_leaving_are_dropped(self):
        for way in ("exit", "kick"):
            with self.subTest(way=way):
                self.voices.clear()
                self.sent.clear()
                pending = [self.run_command(Music.play, url=f"{name}:500") for name in "AB"]
                await asyncio.sleep(0.05)
                if way == "exit":
                    await self.run_command(Music.exit)
                else:
                    await self.guild.voice_client.disconnect()
                await asyncio.gather(*pending)
                self.assertIsNone(self.guild.voice_client)
                self.assertEqual(len(self.voices), 1)
                self.assertEqual(sum("추가하지 않았습니다" in text for text in self.sent), 2)

    async def test_request_during_slow_disconnect_uses_new_connection(self):
        await self.run_command(Music.play, url="A:500")
        voice = self.voices[0]
        disconnect = voice.disconnect

        async def slow_disconnect(**_):
            voice.connected = False
            await asyncio.sleep(0.2)
            await disconnect()

        voice.disconnect = slow_disconnect
        leaving = self.run_command(Music.exit)
        await asyncio.sleep(0.05)
        await self.run_command(Music.play, url="B:500")
        await leaving
        await asyncio.sleep(0.05)
        self.assertEqual(len(self.voices), 2)
        self.assertEqual(self.voices[1].titles, "B")
        await self.run_command(Music.exit)
