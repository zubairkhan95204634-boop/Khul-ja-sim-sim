import discord
from discord.ext import commands, tasks
import asyncio
import datetime
import json
import os
import random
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


def parse_duration(raw: str) -> int:
    raw = raw.strip().lower()
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    if raw[-1] in units:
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
        return f"{d} day{'s' if d != 1 else ''}"
    elif seconds >= 3600:
        h = seconds // 3600
        return f"{h} hour{'s' if h != 1 else ''}"
    elif seconds >= 60:
        m = seconds // 60
        return f"{m} minute{'s' if m != 1 else ''}"
    return f"{seconds} second{'s' if seconds != 1 else ''}"


def time_remaining(end_ts: float) -> str:
    remaining = max(0, int(end_ts - datetime.datetime.utcnow().timestamp()))
    return format_duration(remaining)


def build_giveaway_embed(giveaway: dict, ended: bool = False) -> discord.Embed:
    prize = giveaway["prize"]
    winners = giveaway["winners"]
    end_ts = giveaway["end_ts"]
    entries = len(giveaway.get("entries", []))
    host_id = giveaway["host_id"]
    winners_all = giveaway.get("winners_all", False)

    if ended:
        winner_ids = giveaway.get("winner_ids", [])
        if winners_all:
            desc_winners = f"🎉 **All {entries} entrant(s) won!**"
        elif winner_ids:
            desc_winners = "🎉 **Winner(s):** " + ", ".join(f"<@{w}>" for w in winner_ids)
        else:
            desc_winners = "😔 No valid entries — no winner."

        embed = discord.Embed(
            title=f"🎊 GIVEAWAY ENDED — {prize}",
            description=(
                f"{desc_winners}\n\n"
                f"**Hosted by:** <@{host_id}>\n"
                f"**Total entries:** {entries}"
            ),
            color=0xEB459E,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_footer(text="Giveaway ended")
    else:
        winner_label = "ALL entrants" if winners_all else f"{winners} winner{'s' if winners != 1 else ''}"
        embed = discord.Embed(
            title=f"🎉 GIVEAWAY — {prize}",
            description=(
                f"Click the 🎉 button below to enter!\n\n"
                f"**Prize:** {prize}\n"
                f"**Winners:** {winner_label}\n"
                f"**Ends in:** {time_remaining(end_ts)}\n"
                f"**Hosted by:** <@{host_id}>\n"
                f"**Entries:** {entries}"
            ),
            color=0xEB459E,
            timestamp=datetime.datetime.fromtimestamp(end_ts),
        )
        embed.set_footer(text="🎉 Click the button to enter! • Ends at")
    return embed


class GiveawayEntryView(discord.ui.View):
    def __init__(self, giveaway_id: str):
        super().__init__(timeout=None)
        self.giveaway_id = giveaway_id

    @discord.ui.button(label="Enter Giveaway", style=discord.ButtonStyle.primary, emoji="🎉", custom_id="giveaway:enter")
    async def enter(self, interaction: discord.Interaction, button: discord.ui.Button):
        data = load_data()
        giveaway = data.get("giveaways", {}).get(self.giveaway_id)
        if not giveaway:
            await interaction.response.send_message("❌ This giveaway no longer exists.", ephemeral=True)
            return
        if giveaway.get("ended"):
            await interaction.response.send_message("❌ This giveaway has already ended.", ephemeral=True)
            return
        user_id = interaction.user.id
        entries = giveaway.setdefault("entries", [])
        if user_id in entries:
            entries.remove(user_id)
            save_data(data)
            await interaction.response.send_message("✅ You have **left** the giveaway.", ephemeral=True)
        else:
            entries.append(user_id)
            save_data(data)
            await interaction.response.send_message("🎉 You have **entered** the giveaway! Good luck!", ephemeral=True)

        channel = interaction.channel
        try:
            msg = await channel.fetch_message(int(self.giveaway_id))
            embed = build_giveaway_embed(giveaway)
            await msg.edit(embed=embed)
        except Exception:
            pass


class GiveawaySetupModal(discord.ui.Modal, title="Create a Giveaway"):
    prize = discord.ui.TextInput(label="Prize", placeholder="e.g. Nitro, $10 Gift Card, Custom Role...", max_length=100)
    duration = discord.ui.TextInput(label="Duration", placeholder="e.g. 10m, 2h, 1d, 30s", max_length=10)
    winners = discord.ui.TextInput(
        label="Number of Winners (type 'all' for everyone)",
        placeholder="e.g. 1, 3, all",
        max_length=10,
        default="1",
    )
    requirement = discord.ui.TextInput(
        label="Entry Requirement (optional)",
        placeholder="e.g. Must be a member for 7+ days",
        required=False,
        max_length=200,
    )

    async def on_submit(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("Giveaway")
        if cog:
            await cog.create_giveaway(
                interaction,
                prize=self.prize.value.strip(),
                duration_raw=self.duration.value.strip(),
                winners_raw=self.winners.value.strip(),
                requirement=self.requirement.value.strip() or None,
            )


class Giveaway(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.giveaway_check.start()

    def cog_unload(self):
        self.giveaway_check.cancel()

    async def create_giveaway(self, interaction: discord.Interaction, prize: str, duration_raw: str, winners_raw: str, requirement=None):
        seconds = parse_duration(duration_raw)
        if seconds <= 0:
            await interaction.response.send_message(
                "❌ Invalid duration. Use formats like `10m`, `2h`, `1d`, `30s`.", ephemeral=True
            )
            return

        winners_all = winners_raw.lower() == "all"
        if winners_all:
            winner_count = 0
        else:
            try:
                winner_count = max(1, int(winners_raw))
            except ValueError:
                await interaction.response.send_message("❌ Winners must be a number or `all`.", ephemeral=True)
                return

        end_ts = (datetime.datetime.utcnow() + datetime.timedelta(seconds=seconds)).timestamp()
        giveaway = {
            "prize": prize,
            "winners": winner_count,
            "winners_all": winners_all,
            "end_ts": end_ts,
            "host_id": interaction.user.id,
            "guild_id": interaction.guild_id,
            "channel_id": interaction.channel_id,
            "entries": [],
            "ended": False,
            "requirement": requirement,
            "winner_ids": [],
        }

        embed = build_giveaway_embed(giveaway)
        winner_label = "ALL entrants" if winners_all else f"{winner_count} winner{'s' if winner_count != 1 else ''}"
        req_str = f"\n**Requirement:** {requirement}" if requirement else ""
        embed.description += req_str

        await interaction.response.send_message(
            f"✅ Giveaway for **{prize}** created! Ends in **{format_duration(seconds)}**.", ephemeral=True
        )

        msg = await interaction.channel.send(content="🎉 **GIVEAWAY** 🎉", embed=embed)
        giveaway_id = str(msg.id)
        giveaway["message_id"] = msg.id

        view = GiveawayEntryView(giveaway_id)
        await msg.edit(view=view)

        data = load_data()
        if "giveaways" not in data:
            data["giveaways"] = {}
        data["giveaways"][giveaway_id] = giveaway
        save_data(data)

    async def end_giveaway(self, giveaway_id: str, giveaway: dict, guild: discord.Guild):
        if giveaway.get("ended"):
            return
        giveaway["ended"] = True
        entries = giveaway.get("entries", [])

        if giveaway.get("winners_all"):
            winner_ids = entries[:]
        else:
            count = giveaway.get("winners", 1)
            valid = [uid for uid in entries if guild.get_member(uid)]
            winner_ids = random.sample(valid, min(count, len(valid))) if valid else []

        giveaway["winner_ids"] = winner_ids

        data = load_data()
        if "giveaways" in data and giveaway_id in data["giveaways"]:
            data["giveaways"][giveaway_id] = giveaway
            save_data(data)

        channel = guild.get_channel(giveaway["channel_id"])
        if not channel:
            return
        try:
            msg = await channel.fetch_message(int(giveaway_id))
            embed = build_giveaway_embed(giveaway, ended=True)
            await msg.edit(content="🎊 **GIVEAWAY ENDED**", embed=embed, view=None)
        except Exception:
            pass

        if giveaway.get("winners_all"):
            if entries:
                winner_mentions = ", ".join(f"<@{w}>" for w in entries[:20])
                suffix = f" and {len(entries) - 20} more!" if len(entries) > 20 else ""
                await channel.send(
                    f"🎉 **ALL {len(entries)} entrant(s) won** the giveaway for **{giveaway['prize']}**!\n"
                    f"{winner_mentions}{suffix}"
                )
            else:
                await channel.send(f"😔 No one entered the giveaway for **{giveaway['prize']}**.")
        elif winner_ids:
            mentions = " ".join(f"<@{w}>" for w in winner_ids)
            await channel.send(
                f"🎉 Congratulations {mentions}! You won **{giveaway['prize']}**!\n"
                f"> Hosted by <@{giveaway['host_id']}>"
            )
        else:
            await channel.send(f"😔 No valid entries for **{giveaway['prize']}** — no winner selected.")

    @tasks.loop(seconds=15)
    async def giveaway_check(self):
        data = load_data()
        now = datetime.datetime.utcnow().timestamp()
        for gid, giveaway in list(data.get("giveaways", {}).items()):
            if giveaway.get("ended"):
                continue
            if now >= giveaway.get("end_ts", 0):
                guild = self.bot.get_guild(giveaway["guild_id"])
                if guild:
                    await self.end_giveaway(gid, giveaway, guild)

    @giveaway_check.before_loop
    async def before_check(self):
        await self.bot.wait_until_ready()

    @commands.hybrid_command(name="gcreate", description="Create a giveaway via a setup form")
    @commands.has_permissions(manage_guild=True)
    async def gcreate(self, ctx):
        if not ctx.interaction:
            try:
                await ctx.message.delete()
            except Exception:
                pass
        embed = discord.Embed(
            title="🎉 Create a Giveaway",
            description="Click the button below to set up your giveaway.",
            color=0xEB459E,
        )
        view = discord.ui.View()
        btn = discord.ui.Button(label="Set Up Giveaway", style=discord.ButtonStyle.primary, emoji="🎉")
        async def btn_callback(interaction: discord.Interaction):
            if interaction.user != ctx.author:
                await interaction.response.send_message("❌ Only the command invoker can do this.", ephemeral=True)
                return
            await interaction.response.send_modal(GiveawaySetupModal())
        btn.callback = btn_callback
        view.add_item(btn)
        msg = await ctx.send(embed=embed, view=view)
        await asyncio.sleep(120)
        try:
            await msg.delete()
        except Exception:
            pass

    @commands.hybrid_command(name="gquick", description="Start a quick giveaway (e.g. /gquick 10m 1 Nitro)")
    @commands.has_permissions(manage_guild=True)
    async def gquick(self, ctx, duration: str, winners: str, *, prize: str):
        """Quick giveaway: !gquick 10m 1 Nitro  OR  !gquick 1h all Server Boost"""
        seconds = parse_duration(duration)
        if seconds <= 0:
            await ctx.send("❌ Invalid duration. Use formats like `10m`, `2h`, `1d`.", delete_after=5)
            return
        winners_all = winners.lower() == "all"
        if not winners_all:
            try:
                winner_count = max(1, int(winners))
            except ValueError:
                await ctx.send("❌ Winners must be a number or `all`.", delete_after=5)
                return
        else:
            winner_count = 0

        end_ts = (datetime.datetime.utcnow() + datetime.timedelta(seconds=seconds)).timestamp()
        giveaway = {
            "prize": prize,
            "winners": winner_count,
            "winners_all": winners_all,
            "end_ts": end_ts,
            "host_id": ctx.author.id,
            "guild_id": ctx.guild.id,
            "channel_id": ctx.channel.id,
            "entries": [],
            "ended": False,
            "requirement": None,
            "winner_ids": [],
        }
        embed = build_giveaway_embed(giveaway)
        msg = await ctx.send(content="🎉 **GIVEAWAY** 🎉", embed=embed)
        giveaway_id = str(msg.id)
        giveaway["message_id"] = msg.id
        view = GiveawayEntryView(giveaway_id)
        await msg.edit(view=view)
        data = load_data()
        if "giveaways" not in data:
            data["giveaways"] = {}
        data["giveaways"][giveaway_id] = giveaway
        save_data(data)
        try:
            await ctx.message.delete()
        except Exception:
            pass

    @commands.hybrid_command(name="gend", description="End a giveaway early")
    @commands.has_permissions(manage_guild=True)
    async def gend(self, ctx, message_id: str):
        data = load_data()
        gid = str(message_id)
        giveaway = data.get("giveaways", {}).get(gid)
        if not giveaway:
            await ctx.send("❌ Giveaway not found.", delete_after=5)
            return
        if giveaway.get("ended"):
            await ctx.send("❌ This giveaway has already ended.", delete_after=5)
            return
        await self.end_giveaway(gid, giveaway, ctx.guild)
        await ctx.send(f"✅ Giveaway for **{giveaway['prize']}** ended.", delete_after=5)

    @commands.hybrid_command(name="greroll", description="Reroll a giveaway winner")
    @commands.has_permissions(manage_guild=True)
    async def greroll(self, ctx, message_id: str, count: int = 1):
        data = load_data()
        gid = str(message_id)
        giveaway = data.get("giveaways", {}).get(gid)
        if not giveaway:
            await ctx.send("❌ Giveaway not found.", delete_after=5)
            return
        if not giveaway.get("ended"):
            await ctx.send("❌ This giveaway hasn't ended yet. Use `!gend` first.", delete_after=5)
            return
        entries = giveaway.get("entries", [])
        valid = [uid for uid in entries if ctx.guild.get_member(uid)]
        if not valid:
            await ctx.send("😔 No valid entries to reroll.", delete_after=5)
            return
        new_winners = random.sample(valid, min(count, len(valid)))
        giveaway["winner_ids"] = new_winners
        data["giveaways"][gid] = giveaway
        save_data(data)
        mentions = " ".join(f"<@{w}>" for w in new_winners)
        await ctx.send(
            f"🎲 **Reroll!** New winner{'s' if len(new_winners) > 1 else ''}: {mentions}\n"
            f"Congratulations on winning **{giveaway['prize']}**!"
        )

    @commands.hybrid_command(name="glist", description="List all active giveaways")
    @commands.has_permissions(manage_guild=True)
    async def glist(self, ctx):
        data = load_data()
        giveaways = {
            gid: g for gid, g in data.get("giveaways", {}).items()
            if g.get("guild_id") == ctx.guild.id and not g.get("ended")
        }
        if not giveaways:
            await ctx.send("✅ No active giveaways.", delete_after=10)
            return
        lines = []
        for gid, g in giveaways.items():
            winner_label = "All" if g.get("winners_all") else str(g["winners"])
            lines.append(
                f"**{g['prize']}** — {winner_label} winner(s) — ends in {time_remaining(g['end_ts'])} "
                f"— {len(g.get('entries', []))} entries — [Jump](https://discord.com/channels/{g['guild_id']}/{g['channel_id']}/{gid})"
            )
        embed = discord.Embed(
            title=f"🎉 Active Giveaways ({len(giveaways)})",
            description="\n".join(lines),
            color=0xEB459E,
            timestamp=datetime.datetime.utcnow(),
        )
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="gdelete", description="Delete a giveaway")
    @commands.has_permissions(manage_guild=True)
    async def gdelete(self, ctx, message_id: str):
        data = load_data()
        gid = str(message_id)
        if gid not in data.get("giveaways", {}):
            await ctx.send("❌ Giveaway not found.", delete_after=5)
            return
        del data["giveaways"][gid]
        save_data(data)
        channel = data.get("giveaways", {})
        try:
            msg = await ctx.channel.fetch_message(message_id)
            await msg.delete()
        except Exception:
            pass
        await ctx.send("🗑️ Giveaway deleted.", delete_after=5)


async def setup(bot):
    await bot.add_cog(Giveaway(bot))
