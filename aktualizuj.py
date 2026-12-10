"""Wdrażanie najnowszego kodu z GitHuba – uruchamiane przez komendę !wdroz (albo ręcznie).

    python3 aktualizuj.py [bot|strona|wszystko] [id_kanału_na_wynik]

Dla każdej części: pobiera archiwum gałęzi main z publicznego repozytorium, porównuje pliki,
robi kopię zmienionych, sprawdza składnię, podmienia, restartuje proces w pm2 i sprawdza,
czy działa. Jeśli nie – przywraca poprzednią wersję. Wynik wysyła na Discorda.

Konfiguracja w config.json bota:
    "aktualizacje": {"repo_bota": "uzytkownik/discord-bot", "repo_strony": "uzytkownik/discord-panel",
                     "katalog_strony": "../discord-panel", "proces_bota": "PierwszyBot",
                     "proces_strony": "discord-panel", "adres_strony": "http://127.0.0.1:8000"}
"""

import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from datetime import datetime

KATALOG_BOTA = os.path.dirname(os.path.abspath(__file__))
os.chdir(KATALOG_BOTA)

# Tych plików aktualizacja nigdy nie nadpisuje (dane, sekrety, konfiguracja serwera)
CHRONIONE = {"config.json", ".env", "baza.json", "historia.json", "discord_cache.json", "monitor_stan.json"}
POMIJANE_KATALOGI = ("venv/", ".venv/", "__pycache__/", ".git/", ".github/", "docs/")  # docs = zrzuty ekranu do README


def wczytaj_env():
    env = {}
    if os.path.exists(".env"):
        for linia in open(".env", encoding="utf-8"):
            linia = linia.strip()
            if linia and not linia.startswith("#") and "=" in linia:
                k, v = linia.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


CFG = json.load(open("config.json", encoding="utf-8"))
AKT = CFG.get("aktualizacje", {})
TOKEN = wczytaj_env().get("DISCORD_TOKEN", "")
KANAL = sys.argv[2] if len(sys.argv) > 2 else None


def http(url, dane=None, metoda=None, naglowki=None, limit=60):
    zap = urllib.request.Request(url, data=dane, method=metoda, headers={"User-Agent": "discord-bot-aktualizacje",
                                                                       **(naglowki or {})})
    with urllib.request.urlopen(zap, timeout=limit) as odp:
        return odp.read()


def na_discorda(tytul, opis, kolor):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {tytul}\n{opis}\n")
    if not (KANAL and TOKEN):
        return
    tresc = json.dumps({"embeds": [{"title": tytul, "description": opis[:4000], "color": kolor}]}).encode()
    try:
        http(f"https://discord.com/api/v10/channels/{KANAL}/messages", tresc, "POST",
             {"Authorization": f"Bot {TOKEN}", "Content-Type": "application/json"})
    except Exception as e:  # wynik i tak jest w aktualizacja.log
        print(f"Nie udało się wysłać na Discorda: {e}")


def pobierz_repo(repo):
    """{ścieżka: bajty} z archiwum gałęzi main + opis ostatniego commita."""
    dane = http(f"https://codeload.github.com/{repo}/tar.gz/refs/heads/main")
    pliki = {}
    with tarfile.open(fileobj=io.BytesIO(dane), mode="r:gz") as tar:
        for czlon in tar.getmembers():
            if not czlon.isfile():
                continue
            sciezka = czlon.name.split("/", 1)[1] if "/" in czlon.name else ""
            if (not sciezka or ".." in sciezka.split("/") or sciezka.startswith("/")
                    or sciezka in CHRONIONE or sciezka.startswith(POMIJANE_KATALOGI)):
                continue
            pliki[sciezka] = tar.extractfile(czlon).read()
    try:
        c = json.loads(http(f"https://api.github.com/repos/{repo}/commits/main", limit=20))
        wersja = f"`{c['sha'][:7]}` {c['commit']['message'].splitlines()[0]}"
    except Exception:
        wersja = "(nie udało się odczytać commita)"
    return pliki, wersja


def pm2(*argumenty):
    return subprocess.run(["pm2", *argumenty], capture_output=True, text=True, timeout=60)


def wdroz(nazwa, repo, katalog, python, proces, sprawdz):
    """Zwraca (sukces, opis)."""
    pliki, wersja = pobierz_repo(repo)
    zmienione = []
    for sciezka, tresc in pliki.items():
        cel = os.path.join(katalog, sciezka)
        if not os.path.exists(cel) or open(cel, "rb").read() != tresc:
            zmienione.append(sciezka)
    if not zmienione:
        return True, f"**{nazwa}:** bez zmian · {wersja}"

    # 1. składnia nowych plików .py – zanim cokolwiek podmienimy
    tymczasowy = os.path.join("/tmp", f"wdroz-{nazwa}-{os.getpid()}")
    shutil.rmtree(tymczasowy, ignore_errors=True)
    for sciezka in zmienione:
        os.makedirs(os.path.dirname(os.path.join(tymczasowy, sciezka)), exist_ok=True)
        open(os.path.join(tymczasowy, sciezka), "wb").write(pliki[sciezka])
    for sciezka in zmienione:
        if sciezka.endswith(".py"):
            wynik = subprocess.run([python, "-m", "py_compile", os.path.join(tymczasowy, sciezka)],
                                   capture_output=True, text=True)
            if wynik.returncode != 0:
                shutil.rmtree(tymczasowy, ignore_errors=True)
                return False, f"**{nazwa}:** błąd składni w `{sciezka}` – nic nie zmieniono\n```{wynik.stderr[-600:]}```"

    # 2. kopia obecnych wersji
    kopia = os.path.join(os.path.dirname(os.path.abspath(katalog)),
                         f"kopia-{nazwa.lower()}-wdroz-{datetime.now():%Y%m%d-%H%M%S}")
    nowe_pliki = []
    for sciezka in zmienione:
        zrodlo = os.path.join(katalog, sciezka)
        if os.path.exists(zrodlo):
            os.makedirs(os.path.dirname(os.path.join(kopia, sciezka)), exist_ok=True)
            shutil.copy2(zrodlo, os.path.join(kopia, sciezka))
        else:
            nowe_pliki.append(sciezka)

    def przywroc():
        for sciezka in zmienione:
            if sciezka in nowe_pliki:
                try:
                    os.remove(os.path.join(katalog, sciezka))
                except OSError:
                    pass
            else:
                shutil.copy2(os.path.join(kopia, sciezka), os.path.join(katalog, sciezka))
        pm2("restart", proces)

    # 3. podmiana
    for sciezka in zmienione:
        cel = os.path.join(katalog, sciezka)
        os.makedirs(os.path.dirname(cel) or ".", exist_ok=True)
        shutil.copy2(os.path.join(tymczasowy, sciezka), cel)
    shutil.rmtree(tymczasowy, ignore_errors=True)
    if "requirements.txt" in zmienione:
        pip = subprocess.run([python, "-m", "pip", "install", "-q", "-r", os.path.join(katalog, "requirements.txt")],
                             capture_output=True, text=True, timeout=600)
        if pip.returncode != 0:
            przywroc()
            return False, f"**{nazwa}:** nie udało się zainstalować bibliotek – przywrócono poprzednią wersję\n```{pip.stderr[-600:]}```"

    # 4. restart i sprawdzenie
    ok, szczegoly = sprawdz()
    lista = ", ".join(f"`{s}`" for s in zmienione[:15]) + (" …" if len(zmienione) > 15 else "")
    if ok:
        return True, f"**{nazwa}:** ✅ wdrożono · {wersja}\nZmienione pliki: {lista}"
    przywroc()
    return False, f"**{nazwa}:** ❌ nie wstał po aktualizacji – przywrócono poprzednią wersję\n{szczegoly}"


def sprawdz_bota():
    proces = AKT.get("proces_bota", "PierwszyBot")
    log = os.path.expanduser(f"~/.pm2/logs/{proces}-out.log")
    pm2("flush", proces)
    pm2("restart", proces, "--update-env")
    for _ in range(12):
        time.sleep(5)
        if os.path.exists(log) and "Zalogowano jako" in open(log, encoding="utf-8", errors="ignore").read():
            pm2("save")
            return True, ""
    bledy = os.path.expanduser(f"~/.pm2/logs/{proces}-error.log")
    ogon = open(bledy, encoding="utf-8", errors="ignore").read()[-700:] if os.path.exists(bledy) else ""
    return False, f"```{ogon}```" if ogon else ""


def sprawdz_strone():
    pm2("restart", AKT.get("proces_strony", "discord-panel"))
    adres = AKT.get("adres_strony", "http://127.0.0.1:8000")
    blad = "zły kod odpowiedzi"
    for _ in range(6):
        time.sleep(3)
        try:
            if all(urllib.request.urlopen(adres + s, timeout=10).status == 200 for s in ("/", "/ranking")):
                return True, ""
        except Exception as e:
            blad = str(e)
    return False, f"Strona nie odpowiada: {blad}"


def main():
    co = sys.argv[1] if len(sys.argv) > 1 else "wszystko"
    blokada = open("/tmp/wdroz.lock", "w")
    try:
        fcntl.flock(blokada, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        na_discorda("⏳ Aktualizacja już trwa", "Poczekaj, aż skończy się poprzednia.", 0xF0B232)
        return

    wyniki = []
    try:
        if co in ("strona", "wszystko") and AKT.get("repo_strony"):
            katalog = os.path.normpath(os.path.join(KATALOG_BOTA, AKT.get("katalog_strony", "../discord-panel")))
            wyniki.append(wdroz("Strona", AKT["repo_strony"], katalog, os.path.join(katalog, "venv/bin/python"),
                                AKT.get("proces_strony", "discord-panel"), sprawdz_strone))
        if co in ("bot", "wszystko") and AKT.get("repo_bota"):
            wyniki.append(wdroz("Bot", AKT["repo_bota"], KATALOG_BOTA, os.path.join(KATALOG_BOTA, "venv/bin/python"),
                                AKT.get("proces_bota", "PierwszyBot"), sprawdz_bota))
    except Exception as e:
        wyniki.append((False, f"Nieoczekiwany błąd: `{e}`"))

    if not wyniki:
        na_discorda("⚠️ Brak konfiguracji", "Uzupełnij sekcję `aktualizacje` w config.json bota.", 0xF0B232)
        return
    sukces = all(ok for ok, _ in wyniki)
    na_discorda("✅ Aktualizacja zakończona" if sukces else "⚠️ Aktualizacja z problemami",
                "\n\n".join(opis for _, opis in wyniki), 0x23A55A if sukces else 0xDA373C)


if __name__ == "__main__":
    main()
