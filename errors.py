from disnake.ext.commands.errors import CommandError


class CustomCommandError(CommandError):
    def __init__(self, m: str = ""):
        self.m = m