import discord
from discord.ext import commands
from discord import app_commands
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "tickets.json")

CATEGORIES = {
    "messages":   "📝 Message edits, deletes & bulk deletes",
    "members":    "👤 Member join, leave, nick & role changes",
    "moderation": "🔨 Bans & unbans",
    "channels":   "📢 Channel create, delete & updates",
    "roles":      "🏷️ Role create, delete & updates",
    "voice":      "🎙️ Voice channel state changes",
    "server":     "🏠 Server setting changes",
}

COLORS = {
    "join":       0x57F287,
    "leave":      0xED4245,
    "ban":        0xED4245,
    "unban":      0x57F287,
    "msg_edit":   0xFEE75C,
    "msg_delete": 0xED4245,
    "bulk_delete": 0xEB459E,
    "ch_create":  0x57F287,
    "ch_delete":  0xED4245,
    "ch_update":  0xFEE75C,
    "role_create":0x57F287,
    "role_delete":0xED4245,
    "role_update":0xFEE75C,
    "nick":       0xFEE75C,
    "roles":      0x5865F2,
    "voice":      0x5865F2,
    "server":     0x5865F2,
}


def load_data():
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    if not os.path.exists(DATA_FILE):
        return {}
    with open(DATA_FILE, "r") as f:
        return json.load(f)


def save_data(data):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


def get_log_config(guild_id: int) -> dict:
    data = load_data()
    return data.get("logging", {}).get(str(guild_id), {
        "channel_id": None,
        "enabled": True,
        "categories": {k: True for k in CATEGORIES},
        "ignored_channels": [],
    })


def save_log_config(guild_id: int, cfg: dict):
    data = load_data()
    data.setdefault("logging", {})[str(guild_id)] = cfg
    save_data(data)


def ts() -> datetime.datetime:
    return datetime.datetime.utcnow()


class ServerLogs(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _send(self, guild: discord.Guild, category: str, embed: discord.Embed):
        cfg = get_log_config(guild.id)
        if not cfg.get("enabled"):
            return
        if not cfg.get("categories", {}).get(category, True):
            return
        channel_id = cfg.get("channel_id")
        if not channel_id:
            channel = discord.utils.get(guild.text_channels, name="server-logs")
        else:
            channel = guild.get_channel(int(channel_id))
        if not channel:
            return
        embed.timestamp = ts()
        embed.set_footer(text="Nova Logs")
        try:
            await channel.send(embed=embed)
        except discord.Forbidden:
            pass

    def _is_ignored(self, channel_id, cfg: dict) -> bool:
        return channel_id in cfg.get("ignored_channels", [])

    # ── Member Events ────────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        embed = discord.Embed(
            title="📥 Member Joined",
            description=f"{member.mention} **{member}**",
            color=COLORS["join"],
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="Account Created", value=f"<t:{int(member.created_at.timestamp())}:R>", inline=True)
        embed.add_field(name="Member #", value=str(member.guild.member_count), inline=True)
        embed.add_field(name="ID", value=f"`{member.id}`", inline=True)
        await self._send(member.guild, "members", embed)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        roles = [r.mention for r in reversed(member.roles) if r != member.guild.default_role]
        embed = discord.Embed(
            title="📤 Member Left",
            description=f"{member.mention} **{member}**",
            color=COLORS["leave"],
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="ID", value=f"`{member.id}`", inline=True)
        embed.add_field(name="Roles", value=" ".join(roles[:10]) or "None", inline=False)
        await self._send(member.guild, "members", embed)

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        embed = discord.Embed(
            title="🔨 Member Banned",
            description=f"{user.mention} **{user}**",
            color=COLORS["ban"],
        )
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.add_field(name="ID", value=f"`{user.id}`", inline=True)
        await self._send(guild, "moderation", embed)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        embed = discord.Embed(
            title="✅ Member Unbanned",
            description=f"{user.mention} **{user}**",
            color=COLORS["unban"],
        )
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.add_field(name="ID", value=f"`{user.id}`", inline=True)
        await self._send(guild, "moderation", embed)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.nick != after.nick:
            embed = discord.Embed(
                title="✏️ Nickname Changed",
                description=f"{after.mention} **{after}**",
                color=COLORS["nick"],
            )
            embed.add_field(name="Before", value=before.nick or "*None*", inline=True)
            embed.add_field(name="After", value=after.nick or "*None*", inline=True)
            embed.add_field(name="ID", value=f"`{after.id}`", inline=False)
            embed.set_thumbnail(url=after.display_avatar.url)
            await self._send(after.guild, "members", embed)

        if before.roles != after.roles:
            added = [r for r in after.roles if r not in before.roles]
            removed = [r for r in before.roles if r not in after.roles]
            if not added and not removed:
                return
            embed = discord.Embed(
                title="🏷️ Member Roles Updated",
                description=f"{after.mention} **{after}**",
                color=COLORS["roles"],
            )
            if added:
                embed.add_field(name="➕ Added", value=" ".join(r.mention for r in added), inline=False)
            if removed:
                embed.add_field(name="➖ Removed", value=" ".join(r.mention for r in removed), inline=False)
            embed.add_field(name="ID", value=f"`{after.id}`", inline=False)
            embed.set_thumbnail(url=after.display_avatar.url)
            await self._send(after.guild, "members", embed)

    # ── Message Events ───────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not after.guild or after.author.bot:
            return
        if before.content == after.content:
            return
        cfg = get_log_config(after.guild.id)
        if self._is_ignored(after.channel.id, cfg):
            return
        embed = discord.Embed(
            title="📝 Message Edited",
            description=f"In {after.channel.mention} by {after.author.mention} [Jump]({after.jump_url})",
            color=COLORS["msg_edit"],
        )
        embed.add_field(name="Before", value=(before.content[:500] or "*empty*"), inline=False)
        embed.add_field(name="After", value=(after.content[:500] or "*empty*"), inline=False)
        embed.add_field(name="Author ID", value=f"`{after.author.id}`", inline=True)
        embed.set_thumbnail(url=after.author.display_avatar.url)
        await self._send(after.guild, "messages", embed)

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        cfg = get_log_config(message.guild.id)
        if self._is_ignored(message.channel.id, cfg):
            return
        embed = discord.Embed(
            title="🗑️ Message Deleted",
            description=f"In {message.channel.mention} by {message.author.mention}",
            color=COLORS["msg_delete"],
        )
        content = message.content[:800] if message.content else "*no text content*"
        embed.add_field(name="Content", value=content, inline=False)
        if message.attachments:
            embed.add_field(name="Attachments", value="\n".join(a.filename for a in message.attachments), inline=False)
        embed.add_field(name="Author ID", value=f"`{message.author.id}`", inline=True)
        embed.add_field(name="Message ID", value=f"`{message.id}`", inline=True)
        embed.set_thumbnail(url=message.author.display_avatar.url)
        await self._send(message.guild, "messages", embed)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list):
        if not messages or not messages[0].guild:
            return
        guild = messages[0].guild
        channel = messages[0].channel
        cfg = get_log_config(guild.id)
        if self._is_ignored(channel.id, cfg):
            return
        embed = discord.Embed(
            title="🗑️ Bulk Message Delete",
            description=f"**{len(messages)}** messages deleted in {channel.mention}",
            color=COLORS["bulk_delete"],
        )
        lines = []
        for m in messages[-10:]:
            line = f"[{m.author}]: {m.content[:60]}..." if m.content else f"[{m.author}]: *attachment/embed*"
            lines.append(line)
        if lines:
            embed.add_field(name="Sample (last 10)", value="\n".join(lines), inline=False)
        await self._send(guild, "messages", embed)

    # ── Channel Events ───────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        embed = discord.Embed(
            title="📢 Channel Created",
            description=f"{channel.mention} **#{channel.name}**",
            color=COLORS["ch_create"],
        )
        embed.add_field(name="Type", value=str(channel.type).title(), inline=True)
        embed.add_field(name="ID", value=f"`{channel.id}`", inline=True)
        if hasattr(channel, "category") and channel.category:
            embed.add_field(name="Category", value=channel.category.name, inline=True)
        await self._send(channel.guild, "channels", embed)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        embed = discord.Embed(
            title="🗑️ Channel Deleted",
            description=f"**#{channel.name}**",
            color=COLORS["ch_delete"],
        )
        embed.add_field(name="Type", value=str(channel.type).title(), inline=True)
        embed.add_field(name="ID", value=f"`{channel.id}`", inline=True)
        if hasattr(channel, "category") and channel.category:
            embed.add_field(name="Category", value=channel.category.name, inline=True)
        await self._send(channel.guild, "channels", embed)

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before, after):
        changes = []
        if before.name != after.name:
            changes.append(f"**Name:** `{before.name}` → `{after.name}`")
        if hasattr(before, "topic") and before.topic != after.topic:
            changes.append(f"**Topic:** `{before.topic or 'None'}` → `{after.topic or 'None'}`")
        if hasattr(before, "slowmode_delay") and before.slowmode_delay != after.slowmode_delay:
            changes.append(f"**Slowmode:** `{before.slowmode_delay}s` → `{after.slowmode_delay}s`")
        if hasattr(before, "nsfw") and before.nsfw != after.nsfw:
            changes.append(f"**NSFW:** `{before.nsfw}` → `{after.nsfw}`")
        if not changes:
            return
        embed = discord.Embed(
            title="✏️ Channel Updated",
            description=f"{after.mention} **#{after.name}**",
            color=COLORS["ch_update"],
        )
        embed.add_field(name="Changes", value="\n".join(changes), inline=False)
        embed.add_field(name="ID", value=f"`{after.id}`", inline=True)
        await self._send(after.guild, "channels", embed)

    # ── Role Events ──────────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        embed = discord.Embed(
            title="🏷️ Role Created",
            description=f"{role.mention} **{role.name}**",
            color=COLORS["role_create"],
        )
        embed.add_field(name="Color", value=str(role.color), inline=True)
        embed.add_field(name="Mentionable", value=str(role.mentionable), inline=True)
        embed.add_field(name="ID", value=f"`{role.id}`", inline=True)
        await self._send(role.guild, "roles", embed)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        embed = discord.Embed(
            title="🗑️ Role Deleted",
            description=f"**{role.name}**",
            color=COLORS["role_delete"],
        )
        embed.add_field(name="Color", value=str(role.color), inline=True)
        embed.add_field(name="Members Had Role", value=str(len(role.members)), inline=True)
        embed.add_field(name="ID", value=f"`{role.id}`", inline=True)
        await self._send(role.guild, "roles", embed)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role):
        changes = []
        if before.name != after.name:
            changes.append(f"**Name:** `{before.name}` → `{after.name}`")
        if before.color != after.color:
            changes.append(f"**Color:** `{before.color}` → `{after.color}`")
        if before.permissions != after.permissions:
            before_perms = {p for p, v in before.permissions if v}
            after_perms = {p for p, v in after.permissions if v}
            added = after_perms - before_perms
            removed = before_perms - after_perms
            if added:
                changes.append(f"**Perms Added:** `{'`, `'.join(added)}`")
            if removed:
                changes.append(f"**Perms Removed:** `{'`, `'.join(removed)}`")
        if before.mentionable != after.mentionable:
            changes.append(f"**Mentionable:** `{before.mentionable}` → `{after.mentionable}`")
        if before.hoist != after.hoist:
            changes.append(f"**Hoisted:** `{before.hoist}` → `{after.hoist}`")
        if not changes:
            return
        embed = discord.Embed(
            title="✏️ Role Updated",
            description=f"{after.mention} **{after.name}**",
            color=COLORS["role_update"],
        )
        embed.add_field(name="Changes", value="\n".join(changes[:10]), inline=False)
        embed.add_field(name="ID", value=f"`{after.id}`", inline=True)
        await self._send(after.guild, "roles", embed)

    # ── Voice Events ─────────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if before.channel == after.channel:
            return
        if before.channel is None:
            embed = discord.Embed(
                title="🎙️ Joined Voice",
                description=f"{member.mention} joined **{after.channel.name}**",
                color=COLORS["voice"],
            )
            embed.set_thumbnail(url=member.display_avatar.url)
        elif after.channel is None:
            embed = discord.Embed(
                title="🎙️ Left Voice",
                description=f"{member.mention} left **{before.channel.name}**",
                color=COLORS["leave"],
            )
            embed.set_thumbnail(url=member.display_avatar.url)
        else:
            embed = discord.Embed(
                title="🎙️ Switched Voice",
                description=f"{member.mention} moved from **{before.channel.name}** → **{after.channel.name}**",
                color=COLORS["voice"],
            )
            embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="ID", value=f"`{member.id}`", inline=True)
        await self._send(member.guild, "voice", embed)

    # ── Server Events ────────────────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_guild_update(self, before: discord.Guild, after: discord.Guild):
        changes = []
        if before.name != after.name:
            changes.append(f"**Name:** `{before.name}` → `{after.name}`")
        if before.icon != after.icon:
            changes.append("**Icon:** Updated")
        if before.verification_level != after.verification_level:
            changes.append(f"**Verification:** `{before.verification_level}` → `{after.verification_level}`")
        if before.system_channel != after.system_channel:
            bch = before.system_channel.mention if before.system_channel else "None"
            ach = after.system_channel.mention if after.system_channel else "None"
            changes.append(f"**System Channel:** {bch} → {ach}")
        if not changes:
            return
        embed = discord.Embed(
            title="🏠 Server Updated",
            description="\n".join(changes),
            color=COLORS["server"],
        )
        await self._send(after, "server", embed)

    # ── Config Commands ──────────────────────────────────────────────────────

    @commands.group(name="setlogs", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def setlogs(self, ctx, channel: discord.TextChannel = None):
        """Set the logging channel, or view current config if no channel provided."""
        cfg = get_log_config(ctx.guild.id)
        if channel:
            cfg["channel_id"] = channel.id
            save_log_config(ctx.guild.id, cfg)
            embed = discord.Embed(
                description=f"✅ Server logs will be sent to {channel.mention}.",
                color=0x57F287,
            )
            await ctx.send(embed=embed)
            return

        ch_id = cfg.get("channel_id")
        ch = ctx.guild.get_channel(int(ch_id)) if ch_id else discord.utils.get(ctx.text_channels, name="server-logs")
        ch_str = ch.mention if ch else "`#server-logs` (auto-detect)"

        lines = []
        for key, desc in CATEGORIES.items():
            status = "✅" if cfg.get("categories", {}).get(key, True) else "❌"
            lines.append(f"{status} `{key}` — {desc}")

        embed = discord.Embed(
            title="📋 Server Log Config",
            description=f"**Channel:** {ch_str}\n**Enabled:** {'Yes' if cfg.get('enabled', True) else 'No'}\n\n" + "\n".join(lines),
            color=0x5865F2,
        )
        embed.set_footer(text=f"Use {config.BOT_PREFIX}setlogs enable/disable <category>")
        await ctx.send(embed=embed)

    @setlogs.command(name="enable")
    @commands.has_permissions(administrator=True)
    async def setlogs_enable(self, ctx, category: str = "all"):
        cfg = get_log_config(ctx.guild.id)
        if category == "all":
            cfg["enabled"] = True
            for k in CATEGORIES:
                cfg.setdefault("categories", {})[k] = True
            save_log_config(ctx.guild.id, cfg)
            await ctx.send(embed=discord.Embed(description="✅ All logging categories enabled.", color=0x57F287))
        elif category in CATEGORIES:
            cfg.setdefault("categories", {})[category] = True
            cfg["enabled"] = True
            save_log_config(ctx.guild.id, cfg)
            await ctx.send(embed=discord.Embed(description=f"✅ `{category}` logging enabled.", color=0x57F287))
        else:
            await ctx.send(f"❌ Unknown category. Valid: `{'`, `'.join(CATEGORIES)}`", delete_after=5)

    @setlogs.command(name="disable")
    @commands.has_permissions(administrator=True)
    async def setlogs_disable(self, ctx, category: str):
        cfg = get_log_config(ctx.guild.id)
        if category == "all":
            cfg["enabled"] = False
            save_log_config(ctx.guild.id, cfg)
            await ctx.send(embed=discord.Embed(description="❌ All logging disabled.", color=discord.Color.red()))
        elif category in CATEGORIES:
            cfg.setdefault("categories", {})[category] = False
            save_log_config(ctx.guild.id, cfg)
            await ctx.send(embed=discord.Embed(description=f"❌ `{category}` logging disabled.", color=discord.Color.red()))
        else:
            await ctx.send(f"❌ Unknown category. Valid: `{'`, `'.join(CATEGORIES)}`", delete_after=5)

    @setlogs.command(name="ignore")
    @commands.has_permissions(administrator=True)
    async def setlogs_ignore(self, ctx, channel: discord.TextChannel):
        cfg = get_log_config(ctx.guild.id)
        ignored = cfg.setdefault("ignored_channels", [])
        if channel.id in ignored:
            ignored.remove(channel.id)
            save_log_config(ctx.guild.id, cfg)
            await ctx.send(embed=discord.Embed(description=f"✅ {channel.mention} is no longer ignored in logs.", color=0x57F287))
        else:
            ignored.append(channel.id)
            save_log_config(ctx.guild.id, cfg)
            await ctx.send(embed=discord.Embed(description=f"✅ {channel.mention} will be ignored in message logs.", color=0x57F287))


async def setup(bot):
    await bot.add_cog(ServerLogs(bot))
