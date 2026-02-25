import os
import aiohttp
import logging

from disnake.ext import commands, tasks
from disnake import User, TextChannel, Embed
from disnake.errors import NotFound

from db import async_session, DB, TwitchUser, TwitchSettings
from extensions import ACI
from errors import CustomCommandError
from constants import STAFF_ROLE

TWITCH_CLIENT_ID = os.getenv('TWITCH_CLIENT_ID')
TWITCH_CLIENT_SECRET = os.getenv('TWITCH_CLIENT_SECRET')


class TwitchCog(commands.Cog):

    def __init__(self, bot: commands.InteractionBot) -> None:
        self.bot = bot
        self.live_notifications = {}
        self.check_live_status.start()
        self.c = 0

    async def get_oauth_token(self):
        url = 'https://id.twitch.tv/oauth2/token'
        payload = {
            'client_id': TWITCH_CLIENT_ID,
            'client_secret': TWITCH_CLIENT_SECRET,
            'grant_type': 'client_credentials'
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(url, data=payload) as resp:
                resp.raise_for_status()
                data = await resp.json()
                return data['access_token']
    
    async def lookup_twitch_user(self, username, oauth_token):
        url = f'https://api.twitch.tv/helix/users?login={username}'
        headers = {
            'Client-ID': TWITCH_CLIENT_ID,
            'Authorization': f'Bearer {oauth_token}'
        }
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers) as resp:
                resp.raise_for_status()
                data = await resp.json()
                return data['data'][0]
    
    # /clear_live_notifications
    @commands.has_role(STAFF_ROLE)
    @commands.slash_command()
    async def clear_live_notis(
        self,
        ctx: ACI):
        """ 
        Clear all live notifications. If someone is life they will show up again.
        """
        for name in self.live_notifications:
            message = self.live_notifications[name]
            if message:
                try:
                    await message.delete()
                except (NotFound):
                    print('Perhaps doves manually deleted? zzzz')

        self.live_notifications = {}
        await ctx.quick_embed("Live notifications have been deleted.", ephemeral=True)

    # /del_twitch_user
    @commands.has_role(STAFF_ROLE)
    @commands.slash_command()
    async def del_twitch_user(
        self,
        ctx: ACI,
        username: str):
        """
        Delete a user from being announced
        """
        async with async_session() as session:
            async with session.begin():
                db = DB(session)

                twitch_user = await db.get_twitch_user(username=username.lower())
                if not twitch_user:
                    await ctx.quick_embed(f"Cannot find twitch user {username}")

                await db.delete(twitch_user)

        await ctx.quick_embed(f"{username} deleted", ephemeral=True)

    # /add_twitch_user
    @commands.has_role(STAFF_ROLE)
    @commands.slash_command()
    async def add_twitch_user(
            self,
            ctx: ACI,
            username: str,
            announce_msg: str = None):
        """
        Add a twitch user to be announced
        """
        async with async_session() as session:
            async with session.begin():
                oauth_token = await self.get_oauth_token()
                twitch_user_data = await self.lookup_twitch_user(username, oauth_token)
                user_id = twitch_user_data['id']
                profile_pic = twitch_user_data['profile_image_url']
                display_name = twitch_user_data['display_name']

                db = DB(session)

                tw = TwitchUser(
                    username=username.lower(),
                    twitch_user_id=user_id,
                    announce=True,
                    announce_msg=announce_msg,
                    profile_pic=profile_pic
                )

                await db.add(tw)

        await ctx.quick_embed(f"{display_name} streams will now be announced!", ephemeral=True)

    # /twitch_users
    @commands.has_role(STAFF_ROLE)
    @commands.slash_command()
    async def twitch_users(
        self,
        ctx: ACI) -> None:
        """
        Shows all twitch users added
        """
        async with async_session() as session:
            db = DB(session)

            tw = await db.get_twitch_users()
            if not tw:
                await ctx.quick_embed("No users added", ephemeral=True)
                return
            
            s = ""
            for user in tw:
                s += f"`{user.username} - {user.display_announce_msg}`\n"

        await ctx.quick_embed(s)
        
    # /set_announce_channel
    @commands.has_role(STAFF_ROLE)
    @commands.slash_command()
    async def set_announce_channel(
        self,
        ctx: ACI,
        channel: TextChannel):
        """
        Set the channel for streams to be announced
        """
        async with async_session() as session:
            async with session.begin():

                db = DB(session)
                tws = await db.get_twitch_settings()
                if not tws:
                    tws = TwitchSettings(
                        announcement_channel=channel.id,
                        loop_length=5,
                        delete_message_on_stream_end=True
                    )
                    await db.add(tws)
                else:
                    tws.announcement_channel = channel.id

        await ctx.quick_embed(f"Set {channel.mention} as stream announcement channel.", ephemeral=True)

    async def send_live_notification(self, data, channel_id):
        async with async_session() as session:
            db = DB(session)
            broadcaster_name = data['user_login']
            tw = await db.get_twitch_user(username=broadcaster_name)
            if not tw:
                logging.error(f"Could not find {broadcaster_name} in database.")
                return

            data['profile_image_url'] = tw.profile_pic
            e = self.build_embed(data)

        channel = self.bot.get_channel(channel_id)
        if channel:
            message = await channel.send(f"{tw.display_announce_msg}", embed=e)
            self.live_notifications[broadcaster_name] = message

    async def delete_live_notification(self, broadcaster_name):
        message = self.live_notifications.get(broadcaster_name)
        if message:
            try:
                await message.delete()
            except (NotFound):
                logging.error('Perhaps doves manually deleted? zzzz')

            del self.live_notifications[broadcaster_name]

    def build_embed(self, data):
        """ Build embed for stream noti """
        url = f'https://www.twitch.tv/{data["user_login"]}'
        name = data['user_name']
        title = data['title'] or name
        game = data['game_name']
        viewers = data['viewer_count']
        started = data['started_at']
        thumbnail = data['thumbnail_url']
        profile_pic = data['profile_image_url']

        e = Embed()
        e.url = url
        e.add_field(name=f"{name} is live on Twitch!", value=f'[{title}]({url})', inline=False)
        e.add_field(name="Game", value=game, inline=True)
        e.add_field(name="Viewers", value=viewers, inline=True)
        e.set_thumbnail(profile_pic)
        e.set_image(thumbnail.format(width=1920, height=1080)) 
        e.set_default_color(int("0020BD", 16))
        return e
    
    @tasks.loop(minutes=1)
    async def check_live_status(self):
        oauth_token = await self.get_oauth_token()
        headers = {
            'Client-ID': TWITCH_CLIENT_ID,
            'Authorization': f'Bearer {oauth_token}'
        }
        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                twitch_users = await db.get_twitch_users()
                tws = await db.get_twitch_settings()
                if not tws:
                    logging.error("No announcement channels set")
                    return
                announce_channel = tws.announcement_channel

        async with aiohttp.ClientSession() as http_session:
            for user in twitch_users:
                url = f'https://api.twitch.tv/helix/streams?user_id={user.twitch_user_id}'
                async with http_session.get(url, headers=headers) as resp:
                    resp.raise_for_status()
                    data = await resp.json()

                if data['data']:
                    
                    # update embed
                    message = self.live_notifications.get(user.username)
                    if message:
                        data['data'][0]['profile_image_url'] = user.profile_pic
                        e = self.build_embed(data['data'][0])
                        try:
                            await message.edit(embed=e)
                        except NotFound:
                            logging.error('Perhaps doves manually deleted? zzzz')


                    # user is live
                    if user.username not in self.live_notifications:
                        # announce
                        await self.send_live_notification(data['data'][0], announce_channel)
                else:
                    # user is NOT live
                    if user.username in self.live_notifications:
                        await self.delete_live_notification(user.username)

    @check_live_status.before_loop
    async def before_check_live_status(self):
        await self.bot.wait_until_ready()


def setup(bot):
    bot.add_cog(TwitchCog(bot))
