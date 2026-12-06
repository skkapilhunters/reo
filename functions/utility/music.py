import asyncio
import os
import tempfile
import aiohttp
import discord
from discord.ext import commands

VOICE_CHANNEL_ID = 1574806081094287440
MUSIC_URL = (
    "https://ygftwrgyknkgtwlwbtvb.supabase.co/storage/v1/object/public/music/somvaar.mp3"
)


class MusicAutoJoin(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._startup_task: asyncio.Task | None = None
        self._audio_path: str | None = None

    async def _download_audio(self) -> str:
        if self._audio_path and os.path.exists(self._audio_path):
            return self._audio_path

        file_path = os.path.join(tempfile.gettempdir(), "somvaar_bot_audio.mp3")

        async with aiohttp.ClientSession() as session:
            async with session.get(MUSIC_URL) as resp:
                resp.raise_for_status()
                with open(file_path, "wb") as f:
                    while True:
                        chunk = await resp.content.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)

        self._audio_path = file_path
        return file_path

    def _start_playback(self, vc: discord.VoiceClient, audio_path: str):
        if not vc.is_connected() or vc.is_playing():
            return

        def after_playing(error: Exception | None):
            if error:
                print(f"[-] FFmpeg / Playback error: {error}")
            if vc.is_connected() and not vc.is_playing():
                asyncio.run_coroutine_threadsafe(
                    self._schedule_next_loop(vc, audio_path),
                    self.bot.loop,
                )

        try:
            source = discord.FFmpegPCMAudio(audio_path)
            vc.play(source, after=after_playing)
            print("[+] Playback started via FFmpegPCMAudio.")
        except Exception as e:
            print(f"[-] Failed to start vc.play (check if ffmpeg is installed): {e}")

    async def _schedule_next_loop(self, vc: discord.VoiceClient, audio_path: str):
        await asyncio.sleep(1)
        self._start_playback(vc, audio_path)

    async def ensure_joined_and_playing(self):
        await self.bot.wait_until_ready()

        channel = self.bot.get_channel(VOICE_CHANNEL_ID)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(VOICE_CHANNEL_ID)
            except Exception as e:
                print(f"[-] Could not fetch voice channel {VOICE_CHANNEL_ID}: {e}")
                return

        if not isinstance(channel, discord.VoiceChannel):
            print(f"[-] Channel {VOICE_CHANNEL_ID} is not a VoiceChannel.")
            return

        try:
            vc = channel.guild.voice_client
            if vc is None:
                vc = await channel.connect(reconnect=True)
            elif vc.channel.id != channel.id:
                await vc.move_to(channel)

            audio_path = await self._download_audio()
            self._start_playback(vc, audio_path)
            print(f"[+] Joined VC '{channel.name}' ({channel.id}).")
        except Exception as e:
            print(f"[-] Failed to join VC or start playback: {e}")

    @commands.Cog.listener()
    async def on_ready(self):
        if self._startup_task is None or self._startup_task.done():
            self._startup_task = self.bot.loop.create_task(
                self.ensure_joined_and_playing()
            )

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ):
        if self.bot.user is None or member.id != self.bot.user.id:
            return

        if before.channel and before.channel.id == VOICE_CHANNEL_ID and after.channel is None:
            await asyncio.sleep(2)
            if self._startup_task is None or self._startup_task.done():
                self._startup_task = self.bot.loop.create_task(
                    self.ensure_joined_and_playing()
                )

    async def cog_unload(self):
        if self._startup_task and not self._startup_task.done():
            self._startup_task.cancel()
        for guild in self.bot.guilds:
            if guild.voice_client:
                await guild.voice_client.disconnect(force=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(MusicAutoJoin(bot))
