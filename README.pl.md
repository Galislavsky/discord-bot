🇬🇧 [English version](README.md) | 🇵🇱 **Polski**

# Discord Bot

[![CI](https://github.com/Galislavsky/discord-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/Galislavsky/discord-bot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![discord.py](https://img.shields.io/badge/discord.py-2.x-5865F2?logo=discord&logoColor=white)

Wielofunkcyjny bot na Discorda napisany w Pythonie z użyciem [discord.py](https://github.com/Rapptz/discord.py).
Łączy system poziomów, moderację, tickety, muzykę i automatyczne powiadomienia w jednym procesie.

<p>
  <img src="docs/powitanie.png" alt="Grafika powitalna" width="49%">
  <img src="docs/karta-rangi.png" alt="Karta rangi" width="49%">
</p>

<sub>Grafika powitalna dla nowych osób i karta rangi z `/profil` – obie generowane w Pillow (dane przykładowe).</sub>

## Funkcje

**System XP i rang**
- XP za wiadomości (z cooldownem) i za rozmowy na kanałach głosowych (liczone tylko, gdy na kanale są co najmniej 2 niewyciszone osoby)
- 7 rang od Nowicjusza (1 000 XP) aż po Mistrza (500 000 XP), nadawanych automatycznie – także wstecz po dopisaniu nowych progów do configu
- automatyczne nadawanie ról po przekroczeniu progów XP
- karta profilu generowana jako obrazek (Pillow): avatar, ranga, pasek postępu, miejsce w rankingu
- codzienny bonus `!daily` z rosnącą nagrodą za serię
- ranking ogólny i miesięczny; 1. dnia miesiąca najaktywniejsza osoba dostaje rolę VIP
- 12 odznak za osiągnięcia (wiadomości, czas na voice, serie daily, XP, muzyka, pokoje, VIP…) ogłaszanych na czacie, postęp pod `/odznaki`
- urodziny: każdy ustawia datę przez `/urodziny`, a w ten dzień bot składa życzenia i daje bonus XP

**Życie serwera**
- grafika powitalna generowana dla każdej nowej osoby (awatar, nick, numer członka)
- kanały-liczniki z liczbą członków i osób online, odświeżane automatycznie
- podsumowanie tygodnia w niedzielę wieczorem: kto najwięcej pisał, kto najdłużej był na voice, kto zdobył najwięcej XP
- `/ankieta` – ankiety z przyciskami i paskami wyników (głos można zmienić, autor zamyka ankietę)
- `!rolepanel @rola …` – samodzielne branie ról przyciskami (role z uprawnieniami moderatora są odrzucane)
- przyciski obsługiwane po `custom_id`, więc ankiety i panele ról działają też po restarcie

**Wydarzenia i losowania** (tylko administracja, na kanale ogłoszeń)
- `/wydarzenie` – wydarzenie z przyciskami „Będę / Może”, listą zapisanych i przypomnieniem z oznaczeniem 15 minut przed startem; nadchodzące wydarzenia widać też na stronie
- `/losowanie` – losowanie z przyciskiem, opcjonalnym minimum XP, kilkoma zwycięzcami i `!reroll`
- forum propozycji (`!propozycje`): pod każdym nowym postem 👍/👎 i tag „Nowa”; administracja odpowiada komendą `/status` (w realizacji / przyjęta / odrzucona), odrzucone posty są zamykane
- pokoje Join-to-Create z panelem sterowania w czacie pokoju: zablokuj, limit osób, zmiana nazwy, wyrzuć, przekaż – gdy właściciel wychodzi, pokój przejmuje następna osoba
- przycisk „👋 Przywitaj się” pod każdym powitaniem (mały bonus XP raz dziennie)
- zapis ticketów jako czytelna strona HTML (awatary, godziny, obrazki) plus kopia .txt
- `!starboard` – kanał najlepszych wiadomości: wiadomości z 5× ⭐ trafiają tam automatycznie, a autor dostaje bonus XP

**Automoderacja**
- flood, powtarzanie wiadomości, masowe oznaczanie i CAPSLOCK usuwane automatycznie
- coraz dłuższe wyciszenia w ciągu doby (5 min → 30 min → 2 h, do ustawienia); moderatorzy są pomijani
- 24-godzinny okres próbny dla nowych osób: linki są usuwane (druga próba = wyciszenie na 30 min), `!zaufany` zwalnia wcześniej
- alert na kanale logów, gdy wejdzie konto młodsze niż 7 dni, z przyciskami Wyrzuć / Zbanuj
- `/wycisz`, `/odcisz`, `/kary` – ręczne wyciszenia i historia kar (widoczna też w panelu admina na stronie)

**Utrzymanie**
- co tydzień spakowana kopia bazy w prywatnej wiadomości do właściciela (`!kopia` wysyła od razu) – kopia poza VPS
- `!wdroz` – pobiera najnowszy kod z GitHuba (`aktualizuj.py`): sprawdzenie składni, kopia, restart w pm2, test działania i automatyczne cofnięcie; wynik trafia na Discorda
- kanał z czatem AI: bot odpowiada tam na każdą wiadomość przez Claude (API Anthropic, `ANTHROPIC_API_KEY` w `.env`) i pamięta ostatnie wiadomości rozmowy; dzienne limity na osobę i na serwer (VIP i admini bez limitu), rozmowa z AI nie daje XP, odpowiedzi bez pingów, `!ai on|off|status` dla administracji
- dane do mapy aktywności (wiadomości i minuty na voice w każdej godzinie, ostatnie 35 dni) dla strony

**Moderacja i logi**
- wykrywanie zaproszeń na inne serwery, system ostrzeżeń i automatyczny timeout po 3 ostrzeżeniach
- logi wejść, wyjść, banów, usuniętych i edytowanych wiadomości
- komendy bota działają tylko na wyznaczonym kanale komend (wyjątki: administracja i komendy w ticketach)

**Tickety**
- panel z przyciskiem tworzącym prywatny kanał dla użytkownika i supportu
- przyciski działają po restarcie bota (persistent views)
- transkrypt rozmowy zapisywany jako plik `.txt` po zamknięciu ticketu

**Kanały głosowe i muzyka**
- Join-to-Create: wejście na kanał tworzy prywatny pokój (wzór nazwy w configu), który znika, gdy jest pusty
- odtwarzanie muzyki z kolejką, pauzą, pomijaniem i regulacją głośności (yt-dlp + FFmpeg)

**Automatyczne powiadomienia**
- transmisje na żywo na YouTube (strona /live kanału sprawdzana co 2 minuty, bez klucza API) albo na Twitchu (Helix API, token aplikacji odświeżany automatycznie) – platformę wybiera się komendą `!stream youtube|twitch|oba`
- nowe filmy na YouTube (kanał RSS, bez klucza API) – zakończona transmisja nie jest ogłaszana drugi raz jako nowy film
- codzienny mem i przypomnienia o `/bump`
- `!aktualizacja` – ogłoszenia o zmianach na serwerze z pingiem roli, którą członkowie wybierają sami
- linki do opcjonalnego rankingu online ([discord-panel](https://github.com/Galislavsky/discord-panel)) w `!top`, `!ranking` i `!profil`

## Technologie

Python 3.11+ · discord.py · asyncio / aiohttp · Pillow · yt-dlp · FFmpeg · JSON jako lekka baza danych

## Uruchomienie

```bash
git clone https://github.com/Galislavsky/discord-bot.git
cd discord-bot
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Wymagany jest też FFmpeg (do muzyki), np. `sudo apt install ffmpeg`.

1. Skopiuj `.env.example` do `.env` i wpisz token bota (oraz opcjonalnie dane aplikacji Twitch).
2. Skopiuj `config.example.json` do `config.json` i uzupełnij ID kanałów i ról ze swojego serwera.
3. W [Discord Developer Portal](https://discord.com/developers/applications) włącz intenty **Server Members** i **Message Content**.
4. Uruchom:

```bash
python bot.py
```

Na serwerze bot może działać pod menedżerem procesów, np. PM2:

```bash
pm2 start bot.py --name discord-bot --interpreter ./venv/bin/python
```

## Komendy

Komendy dla członków działają zarówno jako `!komenda`, jak i jako slash-komendy Discorda (`/komenda`).

| Komenda | Opis |
|---|---|
| `!profil [@osoba]` | Karta profilu z XP i rangą |
| `!daily` | Codzienny bonus XP |
| `!top`, `!ranking` | Ranking ogólny |
| `!viptop` | Ranking miesięczny |
| `!odznaki [@osoba]` | Odznaki i postęp do kolejnych |
| `!urodziny <DD.MM>` | Ustaw urodziny (`!urodziny usun` usuwa) |
| `/ankieta` | Ankieta z przyciskami (moderatorzy) |
| `!graj <tytuł/link>` | Odtwarzanie muzyki |
| `!pomin`, `!pauza`, `!wznow`, `!kolejka`, `!glosnosc <0-100>`, `!wyjdz` | Sterowanie muzyką |
| `!dodaj @osoba` | Dodanie osoby do ticketu |
| `!ping` | Opóźnienie bota |

Komendy administracyjne: `!ticketpanel`, `!reg`, `!wyczysc <ilość>`, `!usunxp @osoba`, `!nowyfilm <link>`, `!live <link>`, `!aktualizacja <tekst>`, `!ustaw_bump`.

## O projekcie

Bot powstał na potrzeby mojego serwera na Discordzie i działa na nim na co dzień (VPS z Ubuntu, proces pod PM2).
Przy pisaniu kodu korzystałem z pomocy narzędzi AI – pomysły na funkcje, testowanie na żywym serwerze,
wdrożenie i utrzymanie są moje.
