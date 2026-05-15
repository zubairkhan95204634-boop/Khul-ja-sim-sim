import discord
from discord.ext import commands
from discord import app_commands
import datetime
import json
import os
import sys
import asyncio

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "tickets.json")
MOD_LOG_CHANNEL = "mod-logs"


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


def parse_duration(raw: str) -> int:
    raw = raw.strip().lower()
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    if raw and raw[-1] in units:
        try:
            return int(raw[:-1]) * units[raw[-1]]
        except ValueError:
            pass
    try:
        return int(raw)
    except ValueError:
        return 0


def format_duration(seconds: int) -> str:
    if seconds >= 86400:
        d = seconds // 86400
        return f"{d}d"
    elif seconds >= 3600:
        h = seconds // 3600
        return f"{h}h"
    elif seconds >= 60:
        m = seconds // 60
        return f"{m}m"
    return f"{seconds}s"


ACTION_COLORS = {
    "ban": 0xED4245, "unban": 0x57F287, "kick": 0xFEE75C,
    "mute": 0xEB459E, "unmute": 0x57F287, "warn": 0xFEE75C,
    "purge": 0x5865F2, "lock": 0xED4245, "unlock": 0x57F287,
    "slowmode": 0xFEE75C, "nick": 0x5865F2,
}

ACTION_EMOJIS = {
    "ban": "🔨", "unban": "✅", "kick": "👢",
    "mute": "🔇", "unmute": "🔊", "warn": "⚠️",
    "purge": "🗑️", "lock": "🔒", "unlock": "🔓",
    "slowmode": "🐢", "nick": "✏️",
}


class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _log(self, guild, action, moderator, target, reason, extra=""):
        channel = discord.utils.get(guild.text_channels, name=MOD_LOG_CHANNEL)
        if not channel:
            return
        data = load_data()
        logs = data.setdefault("mod_logs", [])
        case_num = len(logs) + 1
        logs.append({
            "case": case_num, "action": action,
            "moderator_id": moderator.id,
            "target_id": target.id if hasattr(target, "id") else target,
            "target_str": str(target), "reason": reason,
            "guild_id": guild.id,
            "timestamp": datetime.datetime.utcnow().isoformat(),
            "extra": extra,
        })
        save_data(data)
        color = ACTION_COLORS.get(action, 0x5865F2)
        emoji = ACTION_EMOJIS.get(action, "⚙️")
        target_mention = target.mention if hasattr(target, "mention") else f"<@{target}>"
        embed = discord.Embed(
            title=f"{emoji} {action.upper()} | Case #{case_num}",
            color=color, timestamp=datetime.datetime.utcnow(),
        )
        embed.add_field(name="Target", value=f"{target_mention}\n`{target}`", inline=True)
        embed.add_field(name="Moderator", value=f"{moderator.mention}\n`{moderator}`", inline=True)
        embed.add_field(name="Reason", value=reason or "No reason provided.", inline=False)
        if extra:
            embed.add_field(name="Details", value=extra, inline=False)
        embed.set_footer(text=f"Nova Mod • Case #{case_num}")
        if hasattr(target, "display_avatar"):
            embed.set_thumbnail(url=target.display_avatar.url)
        await channel.send(embed=embed)

    async def _dm_user(self, member, action, guild, reason, extra=""):
        color = ACTION_COLORS.get(action, 0x5865F2)
        emoji = ACTION_EMOJIS.get(action, "⚙️")
        messages = {
            "ban": f"You have been **banned** from **{guild.name}**.",
            "kick": f"You have been **kicked** from **{guild.name}**.",
            "mute": f"You have been **muted** in **{guild.name}**.",
            "unmute": f"Your mute in **{guild.name}** has been lifted.",
            "warn": f"You have received a **warning** in **{guild.name}**.",
        }
        embed = discord.Embed(
            title=f"{emoji} {action.title()} — {guild.name}",
            description=messages.get(action, f"Moderation action: {action}"),
            color=color, timestamp=datetime.datetime.utcnow(),
        )
        embed.add_field(name="Reason", value=reason or "No reason provided.", inline=False)
        if extra:
            embed.add_field(name="Details", value=extra, inline=False)
        embed.set_footer(text="Nova Moderation")
        try:
            await member.send(embed=embed)
        except discord.Forbidden:
            pass

    def _check_hierarchy(self, ctx, member):
        if member == ctx.author:
            return "You cannot perform this action on yourself."
        if member == ctx.guild.me:
            return "I cannot perform this action on myself."
        if member.top_role >= ctx.author.top_role and ctx.author != ctx.guild.owner:
            return "You cannot moderate someone with an equal or higher role."
        if member.top_role >= ctx.guild.me.top_role:
            return "I cannot moderate someone with a role equal or higher than mine."
        return None

    @commands.hybrid_command(name="ban", description="Ban a member from the server")
    @app_commands.describe(member="Member to ban", reason="Reason for the ban")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def ban(self, ctx, member: discord.Member, *, reason: str = "No reason provided."):
        err = self._check_hierarchy(ctx, member)
        if err:
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        await self._dm_user(member, "ban", ctx.guild, reason)
        await member.ban(reason=f"{ctx.author}: {reason}", delete_message_days=0)
        embed = discord.Embed(
            description=f"🔨 **{member}** has been banned.\n**Reason:** {reason}",
            color=0xED4245, timestamp=datetime.datetime.utcnow()
        )
        await ctx.send(embed=embed)
        await self._log(ctx.guild, "ban", ctx.author, member, reason)

    @commands.hybrid_command(name="unban", description="Unban a user by their ID")
    @app_commands.describe(user_id="User ID to unban", reason="Reason for the unban")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def unban(self, ctx, user_id: str, reason: str = "No reason provided."):
        try:
            user = await self.bot.fetch_user(int(user_id))
            await ctx.guild.unban(user, reason=f"{ctx.author}: {reason}")
            embed = discord.Embed(
                description=f"✅ **{user}** has been unbanned.\n**Reason:** {reason}",
                color=0x57F287, timestamp=datetime.datetime.utcnow()
            )
            await ctx.send(embed=embed)
            await self._log(ctx.guild, "unban", ctx.author, user, reason)
        except (discord.NotFound, ValueError):
            await ctx.send("❌ User not found or not banned.", ephemeral=True)

    @commands.hybrid_command(name="kick", description="Kick a member from the server")
    @app_commands.describe(member="Member to kick", reason="Reason for the kick")
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    async def kick(self, ctx, member: discord.Member, *, reason: str = "No reason provided."):
        err = self._check_hierarchy(ctx, member)
        if err:
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        await self._dm_user(member, "kick", ctx.guild, reason)
        await member.kick(reason=f"{ctx.author}: {reason}")
        embed = discord.Embed(
            description=f"👢 **{member}** has been kicked.\n**Reason:** {reason}",
            color=0xFEE75C, timestamp=datetime.datetime.utcnow()
        )
        await ctx.send(embed=embed)
        await self._log(ctx.guild, "kick", ctx.author, member, reason)

    @commands.hybrid_command(name="mute", description="Timeout a member")
    @app_commands.describe(member="Member to mute", duration="Duration e.g. 10m, 1h, 7d", reason="Reason")
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def mute(self, ctx, member: discord.Member, duration: str = "10m", *, reason: str = "No reason provided."):
        err = self._check_hierarchy(ctx, member)
        if err:
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        seconds = parse_duration(duration)
        if seconds <= 0 or seconds > 2419200:
            await ctx.send("❌ Invalid duration. Max is 28 days. Use `10m`, `1h`, `7d`.", ephemeral=True)
            return
        until = discord.utils.utcnow() + datetime.timedelta(seconds=seconds)
        await member.timeout(until, reason=f"{ctx.author}: {reason}")
        dur_str = format_duration(seconds)
        await self._dm_user(member, "mute", ctx.guild, reason, extra=f"Duration: {dur_str}")
        embed = discord.Embed(
            description=f"🔇 **{member}** has been muted for **{dur_str}**.\n**Reason:** {reason}",
            color=0xEB459E, timestamp=datetime.datetime.utcnow()
        )
        await ctx.send(embed=embed)
        await self._log(ctx.guild, "mute", ctx.author, member, reason, extra=f"Duration: {dur_str}")

    @commands.hybrid_command(name="unmute", description="Remove a member's timeout")
    @app_commands.describe(member="Member to unmute", reason="Reason")
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def unmute(self, ctx, member: discord.Member, reason: str = "Mute removed."):
        err = self._check_hierarchy(ctx, member)
        if err:
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        if not member.is_timed_out():
            await ctx.send(f"ℹ️ **{member}** is not muted.", ephemeral=True)
            return
        await member.timeout(None, reason=f"{ctx.author}: {reason}")
        await self._dm_user(member, "unmute", ctx.guild, reason)
        embed = discord.Embed(
            description=f"🔊 **{member}**'s mute has been removed.\n**Reason:** {reason}",
            color=0x57F287, timestamp=datetime.datetime.utcnow()
        )
        await ctx.send(embed=embed)
        await self._log(ctx.guild, "unmute", ctx.author, member, reason)

    @commands.hybrid_command(name="warn", description="Issue a warning to a member")
    @app_commands.describe(member="Member to warn", reason="Reason for the warning")
    @commands.has_permissions(manage_messages=True)
    async def warn(self, ctx, member: discord.Member, *, reason: str = "No reason provided."):
        err = self._check_hierarchy(ctx, member)
        if err:
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        data = load_data()
        warnings = data.setdefault("warnings", {}).setdefault(str(ctx.guild.id), {}).setdefault(str(member.id), [])
        warn_num = len(warnings) + 1
        warnings.append({
            "reason": reason, "moderator_id": ctx.author.id,
            "moderator": str(ctx.author),
            "timestamp": datetime.datetime.utcnow().isoformat(),
        })
        save_data(data)
        await self._dm_user(member, "warn", ctx.guild, reason, extra=f"Warning #{warn_num}")
        embed = discord.Embed(
            description=f"⚠️ **{member}** has been warned (Warning **#{warn_num}**).\n**Reason:** {reason}",
            color=0xFEE75C, timestamp=datetime.datetime.utcnow()
        )
        await ctx.send(embed=embed)
        await self._log(ctx.guild, "warn", ctx.author, member, reason, extra=f"Warning #{warn_num}")

    @commands.hybrid_command(name="warnings", description="View warnings for a member")
    @app_commands.describe(member="Member to check warnings for")
    @commands.has_permissions(manage_messages=True)
    async def warnings(self, ctx, member: discord.Member):
        data = load_data()
        warns = data.get("warnings", {}).get(str(ctx.guild.id), {}).get(str(member.id), [])
        if not warns:
            await ctx.send(f"✅ **{member}** has no warnings.", ephemeral=True)
            return
        lines = []
        for i, w in enumerate(warns, 1):
            ts = w.get("timestamp", "")[:10]
            lines.append(f"`#{i}` **{w['reason']}** — by {w['moderator']} on {ts}")
        embed = discord.Embed(
            title=f"⚠️ Warnings for {member} ({len(warns)} total)",
            description="\n".join(lines[:20]),
            color=0xFEE75C, timestamp=datetime.datetime.utcnow(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="clearwarns", description="Clear all warnings for a member")
    @app_commands.describe(member="Member to clear warnings for")
    @commands.has_permissions(administrator=True)
    async def clearwarns(self, ctx, member: discord.Member):
        data = load_data()
        guild_warns = data.setdefault("warnings", {}).setdefault(str(ctx.guild.id), {})
        count = len(guild_warns.get(str(member.id), []))
        guild_warns[str(member.id)] = []
        save_data(data)
        embed = discord.Embed(
            description=f"✅ Cleared **{count}** warning(s) for **{member}**.",
            color=0x57F287, timestamp=datetime.datetime.utcnow()
        )
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="purge", description="Delete messages in bulk")
    @app_commands.describe(amount="Number of messages to delete (1-500)", member="Only delete messages from this member")
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def purge(self, ctx, amount: int, member: discord.Member = None):
        if amount < 1 or amount > 500:
            await ctx.send("❌ Amount must be between 1 and 500.", ephemeral=True)
            return
        if ctx.interaction:
            await ctx.interaction.response.defer(ephemeral=True)
        else:
            await ctx.message.delete()
        if member:
            deleted = await ctx.channel.purge(limit=amount * 4, check=lambda m: m.author == member)
            deleted = deleted[:amount]
        else:
            deleted = await ctx.channel.purge(limit=amount)
        count = len(deleted)
        msg = await ctx.channel.send(embed=discord.Embed(
            description=f"🗑️ Deleted **{count}** message{'s' if count != 1 else ''}"
                        + (f" from **{member}**" if member else "") + ".",
            color=0x5865F2
        ))
        await asyncio.sleep(4)
        try:
            await msg.delete()
        except Exception:
            pass
        await self._log(ctx.guild, "purge", ctx.author,
                        member or ctx.author,
                        f"Purged {count} messages" + (f" from {member}" if member else ""),
                        extra=f"Channel: {ctx.channel.mention}")

    @commands.hybrid_command(name="lock", description="Lock a channel so members cannot send messages")
    @app_commands.describe(channel="Channel to lock (defaults to current)", reason="Reason")
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def lock(self, ctx, channel: discord.TextChannel = None, reason: str = "No reason provided."):
        channel = channel or ctx.channel
        await channel.set_permissions(ctx.guild.default_role, send_messages=False, reason=f"{ctx.author}: {reason}")
        embed = discord.Embed(
            description=f"🔒 {channel.mention} has been **locked**.\n**Reason:** {reason}",
            color=0xED4245, timestamp=datetime.datetime.utcnow()
        )
        await ctx.send(embed=embed)
        await self._log(ctx.guild, "lock", ctx.author, ctx.author, reason, extra=f"Channel: {channel.mention}")

    @commands.hybrid_command(name="unlock", description="Unlock a channel")
    @app_commands.describe(channel="Channel to unlock (defaults to current)", reason="Reason")
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def unlock(self, ctx, channel: discord.TextChannel = None, reason: str = "No reason provided."):
        channel = channel or ctx.channel
        await channel.set_permissions(ctx.guild.default_role, send_messages=None, reason=f"{ctx.author}: {reason}")
        embed = discord.Embed(
            description=f"🔓 {channel.mention} has been **unlocked**.\n**Reason:** {reason}",
            color=0x57F287, timestamp=datetime.datetime.utcnow()
        )
        await ctx.send(embed=embed)
        await self._log(ctx.guild, "unlock", ctx.author, ctx.author, reason, extra=f"Channel: {channel.mention}")

    @commands.hybrid_command(name="slowmode", description="Set slowmode for a channel")
    @app_commands.describe(seconds="Slowmode delay in seconds (0 to disable)", channel="Channel (defaults to current)")
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def slowmode(self, ctx, seconds: int, channel: discord.TextChannel = None):
        channel = channel or ctx.channel
        if seconds < 0 or seconds > 21600:
            await ctx.send("❌ Slowmode must be between 0 and 21600 seconds.", ephemeral=True)
            return
        await channel.edit(slowmode_delay=seconds)
        desc = f"🐢 Slowmode **disabled** in {channel.mention}." if seconds == 0 \
            else f"🐢 Slowmode set to **{format_duration(seconds)}** in {channel.mention}."
        embed = discord.Embed(description=desc, color=0xFEE75C, timestamp=datetime.datetime.utcnow())
        await ctx.send(embed=embed)
        await self._log(ctx.guild, "slowmode", ctx.author, ctx.author,
                        f"Slowmode: {seconds}s", extra=f"Channel: {channel.mention}")

    @commands.hybrid_command(name="nick", description="Change a member's nickname")
    @app_commands.describe(member="Member to rename", nickname="New nickname (leave blank to reset)")
    @commands.has_permissions(manage_nicknames=True)
    @commands.bot_has_permissions(manage_nicknames=True)
    async def nick(self, ctx, member: discord.Member, *, nickname: str = None):
        err = self._check_hierarchy(ctx, member)
        if err:
            await ctx.send(f"❌ {err}", ephemeral=True)
            return
        old_nick = member.display_name
        await member.edit(nick=nickname, reason=f"Changed by {ctx.author}")
        new_nick = nickname or member.name
        embed = discord.Embed(
            description=f"✏️ **{member}**'s nickname changed.\n`{old_nick}` → `{new_nick}`",
            color=0x5865F2, timestamp=datetime.datetime.utcnow()
        )
        await ctx.send(embed=embed)
        await self._log(ctx.guild, "nick", ctx.author, member,
                        "Nickname changed", extra=f"`{old_nick}` → `{new_nick}`")

    @commands.hybrid_command(name="modlogs", description="View moderation history for a member")
    @app_commands.describe(member="Member to check")
    @commands.has_permissions(manage_messages=True)
    async def modlogs(self, ctx, member: discord.Member):
        data = load_data()
        all_logs = data.get("mod_logs", [])
        user_logs = [l for l in all_logs if l.get("target_id") == member.id and l.get("guild_id") == ctx.guild.id]
        if not user_logs:
            await ctx.send(f"✅ No moderation history for **{member}**.", ephemeral=True)
            return
        lines = []
        for l in user_logs[-15:]:
            emoji = ACTION_EMOJIS.get(l["action"], "⚙️")
            ts = l.get("timestamp", "")[:10]
            lines.append(f"`Case #{l['case']}` {emoji} **{l['action'].upper()}** — {l['reason'][:50]} *(by <@{l['moderator_id']}> on {ts})*")
        embed = discord.Embed(
            title=f"📋 Mod Logs for {member} ({len(user_logs)} total)",
            description="\n".join(lines),
            color=0x5865F2, timestamp=datetime.datetime.utcnow(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="Nova Moderation • Showing last 15 entries")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="userinfo", description="View information about a member")
    @app_commands.describe(member="Member to look up (defaults to yourself)")
    async def userinfo(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        roles = [r.mention for r in reversed(member.roles) if r != ctx.guild.default_role]
        data = load_data()
        warn_count = len(data.get("warnings", {}).get(str(ctx.guild.id), {}).get(str(member.id), []))
        embed = discord.Embed(
            title=f"👤 {member}",
            color=member.color if member.color.value else 0x5865F2,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="ID", value=f"`{member.id}`", inline=True)
        embed.add_field(name="Nickname", value=member.nick or "None", inline=True)
        embed.add_field(name="Bot", value="Yes" if member.bot else "No", inline=True)
        embed.add_field(name="Account Created", value=f"<t:{int(member.created_at.timestamp())}:R>", inline=True)
        embed.add_field(name="Joined Server", value=f"<t:{int(member.joined_at.timestamp())}:R>", inline=True)
        embed.add_field(name="Warnings", value=str(warn_count), inline=True)
        embed.add_field(name=f"Roles ({len(roles)})", value=" ".join(roles[:10]) or "None", inline=False)
        embed.set_footer(text="Nova Moderation")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="serverinfo", description="View information about this server")
    async def serverinfo(self, ctx):
        guild = ctx.guild
        embed = discord.Embed(title=f"🏠 {guild.name}", color=0x5865F2, timestamp=datetime.datetime.utcnow())
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        embed.add_field(name="ID", value=f"`{guild.id}`", inline=True)
        embed.add_field(name="Owner", value=guild.owner.mention, inline=True)
        embed.add_field(name="Members", value=str(guild.member_count), inline=True)
        embed.add_field(name="Channels", value=str(len(guild.channels)), inline=True)
        embed.add_field(name="Roles", value=str(len(guild.roles)), inline=True)
        embed.add_field(name="Boosts", value=str(guild.premium_subscription_count), inline=True)
        embed.add_field(name="Created", value=f"<t:{int(guild.created_at.timestamp())}:R>", inline=True)
        embed.add_field(name="Verification", value=str(guild.verification_level).title(), inline=True)
        embed.set_footer(text="Nova Moderation")
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Moderation(bot))
