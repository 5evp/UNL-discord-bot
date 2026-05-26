import discord
from discord.ext import commands
from discord import app_commands
import os
import re
import random
import datetime
import asyncio
from collections import defaultdict
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")

# ── Config ───────────────────────────────────────────────────────────────────

LOG_CHANNEL_ID       = 1507750331155611817
REPORT_CHANNEL_ID    = 1508021533313077268
WARN_ROLE_ID         = 1507750328894750935
BAN_ROLE_ID          = 1507750328894750938

VC_247_CHANNEL_ID    = 1507750331155611808
WELCOME_CHANNEL_ID   = 1507750330002051133
WELCOME_CH1          = 1507750330002051137
WELCOME_CH2          = 1507750330572472467

FOOTER_TEXT          = "Unleashed | Unl • AutoMod"
INVITE_LINK          = "https://discord.gg/REPLACEME"   # ← replace with your real invite

# Raid detection: X joins within Y seconds
RAID_JOIN_THRESHOLD  = 5
RAID_JOIN_WINDOW     = 10  # seconds

# ── Intents & Bot ─────────────────────────────────────────────────────────────

intents = discord.Intents.default()
intents.members         = True
intents.message_content = True
intents.bans            = True

bot = commands.Bot(command_prefix="!", intents=intents)

# ── In-memory warning store  { guild_id: { user_id: count } } ────────────────
warnings: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))

# ── Raid tracker  { guild_id: [join_timestamps] } ────────────────────────────
raid_tracker: dict[int, list[float]] = defaultdict(list)

# ── Violation tracker for automod { guild_id: { user_id: count } } ───────────
violations: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))

# ── Helpers ───────────────────────────────────────────────────────────────────

def has_role(member: discord.Member, role_id: int) -> bool:
    return any(r.id == role_id for r in member.roles)

def footer(embed: discord.Embed) -> discord.Embed:
    embed.set_footer(text=FOOTER_TEXT)
    return embed

def log_embed(
    title: str,
    color: discord.Color,
    member: discord.Member | discord.User,
    moderator: str,
    reason: str,
    warning_count: int | None = None,
    duration: str | None = None,
    expires: datetime.datetime | None = None,
) -> discord.Embed:
    embed = discord.Embed(title=title, color=color, timestamp=datetime.datetime.utcnow())
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="🔴 Member",     value=f"{member.mention}\n`{member}` (ID: {member.id})", inline=False)
    embed.add_field(name="👮 Moderator",  value=moderator, inline=True)
    embed.add_field(name="📋 Reason",     value=reason,    inline=True)
    if warning_count is not None:
        embed.add_field(name="🔢 Warning Count", value=f"{warning_count}/3", inline=True)
    if duration:
        embed.add_field(name="⏳ Duration", value=duration, inline=True)
    if expires:
        embed.add_field(name="📅 Expires",  value=discord.utils.format_dt(expires, "F"), inline=True)
    return footer(embed)

async def send_log(guild: discord.Guild, embed: discord.Embed):
    ch = guild.get_channel(LOG_CHANNEL_ID)
    if ch:
        await ch.send(embed=embed)

async def dm_user(member: discord.Member, embed: discord.Embed):
    try:
        await member.send(embed=embed)
    except discord.Forbidden:
        pass  # DMs closed

def dm_embed(title: str, color: discord.Color, description: str, member: discord.Member) -> discord.Embed:
    embed = discord.Embed(title=title, description=description, color=color, timestamp=datetime.datetime.utcnow())
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_author(name=str(member), icon_url=member.display_avatar.url)
    return footer(embed)

# ── Automod action engine ─────────────────────────────────────────────────────

async def automod_action(member: discord.Member, reason: str, violation_type: str):
    """
    Tracks violations per user and applies Warning → Kick → 1-day ban.
    violation_type is a short key like 'everyone', 'advert', 'report_channel'
    """
    guild = member.guild
    key   = f"{violation_type}"

    # Use a combined key so each violation type is tracked independently
    if not hasattr(bot, "_vio"):
        bot._vio = defaultdict(lambda: defaultdict(int))

    bot._vio[guild.id][f"{member.id}:{key}"] += 1
    count = bot._vio[guild.id][f"{member.id}:{key}"]

    if count == 1:
        # ── Warning ──────────────────────────────────────────────────────────
        warnings[guild.id][member.id] += 1
        warn_total = warnings[guild.id][member.id]

        dm = dm_embed(
            "⚠️ You Have Been Warned",
            discord.Color.yellow(),
            f"Hey **{member.display_name}**! This is an official warning from **{guild.name}**.\n\n"
            f"**Reason:** {reason}\n\n"
            f"**Warning [{warn_total}/3]** — Please follow the server rules to avoid further action.",
            member
        )
        await dm_user(member, dm)

        log = log_embed("⚠️ Warning Issued", discord.Color.yellow(),
                        member, "AutoMod", reason, warning_count=warn_total)
        await send_log(guild, log)

    elif count == 2:
        # ── Kick ─────────────────────────────────────────────────────────────
        dm = dm_embed(
            "👢 You Have Been Kicked",
            discord.Color.orange(),
            f"Hey **{member.display_name}**! You have been **kicked** from **{guild.name}**.\n\n"
            f"**Reason:** {reason} — This is your second offense.\n"
            f"You may rejoin the server but further violations will result in a ban.\n\n"
            f"**Invite:** {INVITE_LINK}",
            member
        )
        await dm_user(member, dm)
        await member.kick(reason=f"[AutoMod] {reason}")

        log = log_embed("👢 Member Kicked", discord.Color.orange(),
                        member, "AutoMod", reason)
        await send_log(guild, log)

    else:
        # ── 1-Day Temp Ban ───────────────────────────────────────────────────
        expires = datetime.datetime.utcnow() + datetime.timedelta(days=1)
        dm = dm_embed(
            "🔨 You Have Been Temporarily Banned",
            discord.Color.red(),
            f"Hey **{member.display_name}**! You have been **temporarily banned** from **{guild.name}** for **1 day**.\n\n"
            f"**Reason:** {reason} — Repeated violation.\n"
            f"Here is the invite link to rejoin after your ban expires:\n"
            f"**Invite:** {INVITE_LINK}\n\n"
            f"Please wait **1 day** before attempting to rejoin. Continuing this behaviour will result in a permanent ban.",
            member
        )
        await dm_user(member, dm)
        await member.ban(reason=f"[AutoMod - Temp 1d] {reason}", delete_message_days=0)

        log = log_embed("🔨 Member Temporarily Banned", discord.Color.dark_red(),
                        member, "AutoMod", reason,
                        duration="1 Day", expires=expires)
        await send_log(guild, log)

        # Unban after 24 hours
        async def unban_later():
            await asyncio.sleep(86400)
            try:
                await guild.unban(member, reason="Temporary ban expired")
            except Exception:
                pass
        asyncio.create_task(unban_later())

# ── on_ready ──────────────────────────────────────────────────────────────────

@bot.event
async def on_ready():
    print(f"✅ Logged in as {bot.user} (ID: {bot.user.id})")
    try:
        synced = await bot.tree.sync()
        print(f"⚡ Synced {len(synced)} slash command(s)")
    except Exception as e:
        print(f"❌ Sync error: {e}")

# ── Welcome mottos ───────────────────────────────────────────────────────────

WELCOME_MOTTOS = [
    "the void has claimed another soul.",
    "another one steps into the dark.",
    "the rift widens. welcome.",
    "silence broken. a new presence arrives.",
    "they said don't come here. you came anyway.",
    "the shadows welcome you.",
    "fate brought you here. we don't ask why.",
    "you found us. now you can't leave.",
    "the gates open once. welcome in.",
    "another soul lost in the right place.",
]

async def get_inviter(guild: discord.Guild, member: discord.Member) -> str:
    """Try to find who invited the new member via audit log."""
    try:
        async for entry in guild.audit_logs(limit=10, action=discord.AuditLogAction.invite_create):
            return entry.user.mention
    except Exception:
        pass
    return "Unknown"

# ── on_member_join — Raid detection + Welcome ────────────────────────────────

@bot.event
async def on_member_join(member: discord.Member):
    guild = member.guild
    now   = datetime.datetime.utcnow().timestamp()

    raid_tracker[guild.id].append(now)
    raid_tracker[guild.id] = [t for t in raid_tracker[guild.id] if now - t <= RAID_JOIN_WINDOW]

    if len(raid_tracker[guild.id]) >= RAID_JOIN_THRESHOLD:
        reason = "Possible raid detected — mass join event"
        await automod_action(member, reason, "raid")

    # ── Welcome message ───────────────────────────────────────────────────────
    welcome_ch = guild.get_channel(WELCOME_CHANNEL_ID)
    if not welcome_ch:
        return

    inviter   = await get_inviter(guild, member)
    motto     = random.choice(WELCOME_MOTTOS)
    member_no = guild.member_count

    # Account age
    created   = member.created_at.replace(tzinfo=None)
    age_delta = datetime.datetime.utcnow() - created
    age_years = age_delta.days // 365
    age_months = (age_delta.days % 365) // 30
    if age_years > 0:
        age_str = f"{age_years} yr{'s' if age_years != 1 else ''}, {age_months} mo"
    else:
        age_str = f"{age_months} month{'s' if age_months != 1 else ''}"

    desc = (
        "### ✦ W E L C O M E ✦\n"
        f"*\"{motto}\"*\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🌑 **USER**\n╰ {member.mention}\n\n"
        f"🔗 **INVITED BY**\n╰ {inviter}\n\n"
        f"🪐 **MEMBER**\n╰ #{member_no}\n\n"
        f"🕰️ **JOINED**\n╰ {discord.utils.format_dt(member.joined_at, 'F')}\n\n"
        f"🌌 **ACCOUNT AGE**\n╰ {age_str}\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"**↳ FIND YOUR PLACE**\n"
        f"╰ <#{WELCOME_CH1}>\n"
        f"╰ <#{WELCOME_CH2}>"
    )
    embed = discord.Embed(
        description=desc,
                color=0x5865F2,
        timestamp=datetime.datetime.utcnow()
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_author(name=guild.name, icon_url=guild.icon.url if guild.icon else discord.Embed.Empty)
    embed.set_footer(text=FOOTER_TEXT)

    await welcome_ch.send(embed=embed)

# ── on_message — automod ─────────────────────────────────────────────────────

INVITE_PATTERN = re.compile(
    r"(discord\.gg/|discord\.com/invite/|https?://\S+)",
    re.IGNORECASE
)

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        await bot.process_commands(message)
        return

    member = message.author
    guild  = message.guild

    # ── Reporting channel protection ─────────────────────────────────────────
    if message.channel.id == REPORT_CHANNEL_ID:
        if has_role(member, BAN_ROLE_ID) or member.guild_permissions.administrator:
            pass  # allowed
        else:
            await message.delete()
            await automod_action(member, "Sent a message in the restricted reporting channel", "report_channel")
            return

    # ── @everyone / @here ping detection ────────────────────────────────────────
    has_everyone = message.mention_everyone
    has_here     = "@here" in message.content

    if (has_everyone or has_here) and not has_role(member, BAN_ROLE_ID) and not member.guild_permissions.administrator:
        ping_type = "@everyone" if has_everyone else "@here"
        await message.delete()
        await automod_action(member, f"Pinged {ping_type} without permission", "everyone")
        await bot.process_commands(message)
        return

    # ── Advertising / invite link detection ───────────────────────────────────
    if not has_role(member, BAN_ROLE_ID) and INVITE_PATTERN.search(message.content):
        await message.delete()
        await automod_action(member, "Posted an unauthorized advertisement or invite link", "advert")
        await bot.process_commands(message)
        return

    await bot.process_commands(message)

# ── Slash Commands ────────────────────────────────────────────────────────────

# /ban
@bot.tree.command(name="ban", description="Ban a member (temporary or permanent)")
@app_commands.describe(
    member="Member to ban",
    reason="Reason for the ban",
    delete_days="Days of messages to delete (0–7)",
    duration="Temporary ban duration in hours (0 = permanent)"
)
async def ban_cmd(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str = "No reason provided",
    delete_days: int = 0,
    duration: int = 0
):
    if not has_role(interaction.user, BAN_ROLE_ID):
        return await interaction.response.send_message("❌ You don't have permission to use this command.", ephemeral=True)
    if member.top_role >= interaction.user.top_role:
        return await interaction.response.send_message("❌ You can't ban someone with an equal or higher role.", ephemeral=True)

    delete_days = max(0, min(7, delete_days))
    is_temp     = duration > 0
    expires     = datetime.datetime.utcnow() + datetime.timedelta(hours=duration) if is_temp else None
    dur_str     = f"{duration} hour(s)" if is_temp else "Permanent"
    title       = "🔨 Member Temporarily Banned" if is_temp else "🔨 Member Permanently Banned"
    color       = discord.Color.red() if is_temp else discord.Color.dark_red()

    dm = dm_embed(
        title,
        color,
        f"Hey **{member.display_name}**! You have been **{'temporarily ' if is_temp else ''}banned** from **{interaction.guild.name}**.\n\n"
        f"**Reason:** {reason}\n"
        + (f"**Duration:** {dur_str}\n**Invite:** {INVITE_LINK}\n\nPlease wait before rejoining." if is_temp
           else "This action is final with no appeal."),
        member
    )
    await dm_user(member, dm)
    await member.ban(reason=reason, delete_message_days=delete_days)

    log = log_embed(title, color, member, interaction.user.mention, reason,
                    duration=dur_str, expires=expires)
    await send_log(interaction.guild, log)
    await interaction.response.send_message(embed=log)

    if is_temp:
        async def unban_later():
            await asyncio.sleep(duration * 3600)
            try:
                await interaction.guild.unban(member, reason="Temporary ban expired")
            except Exception:
                pass
        asyncio.create_task(unban_later())


# /warn
@bot.tree.command(name="warn", description="Warn a member")
@app_commands.describe(member="Member to warn", reason="Reason for the warning")
async def warn_cmd(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    if not has_role(interaction.user, WARN_ROLE_ID) and not has_role(interaction.user, BAN_ROLE_ID):
        return await interaction.response.send_message("❌ You don't have permission to use this command.", ephemeral=True)

    warnings[interaction.guild.id][member.id] += 1
    count = warnings[interaction.guild.id][member.id]

    dm = dm_embed(
        "⚠️ You Have Been Warned",
        discord.Color.yellow(),
        f"Hey **{member.display_name}**! This is an official warning from **{interaction.guild.name}**.\n\n"
        f"**Reason:** {reason}\n\n"
        f"**Warning [{count}/3]** — Please follow the server rules to avoid further action.",
        member
    )
    await dm_user(member, dm)

    log = log_embed("⚠️ Warning Issued", discord.Color.yellow(),
                    member, interaction.user.mention, reason, warning_count=count)
    await send_log(interaction.guild, log)
    await interaction.response.send_message(embed=log)


# /clearwarnings
@bot.tree.command(name="clearwarnings", description="Clear all warnings for a member")
@app_commands.describe(member="Member to clear warnings for")
async def clearwarnings_cmd(interaction: discord.Interaction, member: discord.Member):
    if not has_role(interaction.user, WARN_ROLE_ID) and not has_role(interaction.user, BAN_ROLE_ID):
        return await interaction.response.send_message("❌ You don't have permission to use this command.", ephemeral=True)

    warnings[interaction.guild.id][member.id] = 0

    log = log_embed("🧹 Warnings Cleared", discord.Color.green(),
                    member, interaction.user.mention, "All warnings have been cleared for this member.")
    await send_log(interaction.guild, log)
    await interaction.response.send_message(embed=log)


# /kick
@bot.tree.command(name="kick", description="Kick a member from the server")
@app_commands.describe(member="Member to kick", reason="Reason for the kick")
async def kick_cmd(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    if not has_role(interaction.user, BAN_ROLE_ID):
        return await interaction.response.send_message("❌ You don't have permission to use this command.", ephemeral=True)
    if member.top_role >= interaction.user.top_role:
        return await interaction.response.send_message("❌ You can't kick someone with an equal or higher role.", ephemeral=True)

    dm = dm_embed(
        "👢 You Have Been Kicked",
        discord.Color.orange(),
        f"Hey **{member.display_name}**! You have been **kicked** from **{interaction.guild.name}**.\n\n"
        f"**Reason:** {reason}\n"
        f"You may rejoin the server: {INVITE_LINK}",
        member
    )
    await dm_user(member, dm)
    await member.kick(reason=reason)

    log = log_embed("👢 Member Kicked", discord.Color.orange(),
                    member, interaction.user.mention, reason)
    await send_log(interaction.guild, log)
    await interaction.response.send_message(embed=log)


# /unban
@bot.tree.command(name="unban", description="Unban a user by their ID")
@app_commands.describe(user_id="User ID to unban", reason="Reason for unban")
async def unban_cmd(interaction: discord.Interaction, user_id: str, reason: str = "No reason provided"):
    if not has_role(interaction.user, BAN_ROLE_ID):
        return await interaction.response.send_message("❌ You don't have permission to use this command.", ephemeral=True)
    try:
        user = await bot.fetch_user(int(user_id))
        await interaction.guild.unban(user, reason=reason)
        log = log_embed("✅ Member Unbanned", discord.Color.green(),
                        user, interaction.user.mention, reason)
        await send_log(interaction.guild, log)
        await interaction.response.send_message(embed=log)
    except discord.NotFound:
        await interaction.response.send_message("❌ User not found or not banned.", ephemeral=True)
    except ValueError:
        await interaction.response.send_message("❌ Invalid user ID.", ephemeral=True)


# /purge
@bot.tree.command(name="purge", description="Bulk delete messages (1–100)")
@app_commands.describe(amount="Number of messages to delete")
@app_commands.checks.has_permissions(manage_messages=True)
async def purge_cmd(interaction: discord.Interaction, amount: int):
    amount = max(1, min(100, amount))
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=amount)
    await interaction.followup.send(f"🗑️ Deleted **{len(deleted)}** message(s).", ephemeral=True)


# /slowmode
@bot.tree.command(name="slowmode", description="Set slowmode for the current channel")
@app_commands.describe(seconds="Delay in seconds (0 to disable)")
@app_commands.checks.has_permissions(manage_channels=True)
async def slowmode_cmd(interaction: discord.Interaction, seconds: int):
    seconds = max(0, min(21600, seconds))
    await interaction.channel.edit(slowmode_delay=seconds)
    msg = f"⏱️ Slowmode set to **{seconds}s**." if seconds else "⏱️ Slowmode **disabled**."
    await interaction.response.send_message(msg)


# /lock & /unlock
@bot.tree.command(name="lock", description="Lock the current channel")
@app_commands.checks.has_permissions(manage_channels=True)
async def lock_cmd(interaction: discord.Interaction):
    ow = interaction.channel.overwrites_for(interaction.guild.default_role)
    ow.send_messages = False
    await interaction.channel.set_permissions(interaction.guild.default_role, overwrite=ow)
    await interaction.response.send_message("🔒 Channel **locked**.")

@bot.tree.command(name="unlock", description="Unlock the current channel")
@app_commands.checks.has_permissions(manage_channels=True)
async def unlock_cmd(interaction: discord.Interaction):
    ow = interaction.channel.overwrites_for(interaction.guild.default_role)
    ow.send_messages = True
    await interaction.channel.set_permissions(interaction.guild.default_role, overwrite=ow)
    await interaction.response.send_message("🔓 Channel **unlocked**.")


# /userinfo
@bot.tree.command(name="userinfo", description="Get info about a server member")
@app_commands.describe(member="Member to look up (defaults to yourself)")
async def userinfo_cmd(interaction: discord.Interaction, member: discord.Member = None):
    member = member or interaction.user
    roles  = ", ".join(r.mention for r in reversed(member.roles) if r != interaction.guild.default_role) or "None"
    embed  = discord.Embed(title=f"👤 {member}", color=member.color, timestamp=datetime.datetime.utcnow())
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="ID",             value=member.id)
    embed.add_field(name="Joined Server",  value=discord.utils.format_dt(member.joined_at, "R"))
    embed.add_field(name="Account Created",value=discord.utils.format_dt(member.created_at, "R"))
    embed.add_field(name="Top Role",       value=member.top_role.mention)
    embed.add_field(name="Warnings",       value=warnings[interaction.guild.id][member.id])
    embed.add_field(name="Roles",          value=roles, inline=False)
    footer(embed)
    await interaction.response.send_message(embed=embed)


# /serverinfo
@bot.tree.command(name="serverinfo", description="Show info about this server")
async def serverinfo_cmd(interaction: discord.Interaction):
    g = interaction.guild
    embed = discord.Embed(title=f"🏠 {g.name}", color=discord.Color.blurple(), timestamp=datetime.datetime.utcnow())
    if g.icon:
        embed.set_thumbnail(url=g.icon.url)
    embed.add_field(name="Owner",   value=g.owner.mention)
    embed.add_field(name="Members", value=g.member_count)
    embed.add_field(name="Channels",value=len(g.channels))
    embed.add_field(name="Roles",   value=len(g.roles))
    embed.add_field(name="Boosts",  value=g.premium_subscription_count)
    embed.add_field(name="Created", value=discord.utils.format_dt(g.created_at, "R"))
    footer(embed)
    await interaction.response.send_message(embed=embed)



# /avatar
@bot.tree.command(name="avatar", description="Get a user's avatar")
@app_commands.describe(member="The user to get the avatar of (defaults to yourself)")
async def avatar_cmd(interaction: discord.Interaction, member: discord.Member = None):
    member = member or interaction.user
    avatar = member.display_avatar

    embed = discord.Embed(
        description=(
            f"### 🖼️ A V A T A R\n"
            f"*avatar of {member.mention}*\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🌑 **USER**\n╰ {member.mention}\n\n"
            f"🔗 **LINKS**\n"
            f"╰ [PNG]({avatar.replace(format='png', size=1024)}) · "
            f"[JPG]({avatar.replace(format='jpg', size=1024)}) · "
            f"[WEBP]({avatar.replace(format='webp', size=1024)})\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━"
        ),
        color=member.color if member.color != discord.Color.default() else discord.Color(0x5865F2),
        timestamp=datetime.datetime.utcnow()
    )
    embed.set_image(url=avatar.url)
    embed.set_footer(text=FOOTER_TEXT)
    await interaction.response.send_message(embed=embed)


# /247 — uses discord.py's internal gateway voice state update (no PyNaCl needed)
vc_247_active: dict[int, bool] = {}  # guild_id -> active

async def join_vc_247(guild: discord.Guild):
    """Join the 24/7 VC using raw gateway payload — no PyNaCl required."""
    await guild.change_voice_state(channel=guild.get_channel(VC_247_CHANNEL_ID))

@bot.tree.command(name="247", description="Make the bot join and stay in the 24/7 VC")
async def cmd_247(interaction: discord.Interaction):
    is_admin = interaction.user.guild_permissions.administrator
    if not has_role(interaction.user, BAN_ROLE_ID) and not is_admin:
        return await interaction.response.send_message("❌ You don't have permission to use this command.", ephemeral=True)

    vc_channel = interaction.guild.get_channel(VC_247_CHANNEL_ID)
    if vc_channel is None or not isinstance(vc_channel, discord.VoiceChannel):
        return await interaction.response.send_message("❌ 24/7 VC channel not found.", ephemeral=True)

    vc_247_active[interaction.guild.id] = True
    await join_vc_247(interaction.guild)

    embed = discord.Embed(
        title="🔊 24/7 VC Activated",
        description=f"Now connected to {vc_channel.mention} and will stay 24/7.",
        color=discord.Color.green(),
        timestamp=datetime.datetime.utcnow()
    )
    embed.set_footer(text=FOOTER_TEXT)
    await interaction.response.send_message(embed=embed)


@bot.event
async def on_voice_state_update(member, before, after):
    """Auto-rejoin 24/7 VC if the bot gets kicked out."""
    if member.id != bot.user.id:
        return
    guild = before.channel.guild if before.channel else (after.channel.guild if after.channel else None)
    if guild is None:
        return
    if vc_247_active.get(guild.id) and (after.channel is None or after.channel.id != VC_247_CHANNEL_ID):
        await asyncio.sleep(3)
        try:
            await join_vc_247(guild)
        except Exception:
            pass


# ── Error Handler ─────────────────────────────────────────────────────────────

@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        await interaction.response.send_message("❌ You don't have permission to use this command.", ephemeral=True)
    else:
        await interaction.response.send_message(f"⚠️ An error occurred: `{error}`", ephemeral=True)


# ── Run ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    bot.run(TOKEN)
