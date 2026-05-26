# 🤖 Hangout Server Moderation Bot

A Discord moderation bot built with `discord.py` and modern slash commands.

---

## ⚡ Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Create your bot on Discord
1. Go to https://discord.com/developers/applications
2. Click **New Application** → give it a name
3. Go to **Bot** → click **Add Bot**
4. Under **Token**, click **Reset Token** and copy it
5. Enable these **Privileged Gateway Intents**:
   - ✅ Server Members Intent
   - ✅ Message Content Intent

### 3. Configure your token
```bash
cp .env.example .env
# Edit .env and paste your token
```

### 4. Invite the bot to your server
In the Developer Portal → **OAuth2 → URL Generator**:
- Scopes: `bot`, `applications.commands`
- Bot Permissions: `Kick Members`, `Ban Members`, `Manage Messages`, `Moderate Members`, `Manage Channels`

Copy the generated URL and open it in your browser.

### 5. Run the bot
```bash
python bot.py
```

---

## 📋 Commands

| Command | Description | Permission Required |
|---|---|---|
| `/kick @user [reason]` | Kick a member | Kick Members |
| `/ban @user [reason] [delete_days]` | Ban a member | Ban Members |
| `/unban <user_id> [reason]` | Unban by user ID | Ban Members |
| `/timeout @user [minutes] [reason]` | Timeout a member | Moderate Members |
| `/untimeout @user` | Remove a timeout | Moderate Members |
| `/purge <amount>` | Bulk delete messages (1–100) | Manage Messages |
| `/slowmode <seconds>` | Set channel slowmode (0 to disable) | Manage Channels |
| `/lock` | Lock the current channel | Manage Channels |
| `/unlock` | Unlock the current channel | Manage Channels |
| `/userinfo [@user]` | View a member's info | Everyone |
| `/serverinfo` | View server info | Everyone |

---

## 📝 Notes
- Slash commands sync automatically on startup (may take up to 1 hour globally, instant on your server).
- Moderators can't use commands on members with equal or higher roles.
- All mod actions display a clean embed with the moderator, target, and reason.
