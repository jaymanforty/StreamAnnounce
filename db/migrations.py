import logging

from sqlalchemy import inspect, select, update

from db.config import Base, async_session
from db.models.twitch_announce_settings import TwitchSettings
from db.models.twitch_user import TwitchUser
from db.models.guild_member_settings import GuildMemberSettings


def _add_column_if_missing(connection, table: str, column: str, ddl: str) -> None:
    columns = {item["name"] for item in inspect(connection).get_columns(table)}
    if column not in columns:
        connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {ddl}")
        logging.info("Database migration added %s.%s", table, column)


def migrate_schema(connection) -> None:
    """Upgrade the original single-guild SQLite schema in place."""
    tables = set(inspect(connection).get_table_names())

    if "twitch_users" in tables:
        _add_column_if_missing(
            connection, "twitch_users", "guild_id", "guild_id BIGINT"
        )
        _add_column_if_missing(
            connection, "twitch_users", "display_name", "display_name VARCHAR"
        )

    if "twitch_settings" in tables:
        _add_column_if_missing(
            connection, "twitch_settings", "guild_id", "guild_id BIGINT"
        )
        _add_column_if_missing(
            connection,
            "twitch_settings",
            "stream_list_enabled",
            "stream_list_enabled BOOLEAN NOT NULL DEFAULT 0",
        )
        _add_column_if_missing(
            connection,
            "twitch_settings",
            "stream_list_message_id",
            "stream_list_message_id BIGINT",
        )
        _add_column_if_missing(
            connection,
            "twitch_settings",
            "stream_list_color",
            "stream_list_color INTEGER NOT NULL DEFAULT 4891647",
        )
        _add_column_if_missing(
            connection,
            "twitch_settings",
            "stream_list_message",
            "stream_list_message VARCHAR(1500)",
        )

    Base.metadata.create_all(connection)


async def initialize_database(engine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(migrate_schema)


async def assign_legacy_stream_data(bot, session_factory=async_session) -> None:
    """Attach legacy global rows to the guild owning their configured channel."""
    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(
                select(TwitchSettings).where(TwitchSettings.guild_id.is_(None))
            )
            legacy_settings = result.scalars().all()
            if not legacy_settings:
                return

            for settings in legacy_settings:
                channel = bot.get_channel(settings.announcement_channel)
                if channel is None:
                    try:
                        channel = await bot.fetch_channel(
                            settings.announcement_channel
                        )
                    except Exception:
                        logging.exception(
                            "Could not fetch legacy announcement channel %s",
                            settings.announcement_channel,
                        )
                guild = getattr(channel, "guild", None)
                if guild is None:
                    logging.warning(
                        "Legacy stream settings could not be assigned: "
                        "announcement channel %s is not available",
                        settings.announcement_channel,
                    )
                    continue

                settings.guild_id = guild.id
                await session.execute(
                    update(TwitchUser)
                    .where(TwitchUser.guild_id.is_(None))
                    .values(guild_id=guild.id)
                )
                logging.info(
                    "Assigned legacy stream settings and users to guild %s", guild.id
                )
