import discord
from discord.ext import commands
from raccoon.config import COMMAND_PREFIX
from raccoon.player.guild_player import GuildPlayer
from raccoon.player.source import fetch_track


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players: dict[int, GuildPlayer] = {}  # 서버 ID 별 재생 상태

    def cog_check(self, ctx):
        """ DM 에서는 음성 채널이 없으므로 명령을 받지 않습니다. """
        return ctx.guild is not None

    def get_player(self, guild: discord.Guild) -> GuildPlayer:
        if guild.id not in self.players:
            async def show_title(title):
                bot_channel_cog = self.bot.get_cog('BotChannel')
                if bot_channel_cog:
                    await bot_channel_cog.update_ui(guild, title)

            self.players[guild.id] = GuildPlayer(guild, show_title)
        return self.players[guild.id]

    @commands.command(name='j')
    async def join(self, ctx):
        """ 채널에 입장합니다. """
        if ctx.author.voice is None:
            return await ctx.send("음성 채널에 먼저 연결되어야 합니다.", delete_after=5)

        channel = ctx.author.voice.channel

        if ctx.voice_client is not None:
            return await ctx.voice_client.move_to(channel)

        await channel.connect()

    @commands.command(name='p')
    async def play(self, ctx, *, url):
        """ 유튜브 링크를 재생합니다. """
        # 재생 목록 URL인지 확인
        if "playlist" in url or "list=" in url:
            await ctx.send("재생 목록 URL은 지원되지 않습니다. 개별 영상을 사용해주세요.", delete_after=10)
            return

        player = self.get_player(ctx.guild)
        session = player.session
        async with player.add_lock:
            if player.session == session:
                await self.add_track(ctx, player, url)
            else:
                await self.send_left_message(ctx)

    async def add_track(self, ctx, player: GuildPlayer, url: str):
        session = player.session

        # 봇이 음성 채널에 연결되어 있지 않으면 자동으로 연결
        async with player.connection_lock:
            if ctx.voice_client is None:
                if ctx.author.voice is None:
                    await ctx.send("봇이 음성 채널에 연결되어 있지 않으며, 당신도 음성 채널에 연결되어 있지 않습니다.", delete_after=5)
                    return
                await ctx.author.voice.channel.connect()

        async with ctx.typing():
            try:
                track = await fetch_track(url)
            except Exception as e:
                await ctx.send(f"음악을 재생하는 데 실패했습니다: {str(e)}", delete_after=5)
                return

        if player.session == session and ctx.voice_client is None:
            await player.leave()  # 곡을 찾는 사이에 연결이 끊겼으므로 기다리던 요청도 취소한다.
        if player.session != session:
            await self.send_left_message(ctx)
            return

        player.enqueue(track, ctx.channel)
        if len(player.queue) > 1:
            await ctx.send(f'Added to the playlist: {track.title}', delete_after=5)

    async def send_left_message(self, ctx):
        await ctx.send("봇이 음성 채널에서 나가 곡을 추가하지 않았습니다.", delete_after=5)

    @commands.command(name='b')
    async def previous(self, ctx):
        """ 이전 곡으로 재생합니다 """
        if not await self.ensure_voice(ctx):
            return

        if self.get_player(ctx.guild).previous():
            await ctx.send("이전 곡으로 돌아갑니다.", delete_after=5)
        else:
            await ctx.send("이전 곡이 없습니다.", delete_after=5)

    @commands.command(name='r')
    async def repeat(self, ctx):
        """ 반복 재생 모드 """
        if not await self.ensure_voice(ctx):
            return
        
        queue = self.get_player(ctx.guild).queue
        if not queue:
            await ctx.send("플레이리스트가 비어 있습니다. 반복 재생 모드를 활성화할 수 없습니다.", delete_after=5)
            return
        
        queue.repeat = not queue.repeat
        mode = "enabled" if queue.repeat else "disabled"
        await ctx.send(f'Repeat mode is now {mode}.', delete_after=5)

    @commands.command(name='sh')
    async def shuffle(self, ctx):
        """ 셔플 기능을 제공합니다. """
        if not await self.ensure_voice(ctx):
            return
        
        queue = self.get_player(ctx.guild).queue
        if not queue:
            return await ctx.send("플레이리스트가 비어 있습니다.", delete_after=5)

        queue.shuffle()

        await ctx.send("플레이리스트가 셔플되었습니다.", delete_after=5)

    @commands.command(name='s')
    async def skip(self, ctx):
        """ 현재 곡을 스킵합니다. 마지막 곡이면 스킵하지 않습니다. """     
        if not await self.ensure_voice(ctx):
            return
        
        player = self.get_player(ctx.guild)
        if not player.queue:
            await ctx.send("현재 재생 중인 곡이 없습니다.", delete_after=5)
            return

        if not player.queue.has_next:
            await ctx.send("현재 곡이 마지막 곡이므로 스킵할 수 없습니다.", delete_after=5)
            return

        player.skip()
        await ctx.send("다음 곡으로 넘어갑니다.", delete_after=5)

    @commands.command(name='v')
    async def volume(self, ctx, volume: int):
        """ 볼륨을 조절합니다. """
        if not await self.ensure_voice(ctx):
            return
        
        if not 0 <= volume <= 100:
            return await ctx.send("볼륨은 0에서 100 사이로 입력해주세요.", delete_after=5)

        self.get_player(ctx.guild).set_volume(volume / 100)
        await ctx.send(f"Changed volume to {volume}%", delete_after=5)

    @commands.command(name='x')
    async def exit(self, ctx):
        """ 음성채팅방을 나갑니다. """
        if not await self.ensure_voice(ctx):
            return
        
        await self.get_player(ctx.guild).leave()
        await ctx.send("음성 채널에서 연결이 끊겼습니다.", delete_after=5)

    @commands.command(name='ps')
    async def pause(self, ctx):
        """ 음악을 일시정지 할 수 있습니다. """
        if not await self.ensure_voice(ctx):
            return
        
        if ctx.voice_client.is_paused() or not ctx.voice_client.is_playing():
            await ctx.send("음악이 이미 일시 정지 중이거나 재생 중이지 않습니다.", delete_after=5)
            return

        ctx.voice_client.pause()
        await ctx.send("음악이 일시 정지되었습니다.", delete_after=5)

    @commands.command(name='rs')
    async def resume(self, ctx):
        """ 일시정지된 음악을 다시 재생할 수 있습니다. """
        if not await self.ensure_voice(ctx):
            return
        
        if ctx.voice_client.is_playing() or not ctx.voice_client.is_paused():
            await ctx.send("음악이 이미 재생 중이거나 재생할 음악이 존재하지 않습니다.", delete_after=5)
            return

        ctx.voice_client.resume()
        await ctx.send("음악이 다시 재생되었습니다.", delete_after=5)
        
    @commands.command(name='pl')
    async def playlist(self, ctx):
        """ 플레이리스트 내역을 보여줍니다. """
        if not await self.ensure_voice(ctx):
            return
        
        await self.send_playlist(ctx)

    async def send_playlist(self, ctx):
        queue = self.get_player(ctx.guild).queue
        if not queue:
            await ctx.send("현재 플레이리스트가 비어 있습니다.", delete_after=5)
            return

        # 곡이 많으면 Discord 메시지 길이 제한(2000자)에 맞춰 나눠 보냅니다.
        pages = commands.Paginator(prefix="Now Playlist:", suffix=None)
        for number, track in enumerate(queue.tracks, start=1):
            marker = "▶ " if track is queue.current else ""
            pages.add_line(f"{marker}{number}. {track.title[:200]}")
        for page in pages.pages:
            await ctx.send(page, delete_after=10)

    @commands.command(name='e')
    async def remove_song(self, ctx, index: int):
        """ 플레이리스트에서 특정 곡을 삭제합니다. """
        player = self.get_player(ctx.guild)
        if index < 1 or index > len(player.queue):
            await ctx.send("유효하지 않은 번호입니다. 올바른 번호를 입력해주세요.", delete_after=5)
            return

        removed_song = player.remove(index - 1)
        await ctx.send(f"플레이리스트에서 '{removed_song.title}'이(가) 삭제되었습니다.", delete_after=5)

        # 플레이리스트를 다시 보여줌
        await self.send_playlist(ctx)

    @commands.command(name='m')
    async def move_song(self, ctx, song_index: int, new_position: int):
        """플레이리스트에서 특정 곡을 원하는 위치로 이동시킵니다."""
        queue = self.get_player(ctx.guild).queue
        if song_index < 1 or song_index > len(queue):
            await ctx.send("유효하지 않은 곡 번호입니다. 올바른 번호를 입력해주세요.", delete_after=5)
            return

        if new_position < 1 or new_position > len(queue):
            await ctx.send("유효하지 않은 위치입니다. 올바른 위치를 입력해주세요.", delete_after=5)
            return

        song = queue.move(song_index - 1, new_position - 1)
        await ctx.send(f"'{song.title}'이(가) {new_position}번째 위치로 이동되었습니다.", delete_after=5)

    @commands.command(name='h')
    async def help_command(self, ctx):
        """ 명령어 목록을 표시합니다. """
        help_text = f"""
        **명령어 목록:**
        > `{COMMAND_PREFIX}p <url>`: 유튜브 링크를 재생합니다.
        > `{COMMAND_PREFIX}j`: 봇을 음성 채널에 참여시킵니다.
        > `{COMMAND_PREFIX}b`: 이전 음악으로 돌아갑니다.
        > `{COMMAND_PREFIX}ps`: 음악을 일시정지합니다.
        > `{COMMAND_PREFIX}rs`: 음악 재생을 재개합니다.
        > `{COMMAND_PREFIX}s`: 현재 곡을 스킵합니다.
        > `{COMMAND_PREFIX}r`: 반복 재생 모드를 전환합니다.
        > `{COMMAND_PREFIX}e <Playlist 번호>`: Playlist 내 음악을 삭제합니다.
        > `{COMMAND_PREFIX}m <현재 Playlist 번호> <옮기고 싶은 순서 번호>`: 원하는 순번으로 이동시킵니다.
        > `{COMMAND_PREFIX}sh`: 플레이리스트를 셔플합니다.
        > `{COMMAND_PREFIX}pl`: 현재 플레이리스트를 보여줍니다.
        > `{COMMAND_PREFIX}v 0~100`: 볼륨을 조절합니다.
        > `{COMMAND_PREFIX}x`: 음성 채널에서 봇을 나가게 합니다.
        """
        await ctx.send(help_text, delete_after=30)

    async def ensure_voice(self, ctx):
        """ 봇이 음성 채널에 연결되어 있는지 확인합니다. """
        if ctx.voice_client is None:
            await ctx.send("봇이 음성 채널에 연결되어 있지 않습니다. 먼저 봇을 채널에 연결해주세요.", delete_after=5)
            return False
        return True
            
    @commands.Cog.listener()
    async def on_command_completion(self, ctx):
        """ 모든 명령어가 실행된 후 메시지를 삭제합니다. """
        await self.delete_user_message(ctx)
        
    async def delete_user_message(self, ctx, delay: int = 5):
        """ 사용자 메시지를 일정 시간 후에 삭제합니다. """
        await ctx.message.delete(delay=delay)
