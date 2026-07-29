import logging
import os
from pathlib import Path

import disnake
import setproctitle
from disnake.ext import commands
from dotenv import load_dotenv

from db.config import engine
from db.migrations import assign_legacy_stream_data, initialize_database

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%m/%d/%Y %I:%M:%S %p",
    level=logging.INFO,
)

proc_name = os.getenv("PROC_NAME") or "stream-announce"
setproctitle.setproctitle(proc_name)

intents = disnake.Intents.default()
intents.members = True
intents.message_content = True

commands_sync_flags = commands.CommandSyncFlags(sync_commands=True)

bot = commands.InteractionBot(
    intents=intents,
    command_sync_flags=commands_sync_flags,
)

for cog_path in sorted((BASE_DIR / "cogs").glob("*.py")):
    bot.load_extension(f"cogs.{cog_path.stem}")

database_initialized = False


@bot.event
async def on_slash_command(ctx: disnake.ApplicationCommandInteraction):
    logging.info(
        "Command: %s - User: %s|%s",
        ctx.application_command.name,
        ctx.author.id,
        ctx.author,
    )


@bot.event
async def on_connect():
    logging.info("Connected to the Discord gateway")


@bot.event
async def on_disconnect():
    logging.warning("Disconnected from Discord; disnake will keep reconnecting")


@bot.event
async def on_resumed():
    logging.info("Resumed the Discord gateway session")


@bot.event
async def on_ready():
    global database_initialized
    if not database_initialized:
        await initialize_database(engine)
        await assign_legacy_stream_data(bot)
        database_initialized = True
        bot.dispatch("db_ready")
        logging.info("Database initialized")

    logging.info("Ready as %s (ID: %s)", bot.user, bot.user.id)


def main() -> None:
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN is not set")
    # Reconnection is the default, but keeping it explicit documents that a
    # temporary gateway or DNS outage is not a reason to exit.
    bot.run(token, reconnect=True)


if __name__ == "__main__":
    main()
