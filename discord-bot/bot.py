import asyncio
import base64
import io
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

from wld_parser import (
    BOSS_ORDER,
    WorldInfo,
    filter_base_chests,
    parse_wld_chests,
    parse_wld_header,
    render_world_map_png,
    validate_wld_bytes,
)
from wiki_data import (
    CRAFT_PRESETS,
    ITEM_NAMES,
    SPANISH_TO_ENGLISH_ALIASES,
    WIKI_ENTRIES,
)
from sprite_renderer import (
    check_which_have_recipes,
    fetch_sprites_for_chests,
    fetch_sprites_for_ids,
    fetch_wiki_recipes,
    get_craft_autocomplete,
    get_item_display_name,
    get_item_sprite_filename,
    get_npc_display_and_file,
    render_chest_grid_png,
    render_craft_card_png,
    resolve_item_name_en,
    resolve_wiki_image_urls,
    search_item_ids,
    translate_boss_name,
    translate_en_item_name,
    translate_mob_name,
    translate_station,
    wiki_file_url,
    wiki_page_url_es,
)


def item_label(item_id: int) -> str:
    return get_item_display_name(item_id, ITEM_NAMES)


def translate_death_message(player: str, raw_msg: str) -> str:
    """Translates standard English Terraria server death messages into Spanish."""
    msg = (raw_msg or "").strip()
    if not msg:
        return f"{player} murió."
    patterns: list[tuple[str, str]] = [
        (r"was slain by (.+?)\.?$", "{p} fue asesinado por {k}."),
        (r"was eviscerated by (.+?)\.?$", "{p} fue destripado por {k}."),
        (r"was murdered by (.+?)\.?$", "{p} fue brutalmente asesinado por {k}."),
        (r"was smashed by (.+?)\.?$", "{p} fue aplastado por {k}."),
        (r"was torn to pieces by (.+?)\.?$", "{p} fue hecho pedazos por {k}."),
        (r"was ripped to shreds by (.+?)\.?$", "{p} fue despedazado por {k}."),
        (r"was eaten by (.+?)\.?$", "{p} fue devorado por {k}."),
        (r"was crushed by (.+?)\.?$", "{p} fue aplastado por {k}."),
        (r"was shredded by (.+?)\.?$", "{p} fue triturado por {k}."),
        (r"was killed by (.+?)\.?$", "{p} murió a manos de {k}."),
    ]
    body = msg[len(player):].strip() if msg.startswith(player) else msg
    for pat, tmpl in patterns:
        m = re.search(pat, body, flags=re.I)
        if m:
            killer_raw = m.group(1).strip().rstrip(".")
            # Strip trailing "'s ..." if e.g. "Blue Slime's ..."
            killer_es = translate_mob_name(killer_raw)
            return tmpl.format(p=player, k=killer_es)

    low = body.lower()
    if "was slain" in low:
        return f"{player} fue asesinado."
    if "fell to" in low or "didn't bounce" in low:
        return f"{player} cayó al vacío y murió."
    if "tried to swim in lava" in low:
        return f"{player} intentó nadar en lava."
    if "drowned" in low:
        return f"{player} se ahogó."
    if "suffocated" in low:
        return f"{player} se asfixió."
    if "was burned" in low or "melted" in low:
        return f"{player} murió quemado."
    if "was blown up" in low:
        return f"{player} explotó en pedazos."
    if "was frozen" in low:
        return f"{player} murió congelado."
    if "became a statistic" in low or "got rekt" in low:
        return f"{player} no pudo sobrevivir."
    return msg


def chest_display_name(chest: dict) -> str:
    name = (chest.get("name") or "").strip()
    x, y = chest.get("x", 0), chest.get("y", 0)
    return f"{name} ({x},{y})" if name else f"Cofre ({x},{y})"


def summarize_chest_totals(chests: list[dict]) -> dict[str, dict[int, int]]:
    snap: dict[str, dict[int, int]] = {}
    for ch in chests:
        items = ch.get("items") or []
        if not items:
            continue
        key = chest_display_name(ch)
        totals: dict[int, int] = snap.setdefault(key, {})
        for it in items:
            iid = int(it["id"])
            totals[iid] = totals.get(iid, 0) + int(it["stack"])
    return snap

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
STATS_BRANCH = "bot-state"

BOSS_NAME_TO_KEY: dict[str, str] = {
    "king slime": "king_slime",
    "eye of cthulhu": "eye_of_cthulhu",
    "eater of worlds": "evil_boss",
    "brain of cthulhu": "evil_boss",
    "queen bee": "queen_bee",
    "skeletron": "skeletron",
    "deerclops": "deerclops",
    "wall of flesh": "wall_of_flesh",
    "queen slime": "queen_slime",
    "the twins": "twins",
    "twins": "twins",
    "the destroyer": "destroyer",
    "destroyer": "destroyer",
    "skeletron prime": "skeletron_prime",
    "plantera": "plantera",
    "golem": "golem",
    "duke fishron": "duke_fishron",
    "empress of light": "empress_of_light",
    "lunatic cultist": "lunatic_cultist",
    "moon lord": "moon_lord",
}

EVENT_LABELS: dict[str, str] = {
    "goblin_army": "Ejército de Duendes",
    "frost_legion": "Legión de Escarcha",
    "pirates": "Invasión Pirata",
    "martians": "Locura Marciana",
    "pumpkin_moon": "Luna Calabaza",
    "frost_moon": "Luna Helada",
    "old_ones_army": "Ejército del Antiguo",
    "pillars": "Torres Celestiales",
}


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


def build_world_summary_embed(info: WorldInfo, title_prefix: str = "📦 Mundo analizado") -> discord.Embed:
    embed = discord.Embed(
        title=f"{title_prefix}: {info.world_name}",
        color=0x57F287 if info.hardmode else 0x3498DB,
        timestamp=datetime.now(timezone.utc),
    )
    embed.add_field(
        name="Configuración",
        value=(
            f"**Tamaño:** {info.size_label} ({info.width}×{info.height})\n"
            f"**Dificultad:** {info.difficulty_label}\n"
            f"**Maldad:** {info.evil_label}\n"
            f"**Semilla:** `{info.seed or '—'}`"
        ),
        inline=True,
    )
    hm_str = "✅ **SÍ (Hardmode activo)**" if info.hardmode else "⬜ Aún en Pre-Hardmode"
    meteor_str = "✅ Cayó" if info.spawn_meteor else "⬜ No"
    embed.add_field(
        name="Estado",
        value=(
            f"**Hardmode:** {hm_str}\n"
            f"**Meteorito:** {meteor_str}\n"
            f"**Orbes/Corazones:** {info.shadow_orb_count}\n"
            f"**Altares rotos:** {info.altar_count}"
        ),
        inline=True,
    )
    defeated = [label for key, label, _ in BOSS_ORDER if info.bosses.get(key)]
    embed.add_field(
        name=f"Jefes derrotados ({len(defeated)}/{len(BOSS_ORDER)})",
        value=", ".join(defeated) if defeated else "Ninguno todavía.",
        inline=False,
    )
    next_b = info.next_boss()
    if next_b:
        embed.add_field(name="Siguiente jefe sugerido", value=f"➡️ **{next_b}**", inline=True)
    if info.ores:
        embed.add_field(name="Minerales detectados", value=", ".join(info.ores), inline=True)
    saved_npcs = [name for name, ok in info.npcs.items() if ok]
    if saved_npcs:
        embed.add_field(name="NPCs rescatados", value=", ".join(saved_npcs), inline=False)
    done_events = [EVENT_LABELS[k] for k, ok in info.events.items() if ok and k in EVENT_LABELS]
    if done_events:
        embed.add_field(name="Eventos superados", value=", ".join(done_events), inline=False)
    embed.set_footer(text=f"Formato .wld v{info.version} · Checklist /progreso actualizado")
    return embed


class ServerState:
    def __init__(self) -> None:
        self.online: bool = False
        self.world_name: str = "Maestro"
        self.world_display_name: str = ""
        self.world_size: str = "2"
        self.difficulty: str = "2"
        self.max_players: int = 6
        self.players: set[str] = set()
        self.players_synced: bool = False
        self.player_joined_at: dict[str, datetime] = {}
        self.player_alive_since: dict[str, datetime] = {}
        self.last_event: Optional[str] = None
        self.pending_commands: list[dict] = []
        self.shutdown_eta: Optional[str] = None

        # Session tracking (reset on server_started)
        self.session_started_at: Optional[datetime] = None
        self.session_players: set[str] = set()
        self.session_deaths: int = 0
        self.session_bosses: list[str] = []
        self.session_events: list[str] = []
        self.active_boss: Optional[str] = None
        self.active_event: Optional[str] = None

        # Empty-server auto-shutdown timer
        self.empty_since: Optional[datetime] = None
        self.idle_shutdown_triggered: bool = False

        # Persistent stats (synced to stats.json in private backup repo)
        self.deaths: dict[str, int] = {}
        self.last_death: dict[str, str] = {}
        self.best_streak_seconds: dict[str, float] = {}
        self.playtime_seconds: dict[str, float] = {}
        self.bosses_defeated: dict[str, int] = {}
        self.user_craft_owned: dict[str, list[int]] = {}
        self.progress: dict = {
            "bosses": {},
            "events": {},
            "npcs": {},
            "hardmode": False,
            "evil": "",
            "seed": "",
            "ores": [],
        }
        self.stats_sha: Optional[str] = None
        self.stats_dirty: bool = False

        # Live Discord panel message reference
        self.panel_channel_id: Optional[int] = None
        self.panel_message_id: Optional[int] = None

        # Watchdog heartbeat & 5-minute chest diff snapshot
        self.last_heartbeat: Optional[datetime] = None
        self.last_chest_snapshot: Optional[dict[str, dict[int, int]]] = None

        # Base chest filter (prevents spoiling unexplored world chests)
        self.base_x: Optional[int] = None
        self.base_y: Optional[int] = None
        self.base_radius_x: int = 100
        self.base_radius_y: int = 60
        self.base_mode: str = "ambos"  # ambos | radio | nombrados

    def difficulty_label(self) -> str:
        return {"0": "Clásico", "1": "Experto", "2": "Maestro", "3": "Viaje"}.get(
            str(self.difficulty), str(self.difficulty)
        )

    def size_label(self) -> str:
        return {"1": "Pequeño", "2": "Mediano", "3": "Grande"}.get(
            str(self.world_size), str(self.world_size)
        )

    def update_streak_for_player(self, player: str, reset: bool = False) -> None:
        now = datetime.now(timezone.utc)
        started = self.player_alive_since.get(player)
        if started is not None:
            elapsed = (now - started).total_seconds()
            if elapsed > self.best_streak_seconds.get(player, 0.0):
                self.best_streak_seconds[player] = elapsed
                self.stats_dirty = True
        if reset:
            self.player_alive_since[player] = now
        else:
            self.player_alive_since.pop(player, None)

    def current_streak(self, player: str) -> float:
        started = self.player_alive_since.get(player)
        if started is None:
            return 0.0
        return max(0.0, (datetime.now(timezone.utc) - started).total_seconds())

    def flush_player_time(self, player: str) -> None:
        self.update_streak_for_player(player, reset=False)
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
        for player in list(self.player_alive_since.keys()):
            elapsed = (now - self.player_alive_since[player]).total_seconds()
            if elapsed > self.best_streak_seconds.get(player, 0.0):
                self.best_streak_seconds[player] = elapsed
                self.stats_dirty = True

    def current_playtime(self, player: str) -> float:
        total = self.playtime_seconds.get(player, 0.0)
        joined = self.player_joined_at.get(player)
        if joined is not None:
            total += max(0.0, (datetime.now(timezone.utc) - joined).total_seconds())
        return total

    def world_label(self) -> str:
        if self.world_display_name and self.world_display_name.lower() != self.world_name.lower():
            return f"**{self.world_display_name}** (`{self.world_name}.wld`)"
        return f"**{self.world_name}**"

    def merge_world_info(self, info: WorldInfo) -> None:
        self.world_display_name = info.world_name or self.world_display_name
        self.difficulty = str(info.difficulty)
        if info.width <= 4500:
            self.world_size = "1"
        elif info.width <= 6600:
            self.world_size = "2"
        else:
            self.world_size = "3"
        self.progress = {
            "bosses": dict(info.bosses),
            "events": info.events,
            "npcs": info.npcs,
            "hardmode": info.hardmode,
            "spawn_meteor": info.spawn_meteor,
            "shadow_orb_count": info.shadow_orb_count,
            "altar_count": info.altar_count,
            "evil": info.evil_label,
            "seed": info.seed,
            "ores": info.ores,
        }
        self.stats_dirty = True

    def next_boss_info(self) -> tuple[int, Optional[str]]:
        bosses = self.progress.get("bosses", {})
        defeated = 0
        next_b: Optional[str] = None
        for key, label, _ in BOSS_ORDER:
            if bosses.get(key):
                defeated += 1
            elif next_b is None:
                next_b = label
        return defeated, next_b

    def build_status_embed(self) -> discord.Embed:
        defeated, next_b = self.next_boss_info()
        boss_progress = f"{defeated}/{len(BOSS_ORDER)}"
        next_txt = f"➡️ **{next_b}** ({boss_progress})" if next_b else f"🏆 **¡Todos derrotados!** ({boss_progress})"
        hm_txt = "Hardmode ✅" if self.progress.get("hardmode") else "Pre-Hardmode"

        if self.online:
            if self.players:
                names = ", ".join(sorted(self.players))
                players_val = f"**{len(self.players)}/{self.max_players}** — {names}"
            elif not self.players_synced:
                players_val = f"Sincronizando... *(máx {self.max_players})*"
            else:
                players_val = f"**0/{self.max_players}** — Nadie conectado ahora"
            embed = discord.Embed(title="🟢 Terraria: EN LÍNEA", color=0x57F287)
            embed.add_field(
                name="IP / Puerto",
                value=f"`{SERVER_ADDRESS}` *(v{SERVER_VERSION})*",
                inline=False,
            )
            embed.add_field(
                name="Mundo",
                value=f"{self.world_label()} ({self.size_label()} · {self.difficulty_label()} · {hm_txt})",
                inline=False,
            )
            embed.add_field(
                name="Jugadores",
                value=players_val,
                inline=False,
            )
            embed.add_field(name="Próximo jefe", value=next_txt, inline=False)
            if self.active_boss:
                embed.add_field(name="⚔️ Jefe activo", value=f"**{self.active_boss}**", inline=True)
            if self.active_event:
                embed.add_field(name="🌙 Evento / alerta", value=self.active_event, inline=True)
            if self.session_started_at:
                started_ts = int(self.session_started_at.timestamp())
                embed.add_field(
                    name="Encendido",
                    value=f"<t:{started_ts}:R> *(desde <t:{started_ts}:t>)*",
                    inline=True,
                )
            embed.add_field(name="Muertes hoy", value=str(self.session_deaths), inline=True)
            if self.shutdown_eta:
                embed.add_field(name="Cierre programado", value=self.shutdown_eta, inline=False)
        else:
            embed = discord.Embed(
                title="🔴 Terraria: APAGADO",
                description=(
                    f"IP: `{SERVER_ADDRESS}` *(v{SERVER_VERSION})*\n"
                    f"Mundo: {self.world_label()} ({self.size_label()} · {self.difficulty_label()} · {hm_txt})\n"
                    f"Próximo jefe: {next_txt}\n\n"
                    "Usa **`/prender`** o el botón **🟢 Prender** para iniciar el servidor."
                ),
                color=0xED4245,
            )
        embed.set_footer(text=f"Panel en vivo · Auto-apagado si está vacío {IDLE_SHUTDOWN_MINUTES} min")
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
        self.stats_lock = asyncio.Lock()

    async def setup_hook(self) -> None:
        self.http_session = aiohttp.ClientSession()
        self.add_view(ControlPanelView())
        await self.load_stats_from_github()
        await self.sync_online_from_github()
        await self.tree.sync()
        log.info("Slash commands sincronizados (v7).")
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
                now = datetime.now(timezone.utc)

                # Heartbeat / Watchdog: >90s without /poll or /event -> mark offline
                if state.online and state.last_heartbeat is not None:
                    hb_age = (now - state.last_heartbeat).total_seconds()
                    if hb_age > 90:
                        state.flush_all_playtimes()
                        state.online = False
                        state.players_synced = False
                        state.players.clear()
                        state.player_joined_at.clear()
                        state.player_alive_since.clear()
                        state.active_boss = None
                        state.active_event = None
                        state.shutdown_eta = None
                        state.empty_since = None
                        state.idle_shutdown_triggered = False
                        state.session_started_at = None
                        if state.stats_dirty:
                            await self.save_stats_to_github()
                        await self.send_notice(
                            "🔴 **Conexión perdida con el servidor** (sin señal >90s). Panel actualizado a **APAGADO**.",
                            color=0xED4245,
                        )
                        await self.update_presence()
                        await self.refresh_panel()

                if state.online and state.players_synced and len(state.players) == 0:
                    if state.empty_since is None:
                        state.empty_since = now
                    idle_secs = (now - state.empty_since).total_seconds()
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

                if ticks % 10 == 0:
                    if state.online and state.player_joined_at:
                        state.flush_all_playtimes()
                    if state.stats_dirty:
                        await self.save_stats_to_github()
                    if state.online:
                        await self.check_chest_diff()

                if ticks % 4 == 0 and state.online and state.panel_message_id:
                    await self.refresh_panel()
            except Exception as exc:
                log.warning("Error en background_loop: %s", exc)
            await asyncio.sleep(30)

    def _extract_base_chests_sync(self, data: bytes) -> tuple[list[dict], str]:
        info = parse_wld_header(data)
        all_chests = parse_wld_chests(data)
        if not all_chests:
            return [], "no hay cofres legibles"
        cx = state.base_x if state.base_x is not None else info.spawn_x
        cy = state.base_y if state.base_y is not None else info.spawn_y
        base = filter_base_chests(
            all_chests,
            cx,
            cy,
            radius_x=state.base_radius_x,
            radius_y=state.base_radius_y,
            mode=state.base_mode,
        )
        origin = "base personalizada" if state.base_x is not None else "spawn"
        if state.base_mode == "nombrados":
            desc = f"solo cofres con nombre ({len(base)} encontrados)"
        elif state.base_mode == "radio":
            desc = f"radio ±{state.base_radius_x}×{state.base_radius_y} desde {origin} ({cx},{cy})"
        else:
            desc = f"radio ±{state.base_radius_x}×{state.base_radius_y} desde {origin} ({cx},{cy}) o nombrados"
        return base, desc

    async def get_base_chests(self, data: bytes) -> tuple[list[dict], str]:
        return await asyncio.to_thread(self._extract_base_chests_sync, data)

    async def check_chest_diff(self) -> None:
        filename = state.world_name if state.world_name.endswith(".wld") else f"{state.world_name}.wld"
        data, _ = await self.download_world_bytes(filename)
        if not data:
            return
        chests, _ = await self.get_base_chests(data)
        if not chests:
            return
        curr_snap = summarize_chest_totals(chests)
        if state.last_chest_snapshot is None:
            state.last_chest_snapshot = curr_snap
            log.info("Snapshot inicial de cofres de la base cargado (%d cofres).", len(curr_snap))
            return

        prev_snap = state.last_chest_snapshot
        changes: list[str] = []
        all_keys = sorted(set(prev_snap.keys()) | set(curr_snap.keys()))
        for key in all_keys:
            p_items = prev_snap.get(key, {})
            c_items = curr_snap.get(key, {})
            if p_items == c_items:
                continue
            item_ids = sorted(set(p_items.keys()) | set(c_items.keys()))
            diffs: list[str] = []
            for iid in item_ids:
                delta = c_items.get(iid, 0) - p_items.get(iid, 0)
                if delta > 0:
                    diffs.append(f"+{delta} {item_label(iid)}")
                elif delta < 0:
                    diffs.append(f"{delta} {item_label(iid)}")
            if diffs:
                summary = ", ".join(diffs[:6])
                if len(diffs) > 6:
                    summary += f" (+{len(diffs) - 6} más)"
                changes.append(f"**{key}**: {summary}")

        state.last_chest_snapshot = curr_snap
        if not changes:
            return

        who = ", ".join(sorted(state.players)) if state.players else "desconocido"
        body = "\n".join(changes[:10])
        if len(changes) > 10:
            body += f"\n_...y {len(changes) - 10} cofre(s) más modificados._"
        await self.send_notice(
            f"📦 **Cambios en cofres de la base** *(últimos 5 min · conectados: {who})*\n{body}",
            color=0xE67E22,
        )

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

    # --- GitHub Persistence Helpers ---
    async def load_stats_from_github(self) -> None:
        if not GITHUB_TOKEN or not BACKUP_REPO or not self.http_session:
            return
        url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{STATS_PATH}?ref={STATS_BRANCH}"
        try:
            async with self.http_session.get(url, headers=github_headers()) as resp:
                if resp.status == 404:
                    fallback_url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{STATS_PATH}?ref=main"
                    async with self.http_session.get(fallback_url, headers=github_headers()) as fb:
                        if fb.status != 200:
                            return
                        data = await fb.json()
                        state.stats_sha = None  # force fresh write to STATS_BRANCH later
                        branch_used = "main (fallback)"
                elif resp.status == 200:
                    data = await resp.json()
                    state.stats_sha = data.get("sha")
                    branch_used = STATS_BRANCH
                else:
                    return

                raw = base64.b64decode(data["content"]).decode("utf-8")
                parsed = json.loads(raw)
                state.deaths = {k: int(v) for k, v in parsed.get("deaths", {}).items()}
                state.last_death = {k: str(v) for k, v in parsed.get("last_death", {}).items()}
                state.best_streak_seconds = {
                    k: float(v) for k, v in parsed.get("best_streak_seconds", {}).items()
                }
                state.playtime_seconds = {
                    k: float(v) for k, v in parsed.get("playtime_seconds", {}).items()
                }
                state.bosses_defeated = {
                    k: int(v) for k, v in parsed.get("bosses_defeated", {}).items()
                }
                if isinstance(parsed.get("progress"), dict):
                    state.progress.update(parsed["progress"])
                if isinstance(parsed.get("user_craft_owned"), dict):
                    state.user_craft_owned = {
                        str(uid): [int(x) for x in vals if isinstance(x, int) or str(x).isdigit()]
                        for uid, vals in parsed["user_craft_owned"].items()
                        if isinstance(vals, list)
                    }
                if parsed.get("world_display_name"):
                    state.world_display_name = str(parsed["world_display_name"])
                if parsed.get("panel_channel_id"):
                    state.panel_channel_id = int(parsed["panel_channel_id"])
                if parsed.get("panel_message_id"):
                    state.panel_message_id = int(parsed["panel_message_id"])
                if parsed.get("base_x") is not None:
                    state.base_x = int(parsed["base_x"])
                if parsed.get("base_y") is not None:
                    state.base_y = int(parsed["base_y"])
                if parsed.get("base_radius_x") is not None:
                    state.base_radius_x = int(parsed["base_radius_x"])
                if parsed.get("base_radius_y") is not None:
                    state.base_radius_y = int(parsed["base_radius_y"])
                if parsed.get("base_mode") in ("ambos", "radio", "nombrados"):
                    state.base_mode = str(parsed["base_mode"])
                log.info(
                    "Estadísticas, progreso y panel cargados desde %s/%s (%s).",
                    BACKUP_REPO,
                    STATS_PATH,
                    branch_used,
                )
        except Exception as exc:
            log.warning("No se pudieron cargar stats desde GitHub: %s", exc)

    async def sync_online_from_github(self) -> None:
        if not GITHUB_TOKEN or not GITHUB_REPO or not self.http_session:
            return
        url = (
            f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/"
            f"{WORKFLOW_FILE}/runs?status=in_progress&per_page=1"
        )
        try:
            async with self.http_session.get(url, headers=github_headers()) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    runs = data.get("workflow_runs", [])
                    if runs:
                        state.online = True
                        if state.last_heartbeat is None:
                            state.last_heartbeat = datetime.now(timezone.utc)
                        started = runs[0].get("run_started_at")
                        if started and state.session_started_at is None:
                            state.session_started_at = datetime.fromisoformat(
                                started.replace("Z", "+00:00")
                            )
                        log.info("Detectado servidor Terraria en ejecución (run %s).", runs[0].get("id"))
        except Exception as exc:
            log.warning("No se pudo verificar estado de Actions: %s", exc)

    async def save_stats_to_github(self) -> None:
        if not GITHUB_TOKEN or not BACKUP_REPO or not self.http_session:
            return
        async with self.stats_lock:
            payload_data = {
                "deaths": state.deaths,
                "last_death": state.last_death,
                "best_streak_seconds": {k: round(v, 1) for k, v in state.best_streak_seconds.items()},
                "playtime_seconds": {k: round(v, 1) for k, v in state.playtime_seconds.items()},
                "bosses_defeated": state.bosses_defeated,
                "user_craft_owned": state.user_craft_owned,
                "world_display_name": state.world_display_name,
                "progress": state.progress,
                "panel_channel_id": state.panel_channel_id,
                "panel_message_id": state.panel_message_id,
                "base_x": state.base_x,
                "base_y": state.base_y,
                "base_radius_x": state.base_radius_x,
                "base_radius_y": state.base_radius_y,
                "base_mode": state.base_mode,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            encoded = base64.b64encode(
                json.dumps(payload_data, indent=2, ensure_ascii=False).encode("utf-8")
            ).decode("ascii")
            url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{STATS_PATH}"
            for attempt in range(2):
                body: dict = {
                    "message": "Update Terraria stats & progress",
                    "content": encoded,
                    "branch": STATS_BRANCH,
                }
                if state.stats_sha:
                    body["sha"] = state.stats_sha
                try:
                    async with self.http_session.put(url, headers=github_headers(), json=body) as resp:
                        if resp.status in (200, 201):
                            res = await resp.json()
                            state.stats_sha = res.get("content", {}).get("sha")
                            state.stats_dirty = False
                            return
                        if resp.status in (409, 422) and attempt == 0:
                            # Refresh ONLY the remote SHA — never overwrite in-RAM user toggles
                            sha_url = f"{url}?ref={STATS_BRANCH}"
                            async with self.http_session.get(sha_url, headers=github_headers()) as sr:
                                if sr.status == 200:
                                    sdata = await sr.json()
                                    state.stats_sha = sdata.get("sha")
                            continue
                        err = await resp.text()
                        log.warning("Error guardando stats (%s): %s", resp.status, err[:200])
                        return
                except Exception as exc:
                    log.warning("No se pudieron guardar stats en GitHub: %s", exc)
                    return

    async def download_world_bytes(self, filename: str) -> tuple[Optional[bytes], str]:
        if not GITHUB_TOKEN or not BACKUP_REPO or not self.http_session:
            return None, "Falta `GITHUB_TOKEN` o `GITHUB_BACKUP_REPO`."
        url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{quote(filename)}"
        async with self.http_session.get(url, headers=github_headers()) as resp:
            if resp.status != 200:
                return None, f"No encontré `{filename}` en `{BACKUP_REPO}`."
            info = await resp.json()
            dl_url = info.get("download_url")
            if not dl_url:
                return None, "No se pudo obtener enlace de descarga."
            async with self.http_session.get(dl_url) as rfile:
                if rfile.status != 200:
                    return None, f"Error descargando `{filename}` ({rfile.status})."
                return await rfile.read(), "OK"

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

        # Anti-corruption shield before overwriting
        ok_wld, reason = validate_wld_bytes(content_bytes)
        if not ok_wld:
            return False, f"Escudo anti-corrupción rechazó el archivo: {reason}"

        url = f"https://api.github.com/repos/{BACKUP_REPO}/contents/{quote(filename)}"
        sha = await self.get_world_file_sha(filename)

        if sha:
            prev_bytes, _ = await self.download_world_bytes(filename)
            if prev_bytes:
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
                return True, f"Mundo **`{filename}`** guardado en `{BACKUP_REPO}` ({reason})."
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
                "players_synced": state.players_synced,
                "address": SERVER_ADDRESS,
                "version": "v7",
            }
        )

    async def handle_event(self, request: web.Request) -> web.Response:
        if not self.check_auth(request):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"error": "invalid json"}, status=400)

        now = datetime.now(timezone.utc)
        event = str(data.get("event", "")).strip()
        state.last_event = now.isoformat()
        state.last_heartbeat = now

        if event == "server_started":
            state.online = True
            state.players_synced = True
            state.players.clear()
            state.player_joined_at.clear()
            state.player_alive_since.clear()
            state.shutdown_eta = None
            state.idle_shutdown_triggered = False
            state.empty_since = datetime.now(timezone.utc)
            state.session_started_at = datetime.now(timezone.utc)
            state.session_players.clear()
            state.session_deaths = 0
            state.session_bosses.clear()
            state.session_events.clear()
            state.active_boss = None
            state.active_event = None
            state.world_name = str(data.get("world_name", state.world_name))
            state.world_size = str(data.get("world_size", state.world_size))
            state.difficulty = str(data.get("difficulty", state.difficulty))
            state.max_players = int(data.get("max_players", state.max_players) or 6)
            await self.send_notice(
                f"🟢 **Servidor ENCENDIDO**\n"
                f"IP: **`{SERVER_ADDRESS}`** *(v{SERVER_VERSION})*\n"
                f"Mundo: {state.world_label()} ({state.size_label()} · {state.difficulty_label()})\n"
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
            state.players_synced = False
            state.players.clear()
            state.player_joined_at.clear()
            state.player_alive_since.clear()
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
            now = datetime.now(timezone.utc)
            state.players_synced = True
            state.players.add(player)
            state.session_players.add(player)
            state.player_joined_at[player] = now
            state.player_alive_since[player] = now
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
            state.players_synced = True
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
            es_msg = translate_death_message(player, raw_msg)
            state.update_streak_for_player(player, reset=True)
            state.deaths[player] = state.deaths.get(player, 0) + 1
            state.last_death[player] = es_msg[:120]
            state.session_deaths += 1
            state.stats_dirty = True
            await self.send_notice(
                f"💀 **{es_msg}** *(Total de {player}: {state.deaths[player]})*",
                color=0x992D22,
            )
            await self.refresh_panel()

        elif event == "boss_awoken":
            boss = str(data.get("boss", "Jefe")).strip()
            boss_es = translate_boss_name(boss)
            state.active_boss = boss_es
            await self.send_notice(
                f"👁️ **¡{boss_es} ha despertado!** Entren a ayudar en `{SERVER_ADDRESS}`.",
                color=0xE74C3C,
            )
            await self.refresh_panel()

        elif event == "boss_defeated":
            boss = str(data.get("boss", "Jefe")).strip()
            boss_es = translate_boss_name(boss)
            state.active_boss = None
            state.bosses_defeated[boss_es] = state.bosses_defeated.get(boss_es, 0) + 1
            state.session_bosses.append(boss_es)
            boss_key = BOSS_NAME_TO_KEY.get(boss.lower())
            if boss_key:
                state.progress.setdefault("bosses", {})[boss_key] = True
                if boss_key == "wall_of_flesh":
                    state.progress["hardmode"] = True
            state.stats_dirty = True
            await self.send_notice(
                f"🏆 **¡{boss_es} ha sido derrotado!** *(Veces: {state.bosses_defeated[boss_es]})*",
                color=0xF1C40F,
            )
            await self.refresh_panel()

        elif event == "world_event":
            label = str(data.get("label", "Evento especial")).strip()
            emoji = str(data.get("emoji", "⚡")).strip()
            state.active_event = f"{emoji} {label}"
            if label not in state.session_events:
                state.session_events.append(label)
            if "hardmode" in label.lower() or "espíritus" in label.lower():
                state.progress["hardmode"] = True
                state.stats_dirty = True
            if "meteorito" in label.lower():
                state.progress["spawn_meteor"] = True
                state.stats_dirty = True
            await self.send_notice(f"{emoji} **{label}**", color=0xE67E22)
            await self.refresh_panel()

        elif event == "npc_arrived":
            npc_raw = str(data.get("npc", "")).strip()
            if npc_raw:
                es_name, sprite_file = get_npc_display_and_file(npc_raw)
                sprite_url: Optional[str] = None
                if sprite_file:
                    resolved = await resolve_wiki_image_urls(self.http_session, [sprite_file])
                    sprite_url = resolved.get(sprite_file) or wiki_file_url(sprite_file)
                channel = self.get_channel(DISCORD_CHANNEL_ID) if DISCORD_CHANNEL_ID else None
                if channel is None and DISCORD_CHANNEL_ID:
                    try:
                        channel = await self.fetch_channel(DISCORD_CHANNEL_ID)
                    except Exception:
                        channel = None
                if isinstance(channel, (discord.TextChannel, discord.Thread)):
                    embed = discord.Embed(
                        title=f"🏠 ¡Llegó {es_name}!",
                        description=f"**{es_name}** ha llegado al mundo {state.world_label()}.",
                        color=0x57F287,
                        timestamp=datetime.now(timezone.utc),
                    )
                    if sprite_url:
                        embed.set_thumbnail(url=sprite_url)
                    await channel.send(embed=embed)

        elif event == "players_sync":
            raw_list = data.get("players", [])
            if isinstance(raw_list, list):
                new_players = {str(p).strip() for p in raw_list if str(p).strip()}
                changed = (new_players != state.players) or (not state.online) or (not state.players_synced)
                state.online = True
                state.players_synced = True
                for p in new_players - state.players:
                    state.player_joined_at.setdefault(p, now)
                    state.player_alive_since.setdefault(p, now)
                    state.session_players.add(p)
                for p in state.players - new_players:
                    state.flush_player_time(p)
                state.players = new_players
                if len(state.players) == 0:
                    if state.empty_since is None:
                        state.empty_since = now
                else:
                    state.empty_since = None
                    state.idle_shutdown_triggered = False
                if changed:
                    await self.update_presence()
                    await self.refresh_panel()

        elif event == "warning":
            text = str(data.get("message", "Aviso del servidor"))
            await self.send_notice(f"⚠️ **AVISO:** {text}", color=0xFEE75C)

        return web.json_response({"ok": True})

    async def handle_poll(self, request: web.Request) -> web.Response:
        if not self.check_auth(request):
            return web.json_response({"error": "unauthorized"}, status=401)
        state.last_heartbeat = datetime.now(timezone.utc)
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
    await bot.refresh_panel()


@bot.tree.command(name="estado", description="Ver estado, IP, cuántos hay y quiénes juegan")
async def cmd_estado(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(embed=state.build_status_embed())


@bot.tree.command(name="panel", description="Publica un panel con botones (Prender, Apagar, Guardar, Estado)")
async def cmd_panel(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(embed=state.build_status_embed(), view=ControlPanelView())
    msg = await interaction.original_response()
    state.panel_channel_id = interaction.channel_id
    state.panel_message_id = msg.id
    state.stats_dirty = True
    asyncio.create_task(bot.save_stats_to_github())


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


@bot.tree.command(name="reiniciar", description="Guarda, respalda y reinicia el servidor en caliente sin perder progreso")
async def cmd_reiniciar(interaction: discord.Interaction) -> None:
    if not state.online:
        await interaction.response.send_message("ℹ️ El servidor está apagado. Usa **`/prender`**.", ephemeral=True)
        return
    state.pending_commands.append({"type": "restart"})
    state.shutdown_eta = "Reiniciando en caliente..."
    msg = f"🔄 **Reinicio en caliente** pedido por **{interaction.user.display_name}**. Guardando y volviendo a levantar en ~1 min..."
    await interaction.response.send_message(msg)
    await bot.send_notice(msg, color=0x3498DB)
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


@bot.tree.command(name="progreso", description="Checklist de jefes, Hardmode y eventos del mundo")
async def cmd_progreso(interaction: discord.Interaction) -> None:
    bosses = state.progress.get("bosses", {})
    pre_lines = []
    hm_lines = []
    next_boss: Optional[str] = None
    defeated = 0
    for key, label, stage in BOSS_ORDER:
        done = bool(bosses.get(key))
        if done:
            defeated += 1
        elif next_boss is None:
            next_boss = label
        line = f"{'✅' if done else '⬜'} {label}"
        if stage == "pre":
            pre_lines.append(line)
        else:
            hm_lines.append(line)

    hm_flag = "✅ **Activo**" if state.progress.get("hardmode") else "⬜ Aún no"
    evil = state.progress.get("evil") or "—"
    title_w = (
        f"{state.world_display_name} ({state.world_name}.wld)"
        if state.world_display_name and state.world_display_name.lower() != state.world_name.lower()
        else state.world_name
    )
    embed = discord.Embed(
        title=f"📜 Progreso de {title_w} ({defeated}/{len(BOSS_ORDER)} jefes)",
        description=(
            f"**Hardmode:** {hm_flag} · **Maldad:** {evil}\n"
            f"**Siguiente jefe:** {f'➡️ **{next_boss}**' if next_boss else '🏆 **¡Todo completado!**'}"
        ),
        color=0xF1C40F if next_boss is None else 0x3498DB,
    )
    embed.add_field(name="Pre-Hardmode", value="\n".join(pre_lines), inline=True)
    embed.add_field(name="Hardmode", value="\n".join(hm_lines), inline=True)

    events = state.progress.get("events", {})
    if events:
        elines = [f"{'✅' if events.get(k) else '⬜'} {lbl}" for k, lbl in EVENT_LABELS.items()]
        embed.add_field(name="Eventos", value=" · ".join(elines), inline=False)

    npcs = state.progress.get("npcs", {})
    saved_npcs = [n for n, ok in npcs.items() if ok]
    if saved_npcs:
        embed.add_field(name="NPCs rescatados", value=", ".join(saved_npcs), inline=False)

    embed.set_footer(text="Se actualiza solo al derrotar jefes o con /subir-mundo y /analizar-mundo")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="ranking", description="Ranking de muertes, rachas sin morir y última muerte")
async def cmd_ranking(interaction: discord.Interaction) -> None:
    embed = discord.Embed(title="💀 Ranking de Muertes & Supervivencia", color=0x992D22)
    all_names = set(state.deaths.keys()) | set(state.best_streak_seconds.keys()) | set(state.player_alive_since.keys())
    if all_names:
        top = sorted(all_names, key=lambda n: state.deaths.get(n, 0), reverse=True)[:10]
        lines = []
        for i, name in enumerate(top, 1):
            d_cnt = state.deaths.get(name, 0)
            best = max(state.best_streak_seconds.get(name, 0.0), state.current_streak(name))
            streak_txt = format_duration(best) if best > 0 else "—"
            last_d = state.last_death.get(name)
            entry = f"**{i}.** {name} — **{d_cnt}** muertes · 🏅 Mejor racha: **{streak_txt}**"
            if last_d:
                entry += f"\n   _Última: {last_d}_"
            lines.append(entry)
        embed.add_field(name="Jugadores", value="\n".join(lines), inline=False)
    else:
        embed.add_field(name="Jugadores", value="Todavía no hay muertes registradas.", inline=False)

    if state.bosses_defeated:
        blines = [
            f"🏆 {name} — **{count}x**"
            for name, count in sorted(state.bosses_defeated.items(), key=lambda x: x[1], reverse=True)[:10]
        ]
        embed.add_field(name="Jefes derrotados", value="\n".join(blines), inline=False)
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


@bot.tree.command(name="mapa", description="Genera y envía una imagen PNG del mapa actual del mundo")
@app_commands.describe(mundo="Nombre del mundo (por defecto: Maestro)")
async def cmd_mapa(interaction: discord.Interaction, mundo: str = "Maestro") -> None:
    await interaction.response.defer(thinking=True)
    filename = mundo if mundo.endswith(".wld") else f"{mundo}.wld"
    data, err = await bot.download_world_bytes(filename)
    if not data:
        await interaction.followup.send(f"❌ {err}")
        return
    png_bytes = await asyncio.to_thread(render_world_map_png, data, 840)
    if not png_bytes:
        await interaction.followup.send(
            f"⚠️ Descargué `{filename}`, pero no pude decodificar los tiles para dibujar el PNG "
            "(el encabezado del mundo sí es legible con `/analizar-mundo`)."
        )
        return
    await interaction.followup.send(
        content=f"🗺️ Mapa actual de **`{filename}`**:",
        file=discord.File(io.BytesIO(png_bytes), filename=f"{filename}.png"),
    )


@bot.tree.command(name="analizar-mundo", description="Lee el archivo .wld guardado y actualiza todo /progreso")
@app_commands.describe(mundo="Nombre del mundo (por defecto: Maestro)")
async def cmd_analizar_mundo(interaction: discord.Interaction, mundo: str = "Maestro") -> None:
    await interaction.response.defer(thinking=True)
    filename = mundo if mundo.endswith(".wld") else f"{mundo}.wld"
    data, err = await bot.download_world_bytes(filename)
    if not data:
        await interaction.followup.send(f"❌ {err}")
        return
    try:
        info = await asyncio.to_thread(parse_wld_header, data)
    except Exception as exc:
        await interaction.followup.send(f"❌ Error analizando `{filename}`: {exc}")
        return
    state.merge_world_info(info)
    await bot.save_stats_to_github()
    await interaction.followup.send(embed=build_world_summary_embed(info, "🔍 Mundo analizado"))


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


@bot.tree.command(name="subir-mundo", description="Sube un .wld, valida anti-corrupción, analiza jefes y actualiza /progreso")
@app_commands.describe(
    archivo="Archivo .wld",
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
    if not ok:
        await interaction.followup.send(f"❌ {msg}")
        return

    state.world_name = clean_name
    embed = None
    try:
        info = await asyncio.to_thread(parse_wld_header, content)
        state.merge_world_info(info)
        await bot.save_stats_to_github()
        embed = build_world_summary_embed(info, "📦 Mundo subido y analizado")
    except Exception as exc:
        log.warning("No se pudo analizar el .wld recién subido: %s", exc)

    if embed:
        await interaction.followup.send(
            content=f"✅ {msg}\nUsa **`/prender mundo:{clean_name}`** para jugarlo.",
            embed=embed,
        )
    else:
        await interaction.followup.send(
            f"✅ {msg}\nUsa **`/prender mundo:{clean_name}`** para jugarlo."
        )


@bot.tree.command(name="descargar-mundo", description="Envía el archivo .wld actual desde el repo privado")
@app_commands.describe(mundo="Nombre del mundo (por defecto: Maestro)")
async def cmd_descargar_mundo(interaction: discord.Interaction, mundo: str = "Maestro") -> None:
    await interaction.response.defer(thinking=True, ephemeral=True)
    filename = mundo if mundo.endswith(".wld") else f"{mundo}.wld"
    data, err = await bot.download_world_bytes(filename)
    if not data:
        await interaction.followup.send(f"❌ {err}", ephemeral=True)
        return
    if len(data) > 9 * 1024 * 1024:
        await interaction.followup.send(
            f"⚠️ El archivo pesa {len(data)/(1024*1024):.1f} MB (límite de adjunto gratis de Discord). "
            f"Descárgalo directo desde tu repo privado:\nhttps://github.com/{BACKUP_REPO}/blob/main/{quote(filename)}",
            ephemeral=True,
        )
        return
    await interaction.followup.send(
        content=f"📦 Aquí tienes **`{filename}`** actualizado:",
        file=discord.File(io.BytesIO(data), filename=filename),
        ephemeral=True,
    )


async def wiki_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    q = current.lower().strip()
    matches = [
        app_commands.Choice(name=entry["title"].replace("👑 ", "").replace("👁️ ", "").replace("🐛 ", "").replace("🧠 ", "").replace("🐝 ", "").replace("💀 ", "").replace("🦌 ", "").replace("🔥 ", "").replace("💗 ", "").replace("👀 ", "").replace("🤖 ", "").replace("🌿 ", "").replace("🗿 ", "").replace("🦈 ", "").replace("🦋 ", "").replace("🧙 ", "").replace("🌙 ", "").replace("🛠️ ", "").replace("🔧 ", "").replace("✂️ ", "").replace("🍺 ", "").replace("🎣 ", "").replace("🎩 ", "")[:100], value=key)
        for key, entry in WIKI_ENTRIES.items()
        if not q or q in key or q in entry["title"].lower()
    ]
    return matches[:25]


@bot.tree.command(name="wiki", description="Mini wiki en español de jefes y NPCs (cruzada con tu progreso)")
@app_commands.describe(tema="Nombre del jefe o NPC")
@app_commands.autocomplete(tema=wiki_autocomplete)
async def cmd_wiki(interaction: discord.Interaction, tema: str) -> None:
    q = tema.lower().strip()
    entry = WIKI_ENTRIES.get(q)
    if entry is None:
        for key, val in WIKI_ENTRIES.items():
            if q in key or q in val["title"].lower():
                entry = val
                break
    if entry is None:
        sample = ", ".join(f"`{k}`" for k in list(WIKI_ENTRIES.keys())[:10])
        await interaction.response.send_message(
            f"❌ No encontré `{tema}` en la mini wiki.\nPrueba con algunos como: {sample}...",
            ephemeral=True,
        )
        return

    await interaction.response.defer()

    if entry["type"] == "boss":
        done = bool(state.progress.get("bosses", {}).get(entry["key"]))
        status_line = "✅ **Ya derrotado en este mundo**" if done else "⬜ **Aún pendiente en este mundo**"
        color = 0x57F287 if done else 0xE74C3C
    else:
        saved = bool(state.progress.get("npcs", {}).get(entry["key"]))
        status_line = "✅ **Ya rescatado en este mundo**" if saved else "⬜ **Aún no rescatado**"
        color = 0x57F287 if saved else 0x3498DB

    embed = discord.Embed(
        title=entry["title"],
        description=f"{status_line}\n\n{entry['body']}",
        color=color,
    )
    wiki_page = entry.get("wiki_page")
    view = discord.ui.View()
    if wiki_page:
        view.add_item(
            discord.ui.Button(
                label="Ver en Terraria Wiki",
                emoji="📖",
                style=discord.ButtonStyle.link,
                url=wiki_page_url_es(wiki_page),
            )
        )
        fname = f"{wiki_page}.png"
        resolved = await resolve_wiki_image_urls(bot.http_session, [fname])
        if fname in resolved:
            embed.set_thumbnail(url=resolved[fname])
    embed.set_footer(text=f"Mundo: {state.world_display_name or state.world_name} · /wiki")
    await interaction.followup.send(embed=embed, view=view if wiki_page else discord.utils.MISSING)


@bot.tree.command(name="cofres", description="Muestra fotos tipo inventario de los cofres de la base (sin spoilers)")
@app_commands.describe(mundo="Nombre del mundo (por defecto: el actual)")
async def cmd_cofres(interaction: discord.Interaction, mundo: Optional[str] = None) -> None:
    await interaction.response.defer(thinking=True)
    target = mundo or state.world_name
    filename = target if target.endswith(".wld") else f"{target}.wld"
    data, err = await bot.download_world_bytes(filename)
    if not data:
        await interaction.followup.send(f"❌ {err}")
        return
    chests, filter_desc = await bot.get_base_chests(data)
    if not chests:
        await interaction.followup.send(
            f"🧰 No encontré cofres en la base de `{filename}` ({filter_desc}).\n"
            "Ajusta el radio o modo con **`/base`**."
        )
        return

    non_empty = [c for c in chests if c.get("items")]
    named = [c for c in non_empty if c.get("name")]
    unnamed = [c for c in non_empty if not c.get("name")]
    ordered = named + unnamed
    to_render = ordered[:10]  # Discord max 10 files per message

    files: list[discord.File] = []
    if to_render:
        sprites = await fetch_sprites_for_chests(bot.http_session, to_render)
        for idx, c in enumerate(to_render, 1):
            png = await asyncio.to_thread(render_chest_grid_png, c, sprites)
            files.append(discord.File(io.BytesIO(png), filename=f"cofre_{idx}_{c['x']}_{c['y']}.png"))

    lines: list[str] = []
    for c in ordered[:15]:
        total_stacks = len(c["items"])
        total_qty = sum(it["stack"] for it in c["items"])
        preview = ", ".join(
            f"{it['stack']}x {item_label(it['id'])}" for it in c["items"][:3]
        )
        if total_stacks > 3:
            preview += "…"
        lines.append(f"**{chest_display_name(c)}** — {total_stacks} slots ({total_qty} ítems)\n   _{preview}_")

    embed = discord.Embed(
        title=f"🧰 Cofres de la base — {filename} ({len(non_empty)} con ítems / {len(chests)} en base)",
        description="\n".join(lines) if lines else "Todos los cofres de la base están vacíos.",
        color=0xE67E22,
    )
    embed.set_footer(text=f"Filtro sin spoilers: {filter_desc} · /base para cambiar")
    await interaction.followup.send(embed=embed, files=files)


@bot.tree.command(name="buscar-item", description="Busca un ítem en español (o ID) en los cofres de la base")
@app_commands.describe(
    item="Nombre en español (ej: bellota, varita, oro) o ID numérico",
    mundo="Nombre del mundo (por defecto: el actual)",
)
async def cmd_buscar_item(
    interaction: discord.Interaction,
    item: str,
    mundo: Optional[str] = None,
) -> None:
    await interaction.response.defer(thinking=True)
    target = mundo or state.world_name
    filename = target if target.endswith(".wld") else f"{target}.wld"
    data, err = await bot.download_world_bytes(filename)
    if not data:
        await interaction.followup.send(f"❌ {err}")
        return
    chests, filter_desc = await bot.get_base_chests(data)
    if not chests:
        await interaction.followup.send(
            f"⚠️ No hay cofres detectados en la base ({filter_desc}). Ajusta con **`/base`**."
        )
        return

    matched_ids = search_item_ids(item, ITEM_NAMES)
    if not matched_ids:
        await interaction.followup.send(
            f"🔍 No reconocí **`{item}`** en el índice de 6,185 ítems.\n"
            "*(Puedes buscar por nombre en español, con o sin tildes, o por ID numérico.)*"
        )
        return

    hits: list[tuple[str, int, int]] = []  # (chest_label, item_id, qty)
    for c in chests:
        c_label = chest_display_name(c)
        for it in c.get("items") or []:
            iid = int(it["id"])
            if iid in matched_ids:
                hits.append((c_label, iid, int(it["stack"])))

    if not hits:
        await interaction.followup.send(
            f"🔍 No encontré **`{item}`** en los cofres de la base ({len(chests)} revisados).\n"
            "*(No busco fuera de la base para evitar spoilers · usa `/base` si quieres ampliar el radio.)*"
        )
        return

    total_found = sum(h[2] for h in hits)
    lines = [
        f"• **{qty}× {item_label(iid)}** en **{c_label}**"
        for c_label, iid, qty in hits[:20]
    ]
    embed = discord.Embed(
        title=f"🔎 En tu base: \"{item}\" ({total_found} total en {len(hits)} stack(s))",
        description="\n".join(lines),
        color=0x3498DB,
    )
    fname = get_item_sprite_filename(hits[0][1])
    if fname:
        resolved = await resolve_wiki_image_urls(bot.http_session, [fname])
        thumb_url = resolved.get(fname) or wiki_file_url(fname)
        embed.set_thumbnail(url=thumb_url)
    embed.set_footer(text=f"Solo base ({filter_desc}) · /base para cambiar")
    await interaction.followup.send(embed=embed)


async def _load_base_totals_for_world(world_file: str) -> tuple[dict[int, int], str, int]:
    filename = world_file if world_file.endswith(".wld") else f"{world_file}.wld"
    data, err = await bot.download_world_bytes(filename)
    if not data:
        return {}, err, 0
    chests, filter_desc = await bot.get_base_chests(data)
    totals: dict[int, int] = {}
    for c in chests:
        for it in c.get("items") or []:
            iid = int(it["id"])
            totals[iid] = totals.get(iid, 0) + int(it["stack"])
    return totals, filter_desc, len(chests)


async def _build_craft_embed_and_file(view: "CraftTrackerView") -> tuple[discord.Embed, discord.File]:
    rec = view.recipes[view.recipe_idx]
    res_name = rec["result"]
    res_id = int(rec.get("result_id") or 0)
    station = rec.get("station") or "Mano"
    ingredients = rec.get("ingredients") or []

    needed_ids: set[int] = set()
    if res_id > 0:
        needed_ids.add(res_id)
    for ing in ingredients:
        if ing.get("id") is not None:
            needed_ids.add(int(ing["id"]))

    sprites = await fetch_sprites_for_ids(bot.http_session, needed_ids)
    owned = set(state.user_craft_owned.get(str(view.owner_id), []))

    png = await asyncio.to_thread(
        render_craft_card_png,
        res_name,
        res_id,
        station,
        ingredients,
        sprites,
        owned,
        view.base_totals,
        view.craftable_names,
        view.owner_name,
        ITEM_NAMES,
    )
    file = discord.File(io.BytesIO(png), filename="craft.png")

    disp_title = (
        item_label(res_id) if res_id > 0 else translate_en_item_name(res_name, ITEM_NAMES)
    )
    station_es = translate_station(station)
    ready = sum(
        1
        for ing in ingredients
        if (ing.get("id") is not None and int(ing["id"]) in owned)
        or (ing.get("id") is not None and view.base_totals.get(int(ing["id"]), 0) >= int(ing.get("qty", 1)))
    )
    crumb = " › ".join(translate_en_item_name(h, ITEM_NAMES) for h in view.history[-4:])
    desc_lines = [
        f"👤 **Progreso de:** {view.owner_name} · **{ready}/{len(ingredients)}** piezas listas",
        f"🔨 **Estación:** `{station_es}`",
    ]
    if len(view.history) > 1:
        desc_lines.append(f"🧭 **Ruta:** `{crumb}`")
    if view.base_totals.get(res_id, 0) > 0:
        desc_lines.append(f"🎉 *Ya hay {view.base_totals[res_id]}× en cofres de la base.*")

    embed = discord.Embed(
        title=f"🧪 Crafteo: {disp_title}",
        description="\n".join(desc_lines),
        color=0x57F287 if (ingredients and ready == len(ingredients)) else 0xF1C40F,
    )
    embed.set_image(url="attachment://craft.png")
    embed.set_footer(
        text=f"Base: {view.chest_count} cofre(s) ({view.filter_desc}) · Recetas en vivo de la Wiki oficial en español"
    )
    return embed, file


class CraftTrackerView(discord.ui.View):
    def __init__(
        self,
        owner_id: int,
        owner_name: str,
        history: list[str],
        recipes: list[dict],
        recipe_idx: int,
        base_totals: dict[int, int],
        craftable_names: set[str],
        filter_desc: str,
        chest_count: int,
        world_file: str,
    ) -> None:
        super().__init__(timeout=900)
        self.owner_id = owner_id
        self.owner_name = owner_name
        self.history = history
        self.recipes = recipes
        self.recipe_idx = recipe_idx % max(1, len(recipes))
        self.base_totals = base_totals
        self.craftable_names = craftable_names
        self.filter_desc = filter_desc
        self.chest_count = chest_count
        self.world_file = world_file
        self.selectable_ids: list[int] = []
        self._rebuild_components()

    def _rebuild_components(self) -> None:
        self.clear_items()
        rec = self.recipes[self.recipe_idx]
        ingredients = rec.get("ingredients") or []
        owned = set(state.user_craft_owned.get(str(self.owner_id), []))

        # Row 0: Personal checklist multi-select
        check_opts: list[discord.SelectOption] = []
        seen_ids: set[int] = set()
        self.selectable_ids = []
        for ing in ingredients:
            iid = ing.get("id")
            if iid is None:
                continue
            iid = int(iid)
            if iid in seen_ids:
                continue
            seen_ids.add(iid)
            self.selectable_ids.append(iid)
            lbl = item_label(iid)
            qty = int(ing.get("qty", 1))
            if qty > 1:
                lbl = f"{lbl} x{qty}"
            in_base = self.base_totals.get(iid, 0)
            desc = f"En base: {in_base}x" if in_base > 0 else "Marca si lo llevas en tu inventario"
            check_opts.append(
                discord.SelectOption(
                    label=lbl[:95],
                    value=str(iid),
                    description=desc[:95],
                    default=(iid in owned),
                )
            )
            if len(check_opts) >= 25:
                break

        if check_opts:
            sel_owned = discord.ui.Select(
                placeholder="✅ Marcar / desmarcar piezas que tienes (tuyo)",
                min_values=0,
                max_values=len(check_opts),
                options=check_opts,
                row=0,
            )
            sel_owned.callback = self._on_toggle_owned
            self.add_item(sel_owned)

        # Row 1: Drill-down sub-recipes select
        craft_low = {n.lower() for n in self.craftable_names}
        sub_opts: list[discord.SelectOption] = []
        seen_sub: set[str] = set()
        for ing in ingredients:
            en = ing["name"]
            if en.lower() not in craft_low or en.lower() in seen_sub:
                continue
            seen_sub.add(en.lower())
            iid = ing.get("id")
            lbl = item_label(iid) if iid is not None else translate_en_item_name(en, ITEM_NAMES)
            sub_opts.append(
                discord.SelectOption(
                    label=f"Ver receta: {lbl}"[:95],
                    value=en[:100],
                    description="Ver pasos para fabricar",
                )
            )
            if len(sub_opts) >= 25:
                break

        if sub_opts:
            sel_sub = discord.ui.Select(
                placeholder="🔍 Ver sub-receta paso a paso (Wiki en vivo)",
                min_values=1,
                max_values=1,
                options=sub_opts,
                row=1,
            )
            sel_sub.callback = self._on_pick_subrecipe
            self.add_item(sel_sub)

        # Row 2: Action buttons (max 5)
        if len(self.history) > 1:
            btn_back = discord.ui.Button(
                label="Volver", emoji="⬅️", style=discord.ButtonStyle.secondary, row=2
            )
            btn_back.callback = self._on_back
            self.add_item(btn_back)

        if len(self.recipes) > 1:
            btn_alt = discord.ui.Button(
                label=f"Otra receta ({self.recipe_idx + 1}/{len(self.recipes)})",
                emoji="🔀",
                style=discord.ButtonStyle.secondary,
                row=2,
            )
            btn_alt.callback = self._on_next_recipe
            self.add_item(btn_alt)

        btn_mine = discord.ui.Button(
            label="Mi progreso", emoji="👤", style=discord.ButtonStyle.primary, row=2
        )
        btn_mine.callback = self._on_fork_mine
        self.add_item(btn_mine)

        btn_refresh = discord.ui.Button(
            label="Cofres", emoji="🔄", style=discord.ButtonStyle.secondary, row=2
        )
        btn_refresh.callback = self._on_refresh_chests
        self.add_item(btn_refresh)

        self.add_item(
            discord.ui.Button(
                label="Wiki",
                emoji="📖",
                style=discord.ButtonStyle.link,
                url=wiki_page_url_es(rec["result"]),
                row=2,
            )
        )

    async def _ensure_owner(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                f"🔒 Este progreso es de **{self.owner_name}**.\n"
                "Pulsa **👤 Mi progreso** en el mensaje para abrir tu propia lista guardada.",
                ephemeral=True,
            )
            return False
        return True

    async def _on_toggle_owned(self, interaction: discord.Interaction) -> None:
        if not await self._ensure_owner(interaction):
            return
        await interaction.response.defer()
        selected_ids = {int(v) for v in (interaction.data or {}).get("values", []) if str(v).isdigit()}
        uid = str(self.owner_id)
        current = set(state.user_craft_owned.get(uid, []))
        current.difference_update(self.selectable_ids)
        current.update(selected_ids)
        state.user_craft_owned[uid] = sorted(current)
        state.stats_dirty = True
        self._rebuild_components()
        embed, file = await _build_craft_embed_and_file(self)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
        asyncio.create_task(bot.save_stats_to_github())

    async def _navigate_to(self, interaction: discord.Interaction, item_en: str, push: bool) -> None:
        new_recs = await fetch_wiki_recipes(bot.http_session, item_en)
        if not new_recs:
            item_es = translate_en_item_name(item_en, ITEM_NAMES)
            await interaction.followup.send(
                f"ℹ️ **`{item_es}`** no tiene receta de crafteo (se consigue explorando o como botín).",
                ephemeral=True,
            )
            return
        if push:
            self.history.append(new_recs[0]["result"])
        self.recipes = new_recs
        self.recipe_idx = 0
        ing_names = [i["name"] for i in new_recs[0]["ingredients"]]
        self.craftable_names = await check_which_have_recipes(bot.http_session, ing_names)
        self._rebuild_components()
        embed, file = await _build_craft_embed_and_file(self)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    async def _on_pick_subrecipe(self, interaction: discord.Interaction) -> None:
        if not await self._ensure_owner(interaction):
            return
        await interaction.response.defer()
        vals = (interaction.data or {}).get("values", [])
        if not vals:
            return
        await self._navigate_to(interaction, str(vals[0]), push=True)

    async def _on_back(self, interaction: discord.Interaction) -> None:
        if not await self._ensure_owner(interaction):
            return
        if len(self.history) <= 1:
            await interaction.response.defer()
            return
        await interaction.response.defer()
        self.history.pop()
        prev_item = self.history[-1]
        await self._navigate_to(interaction, prev_item, push=False)

    async def _on_next_recipe(self, interaction: discord.Interaction) -> None:
        if not await self._ensure_owner(interaction):
            return
        await interaction.response.defer()
        self.recipe_idx = (self.recipe_idx + 1) % len(self.recipes)
        ing_names = [i["name"] for i in self.recipes[self.recipe_idx]["ingredients"]]
        self.craftable_names = await check_which_have_recipes(bot.http_session, ing_names)
        self._rebuild_components()
        embed, file = await _build_craft_embed_and_file(self)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    async def _on_fork_mine(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        new_view = CraftTrackerView(
            owner_id=interaction.user.id,
            owner_name=interaction.user.display_name,
            history=list(self.history),
            recipes=self.recipes,
            recipe_idx=self.recipe_idx,
            base_totals=dict(self.base_totals),
            craftable_names=set(self.craftable_names),
            filter_desc=self.filter_desc,
            chest_count=self.chest_count,
            world_file=self.world_file,
        )
        embed, file = await _build_craft_embed_and_file(new_view)
        await interaction.followup.send(embed=embed, file=file, view=new_view)

    async def _on_refresh_chests(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        totals, fdesc, ccnt = await _load_base_totals_for_world(self.world_file)
        if ccnt > 0 or not fdesc.startswith("No encontré"):
            self.base_totals = totals
            self.filter_desc = fdesc
            self.chest_count = ccnt
        self._rebuild_components()
        embed, file = await _build_craft_embed_and_file(self)
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)


async def crafteo_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    opts = get_craft_autocomplete(current, CRAFT_PRESETS, ITEM_NAMES)
    return [app_commands.Choice(name=label, value=en) for label, en in opts]


@bot.tree.command(
    name="crafteo",
    description="Tracker visual con fotos de la Wiki, sub-recetas y progreso por persona",
)
@app_commands.describe(item="Ítem a fabricar en español (ej: Cénit, Terraspark, Escudo de cruz ansata, Teleconcha...)")
@app_commands.autocomplete(item=crafteo_autocomplete)
async def cmd_crafteo(interaction: discord.Interaction, item: str) -> None:
    await interaction.response.defer(thinking=True)
    resolved = resolve_item_name_en(item, ITEM_NAMES, SPANISH_TO_ENGLISH_ALIASES)
    if not resolved:
        await interaction.followup.send(
            f"❌ No encontré **`{item}`** en el índice de Terraria.\n"
            "*(Prueba con `Cénit`, `Botas de terrachispa`, `Escudo de cruz ansata`, `Teleconcha` o escribe su nombre en español.)*"
        )
        return
    item_id_res, item_en = resolved
    recipes = await fetch_wiki_recipes(bot.http_session, item_en)
    if not recipes:
        item_es = item_label(item_id_res) if item_id_res else translate_en_item_name(item_en, ITEM_NAMES)
        await interaction.followup.send(
            f"ℹ️ **`{item_es}`** no tiene receta de fabricación en la Wiki.\n"
            f"🔗 Puedes verlo aquí: {wiki_page_url_es(item_en)}"
        )
        return

    base_totals, filter_desc, chest_count = await _load_base_totals_for_world(state.world_name)
    ing_names = [i["name"] for i in recipes[0]["ingredients"]]
    craftable = await check_which_have_recipes(bot.http_session, ing_names)

    view = CraftTrackerView(
        owner_id=interaction.user.id,
        owner_name=interaction.user.display_name,
        history=[recipes[0]["result"]],
        recipes=recipes,
        recipe_idx=0,
        base_totals=base_totals,
        craftable_names=craftable,
        filter_desc=filter_desc,
        chest_count=chest_count,
        world_file=state.world_name,
    )
    embed, file = await _build_craft_embed_and_file(view)
    await interaction.followup.send(embed=embed, file=file, view=view)


@bot.tree.command(name="base", description="Configura qué cofres cuentan como 'tu base' (para evitar spoilers)")
@app_commands.describe(
    modo="ambos (cerca del spawn o con nombre), radio (solo cerca), o nombrados (solo con nombre)",
    radio="Radio horizontal en bloques alrededor de la base/spawn (por defecto: 100)",
    x="Coordenada X personalizada de tu base (opcional, vacío = spawn)",
    y="Coordenada Y personalizada de tu base (opcional, vacío = spawn)",
    reiniciar_spawn="Si es True, vuelve al spawn automático del mundo",
)
@app_commands.choices(
    modo=[
        app_commands.Choice(name="Ambos (cerca o nombrados)", value="ambos"),
        app_commands.Choice(name="Solo radio cerca de la base", value="radio"),
        app_commands.Choice(name="Solo cofres renombrados", value="nombrados"),
    ]
)
async def cmd_base(
    interaction: discord.Interaction,
    modo: Optional[app_commands.Choice[str]] = None,
    radio: Optional[app_commands.Range[int, 20, 400]] = None,
    x: Optional[int] = None,
    y: Optional[int] = None,
    reiniciar_spawn: bool = False,
) -> None:
    await interaction.response.defer()
    changed = False
    warning_note = ""
    if modo is not None:
        state.base_mode = modo.value
        changed = True
    if radio is not None:
        state.base_radius_x = int(radio)
        state.base_radius_y = max(40, int(radio * 0.6))
        changed = True
    if reiniciar_spawn:
        state.base_x = None
        state.base_y = None
        changed = True
    elif x is not None and y is not None:
        state.base_x = int(x)
        state.base_y = int(y)
        changed = True
    elif (x is None) != (y is None):
        warning_note = "\n\n⚠️ **Debes indicar tanto `x` como `y`** para fijar coordenadas personalizadas."
    if changed:
        state.last_chest_snapshot = None  # reset diff baseline for new filter
        state.stats_dirty = True
        await bot.save_stats_to_github()

    origin = f"Personalizada (`{state.base_x}`, `{state.base_y}`)" if state.base_x is not None else "Spawn automático del mundo"
    embed = discord.Embed(
        title="🏠 Configuración de cofres de la base",
        description=(
            f"**Modo:** `{state.base_mode}`\n"
            f"**Radio:** ±`{state.base_radius_x}` × ±`{state.base_radius_y}` bloques\n"
            f"**Centro:** {origin}\n\n"
            "_`/cofres`, `/buscar-item`, `/crafteo` y el aviso cada 5 min solo miran estos cofres para no hacer spoilers del mapa._"
            f"{warning_note}"
        ),
        color=0x57F287 if changed else 0x3498DB,
    )
    await interaction.followup.send(embed=embed)


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise SystemExit("Falta la variable DISCORD_TOKEN.")
    bot.run(DISCORD_TOKEN)
