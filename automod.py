import discord
from discord.ext import commands
from discord import app_commands
import datetime
import json
import os
import sys
import re
import asyncio
from collections import defaultdict, deque

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import config

DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "tickets.json")

INVITE_PATTERN = re.compile(r"(discord\.gg|discord\.com/invite|discordapp\.com/invite)/[\w-]+", re.IGNORECASE)
DEFAULT_BAD_WORDS = ["spam", "scam"]

RULES = {
    "antispam": "Anti-Spam (rate limit messages)",
    "antiinvite": "Anti-Invite (block Discord invite links)",
    "anticaps": "Anti-Caps (block excessive capitalization)",
    "antimention": "Anti-Mention (block mass mentions)",
    "badwords": "Bad Words Filter",
    "antiduplicate": "Anti-Duplicate (block repeated messages)",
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


def get_automod_config(guild_id: int) -> dict:
    data = load_data()
    return data.get("automod", {}).get(str(guild_id), {
        "antispam": True,
        "antiinvite": True,
        "anticaps": False,
        "antimention": True,
        "badwords": False,
        "antiduplicate": False,
        "spam_count": 5,
        "spam_seconds": 5,
        "caps_threshold": 70,
        "mention_limit": 5,
        "bad_words": DEFAULT_BAD_WORDS[:],
        "ignored_channels": [],
        "ignored_roles": [],
    })


def save_automod_config(guild_id: int, cfg: dict):
    data = load_data()
    if "automod" not in data:
        data["automod"] = {}
    data["automod"][str(guild_id)] = cfg
    save_data(data)


class AutoMod(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._spam_tracker: dict[int, dict[int, deque]] = defaultdict(lambda: defaultdict(deque))
        self._last_message: dict[int, dict[int, str]] = defaultdict(dict)

    async def _delete_and_warn(self, message: discord.Message, rule: str, reason: str):
        try:
            await message.delete()
        except Exception:
            pass
        warn_embed = discord.Embed(
            description=f"⚠️ {message.author.mention}, your message was removed — **{reason}**",
            color=0xFEE75C,
        )
        warn_embed.set_footer(text="Nova AutoMod")
        try:
            msg = await message.channel.send(embed=warn_embed)
            await asyncio.sleep(5)
            await msg.delete()
        except Exception:
            pass
        await self._log_automod(message.guild, message.author, rule, reason, message.content[:200])

    async def _log_automod(self, guild: discord.Guild, member: discord.Member, rule: str, reason: str, content: str):
        log_channel = discord.utils.get(guild.text_channels, name="mod-logs")
        if not log_channel:
            return
        embed = discord.Embed(
            title=f"🤖 AutoMod — {rule}",
            color=0xFEE75C,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.add_field(name="Member", value=f"{member.mention} (`{member}`)", inline=True)
        embed.add_field(name="Rule", value=reason, inline=True)
        embed.add_field(name="Message", value=f"```{content[:300]}```", inline=False)
        embed.set_footer(text="Nova AutoMod")
        await log_channel.send(embed=embed)

    def _is_ignored(self, message: discord.Message, cfg: dict) -> bool:
        if message.channel.id in cfg.get("ignored_channels", []):
            return True
        if message.author.guild_permissions.administrator:
            return True
        staff_role = discord.utils.get(message.guild.roles, name=config.STAFF_ROLE_NAME)
        if staff_role and staff_role in message.author.roles:
            return True
        user_role_ids = [r.id for r in message.author.roles]
        if any(rid in cfg.get("ignored_roles", []) for rid in user_role_ids):
            return True
        return False

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        cfg = get_automod_config(message.guild.id)
        if self._is_ignored(message, cfg):
            return

        content = message.content

        if cfg.get("antispam"):
            now = datetime.datetime.utcnow().timestamp()
            count = cfg.get("spam_count", 5)
            window = cfg.get("spam_seconds", 5)
            tracker = self._spam_tracker[message.guild.id][message.author.id]
            tracker.append(now)
            while tracker and now - tracker[0] > window:
                tracker.popleft()
            if len(tracker) >= count:
                tracker.clear()
                await self._delete_and_warn(message, "Anti-Spam", f"Sending too many messages ({count} in {window}s)")
                return

        if cfg.get("antiinvite") and INVITE_PATTERN.search(content):
            await self._delete_and_warn(message, "Anti-Invite", "Discord invite links are not allowed")
            return

        if cfg.get("anticaps") and len(content) > 10:
            letters = [c for c in content if c.isalpha()]
            if letters:
                caps_pct = sum(1 for c in letters if c.isupper()) / len(letters) * 100
                threshold = cfg.get("caps_threshold", 70)
                if caps_pct >= threshold:
                    await self._delete_and_warn(message, "Anti-Caps", f"Excessive caps ({int(caps_pct)}% — limit {threshold}%)")
                    return

        if cfg.get("antimention"):
            limit = cfg.get("mention_limit", 5)
            total_mentions = len(message.mentions) + len(message.role_mentions)
            if message.mention_everyone or total_mentions >= limit:
                await self._delete_and_warn(message, "Anti-Mention", f"Too many mentions ({total_mentions} — limit {limit})")
                return

        if cfg.get("badwords") and content:
            bad_words = cfg.get("bad_words", [])
            lower = content.lower()
            for word in bad_words:
                if re.search(rf"\b{re.escape(word.lower())}\b", lower):
                    await self._delete_and_warn(message, "Bad Words", f"Message contained a filtered word")
                    return

        if cfg.get("antiduplicate") and content:
            last = self._last_message[message.guild.id].get(message.author.id, "")
            if content == last and len(content) > 5:
                await self._delete_and_warn(message, "Anti-Duplicate", "Repeated messages are not allowed")
                return
            self._last_message[message.guild.id][message.author.id] = content

    @commands.group(name="automod", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def automod(self, ctx):
        cfg = get_automod_config(ctx.guild.id)
        lines = []
        for key, label in RULES.items():
            status = "✅ ON" if cfg.get(key) else "❌ OFF"
            lines.append(f"{status} — **{label}**")

        extra = (
            f"\n**Spam:** {cfg.get('spam_count', 5)} msgs / {cfg.get('spam_seconds', 5)}s\n"
            f"**Caps threshold:** {cfg.get('caps_threshold', 70)}%\n"
            f"**Mention limit:** {cfg.get('mention_limit', 5)} mentions\n"
            f"**Bad words:** {len(cfg.get('bad_words', []))} words\n"
            f"**Ignored channels:** {len(cfg.get('ignored_channels', []))}\n"
            f"**Ignored roles:** {len(cfg.get('ignored_roles', []))}"
        )
        embed = discord.Embed(
            title="🤖 AutoMod Configuration",
            description="\n".join(lines) + extra,
            color=0x5865F2,
            timestamp=datetime.datetime.utcnow(),
        )
        embed.set_footer(text=f"Use {config.BOT_PREFIX}automod enable/disable <rule>")
        await ctx.send(embed=embed)

    @automod.command(name="enable")
    @commands.has_permissions(manage_guild=True)
    async def automod_enable(self, ctx, rule: str):
        rule = rule.lower()
        if rule not in RULES:
            await ctx.send(f"❌ Unknown rule. Valid rules: `{'`, `'.join(RULES)}`", delete_after=5)
            return
        cfg = get_automod_config(ctx.guild.id)
        cfg[rule] = True
        save_automod_config(ctx.guild.id, cfg)
        await ctx.send(embed=discord.Embed(description=f"✅ **{RULES[rule]}** has been **enabled**.", color=0x57F287))

    @automod.command(name="disable")
    @commands.has_permissions(manage_guild=True)
    async def automod_disable(self, ctx, rule: str):
        rule = rule.lower()
        if rule not in RULES:
            await ctx.send(f"❌ Unknown rule. Valid rules: `{'`, `'.join(RULES)}`", delete_after=5)
            return
        cfg = get_automod_config(ctx.guild.id)
        cfg[rule] = False
        save_automod_config(ctx.guild.id, cfg)
        await ctx.send(embed=discord.Embed(description=f"❌ **{RULES[rule]}** has been **disabled**.", color=discord.Color.red()))

    @automod.command(name="setspam")
    @commands.has_permissions(manage_guild=True)
    async def automod_setspam(self, ctx, count: int, seconds: int):
        if count < 2 or seconds < 1:
            await ctx.send("❌ Count must be ≥2 and seconds ≥1.", delete_after=5)
            return
        cfg = get_automod_config(ctx.guild.id)
        cfg["spam_count"] = count
        cfg["spam_seconds"] = seconds
        save_automod_config(ctx.guild.id, cfg)
        await ctx.send(embed=discord.Embed(
            description=f"✅ Spam threshold set to **{count} messages** in **{seconds} seconds**.",
            color=0x57F287
        ))

    @automod.command(name="setcaps")
    @commands.has_permissions(manage_guild=True)
    async def automod_setcaps(self, ctx, percent: int):
        if not 10 <= percent <= 100:
            await ctx.send("❌ Percentage must be between 10 and 100.", delete_after=5)
            return
        cfg = get_automod_config(ctx.guild.id)
        cfg["caps_threshold"] = percent
        save_automod_config(ctx.guild.id, cfg)
        await ctx.send(embed=discord.Embed(
            description=f"✅ Caps threshold set to **{percent}%**.",
            color=0x57F287
        ))

    @automod.command(name="setmentions")
    @commands.has_permissions(manage_guild=True)
    async def automod_setmentions(self, ctx, limit: int):
        if limit < 1:
            await ctx.send("❌ Limit must be at least 1.", delete_after=5)
            return
        cfg = get_automod_config(ctx.guild.id)
        cfg["mention_limit"] = limit
        save_automod_config(ctx.guild.id, cfg)
        await ctx.send(embed=discord.Embed(
            description=f"✅ Mention limit set to **{limit}** mentions.",
            color=0x57F287
        ))

    @automod.command(name="addword")
    @commands.has_permissions(manage_guild=True)
    async def automod_addword(self, ctx, *, word: str):
        word = word.strip().lower()
        cfg = get_automod_config(ctx.guild.id)
        if word in cfg.get("bad_words", []):
            await ctx.send(f"ℹ️ `{word}` is already in the filter.", delete_after=5)
            return
        cfg.setdefault("bad_words", []).append(word)
        save_automod_config(ctx.guild.id, cfg)
        await ctx.send(embed=discord.Embed(
            description=f"✅ Added `{word}` to the bad words filter. ({len(cfg['bad_words'])} total)",
            color=0x57F287
        ))

    @automod.command(name="removeword")
    @commands.has_permissions(manage_guild=True)
    async def automod_removeword(self, ctx, *, word: str):
        word = word.strip().lower()
        cfg = get_automod_config(ctx.guild.id)
        if word not in cfg.get("bad_words", []):
            await ctx.send(f"ℹ️ `{word}` is not in the filter.", delete_after=5)
            return
        cfg["bad_words"].remove(word)
        save_automod_config(ctx.guild.id, cfg)
        await ctx.send(embed=discord.Embed(
            description=f"✅ Removed `{word}` from the filter. ({len(cfg['bad_words'])} total)",
            color=0x57F287
        ))

    @automod.command(name="listwords")
    @commands.has_permissions(manage_guild=True)
    async def automod_listwords(self, ctx):
        cfg = get_automod_config(ctx.guild.id)
        words = cfg.get("bad_words", [])
        if not words:
            await ctx.send("✅ No bad words in the filter.", delete_after=5)
            return
        chunks = [words[i:i+20] for i in range(0, len(words), 20)]
        embed = discord.Embed(
            title=f"🚫 Bad Words Filter ({len(words)} words)",
            description="\n".join(f"• ||{w}||" for w in chunks[0]),
            color=0xED4245,
        )
        await ctx.send(embed=embed)

    @automod.command(name="ignore")
    @commands.has_permissions(manage_guild=True)
    async def automod_ignore(self, ctx, target: discord.TextChannel | discord.Role):
        cfg = get_automod_config(ctx.guild.id)
        if isinstance(target, discord.TextChannel):
            ignored = cfg.setdefault("ignored_channels", [])
            key = "channel"
        else:
            ignored = cfg.setdefault("ignored_roles", [])
            key = "role"
        if target.id in ignored:
            ignored.remove(target.id)
            save_automod_config(ctx.guild.id, cfg)
            await ctx.send(embed=discord.Embed(description=f"✅ Removed {target.mention} from automod ignore list.", color=0x57F287))
        else:
            ignored.append(target.id)
            save_automod_config(ctx.guild.id, cfg)
            await ctx.send(embed=discord.Embed(description=f"✅ Added {target.mention} to automod ignore list.", color=0x57F287))


async def setup(bot):
    await bot.add_cog(AutoMod(bot))
