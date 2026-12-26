import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Optional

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
WORKFLOW_FILE = os.environ.get("WORKFLOW_FILE", "terraria-relay.yml").strip()
BOT_AUTH_SECRET = os.environ.get("BOT_AUTH_SECRET", "").strip()
PORT = int(os.environ.get("PORT", "8080"))


class ServerState:
    def __init__(self) -> None:
        self.online: bool = False
        self.world_name: str = "Maestro"
        self.world_size: str = "2"
        self.difficulty: str = "2"
        self.max_players: int = 6
        self.players: set[str] = set()
        self.last_event: Optional[str] = None
        self.pending_commands: list[dict] = []
        self.shutdown_eta: Optional[str] = None

    def difficulty_label(self) -> str:
        return {"0": "Clásico", "1": "Experto", "2": "Maestro", "3": "Viaje"}.get(
            str(self.difficulty), str(self.difficulty)
        )

    def size_label(self) -> str:
        return {"1": "Pequeño", "2": "Mediano", "3": "Grande"}.get(
            str(self.world_size), str(self.world_size)
        )


state = ServerState()


class TerrariaBot(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.http_session: Optional[aiohttp.ClientSession] = None
        self.web_runner: Optional[web.AppRunner] = None

    async def setup_hook(self) -> None:
        self.http_session = aiohttp.ClientSession()
        await self.tree.sync()
        log.info("Slash commands sincronizados.")
        await self.start_web_server()

    async def close(self) -> None:
        if self.web_runner:
            await self.web_runner.cleanup()
        if self.http_session:
            await self.http_session.close()
        await super().close()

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
            embed = discord.Embed(description=message, color=color, timestamp=datetime.now(timezone.utc))
            await channel.send(embed=embed)

    def check_auth(self, request: web.Request) -> bool:
        if not BOT_AUTH_SECRET:
            return True
        auth = request.headers.get("Authorization", "")
        return auth == f"Bearer {BOT_AUTH_SECRET}"

    async def handle_health(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "online": state.online, "players": len(state.players)})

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
            state.shutdown_eta = None
            state.world_name = str(data.get("world_name", state.world_name))
            state.world_size = str(data.get("world_size", state.world_size))
            state.difficulty = str(data.get("difficulty", state.difficulty))
            state.max_players = int(data.get("max_players", state.max_players) or 6)
            await self.send_notice(
                f"🟢 **Servidor ENCENDIDO**\n"
                f"Mundo: **{state.world_name}** ({state.size_label()} · {state.difficulty_label()})\n"
                f"Capacidad: **0/{state.max_players}**",
                color=0x57F287,
            )

        elif event == "server_stopped":
            state.online = False
            state.players.clear()
            state.shutdown_eta = None
            reason = str(data.get("reason", "Cierre normal"))
            await self.send_notice(f"🔴 **Servidor APAGADO**\nMotivo: {reason}", color=0xED4245)

        elif event == "player_join":
            player = str(data.get("player", "Jugador")).strip()
            state.players.add(player)
            await self.send_notice(
                f"➡️ **{player}** entró al mundo ({len(state.players)}/{state.max_players})",
                color=0x3498DB,
            )

        elif event == "player_leave":
            player = str(data.get("player", "Jugador")).strip()
            state.players.discard(player)
            await self.send_notice(
                f"⬅️ **{player}** salió del mundo ({len(state.players)}/{state.max_players})",
                color=0x95A5A6,
            )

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
        headers = {
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        assert self.http_session is not None
        async with self.http_session.post(url, json=payload, headers=headers) as resp:
            if resp.status in (200, 201, 204):
                return True, "Workflow disparado en GitHub Actions."
            body = await resp.text()
            return False, f"Error GitHub ({resp.status}): {body[:300]}"


bot = TerrariaBot()


@bot.event
async def on_ready() -> None:
    log.info("Bot conectado como %s (ID: %s)", bot.user, bot.user.id if bot.user else "?")


@bot.tree.command(name="estado", description="Ver si el servidor está encendido, cuántos hay y quiénes juegan")
async def cmd_estado(interaction: discord.Interaction) -> None:
    if state.online:
        names = ", ".join(sorted(state.players)) if state.players else "Nadie conectado ahora"
        embed = discord.Embed(title="🟢 Terraria: EN LÍNEA", color=0x57F287)
        embed.add_field(name="Mundo", value=f"{state.world_name} ({state.size_label()} · {state.difficulty_label()})", inline=False)
        embed.add_field(name="Jugadores", value=f"**{len(state.players)}/{state.max_players}** — {names}", inline=False)
        if state.shutdown_eta:
            embed.add_field(name="Cierre programado", value=state.shutdown_eta, inline=False)
    else:
        embed = discord.Embed(
            title="🔴 Terraria: APAGADO",
            description="Usa **`/prender`** para encenderlo desde Discord.",
            color=0xED4245,
        )
    await interaction.response.send_message(embed=embed)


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
            f"Mundo: **{mundo}** | Tamaño: **{w_size}** | Dificultad: **{w_diff}** | Máx: **{max_jugadores}** | Auto-relevo: **{'Sí' if auto_relevo else 'No'}**\n"
            f"Te aviso por aquí apenas esté listo."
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


@bot.tree.command(name="decir", description="Envía un mensaje al chat dentro de Terraria")
@app_commands.describe(mensaje="Texto que aparecerá en el juego")
async def cmd_decir(interaction: discord.Interaction, mensaje: str) -> None:
    if not state.online:
        await interaction.response.send_message("🔴 El servidor está apagado.", ephemeral=True)
        return
    clean = mensaje.replace("\n", " ").replace("\r", " ")[:200]
    state.pending_commands.append({"type": "say", "message": f"[Discord - {interaction.user.display_name}] {clean}"})
    await interaction.response.send_message(f"💬 Enviado al juego: **{clean}**")


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise SystemExit("Falta la variable DISCORD_TOKEN.")
    bot.run(DISCORD_TOKEN)
