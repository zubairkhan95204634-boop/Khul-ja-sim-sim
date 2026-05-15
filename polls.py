import discord
from discord.ext import commands
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "tickets.json")

OPTION_EMOJIS = ["🇦", "🇧", "🇨", "🇩", "🇪", "🇫", "🇬", "🇭", "🇮", "🇯"]
OPTION_COLORS = [0x5865F2, 0x57F287, 0xFEE75C, 0xEB459E, 0xED4245, 0x9B59B6, 0xE67E22, 0x1ABC9C, 0xE91E63, 0x607D8B]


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


def build_poll_embed(poll: dict, ended: bool = False) -> discord.Embed:
    question = poll["question"]
    options = poll["options"]
    votes = poll.get("votes", {})
    total = sum(len(v) for v in votes.values())
    is_yesno = poll.get("yesno", False)
    anonymous = poll.get("anonymous", False)
    host_id = poll["host_id"]

    color = 0xEB459E if ended else 0x5865F2
    title = f"📊 {'[ENDED] ' if ended else ''}Poll: {question}"

    lines = []
    for i, opt in enumerate(options):
        key = str(i)
        count = len(votes.get(key, []))
        pct = round((count / total) * 100) if total > 0 else 0
        filled = round(pct / 10)
        bar = "█" * filled + "░" * (10 - filled)
        emoji = "✅" if opt == "Yes" and is_yesno else ("❌" if opt == "No" and is_yesno else OPTION_EMOJIS[i])
        lines.append(f"{emoji} **{opt}**\n`{bar}` {count} vote{'s' if count != 1 else ''} ({pct}%)")

    description = "\n\n".join(lines)
    if not ended:
        description += f"\n\n*{'Anonymous voting' if anonymous else 'Click a button to vote — you can change your vote anytime'}*"

    embed = discord.Embed(title=title, description=description, color=color, timestamp=datetime.datetime.utcnow())
    embed.set_footer(text=f"{'Poll ended' if ended else 'Nova Polls'} • Hosted by {poll.get('host_name', 'Unknown')} • {total} total vote{'s' if total != 1 else ''}")
    return embed


class PollView(discord.ui.View):
    def __init__(self, poll_id: str, options: list, yesno: bool = False):
        super().__init__(timeout=None)
        self.poll_id = poll_id

        for i, opt in enumerate(options):
            if yesno:
                emoji = "✅" if opt == "Yes" else "❌"
                style = discord.ButtonStyle.success if opt == "Yes" else discord.ButtonStyle.danger
            else:
                emoji = OPTION_EMOJIS[i]
                style = discord.ButtonStyle.secondary

            btn = discord.ui.Button(
                label=opt[:80],
                emoji=emoji,
                style=style,
                custom_id=f"poll:{poll_id}:{i}",
                row=i // 4,
            )
            btn.callback = self._make_callback(i, opt)
            self.add_item(btn)

    def _make_callback(self, index: int, label: str):
        async def callback(interaction: discord.Interaction):
            data = load_data()
            poll = data.get("polls", {}).get(self.poll_id)
            if not poll:
                await interaction.response.send_message("❌ Poll not found.", ephemeral=True)
                return
            if poll.get("ended"):
                await interaction.response.send_message("❌ This poll has ended.", ephemeral=True)
                return

            user_id = interaction.user.id
            key = str(index)
            votes = poll.setdefault("votes", {str(i): [] for i in range(len(poll["options"]))})

            already_voted_key = None
            for k, voters in votes.items():
                if user_id in voters:
                    already_voted_key = k
                    break

            if already_voted_key == key:
                votes[key].remove(user_id)
                save_data(data)
                await interaction.response.send_message(f"✅ Removed your vote from **{label}**.", ephemeral=True)
            else:
                if already_voted_key is not None:
                    votes[already_voted_key].remove(user_id)
                votes[key].append(user_id)
                save_data(data)
                await interaction.response.send_message(f"✅ Voted for **{label}**!", ephemeral=True)

            try:
                embed = build_poll_embed(poll)
                await interaction.message.edit(embed=embed)
            except Exception:
                pass

        return callback


class PollSetupModal(discord.ui.Modal, title="Create a Poll"):
    question = discord.ui.TextInput(label="Question", placeholder="What do you want to ask?", max_length=200)
    options_input = discord.ui.TextInput(
        label="Options (one per line, max 10)",
        placeholder="Option 1\nOption 2\nOption 3",
        style=discord.TextStyle.paragraph,
        max_length=800,
    )
    anonymous = discord.ui.TextInput(
        label="Anonymous voting? (yes/no)",
        placeholder="no",
        default="no",
        max_length=3,
        required=False,
    )

    async def on_submit(self, interaction: discord.Interaction):
        options = [o.strip() for o in self.options_input.value.strip().splitlines() if o.strip()]
        if len(options) < 2:
            await interaction.response.send_message("❌ You need at least 2 options.", ephemeral=True)
            return
        if len(options) > 10:
            await interaction.response.send_message("❌ Maximum 10 options allowed.", ephemeral=True)
            return
        anon = self.anonymous.value.strip().lower() in ("yes", "y", "true")
        cog = interaction.client.get_cog("Polls")
        if cog:
            await cog.post_poll(
                interaction,
                question=self.question.value.strip(),
                options=options,
                anonymous=anon,
                yesno=False,
            )


class Polls(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def post_poll(self, interaction: discord.Interaction, question: str, options: list, anonymous: bool, yesno: bool):
        poll_data = {
            "question": question,
            "options": options,
            "votes": {str(i): [] for i in range(len(options))},
            "host_id": interaction.user.id,
            "host_name": str(interaction.user),
            "anonymous": anonymous,
            "yesno": yesno,
            "ended": False,
            "guild_id": interaction.guild_id,
            "channel_id": interaction.channel_id,
            "created_at": datetime.datetime.utcnow().isoformat(),
        }

        embed = build_poll_embed(poll_data)
        await interaction.response.send_message("✅ Poll created!", ephemeral=True)
        msg = await interaction.channel.send(embed=embed)

        poll_id = str(msg.id)
        poll_data["message_id"] = msg.id
        view = PollView(poll_id=poll_id, options=options, yesno=yesno)
        await msg.edit(view=view)

        data = load_data()
        if "polls" not in data:
            data["polls"] = {}
        data["polls"][poll_id] = poll_data
        save_data(data)

    @commands.hybrid_command(name="poll", description="Create a multi-option poll via a popup form")
    @commands.has_permissions(manage_messages=True)
    async def poll(self, ctx):
        """Create a multi-option poll via a popup form."""
        class TriggerView(discord.ui.View):
            def __init__(self_inner):
                super().__init__(timeout=60)

            @discord.ui.button(label="Create Poll", style=discord.ButtonStyle.primary, emoji="📊")
            async def trigger(self_inner, interaction: discord.Interaction, button: discord.ui.Button):
                if interaction.user != ctx.author:
                    await interaction.response.send_message("❌ Only the command invoker can do this.", ephemeral=True)
                    return
                await interaction.response.send_modal(PollSetupModal())

        embed = discord.Embed(
            title="📊 Create a Poll",
            description="Click below to set up your poll with custom options.",
            color=0x5865F2,
        )
        msg = await ctx.send(embed=embed, view=TriggerView())
        try:
            await ctx.message.delete()
        except Exception:
            pass
        import asyncio
        await asyncio.sleep(60)
        try:
            await msg.delete()
        except Exception:
            pass

    @commands.hybrid_command(name="quickpoll", description="Create a quick Yes/No poll")
    @commands.has_permissions(manage_messages=True)
    async def quickpoll(self, ctx, *, question: str):
        """Create a quick Yes/No poll: $quickpoll Is this awesome?"""
        options = ["Yes", "No"]
        poll_data = {
            "question": question,
            "options": options,
            "votes": {"0": [], "1": []},
            "host_id": ctx.author.id,
            "host_name": str(ctx.author),
            "anonymous": False,
            "yesno": True,
            "ended": False,
            "guild_id": ctx.guild.id,
            "channel_id": ctx.channel.id,
            "created_at": datetime.datetime.utcnow().isoformat(),
        }
        embed = build_poll_embed(poll_data)
        msg = await ctx.send(embed=embed)
        poll_id = str(msg.id)
        poll_data["message_id"] = msg.id
        view = PollView(poll_id=poll_id, options=options, yesno=True)
        await msg.edit(view=view)
        data = load_data()
        if "polls" not in data:
            data["polls"] = {}
        data["polls"][poll_id] = poll_data
        save_data(data)
        try:
            await ctx.message.delete()
        except Exception:
            pass

    @commands.hybrid_command(name="pollend", description="End a poll and show the winner")
    @commands.has_permissions(manage_messages=True)
    async def pollend(self, ctx, message_id: str):
        """End a poll and show final results."""
        data = load_data()
        pid = str(message_id)
        poll = data.get("polls", {}).get(pid)
        if not poll:
            await ctx.send("❌ Poll not found.", delete_after=5)
            return
        if poll.get("ended"):
            await ctx.send("❌ This poll has already ended.", delete_after=5)
            return
        poll["ended"] = True
        data["polls"][pid] = poll
        save_data(data)
        try:
            channel = ctx.guild.get_channel(poll["channel_id"])
            msg = await channel.fetch_message(message_id)
            embed = build_poll_embed(poll, ended=True)
            await msg.edit(embed=embed, view=None)
        except Exception:
            pass
        votes = poll.get("votes", {})
        total = sum(len(v) for v in votes.values())
        if total == 0:
            winner_str = "No votes were cast."
        else:
            winner_idx = max(votes, key=lambda k: len(votes[k]))
            winner_opt = poll["options"][int(winner_idx)]
            winner_count = len(votes[winner_idx])
            winner_str = f"🏆 **{winner_opt}** won with **{winner_count}** vote{'s' if winner_count != 1 else ''} out of {total}!"
        embed = discord.Embed(
            title=f"📊 Poll Ended: {poll['question']}",
            description=winner_str,
            color=0xEB459E,
            timestamp=datetime.datetime.utcnow(),
        )
        await ctx.send(embed=embed)
        try:
            await ctx.message.delete()
        except Exception:
            pass

    @commands.hybrid_command(name="pollresults", description="View current results of a poll")
    async def pollresults(self, ctx, message_id: str):
        """View current results of a poll."""
        data = load_data()
        pid = str(message_id)
        poll = data.get("polls", {}).get(pid)
        if not poll:
            await ctx.send("❌ Poll not found.", delete_after=5)
            return
        embed = build_poll_embed(poll, ended=poll.get("ended", False))
        embed.title = f"📊 Results: {poll['question']}"
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Polls(bot))
