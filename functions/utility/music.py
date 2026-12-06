import asyncio
import discord
from discord.ext import commands
import wavelink

VOICE_CHANNEL_ID = 1574806081094287440
MUSIC_URL = (
    "https://ygftwrgyknkgtwlwbtvb.supabase.co/storage/v1/object/public/music/"
    "Devender%20Ahlawat%20-%20Somvaar.ogg"
)
LAVALINK_URI = "http://193.226.78.187:7713"
LAVALINK_PASSWORD = "CodeX"


class MusicWavelinkAutoJoin(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._startup_task: asyncio.Task | None = None
        self._rejoin_task: asyncio.Task | None = None
        self._pool_initialized = False

    def _has_connected_node(self) -> bool:
        return any(
            node.status == wavelink.NodeStatus.CONNECTED
            for node in wavelink.Pool.nodes.values()
        )

    async def _connect_node(self) -> bool:
        if self._has_connected_node():
            return True

        try:
            if not self._pool_initialized:
                nodes = [
                    wavelink.Node(
                        uri=LAVALINK_URI,
                        password=LAVALINK_PASSWORD,
                        retries=5,
                    )
                ]
                await wavelink.Pool.connect(
                    nodes=nodes,
                    client=self.bot,
                    cache_capacity=100,
                )
                self._pool_initialized = True
            else:
                for node in list(wavelink.Pool.nodes.values()):
                    if node.status != wavelink.NodeStatus.CONNECTED:
                        await node.connect()

            if self._has_connected_node():
                print("[+] Connected to Lavalink node.")
                return True

            print("[-] Lavalink connect finished, but no node is in CONNECTED state.")
            return False
        except Exception as e:
            print(f"[-] Lavalink connection failed: {e}")
            return False

    async def _play_track(self, player: wavelink.Player):
        tracks = await wavelink.Playable.search(MUSIC_URL)
        if not tracks:
            print(f"[-] No playable tracks returned by Lavalink for: {MUSIC_URL}")
            return

        track = tracks[0]
        if isinstance(tracks, wavelink.Playlist) and tracks.tracks:
            track = tracks.tracks[0]

        await player.play(track)
        print(f"[+] Playing '{track.title}' via Lavalink.")

    async def ensure_joined_and_playing(self):
        await self.bot.wait_until_ready()

        ok = await self._connect_node()
        if not ok:
            return

        channel = self.bot.get_channel(VOICE_CHANNEL_ID)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(VOICE_CHANNEL_ID)
            except Exception as e:
                print(f"[-] Could not fetch VC {VOICE_CHANNEL_ID}: {e}")
                return

        if not isinstance(channel, discord.VoiceChannel):
            print(f"[-] Channel {VOICE_CHANNEL_ID} is not a VoiceChannel.")
            return

        try:
            player: wavelink.Player | None = channel.guild.voice_client  # type: ignore
            if player is None:
                player = await channel.connect(cls=wavelink.Player)
            elif not isinstance(player, wavelink.Player):
                await player.disconnect(force=True)
                player = await channel.connect(cls=wavelink.Player)
            elif player.channel != channel:
                await player.move_to(channel)

            if not player.playing:
                await self._play_track(player)

            print(f"[+] Joined VC '{channel.name}' ({channel.id}).")
        except Exception as e:
            print(f"[-] Failed to join VC or start Lavalink playback: {e}")

    @commands.Cog.listener()
    async def on_ready(self):
        if self._startup_task is None or self._startup_task.done():
            self._startup_task = self.bot.loop.create_task(
                self.ensure_joined_and_playing()
            )

    @commands.Cog.listener()
    async def on_wavelink_track_end(self, payload: wavelink.TrackEndEventPayload):
        player = payload.player
        if player and player.connected and player.channel and player.channel.id == VOICE_CHANNEL_ID:
            await asyncio.sleep(1)
            if not player.playing:
                await self._play_track(player)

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
            if self._rejoin_task is None or self._rejoin_task.done():
                self._rejoin_task = self.bot.loop.create_task(
                    self.ensure_joined_and_playing()
                )

    async def cog_unload(self):
        for task in (self._startup_task, self._rejoin_task):
            if task and not task.done():
                task.cancel()
        for guild in self.bot.guilds:
            if guild.voice_client:
                await guild.voice_client.disconnect(force=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(MusicWavelinkAutoJoin(bot))
