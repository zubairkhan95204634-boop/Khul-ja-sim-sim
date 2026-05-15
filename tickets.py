import discord
from discord.ext import commands, tasks
from discord import app_commands
import asyncio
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


def save_data(data):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


class TicketCategorySelect(discord.ui.Select):
    def __init__(self):
        options = []
        for key, cat in config.TICKET_CATEGORIES.items():
            options.append(
                discord.SelectOption(
                    label=cat["label"],
                    value=key,
                    description=cat["description"],
                    emoji=cat["emoji"],
                )
            )
        super().__init__(
            placeholder="Choose a category...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        category_key = self.values[0]
        modal = TicketReasonModal(category_key)
        await interaction.response.send_modal(modal)


class TicketCategoryView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)
        self.add_item(TicketCategorySelect())


class TicketReasonModal(discord.ui.Modal):
    def __init__(self, category_key: str):
        self.category_key = category_key
        cat = config.TICKET_CATEGORIES[category_key]
        super().__init__(title=f"Open Ticket — {cat['label']}")
        self.reason = discord.ui.TextInput(
            label="Describe your issue",
            placeholder="Please explain what you need help with...",
            style=discord.TextStyle.paragraph,
            min_length=10,
            max_length=1000,
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        cog = interaction.client.get_cog("Tickets")
        if cog:
            await cog.create_ticket(interaction, self.category_key, self.reason.value)


class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="ticket:close")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        cog = interaction.client.get_cog("Tickets")
        if cog:
            await cog.close_ticket(interaction)

    @discord.ui.button(label="Add Member", style=discord.ButtonStyle.secondary, emoji="➕", custom_id="ticket:add")
    async def add_member(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await is_staff(interaction):
            await interaction.response.send_message("❌ Only staff can add members.", ephemeral=True)
            return
        modal = AddMemberModal()
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Claim", style=discord.ButtonStyle.success, emoji="✋", custom_id="ticket:claim")
    async def claim_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await is_staff(interaction):
            await interaction.response.send_message("❌ Only staff can claim tickets.", ephemeral=True)
            return
        data = load_data()
        channel_id = str(interaction.channel_id)
        ticket = data["tickets"].get(channel_id)
        if not ticket:
            await interaction.response.send_message("❌ This is not a ticket channel.", ephemeral=True)
            return
        ticket["claimed_by"] = interaction.user.id
        save_data(data)
        embed = discord.Embed(
            description=f"✋ **{interaction.user.mention}** has claimed this ticket.",
            color=discord.Color.green(),
        )
        await interaction.response.send_message(embed=embed)


class ConfirmCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=30)

    @discord.ui.button(label="Yes, Close", style=discord.ButtonStyle.danger, custom_id="confirm:close")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        cog = interaction.client.get_cog("Tickets")
        if cog:
            await cog.finalize_close(interaction)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, custom_id="confirm:cancel")
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="❌ Close cancelled.", view=None, embed=None)


class RatingView(discord.ui.View):
    def __init__(self, ticket_id: int, guild_id: int):
        super().__init__(timeout=86400)
        self.ticket_id = ticket_id
        self.guild_id = guild_id
        stars = ["⭐", "⭐⭐", "⭐⭐⭐", "⭐⭐⭐⭐", "⭐⭐⭐⭐⭐"]
        labels = ["1 — Poor", "2 — Bad", "3 — Okay", "4 — Good", "5 — Excellent"]
        styles = [
            discord.ButtonStyle.danger,
            discord.ButtonStyle.danger,
            discord.ButtonStyle.secondary,
            discord.ButtonStyle.success,
            discord.ButtonStyle.success,
        ]
        for i in range(5):
            btn = discord.ui.Button(
                label=labels[i],
                emoji=stars[i].split("⭐")[0] + "⭐",
                style=styles[i],
                custom_id=f"rating:{ticket_id}:{i+1}",
                row=0 if i < 3 else 1,
            )
            btn.callback = self._make_callback(i + 1)
            self.add_item(btn)

    def _make_callback(self, stars: int):
        async def callback(interaction: discord.Interaction):
            data = load_data()
            if "ratings" not in data:
                data["ratings"] = []
            already = any(r.get("ticket_id") == self.ticket_id for r in data["ratings"])
            if already:
                await interaction.response.edit_message(
                    content="✅ You already rated this ticket.",
                    view=None,
                    embed=None,
                )
                return
            data["ratings"].append({
                "ticket_id": self.ticket_id,
                "guild_id": self.guild_id,
                "stars": stars,
                "rated_at": datetime.datetime.utcnow().isoformat(),
            })
            save_data(data)
            star_str = "⭐" * stars
            messages = {
                1: "Sorry to hear that. We'll work on improving.",
                2: "Thanks for the feedback. We'll try to do better.",
                3: "Thanks! We're always working to improve.",
                4: "Glad we could help! Thanks for the rating.",
                5: "Amazing! We're thrilled you had a great experience!",
            }
            embed = discord.Embed(
                title="⭐ Rating Submitted",
                description=f"You rated your support experience **{stars}/5** {star_str}\n\n{messages[stars]}",
                color=[0xED4245, 0xFEE75C, 0xFEE75C, 0x57F287, 0x57F287][stars - 1],
                timestamp=datetime.datetime.utcnow(),
            )
            embed.set_footer(text="Nova Ticket • Thank you for your feedback!")
            await interaction.response.edit_message(embed=embed, view=None, content=None)

            for guild in interaction.client.guilds:
                if guild.id == self.guild_id:
                    log_channel = discord.utils.get(guild.text_channels, name=config.LOG_CHANNEL_NAME)
                    if log_channel:
                        log_embed = discord.Embed(
                            description=f"⭐ **Ticket #{self.ticket_id:04d}** rated **{stars}/5** {'⭐' * stars}",
                            color=0x5865F2,
                            timestamp=datetime.datetime.utcnow(),
                        )
                        log_embed.set_footer(text="Nova Ticket Logs")
                        await log_channel.send(embed=log_embed)
                    break
        return callback


class AddMemberModal(discord.ui.Modal, title="Add Member to Ticket"):
    user_id = discord.ui.TextInput(
        label="User ID or @mention",
        placeholder="Enter user ID (e.g. 123456789012345678)",
        max_length=30,
    )

    async def on_submit(self, interaction: discord.Interaction):
        raw = self.user_id.value.strip().replace("<@", "").replace(">", "").replace("!", "")
        try:
            member = await interaction.guild.fetch_member(int(raw))
            await interaction.channel.set_permissions(member, view_channel=True, send_messages=True)
            embed = discord.Embed(
                description=f"➕ **{member.mention}** has been added to this ticket.",
                color=discord.Color.blurple(),
            )
            await interaction.response.send_message(embed=embed)
        except Exception:
            await interaction.response.send_message("❌ Could not find that user.", ephemeral=True)


class PanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Open a Ticket", style=discord.ButtonStyle.primary, emoji="🎫", custom_id="panel:open")
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        data = load_data()
        user_id = str(interaction.user.id)
        blacklist = data.get("blacklist", {}).get(str(interaction.guild_id), [])
        if interaction.user.id in blacklist:
            entry = next((e for e in data.get("blacklist_log", []) if e["user_id"] == interaction.user.id and e["guild_id"] == interaction.guild_id), {})
            reason = entry.get("reason", "No reason provided.")
            embed = discord.Embed(
                title="🚫 You are blacklisted",
                description=f"You have been blocked from opening tickets in **{interaction.guild.name}**.\n\n**Reason:** {reason}",
                color=discord.Color.red(),
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return
        user_tickets = data["user_tickets"].get(user_id, [])
        active = [t for t in user_tickets if data["tickets"].get(str(t), {}).get("status") == "open"]
        if len(active) >= config.MAX_TICKETS_PER_USER:
            await interaction.response.send_message(
                f"❌ You already have **{len(active)}** open ticket(s). Please close them first.",
                ephemeral=True,
            )
            return
        view = TicketCategoryView()
        await interaction.response.send_message(
            "📋 **Select a category for your ticket:**",
            view=view,
            ephemeral=True,
        )


async def is_staff(interaction: discord.Interaction) -> bool:
    if interaction.user.guild_permissions.administrator:
        return True
    staff_role = discord.utils.get(interaction.guild.roles, name=config.STAFF_ROLE_NAME)
    if staff_role and staff_role in interaction.user.roles:
        return True
    return False


class Tickets(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.auto_close_check.start()

    def cog_unload(self):
        self.auto_close_check.cancel()

    async def create_ticket(self, interaction: discord.Interaction, category_key: str, reason: str):
        guild = interaction.guild
        data = load_data()
        data["counter"] = data.get("counter", 0) + 1
        ticket_num = data["counter"]
        cat_info = config.TICKET_CATEGORIES[category_key]
        user_id = str(interaction.user.id)

        ticket_category = discord.utils.get(guild.categories, name=config.TICKET_CATEGORY_NAME)
        if not ticket_category:
            ticket_category = await guild.create_category(config.TICKET_CATEGORY_NAME)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
        }
        staff_role = discord.utils.get(guild.roles, name=config.STAFF_ROLE_NAME)
        if staff_role:
            overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)

        channel_name = f"ticket-{ticket_num:04d}-{interaction.user.name[:10].lower()}"
        channel = await guild.create_text_channel(
            name=channel_name,
            category=ticket_category,
            overwrites=overwrites,
            topic=f"Ticket #{ticket_num:04d} | {cat_info['label']} | Opened by {interaction.user}",
        )

        data["tickets"][str(channel.id)] = {
            "id": ticket_num,
            "channel_id": channel.id,
            "user_id": interaction.user.id,
            "category": category_key,
            "reason": reason,
            "status": "open",
            "claimed_by": None,
            "opened_at": datetime.datetime.utcnow().isoformat(),
            "last_activity": datetime.datetime.utcnow().isoformat(),
        }
        if user_id not in data["user_tickets"]:
            data["user_tickets"][user_id] = []
        data["user_tickets"][user_id].append(channel.id)
        save_data(data)

        embed = discord.Embed(
            title=f"{cat_info['emoji']} Ticket #{ticket_num:04d} — {cat_info['label']}",
            description=(
                f"Hello {interaction.user.mention}, welcome to your ticket!\n\n"
                f"**Category:** {cat_info['label']}\n"
                f"**Issue:**\n```{reason[:900]}```\n\n"
                f"A member of our staff will be with you shortly.\n"
                f"Use the buttons below to manage this ticket."
            ),
            color=cat_info["color"],
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_footer(text=f"Nova Ticket • #{ticket_num:04d}")
        embed.set_thumbnail(url=interaction.user.display_avatar.url)

        view = TicketControlView()
        mention_str = staff_role.mention if staff_role else ""
        await channel.send(content=f"{interaction.user.mention} {mention_str}", embed=embed, view=view)
        await interaction.followup.send(f"✅ Your ticket has been created: {channel.mention}", ephemeral=True)

        await self._log(guild, f"🎫 **Ticket #{ticket_num:04d}** opened by {interaction.user.mention} in {channel.mention} — Category: {cat_info['label']}")

    async def close_ticket(self, interaction: discord.Interaction):
        data = load_data()
        channel_id = str(interaction.channel_id)
        ticket = data["tickets"].get(channel_id)
        if not ticket:
            await interaction.response.send_message("❌ This is not a ticket channel.", ephemeral=True)
            return

        embed = discord.Embed(
            title="🔒 Close Ticket",
            description="Are you sure you want to close this ticket?\nA transcript will be saved automatically.",
            color=discord.Color.red(),
        )
        view = ConfirmCloseView()
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    async def finalize_close(self, interaction: discord.Interaction):
        await interaction.response.edit_message(content="⏳ Closing ticket and saving transcript...", view=None, embed=None)
        data = load_data()
        channel_id = str(interaction.channel_id)
        ticket = data["tickets"].get(channel_id)
        if not ticket:
            return

        ticket["status"] = "closed"
        ticket["closed_by"] = interaction.user.id
        ticket["closed_at"] = datetime.datetime.utcnow().isoformat()
        save_data(data)

        transcript = await self._generate_transcript(interaction.channel, ticket)
        await self._save_transcript(interaction.guild, ticket, transcript, interaction.user)

        cat_info = config.TICKET_CATEGORIES.get(ticket["category"], {"label": "Unknown", "emoji": "🎫"})
        embed = discord.Embed(
            title="🔒 Ticket Closed",
            description=(
                f"This ticket has been closed by {interaction.user.mention}.\n"
                f"The channel will be deleted in **5 seconds**."
            ),
            color=discord.Color.red(),
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_footer(text=f"Nova Ticket • #{ticket['id']:04d}")
        await interaction.channel.send(embed=embed)

        await self._log(
            interaction.guild,
            f"🔒 **Ticket #{ticket['id']:04d}** closed by {interaction.user.mention} — Category: {cat_info['label']}"
        )

        await self._send_rating_dm(interaction.guild, ticket)

        await asyncio.sleep(5)
        try:
            await interaction.channel.delete(reason=f"Ticket #{ticket['id']:04d} closed by {interaction.user}")
        except discord.NotFound:
            pass

    async def _generate_transcript(self, channel: discord.TextChannel, ticket: dict) -> str:
        lines = [
            f"═══════════════════════════════════════",
            f"  NOVA TICKET — TRANSCRIPT",
            f"  Ticket #{ticket['id']:04d}",
            f"  Category: {ticket.get('category', 'unknown').title()}",
            f"  Opened: {ticket.get('opened_at', 'unknown')}",
            f"  Closed: {datetime.datetime.utcnow().isoformat()}",
            f"═══════════════════════════════════════",
            "",
        ]
        try:
            async for msg in channel.history(limit=500, oldest_first=True):
                ts = msg.created_at.strftime("%Y-%m-%d %H:%M:%S")
                content = msg.content or "[embed/attachment]"
                lines.append(f"[{ts}] {msg.author} ({msg.author.id}): {content}")
                for embed in msg.embeds:
                    if embed.description:
                        lines.append(f"  [EMBED] {embed.description[:200]}")
        except Exception:
            pass
        lines.append("")
        lines.append("═══════════════════════════════════════")
        return "\n".join(lines)

    async def _save_transcript(self, guild: discord.Guild, ticket: dict, transcript: str, closed_by: discord.Member):
        transcript_channel = discord.utils.get(guild.text_channels, name=config.TRANSCRIPTS_CHANNEL_NAME)
        if not transcript_channel:
            return

        cat_info = config.TICKET_CATEGORIES.get(ticket["category"], {"label": "Unknown", "emoji": "🎫", "color": 0x5865F2})
        opener = guild.get_member(ticket["user_id"])
        opener_str = opener.mention if opener else f"<@{ticket['user_id']}>"

        embed = discord.Embed(
            title=f"📄 Transcript — Ticket #{ticket['id']:04d}",
            description=(
                f"**Category:** {cat_info['emoji']} {cat_info['label']}\n"
                f"**Opened by:** {opener_str}\n"
                f"**Closed by:** {closed_by.mention}\n"
                f"**Opened:** {ticket.get('opened_at', 'unknown')[:19].replace('T', ' ')}\n"
                f"**Closed:** {datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}"
            ),
            color=cat_info["color"],
            timestamp=datetime.datetime.utcnow(),
        )
        file = discord.File(
            fp=__import__("io").BytesIO(transcript.encode("utf-8")),
            filename=f"ticket-{ticket['id']:04d}-transcript.txt",
        )
        await transcript_channel.send(embed=embed, file=file)

        if opener:
            try:
                dm_embed = discord.Embed(
                    title=f"🔒 Your ticket #{ticket['id']:04d} has been closed",
                    description=(
                        f"**Server:** {guild.name}\n"
                        f"**Category:** {cat_info['emoji']} {cat_info['label']}\n"
                        f"**Closed by:** {closed_by}\n\n"
                        f"Your transcript is attached below."
                    ),
                    color=cat_info["color"],
                    timestamp=datetime.datetime.utcnow(),
                )
                dm_file = discord.File(
                    fp=__import__("io").BytesIO(transcript.encode("utf-8")),
                    filename=f"ticket-{ticket['id']:04d}-transcript.txt",
                )
                await opener.send(embed=dm_embed, file=dm_file)
            except discord.Forbidden:
                pass

    async def _send_rating_dm(self, guild: discord.Guild, ticket: dict):
        opener = guild.get_member(ticket["user_id"])
        if not opener:
            return
        cat_info = config.TICKET_CATEGORIES.get(ticket["category"], {"label": "Unknown", "emoji": "🎫", "color": 0x5865F2})
        embed = discord.Embed(
            title="⭐ How was your support experience?",
            description=(
                f"Your ticket **#{ticket['id']:04d}** ({cat_info['emoji']} {cat_info['label']}) has been closed.\n\n"
                f"We'd love to know how we did! Please rate your experience below.\n"
                f"Your feedback helps us improve our support quality."
            ),
            color=0x5865F2,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_footer(text=f"Nova Ticket • {guild.name} • Rating expires in 24h")
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        view = RatingView(ticket_id=ticket["id"], guild_id=guild.id)
        try:
            await opener.send(embed=embed, view=view)
        except discord.Forbidden:
            pass

    async def _log(self, guild: discord.Guild, message: str):
        log_channel = discord.utils.get(guild.text_channels, name=config.LOG_CHANNEL_NAME)
        if log_channel:
            embed = discord.Embed(description=message, color=0x5865F2, timestamp=datetime.datetime.utcnow())
            embed.set_footer(text="Nova Ticket Logs")
            await log_channel.send(embed=embed)

    @tasks.loop(hours=1)
    async def auto_close_check(self):
        data = load_data()
        now = datetime.datetime.utcnow()
        for channel_id, ticket in list(data["tickets"].items()):
            if ticket.get("status") != "open":
                continue
            last = datetime.datetime.fromisoformat(ticket.get("last_activity", ticket.get("opened_at", now.isoformat())))
            hours_idle = (now - last).total_seconds() / 3600
            if hours_idle >= config.AUTO_CLOSE_HOURS:
                for guild in self.bot.guilds:
                    channel = guild.get_channel(int(channel_id))
                    if channel:
                        ticket["status"] = "auto-closed"
                        ticket["closed_at"] = now.isoformat()
                        save_data(data)
                        embed = discord.Embed(
                            title="⏰ Ticket Auto-Closed",
                            description=f"This ticket was automatically closed after {config.AUTO_CLOSE_HOURS} hours of inactivity.",
                            color=discord.Color.orange(),
                        )
                        try:
                            await channel.send(embed=embed)
                            await asyncio.sleep(10)
                            await channel.delete(reason="Auto-closed due to inactivity")
                        except Exception:
                            pass

    @auto_close_check.before_loop
    async def before_auto_close(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        data = load_data()
        channel_id = str(message.channel.id)
        if channel_id in data["tickets"] and data["tickets"][channel_id].get("status") == "open":
            data["tickets"][channel_id]["last_activity"] = datetime.datetime.utcnow().isoformat()
            save_data(data)

    @commands.hybrid_command(name="ticket", description="Open a support ticket")
    async def ticket_command(self, ctx):
        data = load_data()
        blacklist = data.get("blacklist", {}).get(str(ctx.guild.id), [])
        if ctx.author.id in blacklist:
            entry = next((e for e in data.get("blacklist_log", []) if e["user_id"] == ctx.author.id and e["guild_id"] == ctx.guild.id), {})
            reason = entry.get("reason", "No reason provided.")
            embed = discord.Embed(
                title="🚫 You are blacklisted",
                description=f"You have been blocked from opening tickets.\n\n**Reason:** {reason}",
                color=discord.Color.red(),
            )
            await ctx.send(embed=embed, ephemeral=True, delete_after=10)
            return
        view = TicketCategoryView()
        embed = discord.Embed(
            title="🎫 Open a Ticket",
            description="Select a category below to open a support ticket.",
            color=0x5865F2,
        )
        await ctx.send(embed=embed, view=view)
        try:
            await ctx.message.delete()
        except Exception:
            pass

    @commands.hybrid_command(name="close", description="Close the current ticket")
    async def close_command(self, ctx):
        data = load_data()
        channel_id = str(ctx.channel.id)
        ticket = data["tickets"].get(channel_id)
        if not ticket:
            await ctx.send("❌ This is not a ticket channel.", delete_after=5)
            return
        is_owner = ticket["user_id"] == ctx.author.id
        staff = ctx.author.guild_permissions.administrator or discord.utils.get(ctx.guild.roles, name=config.STAFF_ROLE_NAME) in ctx.author.roles
        if not (is_owner or staff):
            await ctx.send("❌ You cannot close this ticket.", delete_after=5)
            return
        embed = discord.Embed(
            title="🔒 Close Ticket",
            description="Are you sure you want to close this ticket?\nA transcript will be saved automatically.",
            color=discord.Color.red(),
        )
        view = ConfirmCloseView()
        msg = await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="add", description="Add a member to the current ticket")
    @commands.has_permissions(manage_channels=True)
    async def add_member(self, ctx, member: discord.Member):
        data = load_data()
        if str(ctx.channel.id) not in data["tickets"]:
            await ctx.send("❌ This is not a ticket channel.", delete_after=5)
            return
        await ctx.channel.set_permissions(member, view_channel=True, send_messages=True)
        embed = discord.Embed(description=f"➕ **{member.mention}** added to the ticket.", color=0x57F287)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="remove", description="Remove a member from the current ticket")
    @commands.has_permissions(manage_channels=True)
    async def remove_member(self, ctx, member: discord.Member):
        data = load_data()
        if str(ctx.channel.id) not in data["tickets"]:
            await ctx.send("❌ This is not a ticket channel.", delete_after=5)
            return
        ticket = data["tickets"][str(ctx.channel.id)]
        if member.id == ticket["user_id"]:
            await ctx.send("❌ Cannot remove the ticket owner.", delete_after=5)
            return
        await ctx.channel.set_permissions(member, overwrite=None)
        embed = discord.Embed(description=f"➖ **{member.mention}** removed from the ticket.", color=discord.Color.red())
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="claim", description="Claim a ticket as the assigned staff member")
    async def claim_command(self, ctx):
        staff = ctx.author.guild_permissions.administrator or discord.utils.get(ctx.guild.roles, name=config.STAFF_ROLE_NAME) in ctx.author.roles
        if not staff:
            await ctx.send("❌ Only staff can claim tickets.", delete_after=5)
            return
        data = load_data()
        channel_id = str(ctx.channel.id)
        if channel_id not in data["tickets"]:
            await ctx.send("❌ This is not a ticket channel.", delete_after=5)
            return
        data["tickets"][channel_id]["claimed_by"] = ctx.author.id
        save_data(data)
        embed = discord.Embed(description=f"✋ **{ctx.author.mention}** has claimed this ticket.", color=discord.Color.green())
        await ctx.send(embed=embed)

    @commands.command(name="rename")
    @commands.has_permissions(manage_channels=True)
    async def rename_ticket(self, ctx, *, new_name: str):
        data = load_data()
        if str(ctx.channel.id) not in data["tickets"]:
            await ctx.send("❌ This is not a ticket channel.", delete_after=5)
            return
        await ctx.channel.edit(name=new_name[:100])
        await ctx.send(f"✅ Channel renamed to `{new_name[:100]}`", delete_after=5)


async def setup(bot):
    await bot.add_cog(Tickets(bot))
    bot.add_view(PanelView())
    bot.add_view(TicketControlView())
