import discord
from discord.ext import commands
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "tickets.json")


def load_data():
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    if not os.path.exists(DATA_FILE):
        return {"tickets": {}, "counter": 0, "user_tickets": {}, "settings": {}}
    with open(DATA_FILE, "r") as f:
        return json.load(f)


class Admin(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def cog_check(self, ctx):
        return ctx.author.guild_permissions.administrator

    async def cog_command_error(self, ctx, error):
        if isinstance(error, commands.CheckFailure):
            await ctx.send("❌ You need **Administrator** permission to use this command.", delete_after=5)

    @commands.hybrid_command(name="setup", description="Set up Nova Ticket channels, roles, and categories")
    @commands.has_permissions(administrator=True)
    async def setup(self, ctx):
        guild = ctx.guild
        created = []

        ticket_category = discord.utils.get(guild.categories, name=config.TICKET_CATEGORY_NAME)
        if not ticket_category:
            ticket_category = await guild.create_category(config.TICKET_CATEGORY_NAME)
            created.append(f"📁 Category: **{config.TICKET_CATEGORY_NAME}**")

        for ch_name in [config.TRANSCRIPTS_CHANNEL_NAME, config.LOG_CHANNEL_NAME]:
            if not discord.utils.get(guild.text_channels, name=ch_name):
                overwrites = {
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
                }
                staff_role = discord.utils.get(guild.roles, name=config.STAFF_ROLE_NAME)
                if staff_role:
                    overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True)
                await guild.create_text_channel(ch_name, overwrites=overwrites)
                created.append(f"💬 Channel: **#{ch_name}**")

        staff_role = discord.utils.get(guild.roles, name=config.STAFF_ROLE_NAME)
        if not staff_role:
            staff_role = await guild.create_role(name=config.STAFF_ROLE_NAME, color=discord.Color.blurple(), mentionable=True)
            created.append(f"👤 Role: **{config.STAFF_ROLE_NAME}**")

        created_str = "\n".join(created) if created else "✅ Everything was already set up!"
        embed = discord.Embed(
            title="⚙️ Nova Ticket Setup Complete",
            description=f"**Created:**\n{created_str}\n\n"
                        f"➡️ Now run `!panel` in the channel where you want the ticket panel.",
            color=0x57F287,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_footer(text="Nova Ticket Setup")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="panel", description="Post the ticket panel embed")
    @commands.has_permissions(administrator=True)
    async def panel(self, ctx, *, title: str = "Support Tickets"):
        from cogs.tickets import PanelView
        embed = discord.Embed(
            title=f"🎫 {title}",
            description=(
                "Welcome to our support system!\n\n"
                "Click the button below to open a ticket. Our staff team will assist you as soon as possible.\n\n"
                "**Available Categories:**\n"
                + "\n".join(
                    f"{cat['emoji']} **{cat['label']}** — {cat['description']}"
                    for cat in config.TICKET_CATEGORIES.values()
                )
                + f"\n\n⏰ Tickets are auto-closed after **{config.AUTO_CLOSE_HOURS}h** of inactivity."
            ),
            color=0x5865F2,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_footer(text="Nova Ticket • Click below to get started")
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        view = PanelView()
        await ctx.send(embed=embed, view=view)
        try:
            await ctx.message.delete()
        except Exception:
            pass

    @commands.hybrid_command(name="stats", description="View ticket statistics for this server")
    @commands.has_permissions(administrator=True)
    async def stats(self, ctx):
        data = load_data()
        tickets = data.get("tickets", {})
        total = len(tickets)
        open_t = sum(1 for t in tickets.values() if t.get("status") == "open")
        closed_t = sum(1 for t in tickets.values() if t.get("status") in ("closed", "auto-closed"))
        auto_closed = sum(1 for t in tickets.values() if t.get("status") == "auto-closed")

        by_category = {}
        for t in tickets.values():
            cat = t.get("category", "unknown")
            by_category[cat] = by_category.get(cat, 0) + 1

        cat_lines = "\n".join(
            f"{config.TICKET_CATEGORIES.get(k, {}).get('emoji', '❓')} {config.TICKET_CATEGORIES.get(k, {}).get('label', k)}: **{v}**"
            for k, v in sorted(by_category.items(), key=lambda x: -x[1])
        )

        ratings = data.get("ratings", [])
        guild_ratings = [r for r in ratings if r.get("guild_id") == ctx.guild.id]
        if guild_ratings:
            avg = sum(r["stars"] for r in guild_ratings) / len(guild_ratings)
            star_counts = {i: sum(1 for r in guild_ratings if r["stars"] == i) for i in range(1, 6)}
            bar_lines = []
            for s in range(5, 0, -1):
                count = star_counts[s]
                filled = round((count / len(guild_ratings)) * 10) if guild_ratings else 0
                bar = "█" * filled + "░" * (10 - filled)
                bar_lines.append(f"`{'⭐' * s}` {bar} {count}")
            rating_str = f"**Average: {avg:.1f}/5** ⭐ ({len(guild_ratings)} ratings)\n" + "\n".join(bar_lines)
        else:
            rating_str = "No ratings yet."

        embed = discord.Embed(
            title="📊 Nova Ticket — Statistics",
            color=0x5865F2,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.add_field(name="📋 Total Tickets", value=str(total), inline=True)
        embed.add_field(name="🟢 Open", value=str(open_t), inline=True)
        embed.add_field(name="🔒 Closed", value=str(closed_t), inline=True)
        embed.add_field(name="⏰ Auto-Closed", value=str(auto_closed), inline=True)
        embed.add_field(name="📁 By Category", value=cat_lines or "No data", inline=False)
        embed.add_field(name="⭐ Satisfaction Ratings", value=rating_str, inline=False)
        embed.set_footer(text=f"Nova Ticket v{config.BOT_VERSION}")
        await ctx.send(embed=embed)

    @commands.command(name="listtickets")
    @commands.has_permissions(administrator=True)
    async def list_tickets(self, ctx):
        data = load_data()
        open_tickets = [(cid, t) for cid, t in data["tickets"].items() if t.get("status") == "open"]
        if not open_tickets:
            await ctx.send("✅ There are no open tickets.", delete_after=10)
            return
        lines = []
        for cid, t in open_tickets[:20]:
            channel = ctx.guild.get_channel(int(cid))
            ch_str = channel.mention if channel else f"(deleted #{t['id']:04d})"
            cat = config.TICKET_CATEGORIES.get(t["category"], {}).get("label", "Unknown")
            opened = t.get("opened_at", "")[:10]
            lines.append(f"`#{t['id']:04d}` {ch_str} — {cat} — opened {opened}")
        embed = discord.Embed(
            title=f"🎫 Open Tickets ({len(open_tickets)})",
            description="\n".join(lines),
            color=0x5865F2,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_footer(text="Showing up to 20 tickets")
        await ctx.send(embed=embed)

    @commands.command(name="addstaff")
    @commands.has_permissions(administrator=True)
    async def add_staff(self, ctx, member: discord.Member):
        staff_role = discord.utils.get(ctx.guild.roles, name=config.STAFF_ROLE_NAME)
        if not staff_role:
            await ctx.send(f"❌ Staff role not found. Run `!setup` first.", delete_after=5)
            return
        if staff_role in member.roles:
            await ctx.send(f"ℹ️ {member.mention} is already a staff member.", delete_after=5)
            return
        await member.add_roles(staff_role, reason=f"Added by {ctx.author}")
        embed = discord.Embed(description=f"✅ **{member.mention}** has been added to the staff team.", color=0x57F287)
        await ctx.send(embed=embed)

    @commands.command(name="removestaff")
    @commands.has_permissions(administrator=True)
    async def remove_staff(self, ctx, member: discord.Member):
        staff_role = discord.utils.get(ctx.guild.roles, name=config.STAFF_ROLE_NAME)
        if not staff_role or staff_role not in member.roles:
            await ctx.send(f"ℹ️ {member.mention} is not a staff member.", delete_after=5)
            return
        await member.remove_roles(staff_role, reason=f"Removed by {ctx.author}")
        embed = discord.Embed(description=f"✅ **{member.mention}** has been removed from the staff team.", color=discord.Color.red())
        await ctx.send(embed=embed)

    @commands.command(name="blacklist")
    @commands.has_permissions(administrator=True)
    async def blacklist_user(self, ctx, member: discord.Member, *, reason: str = "No reason provided."):
        data = load_data()
        guild_id = str(ctx.guild.id)
        if "blacklist" not in data:
            data["blacklist"] = {}
        if "blacklist_log" not in data:
            data["blacklist_log"] = []
        if guild_id not in data["blacklist"]:
            data["blacklist"][guild_id] = []
        if member.id in data["blacklist"][guild_id]:
            await ctx.send(f"ℹ️ {member.mention} is already blacklisted.", delete_after=5)
            return
        if member.guild_permissions.administrator:
            await ctx.send("❌ You cannot blacklist an Administrator.", delete_after=5)
            return
        data["blacklist"][guild_id].append(member.id)
        data["blacklist_log"] = [e for e in data["blacklist_log"] if not (e["user_id"] == member.id and e["guild_id"] == ctx.guild.id)]
        data["blacklist_log"].append({
            "user_id": member.id,
            "guild_id": ctx.guild.id,
            "reason": reason,
            "blacklisted_by": ctx.author.id,
            "blacklisted_at": datetime.datetime.utcnow().isoformat(),
        })
        save_data(data)
        embed = discord.Embed(
            title="🚫 User Blacklisted",
            description=(
                f"**User:** {member.mention} (`{member.id}`)\n"
                f"**Reason:** {reason}\n"
                f"**Blacklisted by:** {ctx.author.mention}"
            ),
            color=discord.Color.red(),
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="Nova Ticket • Blacklist")
        await ctx.send(embed=embed)
        try:
            dm_embed = discord.Embed(
                title="🚫 You have been blacklisted",
                description=(
                    f"You have been blocked from opening tickets in **{ctx.guild.name}**.\n\n"
                    f"**Reason:** {reason}\n\n"
                    f"If you believe this is a mistake, please contact a server administrator."
                ),
                color=discord.Color.red(),
                timestamp=datetime.datetime.utcnow(),
            )
            await member.send(embed=dm_embed)
        except discord.Forbidden:
            pass
        log_channel = discord.utils.get(ctx.guild.text_channels, name=config.LOG_CHANNEL_NAME)
        if log_channel:
            log_embed = discord.Embed(
                description=f"🚫 **{member.mention}** has been blacklisted by {ctx.author.mention} — Reason: {reason}",
                color=0x5865F2,
                timestamp=datetime.datetime.utcnow(),
            )
            log_embed.set_footer(text="Nova Ticket Logs")
            await log_channel.send(embed=log_embed)

    @commands.command(name="unblacklist")
    @commands.has_permissions(administrator=True)
    async def unblacklist_user(self, ctx, member: discord.Member):
        data = load_data()
        guild_id = str(ctx.guild.id)
        blacklist = data.get("blacklist", {}).get(guild_id, [])
        if member.id not in blacklist:
            await ctx.send(f"ℹ️ {member.mention} is not blacklisted.", delete_after=5)
            return
        data["blacklist"][guild_id].remove(member.id)
        data["blacklist_log"] = [e for e in data.get("blacklist_log", []) if not (e["user_id"] == member.id and e["guild_id"] == ctx.guild.id)]
        save_data(data)
        embed = discord.Embed(
            title="✅ User Unblacklisted",
            description=(
                f"**User:** {member.mention} (`{member.id}`)\n"
                f"**Unblacklisted by:** {ctx.author.mention}\n\n"
                f"{member.mention} can now open tickets again."
            ),
            color=discord.Color.green(),
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="Nova Ticket • Blacklist")
        await ctx.send(embed=embed)
        try:
            dm_embed = discord.Embed(
                title="✅ Blacklist Removed",
                description=f"You have been removed from the ticket blacklist in **{ctx.guild.name}**.\nYou can now open tickets again.",
                color=discord.Color.green(),
                timestamp=datetime.datetime.utcnow(),
            )
            await member.send(embed=dm_embed)
        except discord.Forbidden:
            pass
        log_channel = discord.utils.get(ctx.guild.text_channels, name=config.LOG_CHANNEL_NAME)
        if log_channel:
            log_embed = discord.Embed(
                description=f"✅ **{member.mention}** has been unblacklisted by {ctx.author.mention}",
                color=0x5865F2,
                timestamp=datetime.datetime.utcnow(),
            )
            log_embed.set_footer(text="Nova Ticket Logs")
            await log_channel.send(embed=log_embed)

    @commands.command(name="blacklistlist")
    @commands.has_permissions(administrator=True)
    async def blacklist_list(self, ctx):
        data = load_data()
        guild_id = str(ctx.guild.id)
        blacklisted_ids = data.get("blacklist", {}).get(guild_id, [])
        if not blacklisted_ids:
            await ctx.send("✅ No users are currently blacklisted.", delete_after=10)
            return
        lines = []
        for uid in blacklisted_ids:
            member = ctx.guild.get_member(uid)
            name_str = member.mention if member else f"<@{uid}> (left server)"
            entry = next((e for e in data.get("blacklist_log", []) if e["user_id"] == uid and e["guild_id"] == ctx.guild.id), {})
            reason = entry.get("reason", "No reason")[:50]
            since = entry.get("blacklisted_at", "")[:10]
            lines.append(f"{name_str} — {reason} *(since {since})*")
        embed = discord.Embed(
            title=f"🚫 Blacklisted Users ({len(blacklisted_ids)})",
            description="\n".join(lines[:20]),
            color=discord.Color.red(),
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_footer(text="Nova Ticket • Use !unblacklist @user to remove")
        await ctx.send(embed=embed)

    @commands.command(name="novahelp")
    async def nova_help(self, ctx):
        embed = discord.Embed(
            title=f"🤖 Nova Ticket — Commands",
            description=f"Prefix: `{config.BOT_PREFIX}`",
            color=0x5865F2,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.add_field(
            name="👥 Everyone",
            value=(
                "`$ticket` — Open a ticket via menu\n"
                "`$close` — Close your ticket\n"
                "⭐ After closing, you'll receive a DM to rate your experience\n"
            ),
            inline=False,
        )
        embed.add_field(
            name="🛡️ Staff",
            value=(
                "`$claim` — Claim a ticket\n"
                "`$add @user` — Add member to ticket\n"
                "`$remove @user` — Remove member from ticket\n"
                "`$rename <name>` — Rename ticket channel\n"
            ),
            inline=False,
        )
        embed.add_field(
            name="🎉 Giveaways",
            value=(
                "`$gcreate` — Create giveaway via form\n"
                "`$gquick <dur> <winners/all> <prize>` — Quick giveaway\n"
                "`$gend <msg_id>` — End a giveaway early\n"
                "`$greroll <msg_id> [count]` — Reroll winner(s)\n"
                "`$glist` — List active giveaways\n"
                "`$gdelete <msg_id>` — Delete a giveaway\n"
            ),
            inline=False,
        )
        embed.add_field(
            name="🛡️ Moderation",
            value=(
                "`$ban @user [reason]` — Ban a member\n"
                "`$unban <id> [reason]` — Unban a user\n"
                "`$kick @user [reason]` — Kick a member\n"
                "`$mute @user <dur> [reason]` — Timeout (e.g. `10m`, `1h`)\n"
                "`$unmute @user` — Remove timeout\n"
                "`$warn @user [reason]` — Issue a warning\n"
                "`$warnings @user` — View warnings\n"
                "`$clearwarns @user` — Clear all warnings\n"
                "`$purge <amount> [@user]` — Delete messages\n"
                "`$lock [#channel]` — Lock a channel\n"
                "`$unlock [#channel]` — Unlock a channel\n"
                "`$slowmode <secs> [#channel]` — Set slowmode\n"
                "`$nick @user [name]` — Change nickname\n"
                "`$modlogs @user` — View mod history\n"
                "`$userinfo [@user]` — View user details\n"
                "`$serverinfo` — View server info\n"
            ),
            inline=False,
        )
        embed.add_field(
            name="📊 Polls",
            value=(
                "`$poll` — Create a multi-option poll via form\n"
                "`$quickpoll <question>` — Quick Yes/No poll\n"
                "`$pollend <msg_id>` — End a poll and show winner\n"
                "`$pollresults <msg_id>` — View current results\n"
            ),
            inline=False,
        )
        embed.add_field(
            name="⚙️ Admin",
            value=(
                "`$setup` — Initial server setup\n"
                "`$panel [title]` — Post ticket panel\n"
                "`$stats` — View ticket statistics\n"
                "`$listtickets` — List open tickets\n"
                "`$addstaff @user` — Add staff member\n"
                "`$removestaff @user` — Remove staff member\n"
                "`$blacklist @user [reason]` — Block user from tickets\n"
                "`$unblacklist @user` — Unblock a user\n"
                "`$blacklistlist` — View all blacklisted users\n"
            ),
            inline=False,
        )
        embed.add_field(
            name="🤖 Auto-Moderation",
            value=(
                "`$automod` — View current automod config\n"
                "`$automod enable <rule>` — Enable a rule\n"
                "`$automod disable <rule>` — Disable a rule\n"
                "`$automod setspam <count> <secs>` — Spam threshold\n"
                "`$automod setcaps <percent>` — Caps % trigger\n"
                "`$automod setmentions <limit>` — Max mentions\n"
                "`$automod addword <word>` — Add to bad word list\n"
                "`$automod removeword <word>` — Remove from list\n"
                "`$automod listwords` — Show filtered words\n"
                "`$automod ignore <#channel|@role>` — Toggle ignore\n\n"
                "**Rules:** `antispam` `antiinvite` `anticaps` `antimention` `badwords` `antiduplicate`"
            ),
            inline=False,
        )
        embed.add_field(
            name="📋 Server Logging",
            value=(
                "`$setlogs #channel` — Set the log channel\n"
                "`$setlogs` — View current config & categories\n"
                "`$setlogs enable <category|all>` — Enable category\n"
                "`$setlogs disable <category|all>` — Disable category\n"
                "`$setlogs ignore #channel` — Toggle channel ignore\n\n"
                "**Categories:** `messages` `members` `moderation`\n"
                "`channels` `roles` `voice` `server`"
            ),
            inline=False,
        )
        embed.set_footer(text=f"Nova Ticket v{config.BOT_VERSION} • All commands also available as /command")
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Admin(bot))
