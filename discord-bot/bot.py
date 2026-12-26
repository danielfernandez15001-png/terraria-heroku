import asyncio
import base64
import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote

import aiohttp
from aiohttp import web
import discord
from discord import app_commands

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("terraria-bot")

# --- Environment Variables (Heroku Config Vars) ---
DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
DISCORD_CHANNEL_ID = int(os.environ.get("DISCORD_CHANNEL_ID", "0") or "0")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
GITHUB_REPO = os.environ.get("GITHUB_REPO", "danielfernandez15001-png/terraria-heroku").strip()
BACKUP_REPO = os.environ.get(
    "GITHUB_BACKUP_REPO", "danielfernandez15001-png/terraria-worlds-backup"
).strip()
WORKFLOW_FILE = os.environ.get("WORKFLOW_FILE", "terraria-relay.yml").strip()
BOT_AUTH_SECRET = os.environ.get("BOT_AUTH_SECRET", "").strip()
SERVER_ADDRESS = os.environ.get("SERVER_ADDRESS", "lotion-feather.tun.ply.gg:62900").strip()
SERVER_VERSION = os.environ.get("SERVER_VERSION", "1.4.6.2").strip()
IDLE_SHUTDOWN_MINUTES = int(os.environ.get("IDLE_SHUTDOWN_MINUTES", "30") or "30")
PORT = int(os.environ.get("PORT", "8080"))

STATS_PATH = "stats.json"


def format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    if minutes > 0:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def github_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


class ServerState:
    def __init__(self) -> None:
        self.online: bool = False
        self.world_name: str = "Maestro"
        self.world_size: str = "2"
        self.difficulty: str = "2"
        self.max_players: int = 6
        self.players: set[str] = set()
        self.player_joined_at: dict[str, datetime] = {}
        self.last_event: Optional[str] = None
        self.pending_commands: list[dict] = []
        self.shutdown_eta: Optional[str] = None

        # Session tracking (reset on server_started)
        self.session_started_at: Optional[datetime] = None
        self.session_players: set[str] = set()
        self.session_deaths: int = 0
        self.session_bosses: list[str] = []
        self.session_events: list[str] = []

        # Empty-server auto-shutdown timer
        self.empty_since: Optional[datetime] = None
        self.idle_shutdown_triggered: bool = False

        # Persistent stats (synced to stats.json in private backup repo)
        self.deaths: dict[str, int] = {}
        self.playtime_seconds: dict[str, float] = {}
        self.bosses_defeated: dict[str, int] = {}
        self.stats_sha: Optional[str] = None
        self.stats_dirty: bool = False

        # Live Discord panel message reference
        self.panel_channel_id: Optional[int] = None
        self.panel_message_id: Optional[int] = None

    def difficulty_label(self) -> str:
        return {"0": "Clásico", "1": "Experto", "2": "Maestro", "3": "Viaje"}.get(
            str(self.difficulty), str(self.difficulty)
        )

    def size_label(self) -> str:
        return {"1": "Pequeño", "2": "Mediano", "3": "Grande"}.get(
            str(self.world_size), str(self.world_size)
        )

    def flush_player_time(self, player: str) -> None:
        joined = self.player_joined_at.pop(player, None)
        if joined is not None:
            elapsed = (datetime.now(timezone.utc) - joined).total_seconds()
            if elapsed > 0:
                self.playtime_seconds[player] = self.playtime_seconds.get(player, 0.0) + elapsed
                self.stats_dirty = True

    def flush_all_playtimes(self) -> None:
        now = datetime.now(timezone.utc)
        for player in list(self.player_joined_at.keys()):
            joined = self.player_joined_at[player]
            elapsed = (now - joined).total_seconds()
            if elapsed > 0:
                self.playtime_seconds[player] = self.playtime_seconds.get(player, 0.0) + elapsed
                self.stats_dirty = True
            self.player_joined_at[player] = now

    def current_playtime(self, player: str) -> float:
        total = self.playtime_seconds.get(player, 0.0)
        joined = self.player_joined_at.get(player)
        if joined is not None:
            total += max(0.0, (datetime.now(timezone.utc) - joined).total_seconds())
        return total

    def build_status_embed(self) -> discord.Embed:
        if self.online:
            names = ", ".join(sorted(self.players)) if self.players else "Nadie conectado ahora"
            embed = discord.Embed(title="🟢 Terraria: EN LÍNEA", color=0x57F287)
            embed.add_field(
                name="IP / Puerto",
                value=f"`{SERVER_ADDRESS}` *(v{SERVER_VERSION})*",
                inline=False,
            )
            embed.add_field(
                name="Mundo",
                value=f"**{self.world_name}** ({self.size_label()} · {self.difficulty_label()})",
                inline=False,
            )
            embed.add_field(
                name="Jugadores",
                value=f"**{len(self.players)}/{self.max_players}** — {names}",
                inline=False,
            )
            if self.session_started_at:
                uptime = format_duration(
                    (datetime.now(timezone.utc) - self.session_started_at).total_seconds()
                )
                embed.add_field(name="Tiempo encendido", value=uptime, inline=True)
            embed.add_field(name="Muertes hoy", value=str(self.session_deaths), inline=True)
            if self.shutdown_eta:
                embed.add_field(name="Cierre programado", value=self.shutdown_eta, inline=False)
        else:
            embed = discord.Embed(
                title="🔴 Terraria: APAGADO",
                description=(
                    f"IP: `{SERVER_ADDRESS}` *(v{SERVER_VERSION})*\n"
                    f"Mundo: **{self.world_name}** ({self.size_label()} · {self.difficulty_label()})\n"
                    "Usa **`/prender`** o el botón **🟢 Prender** para iniciar el servidor."
                ),
                color=0xED4245,
            )
        embed.set_footer(text=f"Auto-apagado si está vacío {IDLE_SHUTDOWN_MINUTES} min")
        embed.timestamp = datetime.now(timezone.utc)
        return embed


state = ServerState()


class ControlPanelView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Prender", style=discord.ButtonStyle.success, emoji="🟢", custom_id="panel:start")
    async def btn_start(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.defer(thinking=True, ephemeral=True)
        if state.online:
            await interaction.followup.send("⚠️ El servidor ya está en línea.", ephemeral=True)
            return
        ok, detail = await bot.dispatch_workflow(
            state.world_name, state.world_size, state.difficulty, state.max_players, False
        )
        if ok:
            await interaction.followup.send(
                f"🚀 **Encendiendo {state.world_name}...** Tarda ~1–2 min. Te aviso en el canal.",
                ephemeral=True,
            )
        else:
            await interaction.followup.send(f"❌ No pude encenderlo: {detail}", ephemeral=True)

    @discord.ui.button(label="Apagar (5m)", style=discord.ButtonStyle.danger, emoji="🔴", custom_id="panel:stop")
    async def btn_stop(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not state.online:
            await interaction.response.send_message("ℹ️ El servidor ya está apagado.", ephemeral=True)
            return
        state.pending_commands.append({"type": "shutdown", "minutes": 5})
        state.shutdown_eta = "En 5 min"
        msg = f"⚠️ **Cierre en 5 minutos** ordenado por **{interaction.user.display_name}**. Aviso enviado dentro del juego."
        await interaction.response.send_message("🛑 Aviso de apagado (5 min) enviado.", ephemeral=True)
        await bot.send_notice(msg, color=0xFEE75C)
        await bot.refresh_panel()

    @discord.ui.button(label="Guardar", style=discord.ButtonStyle.primary, emoji="💾", custom_id="panel:save")
    async def btn_save(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not state.online:
            await interaction.response.send_message("🔴 El servidor está apagado.", ephemeral=True)
            return
        state.pending_commands.append({"type": "save"})
        await interaction.response.send_message(
            "💾 Guardado + respaldo inmediato en `terraria-worlds-backup` solicitado.",
            ephemeral=True,
        )

    @discord.ui.button(label="Estado", style=discord.ButtonStyle.secondary, emoji="📊", custom_id="panel:status")
    async def btn_status(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await bot.refresh_panel()
        await interaction.response.send_message(embed=state.build_status_embed(), ephemeral=True)


class TerrariaBot(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.http_session: Optional[aiohttp.ClientSession] = None
        self.web_runner: Optional[web.AppRunner] = None
        self.bg_task: Optional[asyncio.Task] = None

    async def setup_hook(self) -> None:
        self.http_session = aiohttp.ClientSession()
        self.add_view(ControlPanelView())
        await self.load_stats_from_github()
        await self.tree.sync()
        log.info("Slash commands sincronizados.")
        await self.start_web_server()
        self.bg_task = asyncio.create_task(self.background_loop())

    async def close(self) -> None:
        if self.bg_task:
            self.bg_task.cancel()
        if state.stats_dirty:
            await self.save_stats_to_github()
        if self.web_runner:
            await self.web_runner.cleanup()
        if self.http_session:
            await self.http_session.close()
        await super().close()

    async def background_loop(self) -> None:
        await self.wait_until_ready()
        ticks = 0
        while not self.is_closed():
            try:
                ticks += 1
                # Auto-shutdown when empty for IDLE_SHUTDOWN_MINUTES
                if state.online and len(state.players) == 0:
                    if state.empty_since is None:
                        state.empty_since = datetime.now(timezone.utc)
                    idle_secs = (datetime.now(timezone.utc) - state.empty_since).total_seconds()
                    if idle_secs >= IDLE_SHUTDOWN_MINUTES * 60 and not state.idle_shutdown_triggered:
                        state.idle_shutdown_triggered = True
                        state.pending_commands.append({"type": "shutdown", "minutes": 1})
                        state.shutdown_eta = "En 1 min (auto-apagado por inactividad)"
                        await self.send_notice(
                            f"💤 Nadie jugó durante **{IDLE_SHUTDOWN_MINUTES} min**. Guardando y apagando automáticamente en 1 minuto...",
                            color=0xFEE75C,
                        )
                        await self.refresh_panel()
                else:
                    state.empty_since = None

                # Flush & persist stats every 5 minutes
                if ticks % 10 == 0:
                    if state.online and state.player_joined_at:
                        state.flush_all_playtimes()
                    if state.stats_dirty:
                        await self.save_stats_to_github()

                # Refresh panel uptime every 2 minutes when online
                if ticks % 4 == 0 and state.online and state.panel_message_id:
                    await self.refresh_panel()
            except Exception as exc:
                log.warning("Error en background_loop: %s", exc)
            await asyncio.sleep(30)

    async def update_presence(self) -> None:
        if not self.is_ready():
            return
        try:
            if state.online:
                text = f"Terraria ({len(state.players)}/{state.max_players})"
                await self.change_presence(
                    status=discord.Status.online,
                    activity=discord.Game(name=text),
                )
            else:
                await self.change_presence(
                    status=discord.Status.idle,
                    activity=discord.Activity(
                        type=discord.ActivityType.watching,
                        name="Servidor apagado",
                    ),
                )
        except Exception as exc:
            log.warning("No se pudo actualizar presencia: %s", exc)

    async def refresh_panel(self) -> None:
        if not state.panel_channel_id or not state.panel_message_id:
            return
        try:
            channel = self.get_channel(state.panel_channel_id)
            if channel is None:
                channel = await self.fetch_channel(state.panel_channel_id)
            if isinstance(channel, (discord.TextChannel, discord.Thread)):
                msg = await channel.fetch_message(state.panel_message_id)
                await msg.edit(embed=state.build_status_embed(), view=ControlPanelView())
        except Exception as exc:
            log.debug("No se pudo actualizar el panel: %s", exc)

    async def send_notice(self, message: str, color: int = 0x57F287) -> None:
        if not DISCORD_CHANNEL_ID:
            return
        channel = self.get_channel(DISCORD_CHANNEL_ID)
        if channel is None:
            try:
                channel = await self.fetch_channel(DISCORD_CHANNEL_ID)
            except Exception as exc:
                log.warning("No se pudo obtener canal %s: %s", DISCORD_CHANNEL_ID, exc)
                return
        if isinstance(channel, (discord.TextChannel, discord.Thread)):
            embed = discord.Embed(
                description=message, color=color, timestamp=datetime.now(timezone.utc)
            )
            await channel.send(embed=embed)

    # --- GitHub Persistence Helpers (stats.json + .wld backups/uploads) ---
    async def load_stats_from_github(self) -> None:
        if not GITHUB_TOKEN or not BACKUP_REPO or not self.http_session:
            return
        url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{STATS_PATH}"
        try:
            async with self.http_session.get(url, headers=github_headers()) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    state.stats_sha = data.get("sha")
                    raw = base64.b64decode(data["content"]).decode("utf-8")
                    parsed = json.loads(raw)
                    state.deaths = {k: int(v) for k, v in parsed.get("deaths", {}).items()}
                    state.playtime_seconds = {
                        k: float(v) for k, v in parsed.get("playtime_seconds", {}).items()
                    }
                    state.bosses_defeated = {
                        k: int(v) for k, v in parsed.get("bosses_defeated", {}).items()
                    }
                    log.info("Estadísticas cargadas desde %s/%s.", BACKUP_REPO, STATS_PATH)
        except Exception as exc:
            log.warning("No se pudieron cargar stats desde GitHub: %s", exc)

    async def save_stats_to_github(self) -> None:
        if not GITHUB_TOKEN or not BACKUP_REPO or not self.http_session:
            return
        payload_data = {
            "deaths": state.deaths,
            "playtime_seconds": {k: round(v, 1) for k, v in state.playtime_seconds.items()},
            "bosses_defeated": state.bosses_defeated,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        encoded = base64.b64encode(json.dumps(payload_data, indent=2, ensure_ascii=False).encode("utf-8")).decode("ascii")
        url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{STATS_PATH}"
        body: dict = {"message": "Update Terraria stats", "content": encoded, "branch": "main"}
        if state.stats_sha:
            body["sha"] = state.stats_sha
        try:
            async with self.http_session.put(url, headers=github_headers(), json=body) as resp:
                if resp.status in (200, 201):
                    res = await resp.json()
                    state.stats_sha = res.get("content", {}).get("sha")
                    state.stats_dirty = False
                elif resp.status == 409:
                    await self.load_stats_from_github()
        except Exception as exc:
            log.warning("No se pudieron guardar stats en GitHub: %s", exc)

    async def get_world_file_sha(self, filename: str) -> Optional[str]:
        if not GITHUB_TOKEN or not BACKUP_REPO or not self.http_session:
            return None
        url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{quote(filename)}"
        async with self.http_session.get(url, headers=github_headers()) as resp:
            if resp.status == 200:
                data = await resp.json()
                return data.get("sha")
            return None

    async def upload_world_bytes(self, filename: str, content_bytes: bytes, message: str) -> tuple[bool, str]:
        if not GITHUB_TOKEN or not BACKUP_REPO or not self.http_session:
            return False, "Falta `GITHUB_TOKEN` o `GITHUB_BACKUP_REPO`."
        url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{quote(filename)}"
        sha = await self.get_world_file_sha(filename)

        # Safety backup of previous world before overwriting
        if sha:
            async with self.http_session.get(url, headers=github_headers()) as resp:
                if resp.status == 200:
                    prev = await resp.json()
                    dl_url = prev.get("download_url")
                    if dl_url:
                        async with self.http_session.get(dl_url) as rprev:
                            if rprev.status == 200:
                                prev_bytes = await rprev.read()
                                backup_name = f"previous_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{filename}"
                                b_url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{quote(backup_name)}"
                                b_body = {
                                    "message": f"Safety backup before replacing {filename}",
                                    "content": base64.b64encode(prev_bytes).decode("ascii"),
                                    "branch": "main",
                                }
                                await self.http_session.put(b_url, headers=github_headers(), json=b_body)

        body: dict = {
            "message": message,
            "content": base64.b64encode(content_bytes).decode("ascii"),
            "branch": "main",
        }
        if sha:
            body["sha"] = sha
        async with self.http_session.put(url, headers=github_headers(), json=body) as resp:
            if resp.status in (200, 201):
                return True, f"Mundo **`{filename}`** guardado en `{BACKUP_REPO}`."
            err = await resp.text()
            return False, f"Error de GitHub ({resp.status}): {err[:250]}"

    async def list_world_commits(self, filename: str, limit: int = 8) -> list[dict]:
        if not GITHUB_TOKEN or not BACKUP_REPO or not self.http_session:
            return []
        url = f"https://api.github.com/repos/{BACKUP_REPO}/commits?path={quote(filename)}&per_page={limit}"
        async with self.http_session.get(url, headers=github_headers()) as resp:
            if resp.status == 200:
                return await resp.json()
            return []

    async def rollback_world(self, filename: str, steps_back: int) -> tuple[bool, str]:
        commits = await self.list_world_commits(filename, limit=max(steps_back + 1, 10))
        if len(commits) <= steps_back:
            return False, f"Solo hay {len(commits)} versión(es) guardada(s) de `{filename}`."
        target = commits[steps_back]
        sha = target["sha"]
        date_str = target["commit"]["committer"]["date"]
        raw_url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{quote(filename)}?ref={sha}"
        assert self.http_session is not None
        async with self.http_session.get(raw_url, headers=github_headers()) as resp:
            if resp.status != 200:
                return False, f"No pude leer el commit `{sha[:7]}` ({resp.status})."
            info = await resp.json()
            dl_url = info.get("download_url")
            if not dl_url:
                return False, "No encontré URL de descarga para esa versión."
            async with self.http_session.get(dl_url) as rfile:
                if rfile.status != 200:
                    return False, f"Error descargando `.wld` ({rfile.status})."
                old_bytes = await rfile.read()
        ok, msg = await self.upload_world_bytes(
            filename, old_bytes, f"Rollback {filename} to {sha[:7]} ({date_str})"
        )
        if ok:
            return True, f"⏪ Rollback aplicado a `{sha[:7]}` ({date_str}).\n{msg}"
        return False, msg

    def check_auth(self, request: web.Request) -> bool:
        if not BOT_AUTH_SECRET:
            return True
        auth = request.headers.get("Authorization", "")
        return auth == f"Bearer {BOT_AUTH_SECRET}"

    async def handle_health(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "ok": True,
                "online": state.online,
                "players": len(state.players),
                "address": SERVER_ADDRESS,
            }
        )

    async def handle_event(self, request: web.Request) -> web.Response:
        if not self.check_auth(request):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "invalid json"}, status=400)

        event = str(data.get("event", "")).strip()
        state.last_event = datetime.now(timezone.utc).isoformat()

        if event == "server_started":
            state.online = True
            state.players.clear()
            state.player_joined_at.clear()
            state.shutdown_eta = None
            state.idle_shutdown_triggered = False
            state.empty_since = datetime.now(timezone.utc)
            state.session_started_at = datetime.now(timezone.utc)
            state.session_players.clear()
            state.session_deaths = 0
            state.session_bosses.clear()
            state.session_events.clear()
            state.world_name = str(data.get("world_name", state.world_name))
            state.world_size = str(data.get("world_size", state.world_size))
            state.difficulty = str(data.get("difficulty", state.difficulty))
            state.max_players = int(data.get("max_players", state.max_players) or 6)
            await self.send_notice(
                f"🟢 **Servidor ENCENDIDO**\n"
                f"IP: **`{SERVER_ADDRESS}`** *(v{SERVER_VERSION})*\n"
                f"Mundo: **{state.world_name}** ({state.size_label()} · {state.difficulty_label()})\n"
                f"Capacidad: **0/{state.max_players}**",
                color=0x57F287,
            )
            await self.update_presence()
            await self.refresh_panel()

        elif event == "server_stopped":
            state.flush_all_playtimes()
            duration_str = "—"
            if state.session_started_at:
                duration_str = format_duration(
                    (datetime.now(timezone.utc) - state.session_started_at).total_seconds()
                )
            players_str = ", ".join(sorted(state.session_players)) if state.session_players else "Ninguno"
            bosses_str = ", ".join(state.session_bosses) if state.session_bosses else "Ninguno"
            events_str = ", ".join(state.session_events) if state.session_events else "Ninguno"
            reason = str(data.get("reason", "Cierre normal"))

            state.online = False
            state.players.clear()
            state.player_joined_at.clear()
            state.shutdown_eta = None
            state.empty_since = None
            state.idle_shutdown_triggered = False
            state.session_started_at = None

            if state.stats_dirty:
                await self.save_stats_to_github()

            await self.send_notice(
                f"🔴 **Servidor APAGADO**\n"
                f"Motivo: {reason}\n\n"
                f"**📋 Resumen de la sesión:**\n"
                f"• ⏱️ Duración: **{duration_str}**\n"
                f"• 👥 Jugadores: **{players_str}**\n"
                f"• 💀 Muertes hoy: **{state.session_deaths}**\n"
                f"• 🏆 Jefes derrotados: **{bosses_str}**\n"
                f"• 🌙 Eventos: **{events_str}**",
                color=0xED4245,
            )
            await self.update_presence()
            await self.refresh_panel()

        elif event == "player_join":
            player = str(data.get("player", "Jugador")).strip()
            state.players.add(player)
            state.session_players.add(player)
            state.player_joined_at[player] = datetime.now(timezone.utc)
            state.empty_since = None
            state.idle_shutdown_triggered = False
            await self.send_notice(
                f"➡️ **{player}** entró al mundo (**{len(state.players)}/{state.max_players}**)",
                color=0x3498DB,
            )
            await self.update_presence()
            await self.refresh_panel()

        elif event == "player_leave":
            player = str(data.get("player", "Jugador")).strip()
            state.flush_player_time(player)
            state.players.discard(player)
            if len(state.players) == 0 and state.online:
                state.empty_since = datetime.now(timezone.utc)
            await self.send_notice(
                f"⬅️ **{player}** salió del mundo (**{len(state.players)}/{state.max_players}**)",
                color=0x95A5A6,
            )
            await self.update_presence()
            await self.refresh_panel()

        elif event == "player_death":
            player = str(data.get("player", "Jugador")).strip()
            raw_msg = str(data.get("message", f"{player} murió")).strip()
            state.deaths[player] = state.deaths.get(player, 0) + 1
            state.session_deaths += 1
            state.stats_dirty = True
            await self.send_notice(
                f"💀 **{raw_msg}** *(Total de {player}: {state.deaths[player]})*",
                color=0x992D22,
            )
            await self.refresh_panel()

        elif event == "boss_defeated":
            boss = str(data.get("boss", "Jefe")).strip()
            state.bosses_defeated[boss] = state.bosses_defeated.get(boss, 0) + 1
            state.session_bosses.append(boss)
            state.stats_dirty = True
            await self.send_notice(
                f"🏆 **¡{boss} ha sido derrotado!** *(Veces: {state.bosses_defeated[boss]})*",
                color=0xF1C40F,
            )

        elif event == "world_event":
            label = str(data.get("label", "Evento especial")).strip()
            emoji = str(data.get("emoji", "⚡")).strip()
            if label not in state.session_events:
                state.session_events.append(label)
            await self.send_notice(f"{emoji} **{label}**", color=0xE67E22)

        elif event == "warning":
            text = str(data.get("message", "Aviso del servidor"))
            await self.send_notice(f"⚠️ **AVISO:** {text}", color=0xFEE75C)

        return web.json_response({"ok": True})

    async def handle_poll(self, request: web.Request) -> web.Response:
        if not self.check_auth(request):
            return web.json_response({"error": "unauthorized"}, status=401)
        commands = state.pending_commands[:]
        state.pending_commands.clear()
        return web.json_response({"commands": commands})

    async def start_web_server(self) -> None:
        app = web.Application()
        app.router.add_get("/", self.handle_health)
        app.router.add_get("/health", self.handle_health)
        app.router.add_post("/event", self.handle_event)
        app.router.add_get("/poll", self.handle_poll)
        self.web_runner = web.AppRunner(app)
        await self.web_runner.setup()
        site = web.TCPSite(self.web_runner, "0.0.0.0", PORT)
        await site.start()
        log.info("API HTTP escuchando en puerto %s", PORT)

    async def dispatch_workflow(
        self,
        world_name: str,
        world_size: str,
        difficulty: str,
        max_players: int,
        auto_relay: bool,
    ) -> tuple[bool, str]:
        if not GITHUB_TOKEN:
            return False, "Falta la variable `GITHUB_TOKEN` en Heroku."
        url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/{WORKFLOW_FILE}/dispatches"
        payload = {
            "ref": "main",
            "inputs": {
                "world_name": world_name,
                "world_size": str(world_size),
                "difficulty": str(difficulty),
                "max_players": str(max_players),
                "auto_relay": auto_relay,
            },
        }
        assert self.http_session is not None
        async with self.http_session.post(url, json=payload, headers=github_headers()) as resp:
            if resp.status in (200, 201, 204):
                return True, "Workflow disparado en GitHub Actions."
            body = await resp.text()
            return False, f"Error GitHub ({resp.status}): {body[:300]}"


bot = TerrariaBot()


@bot.event
async def on_ready() -> None:
    log.info("Bot conectado como %s (ID: %s)", bot.user, bot.user.id if bot.user else "?")
    await bot.update_presence()


@bot.tree.command(name="estado", description="Ver estado, IP, cuántos hay y quiénes juegan")
async def cmd_estado(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(embed=state.build_status_embed())


@bot.tree.command(name="panel", description="Publica un panel con botones (Prender, Apagar, Guardar, Estado)")
async def cmd_panel(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(embed=state.build_status_embed(), view=ControlPanelView())
    msg = await interaction.original_response()
    state.panel_channel_id = interaction.channel_id
    state.panel_message_id = msg.id


@bot.tree.command(name="prender", description="Enciende el servidor de Terraria en GitHub Actions")
@app_commands.describe(
    mundo="Nombre del mundo (.wld)",
    tamano="Tamaño del mundo",
    dificultad="Dificultad del mundo",
    max_jugadores="Máximo de jugadores (1-16)",
    auto_relevo="Relevo automático cada ~5h30m",
)
@app_commands.choices(
    tamano=[
        app_commands.Choice(name="Pequeño (1)", value="1"),
        app_commands.Choice(name="Mediano (2)", value="2"),
        app_commands.Choice(name="Grande (3)", value="3"),
    ],
    dificultad=[
        app_commands.Choice(name="Clásico (0)", value="0"),
        app_commands.Choice(name="Experto (1)", value="1"),
        app_commands.Choice(name="Maestro (2)", value="2"),
        app_commands.Choice(name="Viaje (3)", value="3"),
    ],
)
async def cmd_prender(
    interaction: discord.Interaction,
    mundo: str = "Maestro",
    tamano: Optional[app_commands.Choice[str]] = None,
    dificultad: Optional[app_commands.Choice[str]] = None,
    max_jugadores: app_commands.Range[int, 1, 16] = 6,
    auto_relevo: bool = False,
) -> None:
    await interaction.response.defer(thinking=True)
    if state.online:
        await interaction.followup.send("⚠️ El servidor ya está encendido. Usa `/estado` para ver quiénes están.")
        return

    w_size = tamano.value if tamano else "2"
    w_diff = dificultad.value if dificultad else "2"
    ok, detail = await bot.dispatch_workflow(mundo, w_size, w_diff, max_jugadores, auto_relevo)
    if ok:
        await interaction.followup.send(
            f"🚀 **Encendiendo Terraria...** (tarda ~1–2 min)\n"
            f"IP: `{SERVER_ADDRESS}` *(v{SERVER_VERSION})*\n"
            f"Mundo: **{mundo}** | Tamaño: **{w_size}** | Dificultad: **{w_diff}** | Máx: **{max_jugadores}** | Auto-relevo: **{'Sí' if auto_relevo else 'No'}**"
        )
    else:
        await interaction.followup.send(f"❌ No pude encenderlo: {detail}")


@bot.tree.command(name="apagar", description="Avisa en el juego y en Discord, guarda el mundo y apaga el servidor")
@app_commands.describe(minutos="Minutos de aviso previo antes de cerrar (0 = inmediato)")
async def cmd_apagar(
    interaction: discord.Interaction,
    minutos: app_commands.Range[int, 0, 30] = 5,
) -> None:
    if not state.online:
        await interaction.response.send_message("ℹ️ El servidor ya está apagado.")
        return

    state.pending_commands.append({"type": "shutdown", "minutes": int(minutos)})
    state.shutdown_eta = f"En {minutos} min" if minutos > 0 else "Inmediato"

    if minutos == 0:
        msg = "🛑 **Orden de apagado inmediato enviada.** Guardando y cerrando el mundo..."
    else:
        msg = f"⚠️ **El servidor se cerrará en {minutos} minuto(s).** Ya se envió aviso al chat dentro de Terraria."

    await interaction.response.send_message(msg)
    await bot.send_notice(msg, color=0xFEE75C)
    await bot.refresh_panel()


@bot.tree.command(name="guardar", description="Fuerza guardado + respaldo inmediato del mundo en GitHub")
async def cmd_guardar(interaction: discord.Interaction) -> None:
    if not state.online:
        await interaction.response.send_message("🔴 El servidor está apagado.", ephemeral=True)
        return
    state.pending_commands.append({"type": "save"})
    await interaction.response.send_message("💾 Guardado y respaldo inmediato en `terraria-worlds-backup` solicitado.")


@bot.tree.command(name="decir", description="Envía un mensaje al chat dentro de Terraria")
@app_commands.describe(mensaje="Texto que aparecerá en el juego")
async def cmd_decir(interaction: discord.Interaction, mensaje: str) -> None:
    if not state.online:
        await interaction.response.send_message("🔴 El servidor está apagado.", ephemeral=True)
        return
    clean = mensaje.replace("\n", " ").replace("\r", " ")[:200]
    state.pending_commands.append(
        {"type": "say", "message": f"[Discord - {interaction.user.display_name}] {clean}"}
    )
    await interaction.response.send_message(f"💬 Enviado al juego: **{clean}**")


@bot.tree.command(name="ranking", description="Ranking de muertes y jefes derrotados en Modo Maestro")
async def cmd_ranking(interaction: discord.Interaction) -> None:
    embed = discord.Embed(title="💀 Ranking de Muertes & Jefes", color=0x992D22)
    if state.deaths:
        top = sorted(state.deaths.items(), key=lambda x: x[1], reverse=True)[:10]
        lines = [f"**{i}.** {name} — **{count}** muertes" for i, (name, count) in enumerate(top, 1)]
        embed.add_field(name="Más muertes", value="\n".join(lines), inline=False)
    else:
        embed.add_field(name="Más muertes", value="Todavía no hay muertes registradas.", inline=False)

    if state.bosses_defeated:
        blines = [
            f"🏆 {name} — **{count}x**"
            for name, count in sorted(state.bosses_defeated.items(), key=lambda x: x[1], reverse=True)[:10]
        ]
        embed.add_field(name="Jefes derrotados", value="\n".join(blines), inline=False)
    else:
        embed.add_field(name="Jefes derrotados", value="Todavía ninguno.", inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="horas", description="Ranking de tiempo jugado (el más vicioso)")
async def cmd_horas(interaction: discord.Interaction) -> None:
    all_players = set(state.playtime_seconds.keys()) | set(state.player_joined_at.keys())
    if not all_players:
        await interaction.response.send_message("⏱️ Todavía no hay tiempo jugado registrado.")
        return
    ranking = sorted(
        ((p, state.current_playtime(p)) for p in all_players),
        key=lambda x: x[1],
        reverse=True,
    )[:10]
    lines = [
        f"**{i}.** {name} — **{format_duration(secs)}**"
        for i, (name, secs) in enumerate(ranking, 1)
    ]
    embed = discord.Embed(
        title="⏱️ Ranking de Tiempo Jugado",
        description="\n".join(lines),
        color=0x3498DB,
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="backups", description="Muestra los últimos puntos de guardado del mundo")
@app_commands.describe(mundo="Nombre del mundo (por defecto: Maestro)")
async def cmd_backups(interaction: discord.Interaction, mundo: str = "Maestro") -> None:
    await interaction.response.defer(thinking=True)
    filename = mundo if mundo.endswith(".wld") else f"{mundo}.wld"
    commits = await bot.list_world_commits(filename, limit=8)
    if not commits:
        await interaction.followup.send(f"No encontré respaldos para `{filename}` en `{BACKUP_REPO}`.")
        return
    lines = []
    for idx, c in enumerate(commits):
        sha = c["sha"][:7]
        date_str = c["commit"]["committer"]["date"].replace("T", " ").replace("Z", " UTC")
        msg = c["commit"]["message"].splitlines()[0][:50]
        label = " *(actual)*" if idx == 0 else f" — `/rollback {idx}`"
        lines.append(f"**{idx}.** `{sha}` · {date_str}{label}\n   _{msg}_")
    embed = discord.Embed(
        title=f"🕰️ Respaldos de {filename}",
        description="\n".join(lines),
        color=0x9B59B6,
    )
    await interaction.followup.send(embed=embed)


@bot.tree.command(name="rollback", description="Restaura una versión anterior del mundo (usa /backups primero)")
@app_commands.describe(pasos="Cuántos backups atrás volver (1 = anterior)", mundo="Nombre del mundo")
async def cmd_rollback(
    interaction: discord.Interaction,
    pasos: app_commands.Range[int, 1, 9] = 1,
    mundo: str = "Maestro",
) -> None:
    await interaction.response.defer(thinking=True)
    if state.online:
        await interaction.followup.send("⚠️ Primero apaga el servidor con `/apagar` antes de hacer rollback.")
        return
    filename = mundo if mundo.endswith(".wld") else f"{mundo}.wld"
    ok, msg = await bot.rollback_world(filename, int(pasos))
    await interaction.followup.send(("✅ " if ok else "❌ ") + msg)


@bot.tree.command(name="subir-mundo", description="Sube un archivo .wld desde Discord al repo privado de respaldos")
@app_commands.describe(
    archivo="Archivo .wld (si pesa <= 10 MB)",
    nombre="Nombre destino en el servidor (ej: Maestro)",
)
async def cmd_subir_mundo(
    interaction: discord.Interaction,
    archivo: discord.Attachment,
    nombre: str = "Maestro",
) -> None:
    await interaction.response.defer(thinking=True)
    if state.online:
        await interaction.followup.send("⚠️ Apaga el servidor primero con `/apagar` para no sobrescribir un mundo en uso.")
        return
    if not archivo.filename.lower().endswith(".wld"):
        await interaction.followup.send("❌ El archivo debe terminar en `.wld`.")
        return
    if archivo.size > 25 * 1024 * 1024:
        await interaction.followup.send("❌ El archivo supera 25 MB.")
        return
    clean_name = re.sub(r"[^a-zA-Z0-9_\- ]", "", nombre).strip() or "Maestro"
    target_filename = f"{clean_name}.wld"
    content = await archivo.read()
    ok, msg = await bot.upload_world_bytes(
        target_filename,
        content,
        f"Upload {target_filename} by {interaction.user.display_name}",
    )
    if ok:
        state.world_name = clean_name
        await interaction.followup.send(
            f"✅ {msg}\nSe guardó copia de seguridad del mundo anterior (si existía).\n"
            f"Ahora usa **`/prender mundo:{clean_name}`** para jugarlo."
        )
    else:
        await interaction.followup.send(f"❌ {msg}")


@bot.tree.command(name="descargar-mundo", description="Envía el archivo .wld actual desde el repo privado")
@app_commands.describe(mundo="Nombre del mundo (por defecto: Maestro)")
async def cmd_descargar_mundo(interaction: discord.Interaction, mundo: str = "Maestro") -> None:
    await interaction.response.defer(thinking=True, ephemeral=True)
    if not GITHUB_TOKEN or not BACKUP_REPO or not bot.http_session:
        await interaction.followup.send("❌ Falta configurar `GITHUB_TOKEN`.", ephemeral=True)
        return
    filename = mundo if mundo.endswith(".wld") else f"{mundo}.wld"
    url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{quote(filename)}"
    async with bot.http_session.get(url, headers=github_headers()) as resp:
        if resp.status != 200:
            await interaction.followup.send(f"❌ No encontré `{filename}` en `{BACKUP_REPO}`.", ephemeral=True)
            return
        info = await resp.json()
        dl_url = info.get("download_url")
        if not dl_url:
            await interaction.followup.send("❌ No se pudo obtener enlace de descarga.", ephemeral=True)
            return
        async with bot.http_session.get(dl_url) as rfile:
            data = await rfile.read()
    if len(data) > 9 * 1024 * 1024:
        await interaction.followup.send(
            f"⚠️ El archivo pesa {len(data)/(1024*1024):.1f} MB (límite de adjunto gratis de Discord). "
            f"Descárgalo directo desde tu repo privado:\nhttps://github.com/{BACKUP_REPO}/blob/main/{quote(filename)}",
            ephemeral=True,
        )
        return
    import io
    await interaction.followup.send(
        content=f"📦 Aquí tienes **`{filename}`** actualizado:",
        file=discord.File(io.BytesIO(data), filename=filename),
        ephemeral=True,
    )


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise SystemExit("Falta la variable DISCORD_TOKEN.")
    bot.run(DISCORD_TOKEN)
