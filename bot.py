import asyncio
import io
import json
import os
import random
import re
import subprocess
import sys
import time
import zipfile
from html import escape as html_escape
from collections import defaultdict, deque
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import aiohttp
from aiohttp import web
import discord
import yt_dlp
from discord import app_commands
from discord.ext import commands, tasks
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ================= KONFIGURACJA =================

TOKEN_BOTA = os.getenv("DISCORD_TOKEN")
TWITCH_CLIENT_ID = os.getenv("TWITCH_CLIENT_ID")
TWITCH_CLIENT_SECRET = os.getenv("TWITCH_CLIENT_SECRET")

PLIK_KONFIGURACJI = "config.json"
PLIK_BAZY = "baza.json"


def wczytaj_konfiguracje():
    if not os.path.exists(PLIK_KONFIGURACJI):
        raise SystemExit(f"Brak pliku {PLIK_KONFIGURACJI}. Skopiuj config.example.json i uzupełnij ID.")
    with open(PLIK_KONFIGURACJI, "r", encoding="utf-8") as f:
        return json.load(f)


CFG = wczytaj_konfiguracje()
KANALY = CFG["kanaly"]
ROLE = CFG["role"]

ID_KANALU_LOGOW = KANALY["logi"]
ID_KANALU_BUMP = KANALY["bump"]
ID_KANALU_MEMY = KANALY["memy"]
ID_KANALU_POWITAN = KANALY["powitania"]
ID_KANALU_CZATU = KANALY["czat"]
ID_KANALU_OGLOSZEN = KANALY["ogloszenia"]
ID_KANALU_JTC = KANALY["join_to_create"]
ID_KATEGORII_TICKETOW = KANALY["kategoria_ticketow"]
ID_KANALU_KOMEND = KANALY.get("komendy", 0)
ID_LICZNIK_CZLONKOW = KANALY.get("licznik_czlonkow", 0)
ID_LICZNIK_ONLINE = KANALY.get("licznik_online", 0)

ID_ROLI_NOWY = ROLE["nowy_uzytkownik"]
ID_ROLI_VIP = ROLE["vip"]
ID_ROLI_YT = ROLE["ping_youtube"]
ID_ROLI_TWITCH = ROLE["ping_twitch"]
ID_ROLI_AKTUALIZACJE = ROLE.get("ping_aktualizacje", 0)
ID_ROLI_SUPPORT = ROLE["support"]
ROLE_BEZ_XP = ROLE["bez_xp"]

# Próg XP -> ID roli
RANGI = {int(prog): rola_id for prog, rola_id in CFG["rangi"].items()}

TWITCH_LOGIN = CFG.get("twitch_login", "")
YOUTUBE_CHANNEL_ID = CFG.get("youtube_channel_id", "")
SUBREDDIT_MEMOW = CFG.get("subreddit_memow", "memes")
NAZWA_SERWERA = CFG.get("nazwa_serwera", "serwerze")
STATUSY = CFG.get("statusy", [])
STRONA = CFG.get("strona", "")  # np. https://twoja-domena.pl – link do rankingu online
PREFIKS_TICKETOW = CFG.get("prefiks_ticketow", "tickety")
NAZWA_POKOJU = CFG.get("nazwa_pokoju", "🏠┃pokój {uzytkownik}")
NAZWA_LICZNIKA_CZLONKOW = CFG.get("nazwa_licznika_czlonkow", "👥┃Członkowie: {liczba}")
NAZWA_LICZNIKA_ONLINE = CFG.get("nazwa_licznika_online", "🟢┃Online: {liczba}")
GRAFIKA_POWITALNA = CFG.get("grafika_powitalna", True)
XP_URODZINY = CFG.get("xp_urodziny", 100)
PODSUMOWANIE_TYGODNIA = CFG.get("podsumowanie_tygodnia", True)  # niedziela wieczorem na czacie
PORT_API = CFG.get("port_api", 8765)  # lokalne API dla strony (tylko 127.0.0.1)
OKRES_PROBNY_GODZ = CFG.get("okres_probny_godz", 24)  # przez tyle godzin od wejścia nowa osoba nie wrzuca linków
SWIEZE_KONTO_DNI = CFG.get("swieze_konto_dni", 7)    # alert na logach, gdy konto Discord jest młodsze
XP_POWITANIE = CFG.get("xp_powitanie", 10)  # raz dziennie za pierwsze „Przywitaj się”
XP_STARBOARD = CFG.get("xp_starboard", 50)  # bonus dla autora wiadomości, która trafi na tablicę najlepszych
KOPIA_W_DM = CFG.get("kopia_w_dm", True)  # co poniedziałek spakowana baza w prywatnej wiadomości do właściciela
AUTOMOD = {
    "wlaczony": True,
    "flood_wiadomosci": 6, "flood_sekundy": 8,          # 6 wiadomości w 8 s
    "powtorzenia": 3, "powtorzenia_sekundy": 30,        # ta sama wiadomość 3x w 30 s
    "oznaczenia": 5,                                    # 5+ oznaczonych osób/ról w jednej wiadomości
    "caps_min_liter": 15, "caps_procent": 75,           # wiadomość pisana CAPSLOCKIEM
    "wyciszenia_min": [5, 30, 120],                     # kolejne wyciszenia w ciągu doby
    **CFG.get("automod", {}),
}
TOKEN_API = os.getenv("PANEL_API_TOKEN", "")
POWITANIA = CFG.get("powitania", [
    "Witaj {uzytkownik}! Rozgość się i czuj się jak u siebie.",
    "Cześć {uzytkownik}! Wpadaj na czat i przywitaj się z resztą.",
    "Super, że jesteś, {uzytkownik}! Witamy na {serwer}.",
])

DAILY_BAZA = 50
DAILY_ZA_DZIEN = 10
DAILY_MAX = 150

XP_WIADOMOSC = (15, 25)
XP_VOICE_NA_MINUTE = 10
COOLDOWN_XP_SEKUNDY = 60

STREFA = ZoneInfo(CFG.get("strefa_czasowa", "Europe/Warsaw"))
KOLOR_KARTY = (88, 101, 242)


intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.voice_states = True
intents.moderation = True


class Bot(commands.Bot):
    async def setup_hook(self):
        # Rejestracja widoków, żeby przyciski ticketów działały po restarcie
        self.add_view(PanelTicketow())
        self.add_view(ZamknijTicket())
        await uruchom_api()

    async def on_ready_sync(self):
        """Rejestruje slash-komendy na serwerach bota (natychmiast, bez czekania na globalną propagację)."""
        for guild in self.guilds:
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        print(f"Zsynchronizowano slash-komendy ({len(self.tree.get_commands())})")


bot = Bot(command_prefix=CFG.get("prefix", "!"), intents=intents)


# ================= BAZA DANYCH =================

def wczytaj_baze():
    if os.path.exists(PLIK_BAZY):
        with open(PLIK_BAZY, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def zapisz_baze(dane):
    # Zapis atomowy: najpierw plik tymczasowy, potem podmiana
    tmp = PLIK_BAZY + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dane, f, indent=4, ensure_ascii=False)
    os.replace(tmp, PLIK_BAZY)


def meta(dane):
    return dane.setdefault("METADATA", {})


def tylko_uzytkownicy(dane):
    return {k: v for k, v in dane.items() if k != "METADATA"}


def profil_uzytkownika(dane, user_id):
    return dane.setdefault(str(user_id), {"xp": 0, "monthly_xp": 0, "last_msg": 0})


def dodaj_xp(dane, user_id, ile):
    p = profil_uzytkownika(dane, user_id)
    p["xp"] = p.get("xp", 0) + ile
    p["monthly_xp"] = p.get("monthly_xp", 0) + ile
    return p["xp"]


# ================= ODZNAKI =================

# pole – licznik w profilu użytkownika, prog – wartość potrzebna do zdobycia
ODZNAKI = [
    {"id": "wiad_100", "emoji": "💬", "nazwa": "Gaduła", "opis": "Napisz 100 wiadomości", "pole": "wiadomosci", "prog": 100},
    {"id": "wiad_1000", "emoji": "🗣️", "nazwa": "Dusza towarzystwa", "opis": "Napisz 1000 wiadomości", "pole": "wiadomosci", "prog": 1000},
    {"id": "voice_10h", "emoji": "🎤", "nazwa": "Głos serwera", "opis": "Spędź 10 godzin na kanałach głosowych", "pole": "voice_min", "prog": 600},
    {"id": "voice_100h", "emoji": "🎧", "nazwa": "Mieszkaniec voice'a", "opis": "Spędź 100 godzin na kanałach głosowych", "pole": "voice_min", "prog": 6000},
    {"id": "daily_7", "emoji": "🔥", "nazwa": "Tydzień z rzędu", "opis": "Odbierz /daily 7 dni z rzędu", "pole": "max_seria", "prog": 7},
    {"id": "daily_30", "emoji": "💎", "nazwa": "Miesiąc z rzędu", "opis": "Odbierz /daily 30 dni z rzędu", "pole": "max_seria", "prog": 30},
    {"id": "xp_10k", "emoji": "⭐", "nazwa": "10 tysięcy XP", "opis": "Zdobądź 10 000 XP", "pole": "xp", "prog": 10000},
    {"id": "xp_100k", "emoji": "🌟", "nazwa": "100 tysięcy XP", "opis": "Zdobądź 100 000 XP", "pole": "xp", "prog": 100000},
    {"id": "gospodarz", "emoji": "🏠", "nazwa": "Gospodarz", "opis": "Stwórz 10 własnych pokoi głosowych", "pole": "pokoje", "prog": 10},
    {"id": "dj", "emoji": "🎵", "nazwa": "DJ", "opis": "Puść 25 utworów przez bota", "pole": "utwory", "prog": 25},
    {"id": "vip", "emoji": "👑", "nazwa": "Użytkownik miesiąca", "opis": "Wygraj miesięczny wyścig o VIP", "pole": "vip_razy", "prog": 1},
    {"id": "solenizant", "emoji": "🎂", "nazwa": "Solenizant", "opis": "Ustaw swoje urodziny komendą /urodziny", "pole": "urodziny_ustawione", "prog": 1},
]


def przyznaj_odznaki(dane, user_id):
    """Sprawdza progi i zapisuje nowe odznaki. Zwraca listę nowo zdobytych."""
    p = profil_uzytkownika(dane, user_id)
    zdobyte = p.setdefault("odznaki", {})
    nowe = []
    for o in ODZNAKI:
        if o["id"] not in zdobyte and p.get(o["pole"], 0) >= o["prog"]:
            zdobyte[o["id"]] = datetime.now(STREFA).date().isoformat()
            nowe.append(o)
    return nowe


async def oglos_odznaki(user_id, nowe):
    kanal = bot.get_channel(ID_KANALU_CZATU)
    if not kanal or not nowe:
        return
    lista = "\n".join(f"{o['emoji']} **{o['nazwa']}** – {o['opis'].lower()}" for o in nowe)
    embed = discord.Embed(
        title="🏅 Nowa odznaka!" if len(nowe) == 1 else "🏅 Nowe odznaki!",
        description=f"<@{user_id}> zdobywa:\n{lista}\n\nWszystkie odznaki: `/odznaki`",
        color=discord.Color.gold(),
    )
    await kanal.send(embed=embed)


def zaktualizuj_katalog_i_przyznaj_wstecz():
    """Przy starcie: katalog odznak dla strony + ciche przyznanie odznak za to, co już ktoś osiągnął."""
    dane = wczytaj_baze()
    meta(dane)["odznaki_katalog"] = ODZNAKI
    for uid, p in tylko_uzytkownicy(dane).items():
        p.setdefault("max_seria", p.get("daily_streak", 0))
        przyznaj_odznaki(dane, uid)
    zapisz_baze(dane)


def bez_xp(member):
    return any(rola.id in ROLE_BEZ_XP for rola in getattr(member, "roles", []))


def info_rangi(xp):
    """Zwraca (id_aktualnej_roli, próg_aktualny, próg_następny)."""
    aktualna_id, prog_od, prog_do = None, 0, None
    for prog in sorted(RANGI):
        if xp >= prog:
            aktualna_id, prog_od = RANGI[prog], prog
        elif prog_do is None:
            prog_do = prog
    return aktualna_id, prog_od, prog_do


def przytnij(tekst, limit=1000):
    if not tekst or len(tekst) <= limit:
        return tekst
    return tekst[:limit] + "..."


async def sprawdz_range(member, xp):
    rola_id, _, _ = info_rangi(xp)
    if not rola_id:
        return

    nowa_rola = member.guild.get_role(rola_id)
    if not nowa_rola or nowa_rola in member.roles:
        return

    stare_role = [
        r for r in (member.guild.get_role(i) for i in RANGI.values() if i != rola_id)
        if r and r in member.roles
    ]
    if stare_role:
        await member.remove_roles(*stare_role)
    await member.add_roles(nowa_rola)

    kanal = bot.get_channel(ID_KANALU_CZATU)
    if kanal:
        embed = discord.Embed(
            title="🎉 Awans!",
            description=f"Gratulacje {member.mention}! Zdobywasz rangę **{nowa_rola.name}**! 🚀",
            color=discord.Color.green(),
        )
        await kanal.send(embed=embed)


# ================= START I ZADANIA CYKLICZNE =================

@bot.event
async def on_ready():
    print(f"Zalogowano jako {bot.user}")
    if not getattr(bot, "_zsynchronizowano", False):
        try:
            await bot.on_ready_sync()
            bot._zsynchronizowano = True
        except discord.HTTPException as e:
            print(f"[Slash] Błąd synchronizacji: {e}")
    await posprzataj_pokoje_jtc()
    zaktualizuj_katalog_i_przyznaj_wstecz()
    await uzupelnij_historie_vip()
    for petla in (przypomnienie_bump, codzienny_mem, naliczaj_xp_voice, rotacja_statusu,
                  rotacja_vip, sprawdz_twitch, sprawdz_youtube, sprawdz_youtube_live, zapisz_licznik_wiadomosci,
                  urodziny_petla, liczniki_kanalow, podsumowanie_tygodnia, kopia_tygodniowa, harmonogram):
        if not petla.is_running():
            petla.start()
    bot.loop.create_task(przelicz_rangi())


async def przelicz_rangi():
    """Po starcie nadaje rangi, które się należą (np. po dodaniu nowych progów w configu)."""
    dane = wczytaj_baze()
    for guild in bot.guilds:
        for uid, p in tylko_uzytkownicy(dane).items():
            member = guild.get_member(int(uid))
            if member and not member.bot:
                try:
                    await sprawdz_range(member, p.get("xp", 0))
                except discord.HTTPException:
                    pass
                await asyncio.sleep(0.5)


async def posprzataj_pokoje_jtc():
    """Usuwa puste pokoje Join-to-Create, które zostały po restarcie bota."""
    dane = wczytaj_baze()
    m = meta(dane)
    zostaja = []
    for kanal_id in m.get("jtc", []):
        kanal = bot.get_channel(kanal_id)
        if kanal is None:
            continue
        if any(not czl.bot for czl in kanal.members):
            zostaja.append(kanal_id)
            continue
        try:
            await kanal.delete()
        except discord.HTTPException:
            zostaja.append(kanal_id)
    m["jtc"] = zostaja
    zapisz_baze(dane)


@tasks.loop(minutes=5)
async def rotacja_statusu():
    czlonkowie = sum(g.member_count or 0 for g in bot.guilds)
    aktywnosci = [discord.Activity(type=discord.ActivityType.watching, name=f"{czlonkowie} osób na serwerze")]
    for s in STATUSY:
        tekst = s["tekst"].format(czlonkowie=czlonkowie)
        if s.get("typ") == "oglada":
            aktywnosci.append(discord.Activity(type=discord.ActivityType.watching, name=tekst))
        else:
            aktywnosci.append(discord.Game(name=tekst))
    await bot.change_presence(activity=random.choice(aktywnosci))


@tasks.loop(minutes=1)
async def naliczaj_xp_voice():
    dane = wczytaj_baze()
    zmiana = False
    do_ogloszenia = []
    for guild in bot.guilds:
        for vc in guild.voice_channels:
            if guild.afk_channel and vc.id == guild.afk_channel.id:
                continue
            aktywni = [m for m in vc.members if not m.bot and m.voice
                       and not (m.voice.self_mute or m.voice.mute or m.voice.self_deaf or m.voice.deaf)]
            if len(aktywni) < 2:
                continue  # XP za voice tylko za rozmowę – samemu na kanale się nie nalicza
            for member in vc.members:
                if member.bot or bez_xp(member):
                    continue
                v = member.voice
                if v.self_mute or v.mute or v.self_deaf or v.deaf:
                    continue
                xp = dodaj_xp(dane, member.id, XP_VOICE_NA_MINUTE)
                p = profil_uzytkownika(dane, member.id)
                p["voice_min"] = p.get("voice_min", 0) + 1
                dopisz_aktywnosc(dane, "v")
                nowe = przyznaj_odznaki(dane, member.id)
                if nowe:
                    do_ogloszenia.append((member.id, nowe))
                zmiana = True
                bot.loop.create_task(sprawdz_range(member, xp))
    if zmiana:
        zapisz_baze(dane)
    for uid, nowe in do_ogloszenia:
        await oglos_odznaki(uid, nowe)


@tasks.loop(minutes=60)
async def rotacja_vip():
    """Pierwszego dnia miesiąca nadaje rolę VIP najaktywniejszej osobie i zeruje licznik miesięczny."""
    teraz = datetime.now(STREFA)
    if teraz.day != 1:
        return

    dane = wczytaj_baze()
    m = meta(dane)
    if m.get("ostatni_reset") == teraz.month:
        return

    uzytkownicy = {k: v for k, v in tylko_uzytkownicy(dane).items() if jest_na_serwerze(k)}
    if not uzytkownicy:
        return

    najlepszy_id = max(uzytkownicy, key=lambda k: uzytkownicy[k].get("monthly_xp", 0))
    najlepszy_wynik = uzytkownicy[najlepszy_id].get("monthly_xp", 0)

    if najlepszy_wynik > 0:
        for guild in bot.guilds:
            rola_vip = guild.get_role(ID_ROLI_VIP)
            if not rola_vip:
                continue
            for member in rola_vip.members:
                await member.remove_roles(rola_vip)

            nowy_vip = guild.get_member(int(najlepszy_id))
            if not nowy_vip:
                continue
            await nowy_vip.add_roles(rola_vip)

            kanal = bot.get_channel(ID_KANALU_CZATU)
            if kanal:
                embed = discord.Embed(
                    title="👑 Użytkownik miesiąca (VIP)",
                    description=(
                        f"Tytuł VIP za najwyższą aktywność w minionym miesiącu zdobywa {nowy_vip.mention} "
                        f"z wynikiem **{najlepszy_wynik} pkt**!\n\n"
                        "Licznik miesięczny został wyzerowany – walka o tytuł rusza od nowa."
                    ),
                    color=discord.Color.gold(),
                )
                await kanal.send(embed=embed)

    if najlepszy_wynik > 0:
        miesiac = (teraz.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        m.setdefault("vip_historia", []).append({"miesiac": miesiac, "id": najlepszy_id, "pkt": najlepszy_wynik})
        p = dane[najlepszy_id]
        p["vip_razy"] = p.get("vip_razy", 0) + 1
        nowe = przyznaj_odznaki(dane, najlepszy_id)
    else:
        nowe = []
    for k in uzytkownicy:
        dane[k]["monthly_xp"] = 0
    m["ostatni_reset"] = teraz.month
    zapisz_baze(dane)
    await oglos_odznaki(najlepszy_id, nowe)


async def uzupelnij_historie_vip():
    """Jednorazowo: jeśli nie ma historii VIP, zapisuje obecnego VIP-a jako zwycięzcę poprzedniego miesiąca."""
    dane = wczytaj_baze()
    m = meta(dane)
    if "vip_historia" in m:
        return
    m["vip_historia"] = []
    miesiac = (datetime.now(STREFA).replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    for guild in bot.guilds:
        rola_vip = guild.get_role(ID_ROLI_VIP)
        for member in (rola_vip.members if rola_vip else []):
            m["vip_historia"].append({"miesiac": miesiac, "id": str(member.id), "pkt": None})
            p = profil_uzytkownika(dane, member.id)
            p["vip_razy"] = max(1, p.get("vip_razy", 0))
            przyznaj_odznaki(dane, member.id)
    zapisz_baze(dane)


@rotacja_vip.before_loop
async def przed_rotacja_vip():
    await bot.wait_until_ready()


# ================= OGŁOSZENIA (YOUTUBE + TWITCH) =================

def kanal_ogloszen(zapasowy=None):
    return bot.get_channel(ID_KANALU_OGLOSZEN) or zapasowy


def platforma_streamow():
    """'youtube', 'twitch' albo 'oba' – ustawiane komendą !stream."""
    return meta(wczytaj_baze()).get("platforma_streamow", "twitch")


async def ogloszenie_film(kanal, link, tytul=None):
    tytul_txt = f"\n**{tytul}**" if tytul else ""
    await kanal.send(f"🎬 **Nowy film na YouTube!** <@&{ID_ROLI_YT}>{tytul_txt}\n\n{link}")


async def ogloszenie_live(kanal, link, tytul=None, gra=None, miniatura=None, platforma="twitch"):
    opis = ""
    if tytul:
        opis += f"**{tytul}**\n"
    if gra:
        opis += f"🎮 Gra: **{gra}**\n"
    opis += f"\n📺 **Oglądaj:** {link}"
    kolor = 0xFF0000 if platforma == "youtube" else 0x9146FF
    nazwa = "YouTube" if platforma == "youtube" else "Twitch"
    embed = discord.Embed(title=f"🔴 Stream na żywo na {nazwa}!", description=opis, color=kolor, url=link)
    if miniatura:
        embed.set_image(url=miniatura)
    await kanal.send(content=f"<@&{ID_ROLI_TWITCH}>", embed=embed)


twitch_token = {"wartosc": None, "wygasa": 0}
# Stan dla sekcji twórcy na stronie (API /tworca) – trzymany w pamięci, odświeżany przez pętle
stan_tworcy = {"twitch": {"live": False}, "youtube": [], "youtube_live": {"live": False}}
NAGLOWKI_YT = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                             "Chrome/124.0 Safari/537.36", "Accept-Language": "pl,en;q=0.8",
               "Cookie": "CONSENT=YES+cb; SOCS=CAI"}  # bez tego YouTube w UE pokazuje stronę zgody na cookies


async def strona_youtube(session, url):
    async with session.get(url, headers=NAGLOWKI_YT, timeout=aiohttp.ClientTimeout(total=20)) as r:
        return await r.text() if r.status == 200 else ""


def wyciagnij(wzor, tekst):
    m = re.search(wzor, tekst)
    return m.group(1) if m else None


async def czy_transmisja(session, video_id):
    """True, jeśli film to transmisja na żywo (trwająca, zaplanowana albo zapis po streamie)."""
    html = await strona_youtube(session, f"https://www.youtube.com/watch?v={video_id}")
    return '"isLiveContent":true' in html or '"isUpcoming":true' in html


async def token_twitch(session):
    """Token aplikacji Twitch (client credentials), odświeżany przed wygaśnięciem."""
    if twitch_token["wartosc"] and time.time() < twitch_token["wygasa"] - 60:
        return twitch_token["wartosc"]
    async with session.post("https://id.twitch.tv/oauth2/token", params={
        "client_id": TWITCH_CLIENT_ID,
        "client_secret": TWITCH_CLIENT_SECRET,
        "grant_type": "client_credentials",
    }) as r:
        d = await r.json()
    twitch_token["wartosc"] = d["access_token"]
    twitch_token["wygasa"] = time.time() + d.get("expires_in", 3600)
    return twitch_token["wartosc"]


@tasks.loop(minutes=2)
async def sprawdz_twitch():
    if not (TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET and TWITCH_LOGIN) or platforma_streamow() == "youtube":
        stan_tworcy["twitch"] = {"live": False}
        return
    kanal = kanal_ogloszen()
    if not kanal:
        return
    try:
        async with aiohttp.ClientSession() as session:
            token = await token_twitch(session)
            naglowki = {"Client-ID": TWITCH_CLIENT_ID, "Authorization": f"Bearer {token}"}
            async with session.get("https://api.twitch.tv/helix/streams",
                                   params={"user_login": TWITCH_LOGIN}, headers=naglowki) as r:
                if r.status == 401:
                    twitch_token["wartosc"] = None
                    return
                if r.status != 200:
                    return
                d = await r.json()

        stream = d["data"][0] if d.get("data") else None
        if not stream:
            stan_tworcy["twitch"] = {"live": False}
            return
        stan_tworcy["twitch"] = {"live": True, "tytul": stream.get("title"), "gra": stream.get("game_name"),
                                 "widzowie": stream.get("viewer_count"), "od": stream.get("started_at"),
                                 "miniatura": stream["thumbnail_url"].replace("{width}", "640").replace("{height}", "360")}

        dane = wczytaj_baze()
        m = meta(dane)
        # Zapamiętujemy ID streamu, żeby nie ogłaszać tego samego live dwa razy
        if m.get("twitch_stream_id") == stream["id"]:
            return
        m["twitch_stream_id"] = stream["id"]
        zapisz_baze(dane)

        miniatura = (stream["thumbnail_url"]
                     .replace("{width}", "1280").replace("{height}", "720")
                     + f"?t={int(time.time())}")
        await ogloszenie_live(kanal, f"https://twitch.tv/{TWITCH_LOGIN}",
                              tytul=stream.get("title"), gra=stream.get("game_name"), miniatura=miniatura)
    except Exception as e:
        print(f"[Twitch] Błąd: {e}")


@tasks.loop(minutes=5)
async def sprawdz_youtube():
    if not YOUTUBE_CHANNEL_ID.startswith("UC"):
        return
    kanal = kanal_ogloszen()
    if not kanal:
        return
    try:
        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={YOUTUBE_CHANNEL_ID}"
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as r:
                if r.status != 200:
                    return
                tekst = await r.text()

        ns = {"atom": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
        root = ET.fromstring(tekst)
        filmy = [
            (e.find("yt:videoId", ns).text, e.find("atom:title", ns).text)
            for e in root.findall("atom:entry", ns)
        ]
        if not filmy:
            return
        stan_tworcy["youtube"] = [
            {"id": e.find("yt:videoId", ns).text, "tytul": e.find("atom:title", ns).text,
             "data": (e.find("atom:published", ns).text or "")[:10]}
            for e in root.findall("atom:entry", ns)[:3]]

        dane = wczytaj_baze()
        m = meta(dane)
        widziane = m.get("yt_widziane")

        if widziane is None:
            # Pierwsze uruchomienie: zapisujemy istniejące filmy, żeby nie ogłaszać starych
            m["yt_widziane"] = [v for v, _ in filmy]
            zapisz_baze(dane)
            return

        nowe = [(v, t) for v, t in filmy if v not in widziane]
        if not nowe:
            return
        if platforma_streamow() != "twitch" and not transmisje_wczytane:
            return  # najpierw lista transmisji – inaczej zapis streamu mógłby pójść jako nowy film

        m["yt_widziane"] = ([v for v, _ in nowe] + widziane)[:50]
        zapisz_baze(dane)

        vid, tytul = nowe[0]
        # Transmisja też trafia na listę filmów – ogłaszamy ją tylko raz, jako stream
        if vid in znane_transmisje or vid in m.get("yt_transmisje", []):
            return
        await ogloszenie_film(kanal, f"https://www.youtube.com/watch?v={vid}", tytul)
    except Exception as e:
        print(f"[YouTube] Błąd: {e}")


def lista_transmisji(kanal_id, ile=6):
    """Zakładka „Na żywo” kanału przez yt-dlp (bez klucza API). Sama lista działa też z serwerów w centrach danych,
    gdzie YouTube blokuje strony filmów. live_status: is_live / is_upcoming / was_live."""
    opcje = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": True, "playlistend": ile}
    with yt_dlp.YoutubeDL(opcje) as y:
        info = y.extract_info(f"https://www.youtube.com/channel/{kanal_id}/streams", download=False)
    return [{"id": e.get("id"), "tytul": e.get("title") or "", "status": e.get("live_status")}
            for e in (info or {}).get("entries") or [] if e.get("id")]


znane_transmisje = set()  # ID transmisji z kanału – żeby zapis streamu nie poszedł jako „Nowy film”
transmisje_wczytane = False


@tasks.loop(minutes=2)
async def sprawdz_youtube_live():
    """Wykrywa transmisję na żywo na kanale YouTube i ogłasza ją jak stream z Twitcha."""
    if not YOUTUBE_CHANNEL_ID.startswith("UC") or platforma_streamow() == "twitch":
        stan_tworcy["youtube_live"] = {"live": False}
        return
    try:
        lista = await asyncio.to_thread(lista_transmisji, YOUTUBE_CHANNEL_ID)
    except Exception as e:
        print(f"[YouTube live] Błąd: {str(e)[:200]}")
        return
    global transmisje_wczytane
    znane_transmisje.update(x["id"] for x in lista)
    transmisje_wczytane = True
    if not stan_tworcy["youtube"]:
        # Kanał bez zwykłych filmów – na stronie pokazujemy ostatnie transmisje
        stan_tworcy["youtube"] = [{"id": x["id"], "tytul": x["tytul"], "data": ""}
                                  for x in lista if x["status"] == "was_live"][:3]
    teraz = next((x for x in lista if x["status"] == "is_live"), None)
    if not teraz:
        stan_tworcy["youtube_live"] = {"live": False}
        return
    vid, tytul = teraz["id"], teraz["tytul"]
    link = f"https://www.youtube.com/watch?v={vid}"
    stan_tworcy["youtube_live"] = {"live": True, "id": vid, "tytul": tytul, "link": link,
                                   "miniatura": f"https://i.ytimg.com/vi/{vid}/mqdefault_live.jpg"}
    dane = wczytaj_baze()
    m = meta(dane)
    transmisje = m.setdefault("yt_transmisje", [])
    if vid in transmisje:
        return  # tę transmisję już ogłosiliśmy
    transmisje.insert(0, vid)
    del transmisje[30:]
    zapisz_baze(dane)
    print(f"[YouTube live] Start transmisji {vid}: {tytul}")
    kanal = kanal_ogloszen()
    if kanal:
        await ogloszenie_live(kanal, link, tytul, miniatura=f"https://i.ytimg.com/vi/{vid}/hqdefault_live.jpg",
                              platforma="youtube")


@sprawdz_youtube_live.before_loop
async def przed_youtube_live():
    await bot.wait_until_ready()


@bot.command()
@commands.has_permissions(administrator=True)
async def stream(ctx, platforma: str = ""):
    """!stream youtube / twitch / oba – gdzie streamujesz (powiadomienia i karta na stronie)."""
    platforma = platforma.lower()
    if platforma not in ("youtube", "twitch", "oba"):
        await ctx.send(f"Teraz: **{platforma_streamow()}**. Użycie: `!stream youtube`, `!stream twitch` albo `!stream oba`.")
        return
    dane = wczytaj_baze()
    meta(dane)["platforma_streamow"] = platforma
    zapisz_baze(dane)
    await ctx.send(f"📺 Powiadomienia o streamach: **{platforma}**.")


@sprawdz_twitch.before_loop
@sprawdz_youtube.before_loop
async def przed_ogloszeniami():
    await bot.wait_until_ready()


# ================= EVENTY I LOGI =================

def transkrypt_html(kanal, wiadomosci):
    """Czytelny zapis ticketu: strona HTML z awatarami, godzinami, obrazkami i załącznikami."""
    wiersze = []
    for m in wiadomosci:
        czas = m.created_at.astimezone(STREFA).strftime("%d.%m.%Y %H:%M")
        tresc = html_escape(m.content or "").replace("\n", "<br>")
        dodatki = ""
        for z in m.attachments:
            if (z.content_type or "").startswith("image/"):
                dodatki += f'<a href="{html_escape(z.url)}"><img class="obraz" src="{html_escape(z.url)}" alt=""></a>'
            else:
                dodatki += f'<div class="plik">📎 <a href="{html_escape(z.url)}">{html_escape(z.filename)}</a></div>'
        for e in m.embeds:
            if e.title or e.description:
                dodatki += (f'<div class="embed"><b>{html_escape(e.title or "")}</b>'
                            f'<div>{html_escape(e.description or "").replace(chr(10), "<br>")}</div></div>')
        bot_znak = ' <span class="bot">BOT</span>' if m.author.bot else ""
        wiersze.append(
            f'<div class="wiad"><img class="awatar" src="{html_escape(m.author.display_avatar.url)}" alt="">'
            f'<div><div class="naglowek"><b>{html_escape(m.author.display_name)}</b>{bot_znak}'
            f'<span class="czas">{czas}</span></div><div class="tresc">{tresc}</div>{dodatki}</div></div>')
    return f"""<!DOCTYPE html><html lang="pl"><head><meta charset="utf-8"><title>{html_escape(kanal.name)}</title>
<style>body{{background:#313338;color:#dbdee1;font:15px/1.45 system-ui,sans-serif;margin:0;padding:24px}}
h1{{font-size:18px;margin:0 0 4px}}p.info{{color:#949ba4;margin:0 0 20px}}.wiad{{display:flex;gap:14px;padding:8px 0}}
.awatar{{width:40px;height:40px;border-radius:50%;flex:none}}.naglowek b{{color:#f2f3f5}}.czas{{color:#949ba4;font-size:12px;margin-left:8px}}
.bot{{background:#5865f2;color:#fff;font-size:10px;padding:1px 5px;border-radius:3px;margin-left:6px}}
.tresc{{white-space:normal;word-wrap:break-word}}.obraz{{max-width:420px;max-height:320px;border-radius:6px;margin-top:6px;display:block}}
.embed{{border-left:4px solid #5865f2;background:#2b2d31;padding:8px 12px;border-radius:4px;margin-top:6px;max-width:520px}}
.plik a,a{{color:#00a8fc}}</style></head><body>
<h1>🎫 {html_escape(kanal.name)}</h1><p class="info">Wiadomości: {len(wiadomosci)} · zapisano {datetime.now(STREFA):%d.%m.%Y %H:%M}</p>
{"".join(wiersze)}</body></html>"""


async def wyslij_log(embed, **kwargs):
    kanal = bot.get_channel(ID_KANALU_LOGOW)
    if kanal:
        await kanal.send(embed=embed, **kwargs)


def embed_uzytkownika(tytul, kolor, user):
    embed = discord.Embed(title=tytul, color=kolor)
    embed.add_field(name="Użytkownik", value=f"{user.mention} ({user.name})", inline=False)
    return embed


@bot.event
async def on_voice_state_update(member, before, after):
    guild = member.guild

    # Muzyka: czyścimy kolejkę, gdy bot został rozłączony albo został sam na kanale
    if member.id == bot.user.id and after.channel is None:
        wyczysc_muzyke(guild.id)
    vc = guild.voice_client
    if vc and vc.channel and not any(not m.bot for m in vc.channel.members):
        wyczysc_muzyke(guild.id)
        await vc.disconnect()

    # Join-to-Create: tworzenie prywatnego pokoju
    if after.channel and after.channel.id == ID_KANALU_JTC and not member.bot:
        nowy_kanal = await guild.create_voice_channel(
            name=NAZWA_POKOJU.format(uzytkownik=member.display_name)[:100],
            category=after.channel.category,
        )
        dane = wczytaj_baze()
        meta(dane).setdefault("jtc", []).append(nowy_kanal.id)
        meta(dane).setdefault("jtc_wlasciciele", {})[str(nowy_kanal.id)] = member.id
        p = profil_uzytkownika(dane, member.id)
        p["pokoje"] = p.get("pokoje", 0) + 1
        nowe = przyznaj_odznaki(dane, member.id)
        zapisz_baze(dane)
        await oglos_odznaki(member.id, nowe)
        try:
            await member.move_to(nowy_kanal)
            await nowy_kanal.send(embed=embed_pokoju(nowy_kanal, member.id), view=przyciski_pokoju())
        except discord.HTTPException:
            await nowy_kanal.delete()

    # Join-to-Create: usuwanie pustego pokoju
    if before.channel:
        dane = wczytaj_baze()
        lista_jtc = meta(dane).get("jtc", [])
        if before.channel.id in lista_jtc and not any(not m.bot for m in before.channel.members):
            try:
                await before.channel.delete()
            except discord.NotFound:
                pass
            lista_jtc.remove(before.channel.id)
            meta(dane).get("jtc_wlasciciele", {}).pop(str(before.channel.id), None)
            zapisz_baze(dane)
        elif (before.channel.id in lista_jtc and before.channel != after.channel
              and meta(dane).get("jtc_wlasciciele", {}).get(str(before.channel.id)) == member.id):
            # Właściciel wyszedł, ale ktoś został – pokój przejmuje pierwsza osoba na kanale
            nastepca = next((m for m in before.channel.members if not m.bot), None)
            if nastepca:
                meta(dane)["jtc_wlasciciele"][str(before.channel.id)] = nastepca.id
                zapisz_baze(dane)
                try:
                    await before.channel.send(f"👑 {nastepca.mention} przejmuje pokój – panel sterowania jest wyżej.",
                                              allowed_mentions=discord.AllowedMentions(users=True))
                except discord.HTTPException:
                    pass


@bot.event
async def on_member_join(member):
    rola = member.guild.get_role(ID_ROLI_NOWY)
    if rola:
        await member.add_roles(rola)

    kanal_powitan = bot.get_channel(ID_KANALU_POWITAN)
    if kanal_powitan:
        powitania = [p.format(uzytkownik=member.mention, serwer=NAZWA_SERWERA) for p in POWITANIA]
        plik = None
        if GRAFIKA_POWITALNA:
            try:
                avatar_bytes = await member.display_avatar.replace(size=256, format="png").read()
                obraz = await asyncio.to_thread(rysuj_powitanie, avatar_bytes, member.display_name,
                                                member.guild.member_count, member.guild.name)
                plik = discord.File(obraz, filename="powitanie.png")
            except Exception as e:
                print(f"[Powitanie] Błąd grafiki: {e}")
        tekst = random.choice(powitania)
        if OKRES_PROBNY_GODZ:
            tekst += f"\n-# 🔗 Linki możesz wrzucać po {OKRES_PROBNY_GODZ} h na serwerze – zajrzyj do regulaminu."
        await kanal_powitan.send(tekst, file=plik, view=przycisk_powitania(member.id))

    await wyslij_log(embed_uzytkownika("📥 Nowy użytkownik", discord.Color.green(), member))
    await sprawdz_swieze_konto(member)


@bot.event
async def on_member_remove(member):
    await wyslij_log(embed_uzytkownika("👋 Użytkownik opuścił serwer", discord.Color.dark_gray(), member))


@bot.event
async def on_member_ban(guild, user):
    await wyslij_log(embed_uzytkownika("🔨 Użytkownik zbanowany", discord.Color.dark_red(), user))


@bot.event
async def on_member_unban(guild, user):
    await wyslij_log(embed_uzytkownika("🔓 Cofnięto bana", discord.Color.blue(), user))


@bot.event
async def on_message_delete(message):
    if message.author.bot or not message.guild or message.id in usuniete_przez_automod:
        return
    embed = discord.Embed(title="🗑️ Usunięta wiadomość", color=discord.Color.red())
    embed.add_field(name="Autor", value=message.author.mention, inline=True)
    embed.add_field(name="Kanał", value=message.channel.mention, inline=True)
    embed.add_field(name="Treść", value=przytnij(message.content) or "*Brak tekstu (plik/zdjęcie)*", inline=False)
    await wyslij_log(embed)


@bot.event
async def on_message_edit(before, after):
    if before.author.bot or not before.guild or before.content == after.content:
        return
    embed = discord.Embed(title="✏️ Edytowana wiadomość", color=discord.Color.orange())
    embed.add_field(name="Autor", value=before.author.mention, inline=True)
    embed.add_field(name="Kanał", value=before.channel.mention, inline=True)
    embed.add_field(name="Przed", value=przytnij(before.content) or "*Brak*", inline=False)
    embed.add_field(name="Po", value=przytnij(after.content) or "*Brak*", inline=False)
    embed.add_field(name="Link", value=f"[Przejdź do wiadomości]({after.jump_url})", inline=False)
    await wyslij_log(embed)


ZAKAZANE_LINKI = ("discord.gg/", "discord.com/invite/")


async def obsluz_reklame(message):
    """Usuwa zaproszenia na inne serwery, liczy ostrzeżenia i po 3 nakłada timeout."""
    await message.delete()

    dane = wczytaj_baze()
    ostrzezenia = meta(dane).setdefault("ostrzezenia", {})
    uid = str(message.author.id)
    ostrzezenia[uid] = ostrzezenia.get(uid, 0) + 1
    liczba = ostrzezenia[uid]
    if liczba >= 3:
        ostrzezenia[uid] = 0
    zapisz_baze(dane)

    await message.channel.send(
        f"⚠️ {message.author.mention}, zakaz reklamowania! (Ostrzeżenie {liczba}/3)",
        delete_after=5,
    )

    kara = "Brak (tylko ostrzeżenie)"
    if liczba >= 3:
        try:
            await message.author.timeout(timedelta(hours=1), reason="Reklamowanie innych serwerów")
            kara = "Timeout na 1 godzinę"
        except discord.Forbidden:
            kara = "Błąd: bot ma za niskie uprawnienia"

    embed = discord.Embed(title="🚨 Wykryto reklamę", color=discord.Color.dark_red())
    embed.add_field(name="Użytkownik", value=message.author.mention, inline=True)
    embed.add_field(name="Status", value=f"Ostrzeżenie {liczba}/3\n**Akcja:** {kara}", inline=False)
    await wyslij_log(embed)


licznik_wiadomosci = {}  # user_id -> wiadomości od ostatniego zapisu
aktywnosc_wiadomosci = defaultdict(int)  # (data, godzina) -> wiadomości od ostatniego zapisu
DNI_AKTYWNOSCI = 35


def dopisz_aktywnosc(dane, rodzaj, ile=1, kiedy=None):
    """Mapa aktywności: meta["aktywnosc"][data] = {"w": [24 godziny wiadomości], "v": [24 godziny minut na voice]}."""
    kiedy = kiedy or datetime.now(STREFA)
    if isinstance(kiedy, tuple):
        dzien, godzina = kiedy
    else:
        dzien, godzina = kiedy.date().isoformat(), kiedy.hour
    akt = meta(dane).setdefault("aktywnosc", {})
    wpis = akt.setdefault(dzien, {"w": [0] * 24, "v": [0] * 24})
    wpis[rodzaj][godzina] += ile
    if len(akt) > DNI_AKTYWNOSCI:
        for stary in sorted(akt)[:-DNI_AKTYWNOSCI]:
            del akt[stary]


@tasks.loop(minutes=2)
async def zapisz_licznik_wiadomosci():
    if not licznik_wiadomosci and not aktywnosc_wiadomosci:
        return
    porcja = dict(licznik_wiadomosci)
    licznik_wiadomosci.clear()
    godziny = dict(aktywnosc_wiadomosci)
    aktywnosc_wiadomosci.clear()
    dane = wczytaj_baze()
    for kiedy, ile in godziny.items():
        dopisz_aktywnosc(dane, "w", ile, kiedy)
    do_ogloszenia = []
    for uid, ile in porcja.items():
        p = profil_uzytkownika(dane, uid)
        p["wiadomosci"] = p.get("wiadomosci", 0) + ile
        nowe = przyznaj_odznaki(dane, uid)
        if nowe:
            do_ogloszenia.append((uid, nowe))
    zapisz_baze(dane)
    for uid, nowe in do_ogloszenia:
        await oglos_odznaki(uid, nowe)


@bot.event
async def on_message(message):
    if message.author.bot or not message.guild:
        return
    if await automoderacja(message):
        return
    if await okres_probny(message):
        return
    teraz_lok = datetime.now(STREFA)
    aktywnosc_wiadomosci[(teraz_lok.date().isoformat(), teraz_lok.hour)] += 1
    if not bez_xp(message.author):
        licznik_wiadomosci[message.author.id] = licznik_wiadomosci.get(message.author.id, 0) + 1

    if not bez_xp(message.author):
        dane = wczytaj_baze()
        p = profil_uzytkownika(dane, message.author.id)
        teraz = time.time()
        if teraz - p.get("last_msg", 0) >= COOLDOWN_XP_SEKUNDY:
            xp = dodaj_xp(dane, message.author.id, random.randint(*XP_WIADOMOSC))
            p["last_msg"] = teraz
            nowe = przyznaj_odznaki(dane, message.author.id)
            zapisz_baze(dane)
            await sprawdz_range(message.author, xp)
            await oglos_odznaki(message.author.id, nowe)

    if not message.author.guild_permissions.administrator:
        if any(link in message.content.lower() for link in ZAKAZANE_LINKI):
            await obsluz_reklame(message)
            return

    await bot.process_commands(message)


@bot.check
async def tylko_na_kanale_komend(ctx):
    """Komendy działają tylko na kanale komend (wyjątki: administracja i !dodaj w tickecie)."""
    if not ID_KANALU_KOMEND or not ctx.guild:
        return True
    if ctx.author.guild_permissions.administrator or ctx.channel.id == ID_KANALU_KOMEND:
        return True
    if ctx.command and ctx.command.name == "dodaj" and czy_ticket(ctx.channel):
        return True
    raise ZlyKanal()


class ZlyKanal(commands.CheckFailure, app_commands.CheckFailure):
    pass


async def potwierdz(ctx, emoji, tekst):
    """Przy komendzie z '!' dodaje reakcję, przy slash-komendzie odpisuje (interakcja musi dostać odpowiedź)."""
    if ctx.interaction:
        await ctx.send(f"{emoji} {tekst}")
    else:
        await ctx.message.add_reaction(emoji)


@bot.event
async def on_command_error(ctx, error):
    # Slash-komendy owijają błędy – wyciągamy oryginalny
    while isinstance(error, (commands.HybridCommandError, commands.CommandInvokeError, app_commands.CommandInvokeError)) \
            and getattr(error, "original", None):
        error = error.original
    if isinstance(error, commands.CommandNotFound):
        return
    if isinstance(error, ZlyKanal):
        tekst = f"⚠️ {ctx.author.mention}, komend bota używaj na <#{ID_KANALU_KOMEND}>"
        if ctx.interaction:
            await ctx.send(tekst, ephemeral=True)
            return
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
        await ctx.send(tekst, delete_after=6)
        return
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("⛔ Nie masz uprawnień do tej komendy.", delete_after=5)
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"⚠️ Brakuje argumentu. Użycie: `{ctx.prefix}{ctx.command.qualified_name} {ctx.command.signature}`",
                       delete_after=8)
    elif isinstance(error, (commands.MemberNotFound, commands.BadArgument)):
        await ctx.send("⚠️ Nieprawidłowy argument.", delete_after=5)
    elif isinstance(error, commands.CheckFailure):
        await ctx.send("⛔ Ta komenda jest tylko dla właściciela serwera.", delete_after=5)
    else:
        print(f"[Komenda {ctx.command}] Błąd: {error}")


# ================= KARTA RANGI =================

SCIEZKI_CZCIONEK = [
    "font.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def czcionka(rozmiar):
    for sciezka in SCIEZKI_CZCIONEK:
        if os.path.exists(sciezka):
            return ImageFont.truetype(sciezka, rozmiar)
    return ImageFont.load_default(size=rozmiar)


def skroc(draw, tekst, font, max_szer):
    if draw.textlength(tekst, font=font) <= max_szer:
        return tekst
    while tekst and draw.textlength(tekst + "…", font=font) > max_szer:
        tekst = tekst[:-1]
    return tekst + "…"


def rysuj_karte(avatar_bytes, nazwa, ranga, xp, m_xp, prog_od, prog_do, miejsce, seria, odznaki=0):
    W, H = 934, 282
    akcent = KOLOR_KARTY
    szary = (181, 186, 193)
    img = Image.new("RGB", (W, H), (30, 31, 34))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((16, 16, W - 16, H - 16), radius=24, fill=(43, 45, 49))
    d.rounded_rectangle((16, 16, 28, H - 16), radius=6, fill=akcent)

    # Okrągły avatar z obwódką
    rozm = 190
    ax, ay = 50, (H - rozm) // 2
    d.ellipse((ax - 6, ay - 6, ax + rozm + 6, ay + rozm + 6), fill=akcent)
    try:
        avatar = ImageOps.fit(Image.open(io.BytesIO(avatar_bytes)).convert("RGBA"), (rozm, rozm))
    except Exception:
        avatar = Image.new("RGBA", (rozm, rozm), (*akcent, 255))
    maska = Image.new("L", (rozm, rozm), 0)
    ImageDraw.Draw(maska).ellipse((0, 0, rozm, rozm), fill=255)
    img.paste(avatar, (ax, ay), maska)

    f_duza, f_srednia, f_mala = czcionka(40), czcionka(28), czcionka(22)
    x0 = ax + rozm + 40
    prawa = W - 50

    # Miejsce w rankingu
    tekst_miejsca = f"#{miejsce}"
    szer_m = d.textlength(tekst_miejsca, font=f_duza)
    d.text((prawa - szer_m, 42), tekst_miejsca, font=f_duza, fill=akcent)
    d.text((prawa - szer_m - d.textlength("MIEJSCE ", font=f_mala) - 4, 56), "MIEJSCE", font=f_mala, fill=szary)

    # Nazwa i ranga
    max_szer_nazwy = prawa - szer_m - 160 - x0
    d.text((x0, 40), skroc(d, nazwa, f_duza, max_szer_nazwy), font=f_duza, fill=(255, 255, 255))
    d.text((x0, 96), f"Ranga: {ranga}", font=f_srednia, fill=szary)

    # Pasek postępu
    by, bh = 160, 34
    d.rounded_rectangle((x0, by, prawa, by + bh), radius=bh // 2, fill=(30, 31, 34))
    if prog_do:
        postep = (xp - prog_od) / (prog_do - prog_od)
        napis_xp = f"{xp:,} / {prog_do:,} XP".replace(",", " ")
    else:
        postep = 1.0
        napis_xp = f"{xp:,} XP · MAX".replace(",", " ")
    postep = max(0.0, min(1.0, postep))
    if postep > 0:
        koniec = x0 + max(bh, int((prawa - x0) * postep))
        d.rounded_rectangle((x0, by, koniec, by + bh), radius=bh // 2, fill=akcent)
    d.text((prawa - d.textlength(napis_xp, font=f_mala), by - 32), napis_xp, font=f_mala, fill=(255, 255, 255))

    # Punkty miesięczne i seria daily
    czesci = [f"Miesiąc: {m_xp:,} pkt".replace(",", " ")]
    if seria:
        czesci.append(f"Seria: {seria} dni")
    czesci.append(f"Odznaki: {odznaki}/{len(ODZNAKI)}")
    dol = " · ".join(czesci)
    d.text((x0, by + bh + 18), skroc(d, dol, czcionka(20), prawa - x0), font=czcionka(20), fill=szary)

    bufor = io.BytesIO()
    img.save(bufor, "PNG")
    bufor.seek(0)
    return bufor


def rysuj_powitanie(avatar_bytes, nazwa, numer, serwer):
    W, H = 1000, 360
    akcent = KOLOR_KARTY
    img = Image.new("RGB", (W, H), (30, 31, 34))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((14, 14, W - 14, H - 14), radius=28, fill=(43, 45, 49))
    d.rounded_rectangle((14, 14, 30, H - 14), radius=8, fill=akcent)  # pasek akcentu jak na karcie rangi

    rozm = 200
    ax, ay = 60, (H - rozm) // 2
    d.ellipse((ax - 8, ay - 8, ax + rozm + 8, ay + rozm + 8), fill=akcent)
    try:
        avatar = ImageOps.fit(Image.open(io.BytesIO(avatar_bytes)).convert("RGBA"), (rozm, rozm))
    except Exception:
        avatar = Image.new("RGBA", (rozm, rozm), (*akcent, 255))
    maska = Image.new("L", (rozm, rozm), 0)
    ImageDraw.Draw(maska).ellipse((0, 0, rozm, rozm), fill=255)
    img.paste(avatar, (ax, ay), maska)

    x0 = ax + rozm + 50
    d.text((x0, 88), "WITAJ NA SERWERZE", font=czcionka(28), fill=(181, 186, 193))
    d.text((x0, 128), skroc(d, nazwa, czcionka(56), W - x0 - 60), font=czcionka(56), fill=(255, 255, 255))
    d.text((x0, 208), skroc(d, serwer, czcionka(34), W - x0 - 60), font=czcionka(34), fill=akcent)
    d.text((x0, 258), f"Jesteś {numer}. osobą na serwerze!", font=czcionka(26), fill=(181, 186, 193))

    bufor = io.BytesIO()
    img.save(bufor, "PNG")
    bufor.seek(0)
    return bufor


# ================= KOMENDY: PROFIL, RANKINGI, DAILY =================

MEDALE = {1: "🥇", 2: "🥈", 3: "🥉"}


def jest_na_serwerze(user_id):
    """Czy osoba nadal jest na serwerze. Gdy bot nie zna jeszcze listy członków – zakładamy, że tak."""
    guild = bot.guilds[0] if bot.guilds else None
    if guild is None or not guild.chunked:
        return True
    return guild.get_member(int(user_id)) is not None


def posortuj(dane, klucz):
    """Ranking bez osób ukrytych w ustawieniach strony i bez tych, które opuściły serwer
    (ich XP zostaje w bazie – po powrocie wracają do rankingu)."""
    return sorted(((k, v) for k, v in tylko_uzytkownicy(dane).items()
                   if not v.get("ukryty") and jest_na_serwerze(k)),
                  key=lambda x: x[1].get(klucz, 0), reverse=True)


def dodaj_link_strony(embed, tekst="Pełny ranking online", sciezka="/ranking"):
    if STRONA:
        domena = STRONA.removeprefix("https://").removeprefix("http://").rstrip("/")
        embed.set_footer(text=f"{tekst}: {domena}{sciezka}")
    return embed


def nazwa_uzytkownika(guild, user_id):
    member = guild.get_member(int(user_id))
    return member.mention if member else f"Nieznany (ID: {user_id})"


@bot.hybrid_command(description="Twoja karta rangi: XP, ranga i miejsce w rankingu")
@app_commands.describe(member="Czyj profil pokazać (domyślnie Twój)")
async def profil(ctx, member: discord.Member = None):
    await ctx.defer()
    member = member or ctx.author
    dane = wczytaj_baze()
    user_id = str(member.id)

    if user_id not in dane or user_id == "METADATA":
        kto = "nie masz" if member == ctx.author else f"{member.display_name} nie ma"
        await ctx.send(f"⚠️ {ctx.author.mention}, {kto} jeszcze punktów. Pisz na czacie lub wejdź na kanał głosowy!")
        return

    p = dane[user_id]
    xp = p.get("xp", 0)
    rola_id, prog_od, prog_do = info_rangi(xp)
    rola = ctx.guild.get_role(rola_id) if rola_id else None

    miejsce = next((i for i, (k, _) in enumerate(posortuj(dane, "xp"), start=1) if k == user_id), 0)

    # Seria liczy się tylko, jeśli nie została przerwana
    dzis = datetime.now(STREFA).date()
    aktywna = p.get("daily_last") in (dzis.isoformat(), (dzis - timedelta(days=1)).isoformat())
    seria = p.get("daily_streak", 0) if aktywna else 0

    async with ctx.typing():
        avatar_bytes = await member.display_avatar.replace(size=256, format="png").read()
        karta = await asyncio.to_thread(
            rysuj_karte, avatar_bytes, member.display_name, rola.name if rola else "Brak rangi",
            xp, p.get("monthly_xp", 0), prog_od, prog_do, miejsce, seria, len(p.get("odznaki", {})),
        )
    tresc = f"🌐 Twój profil online: <{STRONA.rstrip('/')}/u/{member.id}>" if STRONA else None
    await ctx.send(content=tresc, file=discord.File(karta, filename="karta.png"))


@bot.hybrid_command(aliases=["codzienny", "bonus"], description="Odbierz codzienny bonus XP")
async def daily(ctx):
    if bez_xp(ctx.author):
        await ctx.send("⚠️ Twoja rola nie zbiera XP, więc bonus dzienny Cię nie dotyczy.")
        return

    dane = wczytaj_baze()
    p = profil_uzytkownika(dane, ctx.author.id)
    teraz = datetime.now(STREFA)
    dzis = teraz.date()
    ostatni = p.get("daily_last")

    if ostatni == dzis.isoformat():
        polnoc = datetime.combine(dzis + timedelta(days=1), datetime.min.time(), tzinfo=STREFA)
        godz, reszta = divmod(int((polnoc - teraz).total_seconds()), 3600)
        await ctx.send(f"⏳ {ctx.author.mention}, bonus już odebrany! Kolejny za **{godz} h {reszta // 60} min**.")
        return

    wczoraj = (dzis - timedelta(days=1)).isoformat()
    seria = p.get("daily_streak", 0) + 1 if ostatni == wczoraj else 1
    nagroda = min(DAILY_BAZA + (seria - 1) * DAILY_ZA_DZIEN, DAILY_MAX)

    xp = dodaj_xp(dane, ctx.author.id, nagroda)
    p["daily_streak"] = seria
    p["daily_last"] = dzis.isoformat()
    p["max_seria"] = max(p.get("max_seria", 0), seria)
    nowe = przyznaj_odznaki(dane, ctx.author.id)
    zapisz_baze(dane)

    opis = f"Zgarniasz **+{nagroda} XP**!\n🔥 Seria: **{seria}** {'dzień' if seria == 1 else 'dni'} z rzędu."
    if seria == 1 and ostatni and ostatni != wczoraj:
        opis += "\n*(Seria przerwana – wracaj codziennie, żeby nagroda rosła!)*"
    elif nagroda < DAILY_MAX:
        opis += f"\nJutro: **+{min(nagroda + DAILY_ZA_DZIEN, DAILY_MAX)} XP**."
    else:
        opis += "\nMasz już maksymalną nagrodę dzienną! 💪"

    await ctx.send(embed=discord.Embed(title="🎁 Codzienny bonus", description=opis, color=discord.Color.gold()))
    await sprawdz_range(ctx.author, xp)
    await oglos_odznaki(ctx.author.id, nowe)


@bot.hybrid_command(description="Twoje odznaki i postęp do kolejnych")
@app_commands.describe(member="Czyje odznaki pokazać (domyślnie Twoje)")
async def odznaki(ctx, member: discord.Member = None):
    member = member or ctx.author
    p = wczytaj_baze().get(str(member.id), {})
    zdobyte = p.get("odznaki", {})
    linie_z, linie_b = [], []
    for o in ODZNAKI:
        if o["id"] in zdobyte:
            d = datetime.fromisoformat(zdobyte[o["id"]]).strftime("%d.%m.%Y")
            linie_z.append(f"{o['emoji']} **{o['nazwa']}** – {o['opis'].lower()} *(od {d})*")
        else:
            ile = min(p.get(o["pole"], 0), o["prog"])
            postep = f" – {ile}/{o['prog']}" if o["prog"] > 1 else ""
            linie_b.append(f"🔒 {o['nazwa']} – {o['opis'].lower()}{postep}")
    embed = discord.Embed(title=f"🏅 Odznaki: {member.display_name} ({len(zdobyte)}/{len(ODZNAKI)})",
                          color=discord.Color.gold())
    embed.add_field(name="Zdobyte", value="\n".join(linie_z) or "*Jeszcze żadnej – do dzieła!*", inline=False)
    if linie_b:
        embed.add_field(name="Do zdobycia", value="\n".join(linie_b), inline=False)
    if STRONA:
        embed.set_footer(text=f"Profil online: {STRONA.removeprefix('https://').rstrip('/')}/u/{member.id}")
    await ctx.send(embed=embed)


def parsuj_urodziny(tekst):
    """'15.03', '15.3' albo '15.03.2001' -> '03-15' (rok pomijamy). Zwraca None, gdy data jest błędna."""
    try:
        czesci = tekst.strip().replace("/", ".").replace("-", ".").split(".")
        dzien, miesiac = int(czesci[0]), int(czesci[1])
        datetime(2000, miesiac, dzien)  # rok przestępny – przepuszcza 29.02
        return f"{miesiac:02d}-{dzien:02d}"
    except (ValueError, IndexError):
        return None


@bot.hybrid_command(description="Ustaw swoje urodziny – w ten dzień dostaniesz życzenia i bonus XP")
@app_commands.describe(data="Dzień i miesiąc, np. 15.03 (wpisz 'usun', żeby usunąć)")
async def urodziny(ctx, data: str = None):
    dane = wczytaj_baze()
    p = profil_uzytkownika(dane, ctx.author.id)
    if data is None:
        if p.get("urodziny"):
            m, d = p["urodziny"].split("-")
            await ctx.send(f"🎂 Twoje urodziny: **{int(d)}.{m}**. Zmienisz je komendą `/urodziny 15.03`.", ephemeral=True)
        else:
            await ctx.send("🎂 Nie masz ustawionych urodzin. Wpisz np. `/urodziny 15.03`.", ephemeral=True)
        return
    if data.lower() in ("usun", "usuń", "-"):
        p.pop("urodziny", None)
        zapisz_baze(dane)
        await ctx.send("🗑️ Usunięto Twoje urodziny.", ephemeral=True)
        return
    dzien = parsuj_urodziny(data)
    if not dzien:
        await ctx.send("⚠️ Nie rozumiem daty. Podaj dzień i miesiąc, np. `15.03`.", ephemeral=True)
        return
    p["urodziny"] = dzien
    p["urodziny_ustawione"] = 1
    nowe = przyznaj_odznaki(dane, ctx.author.id)
    zapisz_baze(dane)
    m, d = dzien.split("-")
    await ctx.send(f"🎂 Zapisano! W dniu **{int(d)}.{m}** dostaniesz życzenia i **+{XP_URODZINY} XP**. "
                   "Data (bez roku) będzie widoczna na stronie serwera.", ephemeral=True)
    await oglos_odznaki(ctx.author.id, nowe)


@tasks.loop(minutes=30)
async def urodziny_petla():
    """Raz dziennie po 9:00 składa życzenia solenizantom i daje bonus XP."""
    teraz = datetime.now(STREFA)
    if teraz.hour < 9:
        return
    dane = wczytaj_baze()
    m = meta(dane)
    dzis = teraz.date().isoformat()
    if m.get("urodziny_dzien") == dzis:
        return
    m["urodziny_dzien"] = dzis
    dzien = teraz.strftime("%m-%d")
    przestepny = teraz.year % 4 == 0 and (teraz.year % 100 != 0 or teraz.year % 400 == 0)
    solenizanci = []
    for uid, p in tylko_uzytkownicy(dane).items():
        u = p.get("urodziny")
        if u == dzien or (u == "02-29" and dzien == "02-28" and not przestepny):
            dodaj_xp(dane, uid, XP_URODZINY)
            solenizanci.append(uid)
    zapisz_baze(dane)

    kanal = bot.get_channel(ID_KANALU_CZATU)
    if kanal and solenizanci:
        osoby = ", ".join(f"<@{u}>" for u in solenizanci)
        embed = discord.Embed(
            title="🎂 Wszystkiego najlepszego!",
            description=f"Dziś urodziny {'ma' if len(solenizanci) == 1 else 'mają'} {osoby}! 🎉\n"
                        f"Od serwera prezent: **+{XP_URODZINY} XP**. Sto lat! 🥳",
            color=discord.Color.magenta(),
        )
        await kanal.send(content=osoby, embed=embed)


@tasks.loop(minutes=10)
async def liczniki_kanalow():
    """Aktualizuje nazwy kanałów-liczników (Discord pozwala zmienić nazwę 2× na 10 minut)."""
    if not (ID_LICZNIK_CZLONKOW or ID_LICZNIK_ONLINE):
        return
    for guild in bot.guilds:
        try:
            g = await bot.fetch_guild(guild.id, with_counts=True)
        except discord.HTTPException:
            continue
        for kanal_id, wzor, liczba in ((ID_LICZNIK_CZLONKOW, NAZWA_LICZNIKA_CZLONKOW, g.approximate_member_count),
                                       (ID_LICZNIK_ONLINE, NAZWA_LICZNIKA_ONLINE, g.approximate_presence_count)):
            kanal = guild.get_channel(kanal_id) if kanal_id else None
            if kanal and liczba is not None:
                nazwa = wzor.format(liczba=liczba)
                if kanal.name != nazwa:
                    try:
                        await kanal.edit(name=nazwa, reason="Licznik")
                    except discord.HTTPException as e:
                        print(f"[Licznik] {e}")


@urodziny_petla.before_loop
@liczniki_kanalow.before_loop
@zapisz_licznik_wiadomosci.before_loop
async def przed_nowymi_petlami():
    await bot.wait_until_ready()


@bot.hybrid_command(description="Liderzy rankingu miesięcznego – wyścig o VIP")
async def viptop(ctx):
    posortowani = posortuj(wczytaj_baze(), "monthly_xp")
    if not posortowani:
        await ctx.send("Brak danych o aktywności w tym miesiącu.")
        return

    opis = "Osoba z pierwszego miejsca zdobędzie rangę VIP 1. dnia miesiąca!\n\n"
    for miejsce, (u_id, info) in enumerate(posortowani[:3], start=1):
        opis += f"{MEDALE[miejsce]} {nazwa_uzytkownika(ctx.guild, u_id)} - **{info.get('monthly_xp', 0)} pkt**\n"
    await ctx.send(embed=dodaj_link_strony(discord.Embed(title="👑 Wyścig o VIP", description=opis, color=discord.Color.dark_theme()), "Ranking miesięczny online", "/ranking?typ=miesiac"))


@bot.hybrid_command(description="Podium – top 3 w rankingu ogólnym")
async def top(ctx):
    posortowani = posortuj(wczytaj_baze(), "xp")
    if not posortowani:
        await ctx.send("Brak danych o aktywności.")
        return

    opis = ""
    for miejsce, (u_id, info) in enumerate(posortowani[:3], start=1):
        opis += f"{MEDALE[miejsce]} {nazwa_uzytkownika(ctx.guild, u_id)} - **{info.get('xp', 0)} XP**\n\n"
    await ctx.send(embed=dodaj_link_strony(discord.Embed(title="🏆 Podium (ogólne)", description=opis, color=discord.Color.gold())))


@bot.hybrid_command(description="Pełny ranking XP serwera")
async def ranking(ctx):
    posortowani = posortuj(wczytaj_baze(), "xp")
    if not posortowani:
        await ctx.send("Brak danych o aktywności.")
        return

    opis = ""
    for miejsce, (u_id, info) in enumerate(posortowani, start=1):
        linijka = f"**{miejsce}.** {nazwa_uzytkownika(ctx.guild, u_id)} - **{info.get('xp', 0)} XP**\n"
        if len(opis) + len(linijka) > 4000:  # limit opisu embeda to 4096 znaków
            opis += "\n*...i pozostali*"
            break
        opis += linijka
    await ctx.send(embed=dodaj_link_strony(discord.Embed(title="📋 Pełny ranking", description=opis, color=discord.Color.blue())))


@bot.command()
@commands.has_permissions(administrator=True)
async def usunxp(ctx, member: discord.Member):
    dane = wczytaj_baze()
    user_id = str(member.id)
    if user_id not in dane or user_id == "METADATA":
        await ctx.send(f"⚠️ {member.mention} nie ma jeszcze XP.")
        return

    del dane[user_id]
    zapisz_baze(dane)
    role_rang = [r for r in (ctx.guild.get_role(i) for i in RANGI.values()) if r and r in member.roles]
    if role_rang:
        await member.remove_roles(*role_rang)
    await ctx.send(f"✅ Wyzerowano XP i rangi użytkownika {member.mention}.")


# ================= KOMENDY: ADMINISTRACJA =================

@bot.hybrid_command(description="Sprawdź opóźnienie bota")
async def ping(ctx):
    await ctx.send(f"Pong! Opóźnienie: {round(bot.latency * 1000)} ms")


@bot.command()
@commands.has_permissions(manage_messages=True)
async def wyczysc(ctx, ilosc: int):
    ilosc = max(1, min(ilosc, 200))
    usuniete = await ctx.channel.purge(limit=ilosc + 1)
    await ctx.send(f"🧹 Usunięto {len(usuniete) - 1} wiadomości.", delete_after=4)


# Ręczne ogłoszenia na wypadek, gdyby automat czegoś nie wyłapał
@bot.command()
@commands.has_permissions(administrator=True)
async def nowyfilm(ctx, link: str):
    await ctx.message.delete()
    await ogloszenie_film(kanal_ogloszen(ctx.channel), link)


@bot.command()
@commands.has_permissions(administrator=True)
async def live(ctx, link: str):
    await ctx.message.delete()
    await ogloszenie_live(kanal_ogloszen(ctx.channel), link)


@tasks.loop(hours=2)
async def przypomnienie_bump():
    kanal = bot.get_channel(ID_KANALU_BUMP)
    if kanal:
        embed = discord.Embed(
            title="⏰ Czas na bump!",
            description="Wpisz `/bump`, aby podbić serwer w rankingu Disboard.",
            color=discord.Color.teal(),
        )
        await kanal.send("@here", embed=embed)


@przypomnienie_bump.before_loop
async def przed_przypomnieniem():
    await bot.wait_until_ready()
    await asyncio.sleep(7200)


@bot.command()
@commands.has_permissions(administrator=True)
async def ustaw_bump(ctx):
    przypomnienie_bump.restart()
    await ctx.message.delete()
    await ctx.send("✅ Odliczanie zresetowane – przypomnienie za 2 godziny.", delete_after=5)


@tasks.loop(hours=24)
async def codzienny_mem():
    kanal = bot.get_channel(ID_KANALU_MEMY)
    if not kanal:
        return
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"https://meme-api.com/gimme/{SUBREDDIT_MEMOW}") as r:
                if r.status != 200:
                    return
                dane = await r.json()
        # Tytuł embeda może mieć maksymalnie 256 znaków
        embed = discord.Embed(title=f"🤣 Mem dnia: {dane['title'][:230]}", color=discord.Color.gold())
        embed.set_image(url=dane["url"])
        await kanal.send(embed=embed)
    except Exception as e:
        print(f"[Mem] Błąd: {e}")


@codzienny_mem.before_loop
async def przed_memem():
    await bot.wait_until_ready()


# ================= TICKETY =================

def czy_ticket(kanal):
    return isinstance(kanal, discord.TextChannel) and (kanal.topic or "").startswith("ticket:")


def wlasciciel_ticketu(kanal):
    try:
        return int(kanal.topic.split(":")[1].split()[0])
    except (AttributeError, IndexError, ValueError):
        return None


class PanelTicketow(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Otwórz ticket", emoji="🎫", style=discord.ButtonStyle.primary,
                       custom_id=f"{PREFIKS_TICKETOW}:ticket_otworz")
    async def otworz(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        user = interaction.user

        for kanal in guild.text_channels:
            if czy_ticket(kanal) and wlasciciel_ticketu(kanal) == user.id:
                await interaction.response.send_message(f"Masz już otwarty ticket: {kanal.mention}", ephemeral=True)
                return

        await interaction.response.defer(ephemeral=True, thinking=True)

        dostep = discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                             attach_files=True, read_message_history=True)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: dostep,
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                                  read_message_history=True, manage_channels=True),
        }
        role_support = [r for r in (guild.get_role(i) for i in ID_ROLI_SUPPORT) if r]
        for rola in role_support:
            overwrites[rola] = dostep

        dane = wczytaj_baze()
        m = meta(dane)
        numer = m.get("ticket_licznik", 0) + 1
        m["ticket_licznik"] = numer
        zapisz_baze(dane)

        kategoria = guild.get_channel(ID_KATEGORII_TICKETOW)
        kanal = await guild.create_text_channel(
            name=f"ticket-{numer:04d}",
            category=kategoria if isinstance(kategoria, discord.CategoryChannel) else None,
            overwrites=overwrites,
            topic=f"ticket:{user.id} | Zgłoszenie od {user}",
        )

        embed = discord.Embed(
            title=f"🎫 Ticket #{numer:04d}",
            description=(
                f"Cześć {user.mention}! Opisz dokładnie, w czym możemy pomóc.\n"
                "Administracja odpowie najszybciej, jak się da.\n\n"
                "Gdy sprawa będzie załatwiona, kliknij **Zamknij ticket**."
            ),
            color=discord.Color.blurple(),
        )
        oznaczenia = " ".join([user.mention] + [r.mention for r in role_support])
        await kanal.send(content=oznaczenia, embed=embed, view=ZamknijTicket())
        await interaction.followup.send(f"✅ Ticket utworzony: {kanal.mention}", ephemeral=True)

        log = discord.Embed(title="🎫 Otwarto ticket", color=discord.Color.blurple())
        log.add_field(name="Użytkownik", value=user.mention, inline=True)
        log.add_field(name="Kanał", value=kanal.mention, inline=True)
        await wyslij_log(log)


class ZamknijTicket(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Zamknij ticket", emoji="🔒", style=discord.ButtonStyle.danger,
                       custom_id=f"{PREFIKS_TICKETOW}:ticket_zamknij")
    async def zamknij(self, interaction: discord.Interaction, button: discord.ui.Button):
        kanal = interaction.channel
        if not czy_ticket(kanal):
            await interaction.response.send_message("To nie jest kanał ticketu.", ephemeral=True)
            return

        await interaction.response.send_message(
            f"🔒 Ticket zamknięty przez {interaction.user.mention}. Kanał zniknie za 5 sekund..."
        )

        # Transkrypt rozmowy jako plik .txt na kanale logów
        linie = []
        async for msg in kanal.history(limit=None, oldest_first=True):
            czas = msg.created_at.astimezone(STREFA).strftime("%Y-%m-%d %H:%M")
            tresc = msg.content or ""
            tresc += "".join(f" [załącznik: {z.url}]" for z in msg.attachments)
            tresc += "".join(f" [embed: {e.description}]" for e in msg.embeds if e.description)
            linie.append(f"[{czas}] {msg.author}: {tresc}")
        wiadomosci = [m async for m in kanal.history(limit=None, oldest_first=True)]
        transkrypt = discord.File(io.BytesIO("\n".join(linie).encode("utf-8")), filename=f"{kanal.name}.txt")
        strona = discord.File(io.BytesIO(transkrypt_html(kanal, wiadomosci).encode("utf-8")), filename=f"{kanal.name}.html")

        wlasciciel_id = wlasciciel_ticketu(kanal)
        osoby = {m.author.id for m in wiadomosci if not m.author.bot}
        log = discord.Embed(title="🔒 Zamknięto ticket", color=discord.Color.dark_gray(),
                            description="Pełna rozmowa w załączniku – plik **.html** otwórz w przeglądarce.")
        log.add_field(name="Ticket", value=kanal.name, inline=True)
        log.add_field(name="Zgłaszający", value=f"<@{wlasciciel_id}>" if wlasciciel_id else "?", inline=True)
        log.add_field(name="Zamknął", value=interaction.user.mention, inline=True)
        log.add_field(name="Otwarty", value=f"<t:{int(kanal.created_at.timestamp())}:f> (<t:{int(kanal.created_at.timestamp())}:R>)", inline=True)
        log.add_field(name="Wiadomości", value=f"{len(wiadomosci)} · osób: {len(osoby)}", inline=True)
        await wyslij_log(log, files=[strona, transkrypt])

        await asyncio.sleep(5)
        try:
            await kanal.delete(reason=f"Ticket zamknięty przez {interaction.user}")
        except discord.NotFound:
            pass


@bot.command()
@commands.has_permissions(administrator=True)
async def ticketpanel(ctx):
    """Wysyła panel z przyciskiem do otwierania ticketów."""
    await ctx.message.delete()
    embed = discord.Embed(
        title="🎫 Potrzebujesz pomocy?",
        description=(
            "Masz problem, pytanie do administracji albo chcesz kogoś zgłosić?\n\n"
            "Kliknij przycisk poniżej – utworzy się prywatny kanał widoczny tylko dla Ciebie i administracji."
        ),
        color=0x2B2D31,
    )
    await ctx.send(embed=embed, view=PanelTicketow())


@bot.hybrid_command(description="Dodaj osobę do ticketu (użyj na kanale ticketu)")
@app_commands.describe(member="Kogo dodać do ticketu")
async def dodaj(ctx, member: discord.Member):
    """Dodaje osobę do ticketu (użyj na kanale ticketu)."""
    if not czy_ticket(ctx.channel):
        await ctx.send("Tej komendy używa się na kanale ticketu.", delete_after=5)
        return
    if not (ctx.author.guild_permissions.manage_channels or wlasciciel_ticketu(ctx.channel) == ctx.author.id):
        await ctx.send("⛔ Tylko autor ticketu lub administracja może dodawać osoby.", delete_after=5)
        return
    await ctx.channel.set_permissions(member, view_channel=True, send_messages=True,
                                      attach_files=True, read_message_history=True)
    await ctx.send(f"✅ Dodano {member.mention} do ticketu.")


# ================= MUZYKA =================

YTDL_OPCJE = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True,
    "default_search": "scsearch",
    "source_address": "0.0.0.0",
}
FFMPEG_OPCJE = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn",
}

kolejki = {}    # guild_id -> lista utworów
teraz_gra = {}  # guild_id -> aktualny utwór
glosnosc = {}   # guild_id -> 0.0-1.0


class Utwor:
    def __init__(self, tytul, link, czas, zamawiajacy, kanal):
        self.tytul = tytul
        self.link = link
        self.czas = czas
        self.zamawiajacy = zamawiajacy
        self.kanal = kanal


def format_czasu(sekundy):
    if not sekundy:
        return "na żywo"
    g, reszta = divmod(int(sekundy), 3600)
    m, s = divmod(reszta, 60)
    return f"{g}:{m:02d}:{s:02d}" if g else f"{m}:{s:02d}"


def wyczysc_muzyke(guild_id):
    kolejki.pop(guild_id, None)
    teraz_gra.pop(guild_id, None)


async def wyszukaj(zapytanie):
    def _pobierz():
        with yt_dlp.YoutubeDL(YTDL_OPCJE) as ydl:
            info = ydl.extract_info(zapytanie, download=False)
            if info and "entries" in info:
                wpisy = [e for e in info["entries"] if e]
                info = wpisy[0] if wpisy else None
            return info
    return await asyncio.to_thread(_pobierz)


async def graj_nastepny(guild):
    vc = guild.voice_client
    kolejka = kolejki.get(guild.id, [])
    if not vc or not vc.is_connected() or not kolejka:
        teraz_gra.pop(guild.id, None)
        return
    if vc.is_playing() or vc.is_paused():
        return

    utwor = kolejka.pop(0)
    try:
        # Link do strumienia pobieramy dopiero przed odtworzeniem, bo po czasie wygasa
        info = await wyszukaj(utwor.link)
        if not info:
            raise ValueError("brak wyników")
    except Exception as e:
        await utwor.kanal.send(f"⚠️ Nie udało się odtworzyć **{utwor.tytul}** ({e}). Pomijam.")
        await graj_nastepny(guild)
        return

    if vc.is_playing() or vc.is_paused():
        kolejka.insert(0, utwor)
        return

    zrodlo = discord.PCMVolumeTransformer(
        discord.FFmpegPCMAudio(info["url"], **FFMPEG_OPCJE),
        volume=glosnosc.get(guild.id, 0.5),
    )
    teraz_gra[guild.id] = utwor

    def po_utworze(blad):
        if blad:
            print(f"[Muzyka] Błąd odtwarzania: {blad}")
        asyncio.run_coroutine_threadsafe(graj_nastepny(guild), bot.loop)

    vc.play(zrodlo, after=po_utworze)

    embed = discord.Embed(title="🎵 Teraz gra", description=f"[{utwor.tytul}]({utwor.link})", color=discord.Color.green())
    embed.add_field(name="Długość", value=format_czasu(utwor.czas), inline=True)
    embed.add_field(name="Zamówił(a)", value=utwor.zamawiajacy.mention, inline=True)
    if info.get("thumbnail"):
        embed.set_thumbnail(url=info["thumbnail"])
    await utwor.kanal.send(embed=embed)


async def sprawdz_kanal_muzyki(ctx):
    vc = ctx.voice_client
    if not vc:
        await ctx.send("🔇 Nic teraz nie gram.")
        return None
    if not ctx.author.voice or ctx.author.voice.channel != vc.channel:
        await ctx.send("⚠️ Musisz być na tym samym kanale głosowym co bot.")
        return None
    return vc


@bot.hybrid_command(name="graj", aliases=["play", "p"], description="Zagraj muzykę na kanale głosowym")
@app_commands.describe(zapytanie="Tytuł utworu albo link")
async def graj(ctx, *, zapytanie: str):
    await ctx.defer()
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("⚠️ Najpierw wejdź na kanał głosowy.")
        return

    kanal_glosowy = ctx.author.voice.channel
    vc = ctx.voice_client
    if vc is None:
        vc = await kanal_glosowy.connect(self_deaf=True)
    elif vc.channel != kanal_glosowy:
        if vc.is_playing() or vc.is_paused():
            await ctx.send(f"⚠️ Gram już na kanale **{vc.channel.name}**.")
            return
        await vc.move_to(kanal_glosowy)

    async with ctx.typing():
        try:
            info = await wyszukaj(zapytanie)
        except Exception:
            info = None
    if not info:
        await ctx.send("❌ Nic nie znalazłem. Spróbuj innego tytułu albo linku.")
        return

    utwor = Utwor(
        tytul=info.get("title", "Nieznany utwór"),
        link=info.get("webpage_url") or zapytanie,
        czas=info.get("duration"),
        zamawiajacy=ctx.author,
        kanal=ctx.channel,
    )
    kolejka = kolejki.setdefault(ctx.guild.id, [])
    kolejka.append(utwor)

    dane = wczytaj_baze()
    p = profil_uzytkownika(dane, ctx.author.id)
    p["utwory"] = p.get("utwory", 0) + 1
    nowe = przyznaj_odznaki(dane, ctx.author.id)
    zapisz_baze(dane)
    await oglos_odznaki(ctx.author.id, nowe)

    if vc.is_playing() or vc.is_paused() or ctx.guild.id in teraz_gra:
        await ctx.send(f"➕ Dodano do kolejki (**#{len(kolejka)}**): **{utwor.tytul}** [{format_czasu(utwor.czas)}]")
    else:
        await graj_nastepny(ctx.guild)


@bot.hybrid_command(aliases=["skip", "s"], description="Pomiń aktualny utwór")
async def pomin(ctx):
    vc = await sprawdz_kanal_muzyki(ctx)
    if vc and (vc.is_playing() or vc.is_paused()):
        vc.stop()  # callback po_utworze uruchomi następny utwór
        await potwierdz(ctx, "⏭️", "Pominięto utwór.")
    elif vc:
        await ctx.send("🔇 Teraz nic nie gra (albo nie ma czego wznowić).", ephemeral=True)


@bot.hybrid_command(aliases=["pause"], description="Wstrzymaj muzykę")
async def pauza(ctx):
    vc = await sprawdz_kanal_muzyki(ctx)
    if vc and vc.is_playing():
        vc.pause()
        await potwierdz(ctx, "⏸️", "Wstrzymano muzykę.")
    elif vc:
        await ctx.send("🔇 Teraz nic nie gra (albo nie ma czego wznowić).", ephemeral=True)


@bot.hybrid_command(aliases=["resume"], description="Wznów muzykę")
async def wznow(ctx):
    vc = await sprawdz_kanal_muzyki(ctx)
    if vc and vc.is_paused():
        vc.resume()
        await potwierdz(ctx, "▶️", "Wznowiono muzykę.")
    elif vc:
        await ctx.send("🔇 Teraz nic nie gra (albo nie ma czego wznowić).", ephemeral=True)


@bot.hybrid_command(aliases=["stop", "leave"], description="Zatrzymaj muzykę i wyrzuć bota z kanału")
async def wyjdz(ctx):
    vc = await sprawdz_kanal_muzyki(ctx)
    if vc:
        wyczysc_muzyke(ctx.guild.id)
        vc.stop()
        await vc.disconnect()
        await potwierdz(ctx, "👋", "Do usłyszenia!")


@bot.hybrid_command(name="kolejka", aliases=["queue", "q"], description="Pokaż kolejkę utworów")
async def kolejka_cmd(ctx):
    obecny = teraz_gra.get(ctx.guild.id)
    lista = kolejki.get(ctx.guild.id, [])
    if not obecny and not lista:
        await ctx.send(f"📭 Kolejka jest pusta. Dodaj coś przez `{ctx.prefix}graj <tytuł lub link>`.")
        return
    opis = ""
    if obecny:
        opis += f"🎵 **Teraz:** [{obecny.tytul}]({obecny.link}) [{format_czasu(obecny.czas)}]\n\n"
    for i, u in enumerate(lista[:10], start=1):
        opis += f"**{i}.** {u.tytul} [{format_czasu(u.czas)}] – {u.zamawiajacy.display_name}\n"
    if len(lista) > 10:
        opis += f"\n*...i jeszcze {len(lista) - 10}*"
    await ctx.send(embed=discord.Embed(title="📜 Kolejka", description=opis, color=discord.Color.green()))


@bot.hybrid_command(name="glosnosc", aliases=["volume", "vol"], description="Ustaw głośność muzyki (0–100)")
@app_commands.describe(procent="Głośność w procentach")
async def glosnosc_cmd(ctx, procent: app_commands.Range[int, 0, 100]):
    vc = await sprawdz_kanal_muzyki(ctx)
    if not vc:
        return
    procent = max(0, min(procent, 100))
    glosnosc[ctx.guild.id] = procent / 100
    if isinstance(vc.source, discord.PCMVolumeTransformer):
        vc.source.volume = procent / 100
    await ctx.send(f"🔊 Głośność: **{procent}%**")


# ================= AKTUALIZACJE =================

async def wyslij_aktualizacje(tresc, autor, zapasowy=None):
    kanal = kanal_ogloszen(zapasowy)
    if kanal is None:
        return None
    embed = discord.Embed(title="🆕 Aktualizacja", description=tresc[:4000], color=discord.Color.blurple(),
                          timestamp=discord.utils.utcnow())
    embed.set_footer(text=f"Ogłosił(a): {autor}")
    ping = f"<@&{ID_ROLI_AKTUALIZACJE}>" if ID_ROLI_AKTUALIZACJE else None
    await kanal.send(content=ping, embed=embed,
                     allowed_mentions=discord.AllowedMentions(roles=True, everyone=False, users=False))
    return kanal


@bot.command()
@commands.has_permissions(administrator=True)
async def aktualizacja(ctx, *, tresc: str):
    """Ogłasza aktualizację serwera/bota na kanale ogłoszeń i pinguje rolę Aktualizacje."""
    await ctx.message.delete()
    kanal = await wyslij_aktualizacje(tresc, ctx.author.display_name, ctx.channel)
    if kanal and kanal != ctx.channel:
        await ctx.send(f"✅ Ogłoszono na {kanal.mention}", delete_after=5)



# ================= PODSUMOWANIE TYGODNIA =================

def stan_tygodnia(dane):
    """Zdjęcie liczników wszystkich osób – od niego liczymy, co wydarzyło się w tygodniu."""
    return {uid: [p.get("wiadomosci", 0), p.get("voice_min", 0), p.get("xp", 0)]
            for uid, p in tylko_uzytkownicy(dane).items()}


@tasks.loop(minutes=30)
async def podsumowanie_tygodnia():
    """W niedzielę po 20:00 wrzuca na czat podsumowanie tygodnia."""
    if not PODSUMOWANIE_TYGODNIA:
        return
    teraz = datetime.now(STREFA)
    dane = wczytaj_baze()
    m = meta(dane)
    if "tydzien_stan" not in m:  # pierwsze uruchomienie – zaczynamy liczyć od teraz
        m["tydzien_stan"] = {"od": teraz.date().isoformat(), "u": stan_tygodnia(dane)}
        zapisz_baze(dane)
        return
    tydzien = f"{teraz.isocalendar().year}-W{teraz.isocalendar().week:02d}"
    if teraz.weekday() != 6 or teraz.hour < 20 or m.get("tydzien_podsumowany") == tydzien:
        return

    stary = m["tydzien_stan"]
    od = stary.get("od", "")
    roznice = []
    for uid, (w, v, x) in stan_tygodnia(dane).items():
        pw, pv, px = stary["u"].get(uid, [0, 0, 0])
        if not dane[uid].get("ukryty"):
            roznice.append((uid, w - pw, v - pv, x - px))
    nowe_odznaki = sum(1 for p in tylko_uzytkownicy(dane).values()
                       for data in p.get("odznaki", {}).values() if data >= od)

    def top3(idx, jednostka):
        lista = sorted((r for r in roznice if r[idx] > 0), key=lambda r: r[idx], reverse=True)[:3]
        if not lista:
            return "—"
        return "\n".join(f"{MEDALE[i]} <@{r[0]}> – **{jednostka(r[idx])}**" for i, r in enumerate(lista, 1))

    aktywni = sum(1 for r in roznice if r[3] > 0)
    embed = discord.Embed(
        title="📅 Podsumowanie tygodnia",
        description=f"Aktywnych osób: **{aktywni}** · łącznie **{sum(max(r[3], 0) for r in roznice):,} XP**"
                    .replace(",", " ")
                    + (f" · nowych odznak: **{nowe_odznaki}**" if nowe_odznaki else ""),
        color=discord.Color.teal(),
    )
    embed.add_field(name="💬 Najwięcej wiadomości", value=top3(1, lambda n: f"{n} wiad."), inline=False)
    embed.add_field(name="🎤 Najdłużej na voice", value=top3(2, lambda n: f"{n // 60} h {n % 60} min"), inline=False)
    embed.add_field(name="⭐ Najwięcej XP", value=top3(3, lambda n: f"{n} XP"), inline=False)
    dodaj_link_strony(embed, "Ranking online", "/ranking")

    m["tydzien_podsumowany"] = tydzien
    m["tydzien_stan"] = {"od": teraz.date().isoformat(), "u": stan_tygodnia(dane)}
    zapisz_baze(dane)
    kanal = bot.get_channel(ID_KANALU_CZATU)
    if kanal and aktywni:
        await kanal.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())


@podsumowanie_tygodnia.before_loop
async def przed_podsumowaniem():
    await bot.wait_until_ready()


# ================= ANKIETY I ROLE Z PRZYCISKÓW =================
# Przyciski obsługujemy w on_interaction po custom_id, więc działają też po restarcie bota.

LITERY = ["🇦", "🇧", "🇨", "🇩", "🇪"]


def embed_ankiety(a):
    glosy = list(a["glosy"].values())
    razem = len(glosy)
    linie = []
    for i, opcja in enumerate(a["opcje"]):
        ile = glosy.count(i)
        procent = round(ile * 100 / razem) if razem else 0
        pasek = "█" * round(procent / 10) + "░" * (10 - round(procent / 10))
        linie.append(f"{LITERY[i]} **{opcja}**\n`{pasek}` {procent}% ({ile})")
    embed = discord.Embed(title=f"📊 {a['pytanie']}", description="\n\n".join(linie),
                          color=discord.Color.dark_grey() if a.get("koniec") else discord.Color.blurple())
    stopka = f"Głosów: {razem}" + (" · ankieta zakończona" if a.get("koniec") else " · możesz zmienić głos")
    embed.set_footer(text=stopka)
    return embed


def przyciski_ankiety(a):
    view = discord.ui.View(timeout=None)
    for i, opcja in enumerate(a["opcje"]):
        view.add_item(discord.ui.Button(label=opcja[:80], emoji=LITERY[i], custom_id=f"ankieta:{i}",
                                        style=discord.ButtonStyle.secondary, disabled=bool(a.get("koniec"))))
    if not a.get("koniec"):
        view.add_item(discord.ui.Button(label="Zakończ", custom_id="ankieta:koniec", style=discord.ButtonStyle.danger))
    return view


@bot.hybrid_command(description="Utwórz ankietę z przyciskami (opcje oddziel średnikiem)")
@commands.has_permissions(manage_messages=True)
@app_commands.describe(pytanie="Pytanie", opcje="2–5 odpowiedzi oddzielonych średnikiem, np. Tak; Nie; Nie wiem")
async def ankieta(ctx, pytanie: str, *, opcje: str):
    lista = [o.strip() for o in opcje.split(";") if o.strip()]
    if not 2 <= len(lista) <= 5:
        await ctx.send("⚠️ Podaj od 2 do 5 odpowiedzi oddzielonych średnikiem, np. `Tak; Nie`.", ephemeral=True)
        return
    a = {"pytanie": pytanie[:200], "opcje": lista, "glosy": {}, "autor": ctx.author.id}
    if ctx.interaction:
        await ctx.send("✅ Ankieta utworzona.", ephemeral=True)
    else:
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
    wiad = await ctx.channel.send(embed=embed_ankiety(a), view=przyciski_ankiety(a))
    dane = wczytaj_baze()
    meta(dane).setdefault("ankiety", {})[str(wiad.id)] = a
    zapisz_baze(dane)


@bot.command()
@commands.has_permissions(administrator=True)
async def rolepanel(ctx, *role: discord.Role):
    """Panel z przyciskami do samodzielnego brania ról, np. !rolepanel @Gry @Muzyka."""
    niebezpieczne = discord.Permissions(administrator=True, manage_guild=True, manage_roles=True,
                                        manage_channels=True, manage_messages=True, ban_members=True,
                                        kick_members=True, moderate_members=True, mention_everyone=True)
    dozwolone = [r for r in role if not (r.permissions.value & niebezpieczne.value)
                 and not r.managed and r < ctx.guild.me.top_role][:20]
    if not dozwolone:
        await ctx.send("⚠️ Oznacz role do wyboru, np. `!rolepanel @Gry @Muzyka` (bez ról z uprawnieniami "
                       "moderatora i poniżej roli bota).", delete_after=10)
        return
    await ctx.message.delete()
    view = discord.ui.View(timeout=None)
    for r in dozwolone:
        view.add_item(discord.ui.Button(label=r.name[:80], custom_id=f"rola:{r.id}", style=discord.ButtonStyle.secondary))
    embed = discord.Embed(title="🎭 Wybierz swoje role",
                          description="Kliknij przycisk, żeby dodać rolę. Kliknij jeszcze raz, żeby ją zdjąć.\n\n"
                                      + "\n".join(f"• {r.mention}" for r in dozwolone),
                          color=discord.Color.blurple())
    await ctx.send(embed=embed, view=view)


@bot.event
async def on_interaction(interaction: discord.Interaction):
    if interaction.type != discord.InteractionType.component:
        return
    cid = (interaction.data or {}).get("custom_id", "")
    if cid.startswith("rola:"):
        await klik_roli(interaction, int(cid.split(":")[1]))
    elif cid.startswith("ankieta:"):
        await klik_ankiety(interaction, cid.split(":")[1])
    elif cid.startswith("wydarzenie:"):
        await klik_wydarzenia(interaction, cid.split(":")[1])
    elif cid.startswith("losowanie:"):
        await klik_losowania(interaction)
    elif cid.startswith("pokoj:"):
        await klik_pokoju(interaction, cid.split(":")[1])
    elif cid.startswith("przywitaj:"):
        await klik_powitania(interaction, int(cid.split(":")[1]))
    elif cid.startswith("swieze:"):
        _, akcja, uid = cid.split(":")
        await klik_swiezego_konta(interaction, akcja, int(uid))


async def klik_roli(interaction, rola_id):
    rola = interaction.guild.get_role(rola_id) if interaction.guild else None
    if rola is None:
        await interaction.response.send_message("⚠️ Ta rola już nie istnieje.", ephemeral=True)
        return
    try:
        if rola in interaction.user.roles:
            await interaction.user.remove_roles(rola, reason="Panel ról")
            tekst = f"➖ Zdjęto rolę {rola.mention}"
        else:
            await interaction.user.add_roles(rola, reason="Panel ról")
            tekst = f"➕ Dodano rolę {rola.mention}"
    except discord.Forbidden:
        tekst = "⚠️ Bot nie ma uprawnień do tej roli."
    await interaction.response.send_message(tekst, ephemeral=True)


async def klik_ankiety(interaction, wybor):
    dane = wczytaj_baze()
    a = meta(dane).get("ankiety", {}).get(str(interaction.message.id))
    if a is None or a.get("koniec"):
        await interaction.response.send_message("Ta ankieta jest już zamknięta.", ephemeral=True)
        return
    if wybor == "koniec":
        if interaction.user.id != a["autor"] and not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message("⛔ Zakończyć ankietę może tylko jej autor.", ephemeral=True)
            return
        a["koniec"] = True
    else:
        a["glosy"][str(interaction.user.id)] = int(wybor)
    zapisz_baze(dane)
    await interaction.response.edit_message(embed=embed_ankiety(a), view=przyciski_ankiety(a))



# ================= AUTOMODERACJA =================

historia_wiadomosci = defaultdict(lambda: deque(maxlen=12))  # user_id -> [(czas, treść, wiadomość)]
ukarany_do = {}  # user_id -> czas, do którego kolejne wiadomości z serii są tylko usuwane


def zapisz_kare(dane, user_id, typ, powod, minuty=0, przez="Automoderacja"):
    kary = meta(dane).setdefault("kary", [])
    kary.append({"id": str(user_id), "typ": typ, "powod": powod, "minuty": minuty, "przez": przez,
                 "data": datetime.now(STREFA).isoformat(timespec="minutes")})
    del kary[:-500]


def kary_z_doby(dane, user_id, typ=None):
    granica = (datetime.now(STREFA) - timedelta(hours=24)).isoformat(timespec="minutes")
    return [k for k in meta(dane).get("kary", []) if k["id"] == str(user_id) and k["data"] >= granica
            and (typ is None or k["typ"] == typ)]


usuniete_przez_automod = deque(maxlen=200)  # żeby log usuniętych wiadomości nie dublował automoderacji


async def usun_po_cichu(wiadomosci):
    for w in wiadomosci:
        usuniete_przez_automod.append(w.id)
        try:
            await w.delete()
        except discord.HTTPException:
            pass


async def automoderacja(message):
    """Zwraca True, jeśli wiadomość została usunięta przez automoderację."""
    autor = message.author
    if not AUTOMOD.get("wlaczony") or not isinstance(autor, discord.Member):
        return False
    uprawnienia = autor.guild_permissions
    if uprawnienia.administrator or uprawnienia.manage_messages or uprawnienia.moderate_members:
        return False

    teraz = time.time()
    if ukarany_do.get(autor.id, 0) > teraz:  # reszta serii po karze
        await usun_po_cichu([message])
        return True

    tresc = message.content.strip().lower()
    hist = historia_wiadomosci[autor.id]
    hist.append((teraz, tresc, message))

    powod, do_usuniecia, wycisz = None, [message], True
    w_oknie = [h for h in hist if teraz - h[0] <= AUTOMOD["flood_sekundy"]]
    powtorki = [h for h in hist if tresc and len(tresc) >= 3 and h[1] == tresc
                and teraz - h[0] <= AUTOMOD["powtorzenia_sekundy"]]
    oznaczeni = {m.id for m in message.mentions if m.id != autor.id} | {r.id for r in message.role_mentions}
    litery = [c for c in message.content if c.isalpha()]

    if len(w_oknie) >= AUTOMOD["flood_wiadomosci"]:
        powod, do_usuniecia = "Flood (za dużo wiadomości naraz)", [h[2] for h in w_oknie]
    elif len(powtorki) >= AUTOMOD["powtorzenia"]:
        powod, do_usuniecia = "Spam (powtarzanie tej samej wiadomości)", [h[2] for h in powtorki]
    elif len(oznaczeni) >= AUTOMOD["oznaczenia"] or message.mention_everyone:
        powod = "Masowe oznaczanie"
    elif len(litery) >= AUTOMOD["caps_min_liter"] and \
            sum(c.isupper() for c in litery) * 100 >= AUTOMOD["caps_procent"] * len(litery):
        powod, wycisz = "Pisanie CAPSLOCKIEM", False
    if not powod:
        return False

    hist.clear()
    await usun_po_cichu(do_usuniecia)
    dane = wczytaj_baze()
    minuty = 0
    if not wycisz and len(kary_z_doby(dane, autor.id, "caps")) >= 2:
        wycisz = True  # trzecie upomnienie za CAPS w ciągu doby kończy się wyciszeniem
    if wycisz:
        poprzednie = len(kary_z_doby(dane, autor.id, "wyciszenie"))
        progi = AUTOMOD["wyciszenia_min"]
        minuty = progi[min(poprzednie, len(progi) - 1)]
        try:
            await autor.timeout(timedelta(minutes=minuty), reason=f"Automoderacja: {powod}")
        except discord.HTTPException:
            minuty = 0
        ukarany_do[autor.id] = teraz + 10
    zapisz_kare(dane, autor.id, "wyciszenie" if minuty else "caps" if "CAPS" in powod else "upomnienie", powod, minuty)
    zapisz_baze(dane)

    kara = f"wyciszenie na **{minuty} min**" if minuty else "upomnienie"
    await message.channel.send(f"🛡️ {autor.mention}, {powod.lower()} – {kara}.", delete_after=8,
                               allowed_mentions=discord.AllowedMentions(users=True))
    embed = discord.Embed(title="🛡️ Automoderacja", color=discord.Color.orange(),
                          description=f"{autor.mention} ({autor.name})\n**Powód:** {powod}\n**Kara:** {kara}\n"
                                      f"**Kanał:** {message.channel.mention} · usunięto wiadomości: {len(do_usuniecia)}")
    if message.content:
        embed.add_field(name="Treść", value=przytnij(message.content, 500), inline=False)
    await wyslij_log(embed)
    return True


def parsuj_czas(tekst):
    """'10m', '2h', '1d', '30' (minuty) -> minuty."""
    m = re.fullmatch(r"(\d+)\s*([mhd]?)", tekst.strip().lower())
    if not m:
        return None
    minuty = int(m.group(1)) * {"": 1, "m": 1, "h": 60, "d": 1440}[m.group(2)]
    return minuty if 1 <= minuty <= 28 * 1440 else None


@bot.hybrid_command(description="Wycisz osobę na określony czas, np. 10m, 2h, 1d")
@commands.has_permissions(moderate_members=True)
@app_commands.describe(osoba="Kogo wyciszyć", czas="np. 10m, 2h, 1d", powod="Powód (opcjonalnie)")
async def wycisz(ctx, osoba: discord.Member, czas: str, *, powod: str = "Brak powodu"):
    minuty = parsuj_czas(czas)
    if not minuty:
        await ctx.send("⚠️ Podaj czas, np. `10m`, `2h` albo `1d` (maks. 28 dni).", ephemeral=True)
        return
    if osoba.top_role >= ctx.author.top_role and ctx.author != ctx.guild.owner:
        await ctx.send("⛔ Nie możesz wyciszyć osoby z taką samą lub wyższą rolą.", ephemeral=True)
        return
    try:
        await osoba.timeout(timedelta(minutes=minuty), reason=f"{powod} (przez {ctx.author})")
    except discord.HTTPException:
        await ctx.send("⚠️ Bot nie może wyciszyć tej osoby (za niska rola bota).", ephemeral=True)
        return
    dane = wczytaj_baze()
    zapisz_kare(dane, osoba.id, "wyciszenie", powod, minuty, przez=ctx.author.display_name)
    zapisz_baze(dane)
    await ctx.send(f"🔇 {osoba.mention} wyciszony(a) na **{czas}**. Powód: {powod}",
                   allowed_mentions=discord.AllowedMentions.none())
    await wyslij_log(discord.Embed(title="🔇 Wyciszenie", color=discord.Color.orange(),
                                   description=f"{osoba.mention} na **{czas}**\n**Powód:** {powod}\n"
                                               f"**Przez:** {ctx.author.mention}"))


@bot.hybrid_command(description="Zdejmij wyciszenie")
@commands.has_permissions(moderate_members=True)
async def odcisz(ctx, osoba: discord.Member):
    await osoba.timeout(None, reason=f"Odciszone przez {ctx.author}")
    await ctx.send(f"🔊 Zdjęto wyciszenie z {osoba.mention}.", allowed_mentions=discord.AllowedMentions.none())
    await wyslij_log(discord.Embed(title="🔊 Zdjęto wyciszenie", color=discord.Color.green(),
                                   description=f"{osoba.mention} · przez {ctx.author.mention}"))


@bot.hybrid_command(description="Historia kar (moderacja)")
@commands.has_permissions(moderate_members=True)
async def kary(ctx, osoba: discord.Member = None):
    lista = meta(wczytaj_baze()).get("kary", [])
    if osoba:
        lista = [k for k in lista if k["id"] == str(osoba.id)]
    lista = lista[-10:][::-1]
    if not lista:
        await ctx.send("✅ Brak kar." if osoba else "✅ Nikt nie dostał jeszcze kary.", ephemeral=True)
        return
    linie = [f"`{k['data'][5:16].replace('T', ' ')}` <@{k['id']}> – {k['powod']}"
             + (f" · **{k['minuty']} min**" if k["minuty"] else "") + f" · {k['przez']}" for k in lista]
    embed = discord.Embed(title="📋 Ostatnie kary" + (f" – {osoba.display_name}" if osoba else ""),
                          description="\n".join(linie), color=discord.Color.orange())
    await ctx.send(embed=embed, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())




# ================= PANEL STEROWANIA POKOJEM (JOIN-TO-CREATE) =================

def wlasciciel_pokoju(kanal_id):
    return meta(wczytaj_baze()).get("jtc_wlasciciele", {}).get(str(kanal_id))


def embed_pokoju(kanal, wlasciciel_id):
    zablokowany = kanal.overwrites_for(kanal.guild.default_role).connect is False
    embed = discord.Embed(title="🏠 Panel pokoju", color=discord.Color.blurple(),
                          description=f"👑 Właściciel: <@{wlasciciel_id}>\n"
                                      f"{'🔒 Zablokowany – nikt nowy nie wejdzie' if zablokowany else '🔓 Otwarty'}\n"
                                      f"👥 Limit: {kanal.user_limit or 'brak'}")
    embed.set_footer(text="Przyciski działają tylko dla właściciela pokoju")
    return embed


def przyciski_pokoju():
    view = discord.ui.View(timeout=None)
    for cid, emoji, nazwa, styl in (("zamek", "🔒", "Zablokuj / odblokuj", discord.ButtonStyle.secondary),
                                    ("limit", "👥", "Limit osób", discord.ButtonStyle.secondary),
                                    ("nazwa", "✏️", "Zmień nazwę", discord.ButtonStyle.secondary),
                                    ("wyrzuc", "👢", "Wyrzuć", discord.ButtonStyle.danger),
                                    ("przekaz", "👑", "Przekaż pokój", discord.ButtonStyle.primary)):
        view.add_item(discord.ui.Button(label=nazwa, emoji=emoji, custom_id=f"pokoj:{cid}", style=styl))
    return view


class OknoPokoju(discord.ui.Modal):
    def __init__(self, kanal, rodzaj, wiadomosc):
        super().__init__(title="Limit osób w pokoju" if rodzaj == "limit" else "Nowa nazwa pokoju")
        self.kanal, self.rodzaj, self.wiadomosc = kanal, rodzaj, wiadomosc
        if rodzaj == "limit":
            self.pole = discord.ui.TextInput(label="Ile osób (0 = bez limitu, maks. 99)", max_length=2,
                                             default=str(kanal.user_limit or 0))
        else:
            self.pole = discord.ui.TextInput(label="Nazwa", max_length=90, default=kanal.name)
        self.add_item(self.pole)

    async def on_submit(self, interaction):
        wartosc = str(self.pole.value).strip()
        try:
            if self.rodzaj == "limit":
                if not wartosc.isdigit() or int(wartosc) > 99:
                    await interaction.response.send_message("⚠️ Podaj liczbę od 0 do 99.", ephemeral=True)
                    return
                await self.kanal.edit(user_limit=int(wartosc))
                tekst = f"👥 Limit: **{int(wartosc) or 'brak'}**"
            else:
                if not wartosc:
                    await interaction.response.send_message("⚠️ Nazwa nie może być pusta.", ephemeral=True)
                    return
                await self.kanal.edit(name=wartosc[:90])
                tekst = f"✏️ Nowa nazwa: **{wartosc[:90]}**"
        except discord.HTTPException:
            await interaction.response.send_message(
                "⚠️ Discord pozwala zmieniać nazwę kanału tylko 2 razy na 10 minut – spróbuj za chwilę.", ephemeral=True)
            return
        await interaction.response.send_message(tekst, ephemeral=True)
        await odswiez_panel(self.kanal, self.wiadomosc)


async def odswiez_panel(kanal, wiadomosc):
    try:
        await wiadomosc.edit(embed=embed_pokoju(kanal, wlasciciel_pokoju(kanal.id)))
    except (discord.HTTPException, AttributeError):
        pass


async def klik_pokoju(interaction, akcja):
    kanal = interaction.channel
    wlasciciel = wlasciciel_pokoju(getattr(kanal, "id", 0))
    if wlasciciel is None:
        await interaction.response.send_message("Ten pokój nie ma już panelu.", ephemeral=True)
        return
    if interaction.user.id != wlasciciel and not interaction.user.guild_permissions.manage_channels:
        await interaction.response.send_message("⛔ Tylko właściciel pokoju może tym sterować.", ephemeral=True)
        return
    obecni = [m for m in kanal.members if not m.bot and m.id != interaction.user.id]

    if akcja == "zamek":
        zablokowany = kanal.overwrites_for(kanal.guild.default_role).connect is False
        await kanal.set_permissions(kanal.guild.default_role, connect=None if zablokowany else False)
        if not zablokowany:  # osoby, które już są w pokoju, mogą wrócić po rozłączeniu
            for m in kanal.members:
                if not m.bot:
                    await kanal.set_permissions(m, connect=True)
        await interaction.response.send_message("🔓 Pokój otwarty." if zablokowany else
                                                "🔒 Pokój zablokowany – nikt nowy nie wejdzie.", ephemeral=True)
        await odswiez_panel(kanal, interaction.message)
    elif akcja in ("limit", "nazwa"):
        await interaction.response.send_modal(OknoPokoju(kanal, akcja, interaction.message))
    elif akcja in ("wyrzuc", "przekaz"):
        if not obecni:
            await interaction.response.send_message("W pokoju nie ma nikogo poza Tobą.", ephemeral=True)
            return
        wybor = discord.ui.Select(placeholder="Wybierz osobę", options=[
            discord.SelectOption(label=m.display_name[:100], value=str(m.id)) for m in obecni[:25]])

        async def wybrano(inter):
            osoba = kanal.guild.get_member(int(wybor.values[0]))
            if osoba is None:
                await inter.response.send_message("Tej osoby już tu nie ma.", ephemeral=True)
                return
            if akcja == "wyrzuc":
                await kanal.set_permissions(osoba, connect=False)
                if osoba.voice and osoba.voice.channel == kanal:
                    await osoba.move_to(None)
                await inter.response.edit_message(content=f"👢 {osoba.display_name} wyrzucony(a) z pokoju i nie wróci.", view=None)
            else:
                dane = wczytaj_baze()
                meta(dane).setdefault("jtc_wlasciciele", {})[str(kanal.id)] = osoba.id
                zapisz_baze(dane)
                await inter.response.edit_message(content=f"👑 Pokój należy teraz do {osoba.display_name}.", view=None)
                await kanal.send(f"👑 {osoba.mention} jest teraz właścicielem pokoju.",
                                 allowed_mentions=discord.AllowedMentions(users=True))
                await odswiez_panel(kanal, interaction.message)

        wybor.callback = wybrano
        widok = discord.ui.View(timeout=120)
        widok.add_item(wybor)
        await interaction.response.send_message("Kogo wyrzucić?" if akcja == "wyrzuc" else "Komu przekazać pokój?",
                                                view=widok, ephemeral=True)


# ================= PRZYCISK „PRZYWITAJ SIĘ” =================

POZDROWIENIA = ["👋 {kto} wita {nowy} na serwerze!", "🎉 {kto} mówi: cześć {nowy}, fajnie, że jesteś!",
                "🙌 {kto} macha do {nowy} – rozgość się!", "😄 {kto}: siema {nowy}, wbijaj na voice!"]
powitania_kliki = set()  # (kto, nowy) – żeby jedna osoba witała drugą tylko raz


def przycisk_powitania(nowy_id):
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="Przywitaj się", emoji="👋", custom_id=f"przywitaj:{nowy_id}",
                                    style=discord.ButtonStyle.secondary))
    return view


async def klik_powitania(interaction, nowy_id):
    kto = interaction.user
    if kto.id == nowy_id:
        await interaction.response.send_message("😄 Witamy Cię! Ten przycisk jest dla innych.", ephemeral=True)
        return
    if (kto.id, nowy_id) in powitania_kliki:
        await interaction.response.send_message("Już się przywitałeś(-aś) 👍", ephemeral=True)
        return
    powitania_kliki.add((kto.id, nowy_id))
    tekst = random.choice(POZDROWIENIA).format(kto=kto.mention, nowy=f"<@{nowy_id}>")
    dane = wczytaj_baze()
    p = profil_uzytkownika(dane, kto.id)
    dzis = datetime.now(STREFA).date().isoformat()
    bonus = ""
    if XP_POWITANIE and p.get("powitanie_xp") != dzis and isinstance(kto, discord.Member) and not bez_xp(kto):
        p["powitanie_xp"] = dzis
        dodaj_xp(dane, kto.id, XP_POWITANIE)
        bonus = f" (+{XP_POWITANIE} XP za pierwsze powitanie dziś)"
    zapisz_baze(dane)
    await interaction.response.send_message(tekst, allowed_mentions=discord.AllowedMentions(users=True))
    if bonus:
        await interaction.followup.send(f"Dzięki za miłe przyjęcie!{bonus}", ephemeral=True)


# ================= OKRES PRÓBNY I ŚWIEŻE KONTA =================
# Nowe osoby przez pierwsze OKRES_PROBNY_GODZ godzin nie mogą wrzucać linków (pisać, wrzucać obrazki mogą normalnie).

WZOR_LINKU = re.compile(
    r"(https?://\S+|www\.\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|pl|net|org|io|be|tv|gg|ly|me|xyz|ru|de|eu|info|app|link|to|co|cc|us|uk|fm)\b(?:/\S*)?)",
    re.IGNORECASE)
POWOD_PROBNY = "Link w okresie próbnym"


def w_okresie_probnym(member):
    """Zwraca liczbę godzin do końca okresu próbnego (0 = już po)."""
    if not OKRES_PROBNY_GODZ or not isinstance(member, discord.Member) or not member.joined_at:
        return 0
    if str(member.id) in meta(wczytaj_baze()).get("zaufani", []):
        return 0
    zostalo = member.joined_at + timedelta(hours=OKRES_PROBNY_GODZ) - discord.utils.utcnow()
    return max(0, zostalo.total_seconds() / 3600)


async def okres_probny(message):
    """True, jeśli wiadomość z linkiem od nowej osoby została usunięta."""
    autor = message.author
    if not isinstance(autor, discord.Member):
        return False
    uprawnienia = autor.guild_permissions
    if uprawnienia.administrator or uprawnienia.manage_messages or uprawnienia.moderate_members:
        return False
    tresc = message.content
    if not tresc or any(z in tresc.lower() for z in ZAKAZANE_LINKI):  # zaproszenia obsługuje system reklam
        return False
    linki = WZOR_LINKU.findall(tresc)
    if not linki:
        return False
    zostalo = w_okresie_probnym(autor)
    if not zostalo:
        return False

    await usun_po_cichu([message])
    dane = wczytaj_baze()
    poprzednie = [k for k in kary_z_doby(dane, autor.id) if k["powod"] == POWOD_PROBNY]
    minuty = 0
    if poprzednie:
        minuty = 30
        try:
            await autor.timeout(timedelta(minutes=minuty), reason=f"Automoderacja: {POWOD_PROBNY} (kolejny raz)")
        except discord.HTTPException:
            minuty = 0
    zapisz_kare(dane, autor.id, "wyciszenie" if minuty else "upomnienie", POWOD_PROBNY, minuty)
    zapisz_baze(dane)

    godziny = max(1, round(zostalo))
    if minuty:
        tekst = f"🔇 {autor.mention}, linki są dostępne po {OKRES_PROBNY_GODZ} h na serwerze – wyciszenie na **{minuty} min**."
    else:
        tekst = (f"🔗 {autor.mention}, nowe osoby mogą wrzucać linki po {OKRES_PROBNY_GODZ} h na serwerze "
                 f"(zostało ok. {godziny} h). Pisać możesz normalnie!")
    await message.channel.send(tekst, delete_after=10, allowed_mentions=discord.AllowedMentions(users=True))

    embed = discord.Embed(title="🔗 Link w okresie próbnym", color=discord.Color.orange(),
                          description=f"{autor.mention} ({autor.name}) · na serwerze od <t:{int(autor.joined_at.timestamp())}:R>\n"
                                      f"**Kanał:** {message.channel.mention}\n"
                                      f"**Kara:** {'wyciszenie ' + str(minuty) + ' min' if minuty else 'upomnienie (1. raz)'}")
    embed.add_field(name="Treść", value=przytnij(tresc, 900), inline=False)
    embed.set_footer(text="!zaufany @osoba – zwalnia z okresu próbnego")
    await wyslij_log(embed)
    return True


@bot.command()
@commands.has_permissions(moderate_members=True)
async def zaufany(ctx, osoba: discord.Member):
    """Zwalnia osobę z okresu próbnego (może od razu wrzucać linki)."""
    dane = wczytaj_baze()
    zaufani = meta(dane).setdefault("zaufani", [])
    if str(osoba.id) not in zaufani:
        zaufani.append(str(osoba.id))
        del zaufani[:-500]
        zapisz_baze(dane)
    await ctx.send(f"✅ {osoba.mention} może już wrzucać linki.", allowed_mentions=discord.AllowedMentions.none())


def przyciski_swiezego(uid, wylaczone=False):
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="Wyrzuć", emoji="👢", custom_id=f"swieze:kick:{uid}",
                                    style=discord.ButtonStyle.secondary, disabled=wylaczone))
    view.add_item(discord.ui.Button(label="Zbanuj", emoji="🔨", custom_id=f"swieze:ban:{uid}",
                                    style=discord.ButtonStyle.danger, disabled=wylaczone))
    return view


async def sprawdz_swieze_konto(member):
    if not SWIEZE_KONTO_DNI or member.bot:
        return
    wiek = discord.utils.utcnow() - member.created_at
    if wiek >= timedelta(days=SWIEZE_KONTO_DNI):
        return
    if wiek < timedelta(days=1):
        ile = f"{max(1, int(wiek.total_seconds() // 3600))} h"
    else:
        ile = f"{wiek.days} dni"
    embed = discord.Embed(title="⚠️ Świeże konto na serwerze", color=discord.Color.gold(),
                          description=f"{member.mention} ({member.name})\n"
                                      f"Konto Discord założone **{ile} temu** (<t:{int(member.created_at.timestamp())}:f>).\n"
                                      "Bot nikogo nie karze sam – zdecyduj, czy coś zrobić.")
    embed.set_thumbnail(url=member.display_avatar.url)
    await wyslij_log(embed, view=przyciski_swiezego(member.id))


async def klik_swiezego_konta(interaction, akcja, uid):
    guild = interaction.guild
    uprawnienia = interaction.user.guild_permissions
    if (akcja == "kick" and not uprawnienia.kick_members) or (akcja == "ban" and not uprawnienia.ban_members):
        await interaction.response.send_message("⛔ Nie masz uprawnień do tej akcji.", ephemeral=True)
        return
    powod = f"Świeże konto – decyzja: {interaction.user}"
    try:
        if akcja == "ban":
            await guild.ban(discord.Object(id=uid), reason=powod, delete_message_seconds=3600)
            wynik = f"🔨 Zbanowany przez {interaction.user.mention}"
        else:
            czlonek = guild.get_member(uid)
            if czlonek is None:
                await interaction.response.send_message("Tej osoby już nie ma na serwerze.", ephemeral=True)
                return
            await czlonek.kick(reason=powod)
            wynik = f"👢 Wyrzucony przez {interaction.user.mention}"
    except discord.HTTPException as e:
        await interaction.response.send_message(f"⚠️ Nie udało się: {e}", ephemeral=True)
        return
    embed = interaction.message.embeds[0] if interaction.message.embeds else discord.Embed()
    embed.add_field(name="Decyzja", value=wynik, inline=False)
    await interaction.response.edit_message(embed=embed, view=przyciski_swiezego(uid, wylaczone=True))



# ================= PROPOZYCJE (FORUM) =================
# Forum „💡┃propozycje”: każdy pomysł to osobny post. Bot dodaje 👍/👎 i tag „Nowa”,
# a administracja zmienia status komendą /status wpisaną w poście.

STATUSY_PROPOZYCJI = {
    "nowa": ("🆕", "Nowa", discord.Color.blurple()),
    "realizacja": ("🛠️", "W realizacji", discord.Color.orange()),
    "przyjeta": ("✅", "Przyjęta", discord.Color.green()),
    "odrzucona": ("❌", "Odrzucona", discord.Color.red()),
}
ALIASY_STATUSU = {"nowa": "nowa", "w realizacji": "realizacja", "realizacja": "realizacja", "robimy": "realizacja",
                  "przyjeta": "przyjeta", "przyjęta": "przyjeta", "tak": "przyjeta",
                  "odrzucona": "odrzucona", "nie": "odrzucona"}


def forum_propozycji():
    kid = meta(wczytaj_baze()).get("propozycje_kanal")
    return bot.get_channel(kid) if kid else None


def tag_statusu(forum, klucz):
    nazwa = STATUSY_PROPOZYCJI[klucz][1]
    return next((tg for tg in forum.available_tags if tg.name == nazwa), None)


@bot.command()
@commands.has_permissions(manage_guild=True)
async def propozycje(ctx):
    """Zamienia forum serwera w kanał propozycji: nazwa, opis, tagi statusów, domyślna reakcja 👍."""
    fora = [c for c in ctx.guild.channels if isinstance(c, discord.ForumChannel)]
    forum = next((f for f in fora if "propozycje" in f.name), None) or (fora[0] if len(fora) == 1 else None)
    if forum is None:
        await ctx.send("⚠️ Nie znalazłem jednego forum na serwerze. Utwórz kanał typu Forum i wpisz `!propozycje` jeszcze raz.")
        return
    istniejace = {tg.name: tg for tg in forum.available_tags}
    tagi = [istniejace.get(n) or discord.ForumTag(name=n, emoji=e, moderated=True)
            for e, n, _ in STATUSY_PROPOZYCJI.values()]
    tagi += [tg for tg in forum.available_tags if tg.name not in {n for _, n, _ in STATUSY_PROPOZYCJI.values()}][:20 - len(tagi)]
    await forum.edit(
        name="💡┃propozycje",
        topic=("Masz pomysł na serwer, bota albo wydarzenie? Załóż post: w tytule krótko, w treści szczegóły. "
               "Głosujcie 👍 / 👎 – administracja odpowie w poście i zmieni status."),
        available_tags=tagi, default_reaction_emoji="👍", reason="Kanał propozycji")
    dane = wczytaj_baze()
    meta(dane)["propozycje_kanal"] = forum.id
    zapisz_baze(dane)
    await ctx.send(f"💡 Gotowe: {forum.mention} to teraz kanał propozycji. Pod nowymi postami bot sam doda 👍/👎, "
                   "a status zmienisz komendą `/status` wpisaną w poście.")


@bot.event
async def on_thread_create(thread):
    forum = forum_propozycji()
    if forum is None or thread.parent_id != forum.id:
        return
    await asyncio.sleep(2)  # pierwsza wiadomość posta pojawia się chwilę po samym poście
    try:
        start = thread.starter_message or await thread.fetch_message(thread.id)
        for emoji in ("👍", "👎"):
            await start.add_reaction(emoji)
    except discord.HTTPException:
        pass
    tag = tag_statusu(forum, "nowa")
    if tag and tag not in thread.applied_tags:
        try:
            await thread.edit(applied_tags=(list(thread.applied_tags) + [tag])[:5])
        except discord.HTTPException:
            pass
    dane = wczytaj_baze()
    meta(dane).setdefault("propozycje", {})[str(thread.id)] = {
        "tytul": thread.name[:120], "autor": thread.owner_id, "status": "nowa",
        "data": datetime.now(STREFA).isoformat(timespec="minutes")}
    zapisz_baze(dane)


@bot.hybrid_command(description="Zmień status propozycji – wpisz w poście na kanale propozycji (administracja)")
@commands.has_permissions(manage_guild=True)
@app_commands.describe(status="nowa, realizacja, przyjeta albo odrzucona", powod="Krótkie uzasadnienie (opcjonalnie)")
@app_commands.choices(status=[app_commands.Choice(name=f"{e} {n}", value=k) for k, (e, n, _) in STATUSY_PROPOZYCJI.items()])
async def status(ctx, status: str, *, powod: str = ""):
    forum = forum_propozycji()
    watek = ctx.channel
    if forum is None or not isinstance(watek, discord.Thread) or watek.parent_id != forum.id:
        await ctx.send("⚠️ Wpisz tę komendę w poście na kanale propozycji.", ephemeral=True)
        return
    klucz = ALIASY_STATUSU.get(status.lower().strip())
    if not klucz:
        await ctx.send("⚠️ Status: `nowa`, `realizacja`, `przyjeta` albo `odrzucona`.", ephemeral=True)
        return
    emoji, nazwa, kolor = STATUSY_PROPOZYCJI[klucz]
    nazwy_statusow = {n for _, n, _ in STATUSY_PROPOZYCJI.values()}
    tagi = [tg for tg in watek.applied_tags if tg.name not in nazwy_statusow]
    tag = tag_statusu(forum, klucz)
    if tag:
        tagi = (tagi + [tag])[:5]
    embed = discord.Embed(title=f"{emoji} Status: {nazwa}", description=powod[:1500] or None, color=kolor)
    embed.set_footer(text=f"Odpowiedź administracji · {ctx.author.display_name}")
    if ctx.interaction:
        await ctx.send("✅ Zmieniono status.", ephemeral=True)
    else:
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
    autor = f"<@{watek.owner_id}>" if watek.owner_id else ""
    await watek.send(content=autor or None, embed=embed, allowed_mentions=discord.AllowedMentions(users=True))
    zamknij = klucz == "odrzucona"
    try:
        await watek.edit(applied_tags=tagi, archived=zamknij, locked=zamknij)
    except discord.HTTPException:
        pass
    dane = wczytaj_baze()
    wpis = meta(dane).setdefault("propozycje", {}).setdefault(str(watek.id), {"tytul": watek.name[:120], "autor": watek.owner_id})
    wpis["status"] = klucz
    wpis["odpowiedz"] = powod[:300]
    zapisz_baze(dane)


# ================= KOPIA BAZY I AKTUALIZACJE =================

def spakuj_baze():
    bufor = io.BytesIO()
    with zipfile.ZipFile(bufor, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(PLIK_BAZY, "baza.json")
        if os.path.exists("config.json"):
            z.write("config.json", "config.json")
    bufor.seek(0)
    return bufor


async def wyslij_kopie(odbiorca):
    nazwa = f"kopia-bazy-{datetime.now(STREFA):%Y-%m-%d}.zip"
    await odbiorca.send("💾 Kopia bazy bota (XP, odznaki, ustawienia). Zachowaj ją – przyda się, gdyby serwer padł.",
                        file=discord.File(spakuj_baze(), filename=nazwa))


@tasks.loop(hours=1)
async def kopia_tygodniowa():
    """W poniedziałek rano wysyła właścicielowi serwera spakowaną bazę – kopia poza VPS."""
    if not KOPIA_W_DM:
        return
    teraz = datetime.now(STREFA)
    tydzien = f"{teraz.isocalendar().year}-W{teraz.isocalendar().week:02d}"
    dane = wczytaj_baze()
    if teraz.weekday() != 0 or teraz.hour < 6 or meta(dane).get("kopia_dm") == tydzien:
        return
    for guild in bot.guilds:
        if guild.owner:
            try:
                await wyslij_kopie(guild.owner)
            except discord.HTTPException as e:
                print(f"[Kopia] Nie udało się wysłać: {e}")
                return
    meta(dane)["kopia_dm"] = tydzien
    zapisz_baze(dane)


@kopia_tygodniowa.before_loop
async def przed_kopia():
    await bot.wait_until_ready()


def tylko_wlasciciel():
    async def predykat(ctx):
        return ctx.guild is not None and ctx.author.id == ctx.guild.owner_id
    return commands.check(predykat)


@bot.command()
@tylko_wlasciciel()
async def kopia(ctx):
    """Wysyła Ci teraz kopię bazy w prywatnej wiadomości."""
    try:
        await wyslij_kopie(ctx.author)
        await ctx.message.add_reaction("📬")
    except discord.Forbidden:
        await ctx.send("⚠️ Nie mogę wysłać Ci prywatnej wiadomości – włącz je w ustawieniach prywatności serwera.")


@bot.command()
@tylko_wlasciciel()
async def wdroz(ctx, co: str = "wszystko"):
    """Pobiera najnowszy kod z GitHuba i wdraża go: !wdroz [bot|strona|wszystko]."""
    co = co.lower()
    if co not in ("bot", "strona", "wszystko"):
        await ctx.send("Użycie: `!wdroz` albo `!wdroz bot` / `!wdroz strona`")
        return
    skrypt = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aktualizuj.py")
    if not os.path.exists(skrypt):
        await ctx.send("⚠️ Brak pliku aktualizuj.py obok bota.")
        return
    log = open("aktualizacja.log", "a", encoding="utf-8")
    # Osobna sesja: skrypt przeżyje restart bota i sam wyśle wynik na ten kanał
    # setsid -f: proces odłącza się od bota, więc pm2 nie zabije go razem z botem przy restarcie
    subprocess.Popen(["setsid", "-f", sys.executable, skrypt, co, str(ctx.channel.id)], stdout=log, stderr=log,
                     stdin=subprocess.DEVNULL, cwd=os.path.dirname(skrypt))
    await ctx.send(f"🚀 Pobieram najnowszy kod z GitHuba ({co}) i wdrażam. Wynik pojawi się tutaj za ok. minutę.")



# ================= WYDARZENIA, LOSOWANIA I TABLICA NAJLEPSZYCH =================
# Tworzy tylko administracja (Zarządzanie serwerem); trafiają na kanał ogłoszeń.

async def cicho_potwierdz(ctx, tekst):
    """Slash-komenda: odpowiedź widoczna tylko dla autora; komenda z '!': reakcja ✅."""
    if ctx.interaction:
        await ctx.send(tekst, ephemeral=True)
    else:
        await ctx.message.add_reaction("✅")


def parsuj_termin(tekst):
    """'20.12 20:00', '20.12.2026 20:00', 'dziś 20:00', 'jutro 18:30' -> datetime w strefie serwera."""
    tekst = tekst.strip().lower().replace("dzis", "dziś")
    teraz = datetime.now(STREFA)
    m = re.fullmatch(r"(dziś|jutro|pojutrze)\s+(\d{1,2})[:.](\d{2})", tekst)
    if m:
        dzien = teraz.date() + timedelta(days={"dziś": 0, "jutro": 1, "pojutrze": 2}[m.group(1)])
        godz, minuta = int(m.group(2)), int(m.group(3))
    else:
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\s+(\d{1,2})[:.](\d{2})", tekst)
        if not m:
            return None
        rok = int(m.group(3)) if m.group(3) else teraz.year
        try:
            dzien = date(rok, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
        godz, minuta = int(m.group(4)), int(m.group(5))
        if not m.group(3) and datetime.combine(dzien, datetime.min.time(), STREFA) < teraz - timedelta(days=1):
            dzien = dzien.replace(year=rok + 1)  # np. 05.01 wpisane w grudniu
    if godz > 23 or minuta > 59:
        return None
    return datetime(dzien.year, dzien.month, dzien.day, godz, minuta, tzinfo=STREFA)


def lista_osob(ids, limit=25):
    if not ids:
        return "—"
    txt = ", ".join(f"<@{i}>" for i in ids[:limit])
    return txt + (f" i {len(ids) - limit} więcej" if len(ids) > limit else "")


def embed_wydarzenia(w):
    start = datetime.fromisoformat(w["start"])
    ts = int(start.timestamp())
    stan = "❌ **Odwołane**\n\n" if w.get("odwolane") else "✔️ **Zakończone**\n\n" if w.get("zakonczone") else ""
    embed = discord.Embed(title=f"📅 {w['tytul']}", color=discord.Color.dark_grey() if stan else discord.Color.green(),
                          description=f"{stan}{w.get('opis') or ''}\n\n🕗 **<t:{ts}:F>** (<t:{ts}:R>)".strip())
    embed.add_field(name=f"✅ Będą ({len(w['tak'])})", value=lista_osob(w["tak"]), inline=False)
    embed.add_field(name=f"🤔 Może ({len(w['moze'])})", value=lista_osob(w["moze"]), inline=False)
    embed.set_footer(text="Zapisani dostaną przypomnienie 15 minut przed startem")
    return embed


def przyciski_wydarzenia(w):
    view = discord.ui.View(timeout=None)
    koniec = bool(w.get("odwolane") or w.get("zakonczone"))
    view.add_item(discord.ui.Button(label="Będę", emoji="✅", custom_id="wydarzenie:tak", style=discord.ButtonStyle.success, disabled=koniec))
    view.add_item(discord.ui.Button(label="Może", emoji="🤔", custom_id="wydarzenie:moze", style=discord.ButtonStyle.secondary, disabled=koniec))
    view.add_item(discord.ui.Button(label="Nie będę", custom_id="wydarzenie:nie", style=discord.ButtonStyle.secondary, disabled=koniec))
    if not koniec:
        view.add_item(discord.ui.Button(label="Odwołaj", custom_id="wydarzenie:odwolaj", style=discord.ButtonStyle.danger))
    return view


@bot.hybrid_command(description="Ogłoś wydarzenie z zapisami (administracja)")
@commands.has_permissions(manage_guild=True)
@app_commands.describe(tytul="Np. Wspólne granie w CS2", kiedy="Np. 20.12 20:00, dziś 21:00, jutro 18:30",
                       opis="Szczegóły (opcjonalnie)")
async def wydarzenie(ctx, tytul: str, kiedy: str, *, opis: str = ""):
    start = parsuj_termin(kiedy)
    if not start or start < datetime.now(STREFA):
        await ctx.send("⚠️ Podaj przyszły termin, np. `20.12 20:00`, `dziś 21:00` albo `jutro 18:30`.", ephemeral=True)
        return
    kanal = kanal_ogloszen(ctx.channel)
    w = {"tytul": tytul[:200], "opis": opis[:1500], "start": start.isoformat(), "kanal": kanal.id,
         "autor": ctx.author.id, "tak": [], "moze": []}
    wiad = await kanal.send(embed=embed_wydarzenia(w), view=przyciski_wydarzenia(w))
    dane = wczytaj_baze()
    meta(dane).setdefault("wydarzenia", {})[str(wiad.id)] = w
    zapisz_baze(dane)
    await cicho_potwierdz(ctx, f"✅ Wydarzenie ogłoszone na {kanal.mention}: {wiad.jump_url}")


async def klik_wydarzenia(interaction, wybor):
    dane = wczytaj_baze()
    w = meta(dane).get("wydarzenia", {}).get(str(interaction.message.id))
    if w is None or w.get("odwolane") or w.get("zakonczone"):
        await interaction.response.send_message("To wydarzenie jest już zamknięte.", ephemeral=True)
        return
    uid = interaction.user.id
    if wybor == "odwolaj":
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message("⛔ Odwołać wydarzenie może tylko administracja.", ephemeral=True)
            return
        w["odwolane"] = True
    else:
        for lista in ("tak", "moze"):
            if uid in w[lista]:
                w[lista].remove(uid)
        if wybor in ("tak", "moze"):
            w[wybor].append(uid)
    zapisz_baze(dane)
    await interaction.response.edit_message(embed=embed_wydarzenia(w), view=przyciski_wydarzenia(w))


def embed_losowania(l):
    ts = int(datetime.fromisoformat(l["koniec"]).timestamp())
    if l.get("zakonczone"):
        wynik = (f"🏆 **Wygrywa:** {lista_osob(l['wygrani'])}" if l.get("wygrani") else "Nikt nie wziął udziału. 😢")
        opis = f"{wynik}\n\nZakończone <t:{ts}:R> · uczestników: **{len(l['uczestnicy'])}**"
        kolor = discord.Color.dark_grey()
    else:
        warunek = f"\n🔒 Wymagane: **{l['min_xp']} XP**" if l.get("min_xp") else ""
        opis = (f"Kliknij **🎉 Biorę udział**, żeby się zapisać.{warunek}\n\n"
                f"⏳ Koniec: **<t:{ts}:F>** (<t:{ts}:R>)\n🏆 Zwycięzców: **{l['zwyciezcy']}** · uczestników: **{len(l['uczestnicy'])}**")
        kolor = discord.Color.gold()
    return discord.Embed(title=f"🎁 Losowanie: {l['nagroda']}", description=opis, color=kolor)


def przycisk_losowania(l):
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="Biorę udział", emoji="🎉", custom_id="losowanie:udzial",
                                    style=discord.ButtonStyle.primary, disabled=bool(l.get("zakonczone"))))
    return view


@bot.hybrid_command(description="Losowanie z przyciskiem (administracja)")
@commands.has_permissions(manage_guild=True)
@app_commands.describe(nagroda="Co można wygrać", czas="Jak długo trwa, np. 30m, 2h, 3d",
                       zwyciezcy="Ilu zwycięzców (domyślnie 1)", min_xp="Minimalne XP, żeby wziąć udział (domyślnie 0)")
async def losowanie(ctx, nagroda: str, czas: str, zwyciezcy: int = 1, min_xp: int = 0):
    minuty = parsuj_czas(czas)
    if not minuty or not 1 <= zwyciezcy <= 20 or min_xp < 0:
        await ctx.send("⚠️ Podaj czas (np. `2h`, `3d`, maks. 28 dni) i od 1 do 20 zwycięzców.", ephemeral=True)
        return
    kanal = kanal_ogloszen(ctx.channel)
    l = {"nagroda": nagroda[:200], "koniec": (datetime.now(STREFA) + timedelta(minutes=minuty)).isoformat(),
         "zwyciezcy": zwyciezcy, "min_xp": min_xp, "kanal": kanal.id, "autor": ctx.author.id, "uczestnicy": []}
    wiad = await kanal.send(embed=embed_losowania(l), view=przycisk_losowania(l))
    dane = wczytaj_baze()
    meta(dane).setdefault("losowania", {})[str(wiad.id)] = l
    zapisz_baze(dane)
    await cicho_potwierdz(ctx, f"✅ Losowanie wystartowało na {kanal.mention}: {wiad.jump_url}")


async def klik_losowania(interaction):
    dane = wczytaj_baze()
    l = meta(dane).get("losowania", {}).get(str(interaction.message.id))
    if l is None or l.get("zakonczone"):
        await interaction.response.send_message("To losowanie już się zakończyło.", ephemeral=True)
        return
    uid = interaction.user.id
    if uid in l["uczestnicy"]:
        l["uczestnicy"].remove(uid)
        tekst = "Wypisano Cię z losowania."
    else:
        xp = profil_uzytkownika(dane, uid).get("xp", 0)
        if xp < l.get("min_xp", 0):
            await interaction.response.send_message(
                f"🔒 Do tego losowania potrzebujesz **{l['min_xp']} XP** (masz {xp}).", ephemeral=True)
            return
        l["uczestnicy"].append(uid)
        tekst = "🎉 Bierzesz udział! Kliknij jeszcze raz, żeby się wypisać."
    zapisz_baze(dane)
    await interaction.message.edit(embed=embed_losowania(l))
    await interaction.response.send_message(tekst, ephemeral=True)


async def rozlosuj(l, guild, ile=None):
    obecni = [u for u in l["uczestnicy"] if guild is None or guild.get_member(u)]
    kandydaci = [u for u in obecni if u not in l.get("wygrani", [])] if ile else obecni
    return random.sample(kandydaci, min(ile or l["zwyciezcy"], len(kandydaci)))


async def zakoncz_losowanie(msg_id, l):
    kanal = bot.get_channel(l["kanal"])
    l["zakonczone"] = True
    l["wygrani"] = await rozlosuj(l, kanal.guild if kanal else None)
    if not kanal:
        return
    try:
        wiad = await kanal.fetch_message(int(msg_id))
        await wiad.edit(embed=embed_losowania(l), view=przycisk_losowania(l))
    except discord.HTTPException:
        wiad = None
    if l["wygrani"]:
        tekst = f"🎉 Gratulacje {lista_osob(l['wygrani'])}! Wygrywasz: **{l['nagroda']}**. Odezwij się do administracji."
    else:
        tekst = f"Losowanie **{l['nagroda']}** zakończone – nikt nie wziął udziału."
    await kanal.send(tekst, reference=wiad, mention_author=False,
                     allowed_mentions=discord.AllowedMentions(users=True))


@bot.command()
@commands.has_permissions(manage_guild=True)
async def reroll(ctx):
    """Losuje nowego zwycięzcę w ostatnim zakończonym losowaniu."""
    dane = wczytaj_baze()
    losowania = meta(dane).get("losowania", {})
    zakonczone = [(k, l) for k, l in losowania.items() if l.get("zakonczone")]
    if not zakonczone:
        await ctx.send("Nie ma jeszcze zakończonych losowań.")
        return
    msg_id, l = max(zakonczone, key=lambda x: x[1]["koniec"])
    nowi = await rozlosuj(l, ctx.guild, ile=1)
    if not nowi:
        await ctx.send("Nie ma już kogo losować.")
        return
    l.setdefault("wygrani", []).extend(nowi)
    zapisz_baze(dane)
    kanal = bot.get_channel(l["kanal"]) or ctx.channel
    await kanal.send(f"🔁 Ponowne losowanie **{l['nagroda']}** – wygrywa <@{nowi[0]}>! 🎉",
                     allowed_mentions=discord.AllowedMentions(users=True))


@tasks.loop(minutes=1)
async def harmonogram():
    """Przypomnienia o wydarzeniach i kończenie losowań."""
    teraz = datetime.now(STREFA)
    dane = wczytaj_baze()
    m = meta(dane)
    zmiany = False
    for msg_id, w in list(m.get("wydarzenia", {}).items()):
        start = datetime.fromisoformat(w["start"])
        if w.get("odwolane") or w.get("zakonczone"):
            if teraz - start > timedelta(days=30):
                del m["wydarzenia"][msg_id]
                zmiany = True
            continue
        if not w.get("przypomniano") and start - teraz <= timedelta(minutes=15):
            w["przypomniano"] = True
            zmiany = True
            kanal = bot.get_channel(w["kanal"])
            osoby = w["tak"] + w["moze"]
            if kanal and start > teraz - timedelta(minutes=5):
                ts = int(start.timestamp())
                await kanal.send(f"⏰ **{w['tytul']}** zaczyna się <t:{ts}:R>! {lista_osob(osoby, 50) if osoby else ''}",
                                 allowed_mentions=discord.AllowedMentions(users=True))
        if teraz - start > timedelta(hours=2):
            w["zakonczone"] = True
            zmiany = True
            kanal = bot.get_channel(w["kanal"])
            if kanal:
                try:
                    wiad = await kanal.fetch_message(int(msg_id))
                    await wiad.edit(embed=embed_wydarzenia(w), view=przyciski_wydarzenia(w))
                except discord.HTTPException:
                    pass
    for msg_id, l in list(m.get("losowania", {}).items()):
        if l.get("zakonczone"):
            if teraz - datetime.fromisoformat(l["koniec"]) > timedelta(days=30):
                del m["losowania"][msg_id]
                zmiany = True
            continue
        if datetime.fromisoformat(l["koniec"]) <= teraz:
            await zakoncz_losowanie(msg_id, l)
            zmiany = True
    if zmiany:
        zapisz_baze(dane)


@harmonogram.before_loop
async def przed_harmonogramem():
    await bot.wait_until_ready()


# --- Tablica najlepszych wiadomości (starboard) ---

GWIAZDKA = "⭐"


@bot.command()
@commands.has_permissions(manage_guild=True)
async def starboard(ctx, *argumenty: str):
    """!starboard – tworzy kanał „⭐┃najlepsze”; !starboard #kanał 5 – własny kanał i próg; !starboard off – wyłącza."""
    dane = wczytaj_baze()
    m = meta(dane)
    kanal = ctx.message.channel_mentions[0] if ctx.message.channel_mentions else None
    prog = next((int(a) for a in argumenty if a.isdigit()), 5)
    if "off" in (a.lower() for a in argumenty):
        m.pop("starboard_kanal", None)
        zapisz_baze(dane)
        await ctx.send("⭐ Tablica najlepszych wiadomości wyłączona.")
        return
    if kanal is None:
        czat = bot.get_channel(ID_KANALU_CZATU)
        kategoria = czat.category if czat else ctx.channel.category
        kanal = await ctx.guild.create_text_channel(
            "⭐┃najlepsze", category=kategoria, reason="Tablica najlepszych wiadomości",
            topic=f"Wiadomości, które dostały co najmniej {prog}× {GWIAZDKA}. Dodaj reakcję {GWIAZDKA} pod dobrą wiadomością!",
            overwrites={ctx.guild.default_role: discord.PermissionOverwrite(send_messages=False, add_reactions=False),
                        ctx.guild.me: discord.PermissionOverwrite(send_messages=True, embed_links=True)})
    m["starboard_kanal"] = kanal.id
    m["starboard_prog"] = max(2, min(prog, 50))
    zapisz_baze(dane)
    await ctx.send(f"⭐ Tablica najlepszych: {kanal.mention} · próg: **{m['starboard_prog']}× {GWIAZDKA}** · "
                   f"autor dostaje **+{XP_STARBOARD} XP**.")


async def aktualizuj_starboard(payload):
    if str(payload.emoji) != GWIAZDKA or not payload.guild_id:
        return
    dane = wczytaj_baze()
    m = meta(dane)
    id_tablicy = m.get("starboard_kanal")
    if not id_tablicy or payload.channel_id == id_tablicy:
        return
    kanal = bot.get_channel(payload.channel_id)
    tablica = bot.get_channel(id_tablicy)
    if not kanal or not tablica or getattr(kanal, "nsfw", False):
        return
    try:
        wiad = await kanal.fetch_message(payload.message_id)
    except discord.HTTPException:
        return
    if wiad.author.bot:
        return
    reakcja = discord.utils.find(lambda r: str(r.emoji) == GWIAZDKA, wiad.reactions)
    gwiazdki = 0
    if reakcja:
        gwiazdki = reakcja.count
        if reakcja.me:
            gwiazdki -= 1
        async for u in reakcja.users():
            if u.id == wiad.author.id:  # własna gwiazdka się nie liczy
                gwiazdki -= 1
                break
    wpisy = m.setdefault("starboard", {})
    wpis = wpisy.get(str(wiad.id))
    naglowek = f"{GWIAZDKA} **{gwiazdki}** · {kanal.mention}"
    if wpis:
        wpis["gwiazdki"] = gwiazdki
        zapisz_baze(dane)
        try:
            post = await tablica.fetch_message(wpis["post"])
            await post.edit(content=naglowek)
        except discord.HTTPException:
            pass
        return
    if gwiazdki < m.get("starboard_prog", 5):
        return
    embed = discord.Embed(description=wiad.content[:4000] or None, color=discord.Color.gold(), timestamp=wiad.created_at)
    embed.set_author(name=wiad.author.display_name, icon_url=wiad.author.display_avatar.url)
    obraz = next((a.url for a in wiad.attachments if (a.content_type or "").startswith("image/")), None)
    if obraz:
        embed.set_image(url=obraz)
    embed.add_field(name="Oryginał", value=f"[Przejdź do wiadomości]({wiad.jump_url})")
    post = await tablica.send(naglowek, embed=embed)
    wpisy[str(wiad.id)] = {"post": post.id, "autor": wiad.author.id, "gwiazdki": gwiazdki,
                           "tresc": wiad.content[:1000], "kanal": kanal.name, "obraz": bool(obraz),
                           "data": wiad.created_at.astimezone(STREFA).isoformat(timespec="minutes"),
                           "link": wiad.jump_url}
    if len(wpisy) > 1000:
        for k in list(wpisy)[:-1000]:
            del wpisy[k]
    autor = wiad.guild.get_member(wiad.author.id) if wiad.guild else None
    if autor and not bez_xp(autor):
        xp = dodaj_xp(dane, autor.id, XP_STARBOARD)
        zapisz_baze(dane)
        await sprawdz_range(autor, xp)
    else:
        zapisz_baze(dane)


@bot.event
async def on_raw_reaction_add(payload):
    await aktualizuj_starboard(payload)


@bot.event
async def on_raw_reaction_remove(payload):
    await aktualizuj_starboard(payload)


# ================= LOKALNE API DLA STRONY =================
# Strona (discord-panel) nie zapisuje bazy sama – prosi o to bota, żeby nie nadpisywać sobie nawzajem danych.
# Nasłuch tylko na 127.0.0.1 i wymagany wspólny token z .env (PANEL_API_TOKEN).

START_BOTA = time.time()


def odpowiedz(dane=None, status=200):
    return web.json_response(dane or {"ok": True}, status=status)


@web.middleware
async def autoryzacja_api(request, handler):
    if not TOKEN_API or request.headers.get("X-Token") != TOKEN_API:
        return odpowiedz({"blad": "brak dostępu"}, 403)
    try:
        return await handler(request)
    except (KeyError, ValueError, TypeError) as e:
        return odpowiedz({"blad": f"złe dane: {e}"}, 400)


async def api_zdrowie(request):
    return odpowiedz({"ok": bot.is_ready(), "ping_ms": round(bot.latency * 1000) if bot.is_ready() else None,
                      "dziala_od": int(START_BOTA), "serwery": len(bot.guilds)})


async def api_ustawienia(request):
    d = await request.json()
    uid = str(int(d["user_id"]))
    dane = wczytaj_baze()
    p = profil_uzytkownika(dane, uid)
    nowe = []
    if "urodziny" in d:
        if d["urodziny"]:
            dzien = parsuj_urodziny(d["urodziny"])
            if not dzien:
                return odpowiedz({"blad": "Nieprawidłowa data – podaj np. 15.03"}, 400)
            p["urodziny"] = dzien
            p["urodziny_ustawione"] = 1
            nowe = przyznaj_odznaki(dane, uid)
        else:
            p.pop("urodziny", None)
    if "ukryty" in d:
        if d["ukryty"]:
            p["ukryty"] = True
        else:
            p.pop("ukryty", None)
    zapisz_baze(dane)
    await oglos_odznaki(uid, nowe)
    return odpowiedz()


async def api_ogloszenie(request):
    d = await request.json()
    tresc = str(d["tresc"]).strip()
    if not tresc:
        return odpowiedz({"blad": "Pusta treść"}, 400)
    kanal = await wyslij_aktualizacje(tresc, str(d.get("autor", "Administracja"))[:80])
    if kanal is None:
        return odpowiedz({"blad": "Nie znaleziono kanału ogłoszeń"}, 500)
    return odpowiedz({"ok": True, "kanal": kanal.name})


async def api_xp(request):
    d = await request.json()
    uid = str(int(d["user_id"]))
    zmiana = int(d["zmiana"])
    dane = wczytaj_baze()
    p = profil_uzytkownika(dane, uid)
    p["xp"] = max(0, p.get("xp", 0) + zmiana)
    if d.get("miesieczne"):
        p["monthly_xp"] = max(0, p.get("monthly_xp", 0) + zmiana)
    nowe = przyznaj_odznaki(dane, uid)
    zapisz_baze(dane)
    for guild in bot.guilds:
        member = guild.get_member(int(uid))
        if member:
            await sprawdz_range(member, p["xp"])
    await oglos_odznaki(uid, nowe)
    await wyslij_log(discord.Embed(title="🛠️ Korekta XP (panel www)", color=discord.Color.orange(),
                                   description=f"<@{uid}>: **{zmiana:+} XP** → {p['xp']} XP\n"
                                               f"Wykonał(a): {d.get('autor', '?')}"))
    return odpowiedz({"ok": True, "xp": p["xp"]})


async def api_ostrzezenia(request):
    dane = wczytaj_baze()
    if request.method == "POST":
        d = await request.json()
        meta(dane).setdefault("ostrzezenia", {}).pop(str(int(d["user_id"])), None)
        zapisz_baze(dane)
        return odpowiedz()
    return odpowiedz({"ostrzezenia": {k: v for k, v in meta(dane).get("ostrzezenia", {}).items() if v}})


async def api_voice(request):
    """Kto teraz siedzi na publicznych kanałach głosowych."""
    kanaly = []
    for guild in bot.guilds:
        for k in guild.voice_channels:
            if not k.permissions_for(guild.default_role).view_channel:
                continue  # ukryte kanały (np. prywatne studio) nie trafiają na stronę
            osoby = [{"id": str(m.id), "nazwa": m.display_name, "avatar": m.display_avatar.replace(size=64).url,
                      "wyciszony": bool(m.voice and (m.voice.self_mute or m.voice.mute)),
                      "stream": bool(m.voice and m.voice.self_stream)}
                     for m in k.members if not m.bot]
            if osoby:
                kanaly.append({"nazwa": k.name, "osoby": osoby})
    return odpowiedz({"kanaly": kanaly})


async def api_tworca(request):
    platforma = platforma_streamow()
    return odpowiedz({"twitch_login": TWITCH_LOGIN if platforma != "youtube" else "",
                      "youtube_kanal": YOUTUBE_CHANNEL_ID, "platforma": platforma, **stan_tworcy})


async def api_kary(request):
    return odpowiedz({"kary": meta(wczytaj_baze()).get("kary", [])[-50:][::-1]})


async def uruchom_api():
    if not TOKEN_API:
        print("[API] Brak PANEL_API_TOKEN w .env – API dla strony wyłączone")
        return
    app = web.Application(middlewares=[autoryzacja_api])
    app.router.add_get("/zdrowie", api_zdrowie)
    app.router.add_post("/ustawienia", api_ustawienia)
    app.router.add_post("/ogloszenie", api_ogloszenie)
    app.router.add_post("/xp", api_xp)
    app.router.add_get("/ostrzezenia", api_ostrzezenia)
    app.router.add_post("/ostrzezenia", api_ostrzezenia)
    app.router.add_get("/kary", api_kary)
    app.router.add_get("/voice", api_voice)
    app.router.add_get("/tworca", api_tworca)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", PORT_API).start()
        print(f"[API] Nasłuch na 127.0.0.1:{PORT_API}")
    except OSError as e:
        print(f"[API] Nie udało się uruchomić: {e}")


# ================= REGULAMIN =================

@bot.command()
@commands.has_permissions(administrator=True)
async def reg(ctx):
    """Wysyła regulamin – albo podmienia poprzednią wersję, jeśli bot już go wysłał na tym kanale."""
    await ctx.message.delete()
    p = ctx.prefix
    kanal_komend = f"<#{ID_KANALU_KOMEND}>" if ID_KANALU_KOMEND else "kanale z komendami"
    am = AUTOMOD

    zasady = discord.Embed(
        title="📜 Regulamin serwera",
        description=(
            "🤝 **Szacunek** – zero wyzwisk, hejtu i toksycznego zachowania.\n\n"
            "🛑 **Zakaz spamu** – nie pinguj bez potrzeby (@everyone, @here) i nie powtarzaj wiadomości.\n\n"
            "💬 **Kanały** – trzymaj się tematu danego kanału. Komend bota używaj na " + kanal_komend + ".\n\n"
            "🔞 **Zero NSFW** – zakaz treści 18+ i drastycznych.\n\n"
            "🚫 **Brak reklam** – nie wysyłaj zaproszeń na inne serwery na czacie ani w DM.\n\n"
            "👑 **Administracja** – decyzje administracji i moderacji są ostateczne."
        ),
        color=0x2B2D31,
    )
    zasady.add_field(name="🛡️ Automoderacja – bot pilnuje porządku sam", inline=False, value=(
        f"• **Flood** – {am['flood_wiadomosci']} wiadomości w {am['flood_sekundy']} s\n"
        f"• **Spam** – ta sama wiadomość {am['powtorzenia']}× pod rząd\n"
        f"• **Masowe oznaczanie** – {am['oznaczenia']}+ osób lub ról w jednej wiadomości\n"
        "• **CAPSLOCK** – najpierw upomnienie, za trzecim razem w ciągu doby wyciszenie\n"
        f"Kara to **wyciszenie**: {', '.join(f'{m} min' if m < 60 else f'{m // 60} h' for m in am['wyciszenia_min'])} "
        "– kolejne w ciągu doby trwają dłużej.\n"
        "• **Reklamy** – wiadomość znika, a po **3 ostrzeżeniach** jest wyciszenie na 1 h."
        + (f"\n• **Okres próbny** – przez pierwsze **{OKRES_PROBNY_GODZ} h** na serwerze nie można wrzucać linków "
           "(pisać i wrzucać obrazki możesz od razu)." if OKRES_PROBNY_GODZ else "")))

    bot_info = discord.Embed(title="🤖 Bot, XP i komendy", color=0x5865F2, description=(
        "📈 **Rangi** – XP za pisanie i rozmowy na kanałach głosowych (liczy się, gdy rozmawiają min. 2 osoby), bot sam nadaje wyższe rangi – aż po 🏆 Legendę i 💎 Mistrza.\n"
        "🌟 **VIP** – 1. dnia miesiąca najaktywniejsza osoba z poprzedniego miesiąca dostaje rangę VIP.\n"
        "🏅 **Odznaki** – 12 odznak za aktywność, ogłaszanych na czacie.\n\n"
        f"👤 **{p}profil** – karta rangi: XP, ranga, miejsce w rankingu\n"
        f"🎁 **{p}daily** – codzienny bonus XP, rosnący z serią\n"
        f"🏅 **{p}odznaki** – Twoje odznaki i postęp do kolejnych\n"
        f"🎂 **{p}urodziny 15.03** – w urodziny życzenia i **+{XP_URODZINY} XP**\n"
        f"🏆 **{p}top** · **{p}ranking** · **{p}viptop** – rankingi ogólne i miesięczne\n"
        f"🎵 **{p}graj <tytuł/link>** – muzyka ({p}pomin, {p}pauza, {p}wznow, {p}kolejka, {p}glosnosc, {p}wyjdz)\n"
        "🎫 **Tickety** – kontakt z administracją przez kanał pomocy\n\n"
        f"Komendy działają też jako slash: wpisz `/` na {kanal_komend}."))

    zycie = discord.Embed(title="🎉 Życie serwera", color=0x57F287, description=(
        "📅 **Wydarzenia** – na kanale ogłoszeń; kliknij **Będę** albo **Może**, a bot przypomni Ci 15 min przed startem.\n"
        "🎁 **Losowania** – kliknij **Biorę udział**; zwycięzcę bot losuje sam.\n"
        f"⭐ **Najlepsze wiadomości** – daj ⭐ pod dobrą wiadomością; przy kilku gwiazdkach trafia na tablicę, "
        f"a autor dostaje **+{XP_STARBOARD} XP** (własna gwiazdka się nie liczy).\n"
        "📊 **Ankiety** – głosujesz przyciskiem i możesz zmienić zdanie.\n"
        + (f"💡 **Propozycje** – masz pomysł na serwer? Załóż post na <#{meta(wczytaj_baze()).get('propozycje_kanal')}> "
           "i głosuj 👍 / 👎 pod pomysłami innych.\n" if meta(wczytaj_baze()).get("propozycje_kanal") else "")
        + 
        "📅 **Podsumowanie tygodnia** – w niedzielę wieczorem: kto najwięcej pisał, siedział na voice i zdobył XP.\n"
        + (f"🏠 **Własny pokój** – wejdź na <#{ID_KANALU_JTC}>, a bot utworzy Twój kanał głosowy. W czacie pokoju "
           "masz panel: zablokuj, limit osób, nazwa, wyrzuć, przekaż." if ID_KANALU_JTC else "")
        + (f"\n\n🌐 **Strona serwera: {STRONA}**\nRankingi, profile z odznakami, wydarzenia i mapa aktywności. "
           "Po **zalogowaniu przez Discord** ustawisz urodziny albo ukryjesz się w rankingu." if STRONA else "")))
    zycie.set_footer(text="Dołączenie do serwera oznacza akceptację regulaminu.")

    embedy = [zasady, bot_info, zycie]
    dane = wczytaj_baze()
    zapis = meta(dane).get("regulamin_wiadomosc", {})
    if zapis.get("kanal") == ctx.channel.id:
        try:
            stara = await ctx.channel.fetch_message(zapis["id"])
            await stara.edit(embeds=embedy)
            await ctx.send("✅ Regulamin zaktualizowany.", delete_after=5)
            return
        except discord.HTTPException:
            pass
    wiad = await ctx.send(embeds=embedy)
    meta(dane)["regulamin_wiadomosc"] = {"kanal": ctx.channel.id, "id": wiad.id}
    zapisz_baze(dane)

if __name__ == "__main__":
    if not TOKEN_BOTA:
        raise SystemExit("Brak tokena! Ustaw DISCORD_TOKEN w pliku .env")
    bot.run(TOKEN_BOTA)
