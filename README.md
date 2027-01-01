🇬🇧 **English** | 🇵🇱 [Polska wersja](README.pl.md)

# Discord Bot

[![CI](https://github.com/Galislavsky/discord-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/Galislavsky/discord-bot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![discord.py](https://img.shields.io/badge/discord.py-2.x-5865F2?logo=discord&logoColor=white)

A multi-purpose Discord bot written in Python with [discord.py](https://github.com/Rapptz/discord.py).
It combines a leveling system, moderation, tickets, music and automatic notifications in a single process.

> The bot's messages and commands are in Polish, since it runs on a Polish-speaking server.

<p>
  <img src="docs/powitanie.png" alt="Welcome image" width="49%">
  <img src="docs/karta-rangi.png" alt="Rank card" width="49%">
</p>

<sub>Welcome image for new members and the `/profil` rank card – both generated with Pillow (demo data).</sub>

## Features

**XP and ranks**
- XP for chat messages (with a cooldown) and for talking on voice channels (counted only when at least 2 unmuted people are on the channel)
- 7 ranks from Nowicjusz (1 000 XP) up to Mistrz (500 000 XP), granted automatically – also retroactively after new thresholds are added to the config
- automatic role assignment when XP thresholds are reached
- profile card rendered as an image (Pillow): avatar, rank, progress bar, leaderboard position
- `!daily` bonus with a reward that grows with your streak
- all-time and monthly leaderboards; on the 1st of each month the most active member gets the VIP role
- 12 achievement badges (messages, voice time, daily streaks, XP, music, rooms, VIP…) announced on chat, with progress shown by `/odznaki`
- birthdays: members set their date with `/urodziny`, and on that day the bot posts wishes and gives bonus XP

**Server life**
- welcome image generated for every new member (avatar, name, member number)
- counter channels with the member count and the number of members online, refreshed automatically
- weekly summary on Sunday evening: top chatters, most time on voice, most XP gained
- `/ankieta` – polls with buttons and live result bars (votes can be changed, the author can close the poll)
- `!rolepanel @role …` – self-assignable roles with buttons (moderator-level roles are rejected)
- buttons are handled by `custom_id`, so polls and role panels keep working after a restart

**Events and giveaways** (admins only, posted in the announcements channel)
- `/wydarzenie` – event with “Going / Maybe” buttons, attendee list and a reminder pinging attendees 15 minutes before; upcoming events are also shown on the website
- `/losowanie` – giveaway with a join button, optional minimum XP, several winners and `!reroll`
- suggestions forum (`!propozycje`): every new post gets 👍/👎 and a “New” tag; admins answer with `/status` (in progress / accepted / rejected), rejected posts are closed
- Join-to-Create rooms with a control panel in the room chat: lock, member limit, rename, kick, hand over – the room passes to the next person when the owner leaves
- “👋 Say hi” button under every welcome message (small XP bonus once a day)
- ticket transcripts as a readable HTML page (avatars, timestamps, images) plus a .txt copy
- `!starboard` – “hall of fame” channel: messages with 5× ⭐ are reposted there and the author gets bonus XP

**Auto-moderation**
- flood, repeated messages, mass mentions and CAPS LOCK are removed automatically
- escalating timeouts within 24 h (5 min → 30 min → 2 h, configurable); moderators are exempt
- 24 h trial period for new members: links are removed (second attempt = 30 min timeout), `!zaufany` lifts it early
- alert in the log channel when an account younger than 7 days joins, with Kick / Ban buttons
- `/wycisz`, `/odcisz`, `/kary` – manual timeouts and penalty history (also visible in the web admin panel)

**Maintenance**
- weekly zipped database backup sent to the server owner in a DM (`!kopia` sends one now) – a copy outside the VPS
- `!wdroz` – pulls the latest code from GitHub (`aktualizuj.py`): syntax check, backup, restart via pm2, health check and automatic rollback; the result is posted on Discord
- AI chat channel: the bot answers every message there with Claude (Anthropic API, `ANTHROPIC_API_KEY` in `.env`), remembering the last messages of the conversation; per-user and per-server daily limits (VIP and admins unlimited), no XP for AI chat, no mentions in replies, `!ai on|off|status` for admins
- activity heatmap data (messages and voice minutes per hour, last 35 days) for the web panel

**Moderation and logs**
- detection of invites to other servers, a warning system and an automatic timeout after 3 warnings
- logs for joins, leaves, bans, deleted and edited messages
- bot commands restricted to a dedicated commands channel (admins and ticket commands are exempt)

**Tickets**
- panel with a button that creates a private channel for the user and the support team
- buttons keep working after a restart (persistent views)
- conversation transcript saved as a `.txt` file when the ticket is closed

**Voice channels and music**
- Join-to-Create: joining a channel creates a private room (name template set in the config) that is removed once it's empty
- music playback with a queue, pause, skip and volume control (yt-dlp + FFmpeg)

**Automatic notifications**
- live streams on YouTube (the channel's live page is checked every 2 minutes, no API key needed) or on Twitch (Helix API, app access token refreshed automatically) – pick the platform with `!stream youtube|twitch|oba`
- new YouTube videos (RSS feed, no API key needed) – a live stream is never announced a second time as a new video
- daily meme and `/bump` reminders
- `!aktualizacja` – server update announcements with a ping for an opt-in role
- local HTTP API (127.0.0.1 only, shared token) used by the web panel to change settings, post announcements and adjust XP – the bot stays the only process writing the database
- links to an optional web leaderboard ([discord-panel](https://github.com/Galislavsky/discord-panel)) in `!top`, `!ranking` and `!profil`

## Tech stack

Python 3.11+ · discord.py · asyncio / aiohttp · Pillow · yt-dlp · FFmpeg · JSON as a lightweight database

## Getting started

```bash
git clone https://github.com/Galislavsky/discord-bot.git
cd discord-bot
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

FFmpeg is also required for music, e.g. `sudo apt install ffmpeg`.

1. Copy `.env.example` to `.env` and add your bot token (and optionally your Twitch app credentials).
2. Copy `config.example.json` to `config.json` and fill in the channel and role IDs from your server.
3. In the [Discord Developer Portal](https://discord.com/developers/applications), enable the **Server Members** and **Message Content** intents.
4. Run:

```bash
python bot.py
```

On a server, the bot can run under a process manager such as PM2:

```bash
pm2 start bot.py --name discord-bot --interpreter ./venv/bin/python
```

## Commands

Member commands work both as `!command` and as Discord slash commands (`/command`).

| Command | Description |
|---|---|
| `!profil [@user]` | Profile card with XP and rank |
| `!daily` | Daily XP bonus |
| `!top`, `!ranking` | All-time leaderboard |
| `!viptop` | Monthly leaderboard |
| `!odznaki [@user]` | Achievement badges and progress |
| `!urodziny <DD.MM>` | Set your birthday (`!urodziny usun` removes it) |
| `/ankieta` | Poll with buttons (moderators) |
| `!graj <title/link>` | Play music |
| `!pomin`, `!pauza`, `!wznow`, `!kolejka`, `!glosnosc <0-100>`, `!wyjdz` | Skip, pause, resume, queue, volume, leave |
| `!dodaj @user` | Add someone to a ticket |
| `!ping` | Bot latency |

Admin commands: `!ticketpanel` (ticket panel), `!reg` (server rules), `!wyczysc <amount>` (purge messages), `!usunxp @user` (reset XP), `!nowyfilm <link>` / `!live <link>` (manual announcements), `!aktualizacja <text>` (update announcement), `!ustaw_bump` (reset bump timer), `!rolepanel @role …` (self-assignable roles panel).

## About

I built this bot for my own Discord server, where it runs every day (Ubuntu VPS, managed with PM2).
I used AI tools while writing the code – the feature ideas, testing on a live server,
deployment and maintenance are my own.
