# MiniCode 0.6.0 – projektindító és helyi AI

## Futtatás

1. Nyisd meg a **Mappa** gombbal a megbízható projektet. Ha több játék van benne, lépj be a kívánt almappába.
2. Kattints a **Futtatás** fülre. A csillag jelzi az ajánlott indítást. Ellenőrizd a kiválasztott fájlt, a munkamappát és a parancsot. A listából választhatsz másik indítást, vagy közvetlenül egy fájl mellett is nyomhatsz **Futtatás** gombot.
3. Az **Indítás** elindítja a programot. A kimenet és a kilépési kód a panelen látható, az alsó sorból szöveget küldhetsz. Módosítás után állítsd le és indítsd újra. Az **Újrakeresés** újraértékeli a projektet.
4. Grafikus programoknál várd meg, amíg megjelenik az ablak. A natív Windows-verzióban az **Ablak beágyazása** a futó program ablakát a panelre helyezi. A **Külön ablak** visszaállítja. Egyes ablakkezelők, játékok és teljes képernyős módok csak külön ablakban használhatók.
5. A **Leállítás** a futó folyamatot és a hozzá tartozó alfolyamatokat próbálja bezárni. Munkakönyvtár-váltás előtt ments, mert az is leállítja a programot.

A keresés a kiválasztott mappán belül történik. A program a projektleírókat, a Python főágat, a játékciklust és a fájlneveket értékeli. A teszt- és példamappák alacsonyabb pontszámot kapnak. A keresés nem futtatja a projektet. A javaslat tévedhet, különösen több alkalmazást tartalmazó mappáknál.

| Projekt | Felismerés és előfeltétel |
| --- | --- |
| Python | `.py`, `__main__.py`, Python 3.11-től a `pyproject.toml` scripts bejegyzései. Telepített Python vagy a munkamappa `.venv` környezete kell. |
| C#, WPF, F#, VB | `.csproj`, `.fsproj`, `.vbproj` és a megfelelő .NET SDK. Egyetlen C#-fájlhoz .NET 10 vagy újabb kell. WPF-hez Windows szükséges. |
| JavaScript, TypeScript | Node.js, npm dev/start/serve, illetve külön telepített tsx. |
| Egyéb | HTML, Java, JAR, Go, Cargo, PHP, Ruby, Lua, Dart, Swift, Julia, R, Perl, F# script. Mindig a projekthez szükséges futtatókörnyezetet használd. |

További nyelvekhez vagy saját indításhoz a projekt mappájában hozz létre egy `minicode.run.json` fájlt. Példa egy már lefordított C++-projekthez

```json
{"argv":["C:/Projektek/Jatek/build/Jatek.exe","--windowed"]}
```

A lista első eleme a telepített program neve vagy teljes elérési útja, a többi külön argumentum. A parancs a leíró mappájából indul, közvetlenül, shell nélkül. A függőségeket előre telepítsd. A futtatott kód a saját Windows-fiókod jogaival működik, a munkamappán kívül is módosíthat fájlokat. A **Csak olvasás** mód tiltja a natív indítást.

## Helyi modellek

A Windows-felület az Ollama, LM Studio, llama.cpp és Jan helyi kiszolgálókat keresi. Tölts be helyben egy megfelelő licencű modellt, indítsd el az OpenAI-kompatibilis kiszolgálót, majd kattints a **Helyi modellek keresése** gombra. A felület kiszűri a cloud, remote és embed jelölésű modelleket. A helyi kiszolgáló beállításait te ellenőrzöd, egy helyi proxy továbbíthat kéréseket. Az [Ollama helyi módja](https://docs.ollama.com/faq) is beállítható. A modell hardverigénye és licence továbbra is számít.

Az asztali chat nem vált át külső API-ra. Az elmentett kulcsok és a külön parancssori katalógus megmaradnak. Ha nincs helyi szerver, a fájlkezelés, az előnézet és az indítás tovább működik.

## Élő játék-előnézet az asztali alkalmazásban

1. A **Mappa** gombbal válaszd ki a projektet. A **Fájlok** panelen almappába is beléphetsz.
2. Kattints a kívánt HTML-fájl melletti **▷ Indítás** gombra. Az **Előnézet** fül a kijelölt HTML-t, az index.html-t vagy az egyetlen HTML-fájlt nyitja meg.
3. A chatben kérj változtatást, vagy ments a szerkesztődben. Az **Automatikus** mód kb. 1,2 másodpercenként figyeli a betöltött fájlokat. A frissítés újraindítja a játékot, ezért hosszabb próbához kapcsold ki, majd használd az **Újra** gombot.
4. A **Nagyítás** kitölti az ablakot. A **Fájlok** fül leállítja a játékot.

Statikus webes játékokhoz készült. Használj relatív elérési utakat, a HTML mellé vagy alá helyezett helyi erőforrásokat. A rejtett fájlok és a config.json tiltottak. A külön fejlesztői szervert igénylő projekteknél előbb készíts statikus buildet. A sandbox korlátozza a böngészős tárolást és a külső erőforrásokat. Csak megbízható kódot indíts, külön, titkokat nem tartalmazó játékmappából.


Három felülete van, ugyanazzal az agenttel:

- **Windows alkalmazás** (`MiniCode.exe`, letölthető a [Releases](https://github.com/Testfiok/idk/releases/latest) oldalról):
  natív ablak (Edge WebView2), **nem kell hozzá Python** – dupla klikk, és indul.
- **Asztali app forrásból** (`MiniCode.cmd`, vagy `python -m minicode --app`): ugyanaz a felület,
  natív ablakban, ha telepítve van a `pywebview`, különben Edge/Chrome app-ablakban.
- **Terminál (REPL)** (`python -m minicode`): parancssori felület.

A szolgáltatói katalógus a parancssori felülethez maradt elérhető.

Forrásból futtatva csak a Python szabványos könyvtárát használja: **nincs `pip install`, nincs külső függőség.**
A `MiniCode.exe` ezt csomagolja egy fájlba (PyInstaller + pywebview, a natív ablakhoz Edge WebView2 motorral).

## Mit tud

- **Asztali app** helyi szerverrel, 3 hasított felülettel: helyi szolgáltató, beszélgetés, munkakönyvtár fájljai.
  A `MiniCode.exe` és a `pip install pywebview` után a forrásból indított app is **natív Windows ablakot** nyit
  (nincs külön böngészőablak, nincs konzol); `pywebview` nélkül vagy `--browser-window` kapcsolóval Edge/Chrome app-ablak nyílik.
- **Munkakönyvtár-választó:** az asztali appban a felső sáv *📁 Mappa választása…* (vagy a jobb panel *📁 Mappa*)
  gombja natív mappaválasztó dialógust nyit; kézzel is beírhatod az útvonalat. Az agent onnantól az új mappában
  dolgozik (az eszközök, a fájlpanel és a rendszerprompt is átáll), és a választás a configba mentődik (`last_root`),
  így a következő indításkor is azt nyitja meg.
- **Interaktív REPL** (`›` prompt) vagy **egyéni feladat** (`python -m minicode "Írj egy snake játékot"`).
- **Eszközök:** `list_files`, `read_file`, `write_file`, `edit_file`, `search_files`, `run_command`.
- **Streamelt válasz**, és a tool-call-ok darabonkénti összefűzése az SSE folyamból.
- **Parancssori failover** ha az egyik szolgáltató 429/5xx/hálózati hibát ad, automatikusan a következőre vált, és
  a sikeres szolgáltatót előre teszi a listában.
- **Engedélyezési módok:** `ask` (minden íráshoz/parancshoz kérdez), `auto`, `readonly`.
- **Biztonság:** az eszközök a munkakönyvtárra vannak zárva (nem lehet `..`-tal kiszökni), a `.git` nem módosítható,
  az API-kulcsok soha nem kerülnek ki a kimenetre.
- **Session mentés:** a beszélgetés a `~/.minicode/sessions/last.json`-ba mentődik, `--continue`-val folytatható.
- **Kontextus-kezelés:** ha a beszélgetés túl hosszú, a legrégebbi üzenetek kidobódnak (a tool-hívások párban maradnak).

## Gyors indítás – Windows alkalmazás (`MiniCode.exe`)

1. Töltsd le a **`MiniCode.exe`**-t a [Releases](https://github.com/Testfiok/idk/releases/latest) oldalról,
   és tedd egy mappába (pl. Asztal). **Nem kell hozzá Python**, semmi telepítés.
2. Dupla klikk. Megnyílik a MiniCode saját ablaka (natív Windows ablak, Edge WebView2 motorral).
   A munkakönyvtár alapból `%USERPROFILE%\MiniCode-workspace` (létrehozza, ha még nincs); utána mindig azt nyitja meg,
   amelyiket legutóbb választottál. Indulás közben bármikor válthatsz: felső sáv **📁 Mappa választása…** gomb
   (natív mappaválasztó), jobb panel **📁 Mappa**, vagy a *„Másik mappa megadása útvonallal”* mező.
   Parancssorból: `MiniCode.exe --app --root D:\projektek\sajat`.
3. A chathez indíts helyi modellt, majd válaszd ki a bal oldalon.
4. Írd be a feladatot a középső mezőbe (Enter: küldés). Az agent „Kérdés” módban minden írás és parancs előtt
   engedélyt kér egy kártyán (Engedélyez / Mindig ezt a fajtát / Elutasít).

Jó tudni az exe-ről:

- Kell hozzá a **Microsoft Edge WebView2 futtatókörnyezet** – Windows 11-en és a frissített Windows 10-en
  alapból ott van. Ha mégsem indulna el a natív ablak, a MiniCode automatikusan Edge/Chrome app-ablakkal próbálkozik.
- Az exe **nincs kódaláírva** (az ehhez való tanúsítvány fizetős), ezért az első indításkor a Windows SmartScreen
  piros „Windows protected your PC” ablakot mutathat („Unknown publisher”): kattints a *Run anyway* gombra.
  Miért van ez, és hogyan kerülhető el: lásd a következő részt.
- Az API-kulcsok a gépeden, a `%USERPROFILE%\.minicode\config.json` fájlban tárolódnak; a felület soha nem kapja vissza őket.
- `MiniCode.exe --help` kiírja az összes kapcsolót; argumentum nélkül mindig az asztali app indul.

### „Windows protected your PC” – mit tegyek?

A letöltött `MiniCode.exe` első indításakor a Microsoft Defender SmartScreen piros ablakot mutathat:

> Windows protected your PC — Microsoft Defender SmartScreen prevented an unrecognised app from starting…
> Application: MiniCode.exe · Publisher: Unknown publisher

Ez **nem vírusirtó-találat**, hanem az „ismeretlen kiadó” figyelmeztetése: az exe nincs kódaláírva, ezért a Windows
nem tudja, ki adta ki. A MiniCode forráskódja itt van a repóban, az exe a GitHub Actionsön, ebből a forrásból készül
(`.github/workflows/windows-app.yml`), és a fejlesztőgépen a Windows Defender célzott vizsgálata (friss adatbázissal)
nem talált benne semmit.

Három mód, hogy ne akadjon meg a SmartScreenen:

1. **Run anyway** – a piros ablakban kattints a *Run anyway* gombra. A Windows a fájlra megjegyzi, hogy te engedélyezted,
   és legközelebb nem kérdez rá újra.
2. **Letöltés parancssorból** – a `curl.exe` a Windows 10/11 része, és nem teszi a fájlra az „internetről származó”
   jelölést (Mark of the Web), ezért a SmartScreen nem blokkolja. PowerShellbe vagy Parancssorba (cmd) írd be:

   ```powershell
   curl.exe -L -o MiniCode.exe https://github.com/Testfiok/idk/releases/latest/download/MiniCode.exe
   ```

3. **A letöltött fájl feloldása** – jobb klikk a `MiniCode.exe`-re → *Tulajdonságok* → pipáld be az *Unblock* („Feloldás”)
   négyzetet → *OK*; vagy PowerShellben:

   ```powershell
   Unblock-File .\MiniCode.exe
   ```

A végleges megoldás a **kódaláírás**: ha a repó kap code-signing tanúsítványt (fizetős, pl. Azure Trusted Signing
vagy egy CA-tól vásárolt OV/EV tanúsítvány; nyílt forrású projekteknek a SignPath Foundation ingyen biztosít aláírást),
akkor a workflow már aláírja az exe-t, ha a repó titkai közé beállítod a `WIN_CERT_PFX` és a `WIN_CERT_PASSWORD`
secretet – és a Windows többé nem írja, hogy „Unknown publisher”. A tanúsítvány nélkül a figyelmeztetés
nem kapcsolható ki megbízhatóan: ez a Windows beépített védelme az aláírás nélküli, ismeretlen programok ellen.

## Gyors indítás – asztali app forrásból (Windows)

1. Dupla klikk a `MiniCode.cmd`-re (ebben a mappában) – ez a `python -m minicode --app` parancsot indítja.
   Natív ablakhoz telepítsd a `pywebview`-t (`pip install pywebview`); enélkül külön app-ablak nyílik
   (Edge vagy Chrome `--app` módban; ha egyik sincs, az alapböngésző).
2. A munkakönyvtár alapból `%USERPROFILE%\MiniCode-workspace` (létrehozza, ha még nincs).
   Másikat így adhatsz meg: `MiniCode.cmd --root D:\projektek\sajat`.
3. A chathez indíts helyi modellt, majd válaszd ki a bal oldalon.
4. Írd be a feladatot a középső mezőbe (Enter: küldés). Az agent „Kérdés” módban minden írás és parancs előtt
   engedélyt kér egy kártyán (Engedélyez / Mindig ezt a fajtát / Elutasít).

Parancssorból bármely rendszeren ugyanez:

```powershell
python -m minicode --app [--root MAPPA] [--port 8787] [--no-browser] [--browser-window]
```

Hogyan működik az asztali app:

- A helyi szerver csak a `127.0.0.1`-en figyel, és minden `/api/*` kéréshez véletlen munkamenet-token kell
  (a megnyíló ablak URL-jében van), így más weboldalak nem tudják használni.
- A kulcs a saját gépeden, a `~/.minicode/config.json` fájlban tárolódik (csak te olvashatod); a felület soha nem kapja vissza.
- A jobb oldali panel a munkakönyvtárat mutatja; kattintásra a fájl tartalma is megnyílik (max. 512 KB).
- Munkakönyvtár váltása: `POST /api/pick-folder` (natív dialógus; pywebview ablak → PowerShell `FolderBrowserDialog` → tkinter
  sorrendben) vagy `POST /api/root` `{"path": "..."}`. Amíg az agent dolgozik, a váltás el van utasítva; hibás vagy
  megszakított választás esetén a munkakönyvtár és a config nem változik. A sikeres váltás elmenti a `last_root`-ot.
- Az agent válasza streamelve jelenik meg, a tool-hívások és az engedélykérések külön kártyán/soron látszanak.
- Leállítás: zárd be az ablakot. A `MiniCode.exe`-nél ezzel azonnal, tisztán kilép; a `MiniCode.cmd`-nél
  a konzolablakban Ctrl+C (vagy zárd be a konzolablakot is).

### A `MiniCode.exe` fordítása

A kész exe a GitHub Releases oldalon van; a build a [`.github/workflows/windows-app.yml`](../.github/workflows/windows-app.yml)
workflow-val történik: `app-v*` tag pusholásakor (pl. `git tag app-v0.2.0 && git push origin app-v0.2.0`)
Windows runneren lefuttatja a teszteket, fordít, és a `MiniCode.exe`-t a Release-hez csatolja. Kézzel is indítható
(Actions → windows-app → Run workflow), ilyenkor csak artifactként tölti fel.

**Kódaláírás (opcionális, a SmartScreen ellen):** ha a repó *Settings → Secrets and variables → Actions* oldalán
be van állítva a `WIN_CERT_PFX` (a `.pfx` tanúsítvány base64-ben) és a `WIN_CERT_PASSWORD` titok, a workflow az exe
fordítása után `signtool.exe`-vel aláírja és időbélyeggel látja el a `MiniCode.exe`-t, mielőtt feltöltené. Ha a titkok
nincsenek beállítva, ez a lépés kimarad, és az exe aláírás nélkül készül.

Helyi build (Windows, Python 3.10+):

```powershell
cd minicode-app
python -m pip install pyinstaller pywebview
python -m PyInstaller MiniCode.spec --noconfirm
# eredmény: dist\MiniCode.exe (kb. 13 MB, egy fájl)
```

- A `MiniCode.spec` egyablakos (onefile), ablakos (`console=False`) exe-t készít, a `minicode/web/*` felületet,
  a `catalog.json`-t és az ikont (`web/icon.ico`) beépíti, a `tkinter`/`unittest` modulokat kihagyja.
- A `pyinstaller` és a `pywebview` **csak fordításhoz kell**; a forrásból futtatott app továbbra sem függ tőlük
  (a `pywebview` opcionális: ha van, natív ablak nyílik, ha nincs, Edge/Chrome app-ablak).
- A `tests/winapp_e2e.cjs` (a workspace gyökerében, nem a repóban) a kész exe-t indítja el, WebView2 távoli
  hibakereséssel (CDP) végigjátssza a felületet egy hamis LLM-mel, és ellenőrzi a natív ablakot és a tiszta kilépést.

Környezeti változók a natív ablakhoz:

| Változó | Hatás |
|---|---|
| `MINICODE_WINDOW=browser` | a natív ablak kihagyása (Edge/Chrome app-ablak) |
| `MINICODE_WORKSPACE=<mappa>` | az exe alapértelmezett munkakönyvtára argumentum nélküli indításkor |
| `MINICODE_WEBVIEW_DEBUG_PORT=<port>` | a WebView2 távoli hibakeresése (CDP) – csak tesztekhez |
| `MINICODE_MSGBOX=1` | hibaüzenet natív MessageBoxban is (ablakos exe-nél ez az alap) |
| `MINICODE_CONFIG=<fájl>` | másik config fájl (alap: `~/.minicode/config.json`) |

## Gyors indítás – terminál

1. Szerezz egy ingyenes API-kulcsot (elég egy szolgáltató; a repó adatai szerint mind kártya nélküli):

   | Szolgáltató | Kulcs környezeti változó | Hol kérsz kulcsot | Alapértelmezett modell |
   |---|---|---|---|
   | Groq | `GROQ_API_KEY` | https://console.groq.com/keys | `openai/gpt-oss-120b` |
   | Google AI Studio | `GEMINI_API_KEY` | https://aistudio.google.com/ | `gemini-3.8-flash` |
   | OpenRouter | `OPENROUTER_API_KEY` | https://openrouter.ai/settings/keys | `cohere/north-mini-code:free` |
   | Z.AI (GLM) | `ZAI_API_KEY` | https://z.ai/ | `glm-4.7-flash` |
   | NVIDIA NIM | `NVIDIA_API_KEY` | https://build.nvidia.com/explore/discover | `z-ai/glm-5.3-flash` |
   | OVH AI Endpoints | `OVH_AI_API_KEY` | https://endpoints.ai.cloud.ovh.net/ | `gpt-oss-120b` |

   > A modellnevek a forrásrepóból származnak; a szolgáltatóknál időnként változnak. Ha egy modell nem elérhető,
   > a failover a következő szolgáltatóra lép, vagy a `/model` paranccsal más modellt állíthatsz.
   >
   > Ez a 6 a „legnépszerűbb” kiemelt szolgáltató. A katalógusban összesen **82 használható** szolgáltató van
   > (lásd: `python -m minicode --providers`, vagy az asztali app bal oldali listája). A környezeti változó neve
   > a kiemelteken kívül `<ID>_API_KEY` (pl. `cerebras` → `CEREBRAS_API_KEY`, `z-ai` → `ZAI_API_KEY`), és a
   > kulcsoldal linkjét is kiírja a program.

2. Állítsd be a kulcsot a PowerShellben (a `"a_kulcsod"` helyére a saját kulcsodat írd – chatbe ne!), majd indítsd újra a terminált:

   ```powershell
   [Environment]::SetEnvironmentVariable("GROQ_API_KEY", "a_kulcsod", "User")
   ```

   Csak az adott ablakra: `$env:GROQ_API_KEY = "a_kulcsod"`. (cmd.exe: `set GROQ_API_KEY=a_kulcsod`.)

3. Indítsd el a munkakönyvtáradból:

   ```powershell
   python -m minicode
   ```

Első futáskor létrejön a `~/.minicode/config.json` mind a 82 használható szolgáltatóval. Ha egy szolgáltatónak
sincs kulcsa, a program kiírja, melyik környezeti változóba mit kell tenni. A régebbi (csak 6 szolgáltatós)
config automatikusan kiegészül a katalógusból. `python -m minicode --init` csak létrehozza a configot,
`--providers` pedig kilistázza a szolgáltatókat és a kulcsok állapotát.

Kulcs nélküli kipróbálás a terminálban: `python -m minicode --provider ovh-ai-endpoints` (vagy `kilo-ai-gateway`,
`blockrun`, `vlm-run-gateway`). A kulcs nélküli szolgáltatók nem indulnak el automatikusan: válaszd ki őket
a `--provider` kapcsolóval vagy az asztali appban.

## Használat

```powershell
python -m minicode                              # interaktív REPL
python -m minicode --app                        # asztali app (helyi felület, valódi fájlokkal)
python -m minicode "Adj hozzá teszteket a tools.py-hoz"   # egyéni feladat, utána kilép
python -m minicode --readonly "Magyarázd el, mit csinál az agent.py"  # csak olvashat
python -m minicode --provider google-ai-studio "..."   # ezzel a szolgáltatóval kezdjen
python -m minicode --model gemini-3.1-flash-lite "..."
python -m minicode -c                            # az utolsó beszélgetés folytatása
python -m minicode -y "..."                     # engedélykérdezés nélkül (auto mód)
```

| Kapcsoló | Jelentés |
|---|---|
| `--app` | Asztali app indítása (helyi szerver + natív Windows ablak, vagy app-ablak) |
| `--port <N>` | Az asztali app portja (alap: automatikus, szabad port) |
| `--no-browser` | Az asztali app ne nyisson ablakot (csak a helyi szerver indul, a cím a konzolra kerül) |
| `--browser-window` | Az asztali app Edge/Chrome app-ablakát használja a natív Windows ablak helyett |
| `--config <fájl>` | Másik config fájl (alap: `~/.minicode/config.json`, vagy `MINICODE_CONFIG`) |
| `--provider <név>` | Ezzel a szolgáltatóval kezdjen (`groq`, `google-ai-studio`, `openrouter`, `z-ai`, `nvidia-nim`, `ovh-ai-endpoints`; a többi név: `--providers`) |
| `--model <id>` | A kiválasztott szolgáltató modelljének felülírása |
| `--root <mappa>` | Munkakönyvtár (alap: az aktuális mappa) |
| `-y`, `--yes` | Minden írást és parancsot engedélyezés nélkül (`auto`) |
| `--readonly` | Az agent csak olvashat |
| `--max-steps N` | Max. LLM-kör egy feladaton belül (alap: 25) |
| `-c`, `--continue` | Az utolsó beszélgetés folytatása ugyanabban a munkakönyvtárban |
| `--init`, `--providers` | Config létrehozása / szolgáltatók és kulcsok állapota, majd kilépés |
| `--no-color` | Színek kikapcsolása (a `NO_COLOR` és a nem terminál kimenet is ezt teszi) |

### REPL parancsok

| Parancs | Mit tesz |
|---|---|
| `/help` | Súgó |
| `/model` | Elérhető szolgáltatók és modelljeik; `/model 2` váltás; `/model 2 <model-id>` modellcsere |
| `/mode [ask\|auto\|readonly]` | Engedélyezési mód váltása |
| `/providers` | Az összes beállított szolgáltató és a kulcs forrása |
| `/tools` | Elérhető eszközök |
| `/config` | Config helye, aktív beállítások, szolgáltatók (kulcs nélkül) |
| `/clear` | A beszélgetés törlése |
| `/exit` | Kilépés |

### Engedélyezési módok

- **`ask`** (alap): `write_file`, `edit_file`, `run_command` előtt kérdez: `[i/N/m]` – igen, nem, mindig (az adott eszközre a session végéig).
- **`auto`**: mindent engedélyez (a fájlok továbbra is a munkakönyvtárra vannak zárva).
- **`readonly`**: csak olvasó eszközök (`list_files`, `read_file`, `search_files`).

## Felépítés

```
MiniCode.cmd      Windows indító (dupla klikk): python -m minicode --app a saját munkakönyvtárral
minicode_app.py   a MiniCode.exe belépési pontja: argumentum nélkül asztali app a %USERPROFILE%\MiniCode-workspace mappával
MiniCode.spec     PyInstaller-leírás a MiniCode.exe-hez (egy fájl, ablakos, beépített ikon és felület)
minicode/
  __main__.py     python -m minicode belépési pont
  cli.py          argumentumok, REPL, session mentés/betöltés, /parancsok
  desktop.py      asztali app: helyi HTTP-szerver (127.0.0.1, token), SSE chat, engedélykérés, fájlpanel API, ablakindítás
  winapp.py       natív Windows ablak (pywebview + Edge WebView2) az exe-hez és a pywebview-s forrásból indításhoz
  web/            az asztali app felülete (index.html, app.css, app.js) + az alkalmazás ikonja (icon.ico) – tiszta HTML/CSS/JS
  catalog.json    a 89 szolgáltató adatai (az awesome-free-ai-apis data/*.json fájljaiból generálva)
  agent.py        agent ciklus (LLM -> tool call -> tool eredmény -> ismét), system prompt, kontextus-trimmelés
  llm.py          OpenAI-kompatibilis kliens: SSE stream, tool-call összefűzés, failover
  tools.py        eszközök + JSON sémák, útvonal- és engedélyellenőrzés
  config.py       katalógusból épülő presetek, config betöltés/mentés, régi configok bővítése
  ui.py           színek, streamelt kiírás, állapotsor, engedélykérés
tests/
  mock_server.py   hamis OpenAI-kompatibilis szerver (scriptelt válaszok, 429/500 szimuláció)
  test_agent.py    22 teszt (agent, LLM kliens, toolok, CLI)
  test_desktop.py  17 teszt (katalógus, helyi szerver: token, kulcs, fájlok, SSE chat, engedélykérés; Windows exe: ikon, spec, belépési pont)
```

A `catalog.json` és a weboldal `assets/catalog.js` fájlja ugyanabból a generátorból készül
(`build/gen_catalog.py` a workspace gyökerében), ami a repó `data/providers.json` és `data/models.json` fájlját olvassa.
Ha a forrásadatok változnak, a generátort kell újrafuttatni.

### Hogyan választ szolgáltatót

A config `providers` listája egyben **failover sorrend** is. A terminálban csak azok a szolgáltatók indulnak,
amelyeknek van kulcsa (környezeti változó vagy `api_key` a configban); a kulcs nélkül használható szolgáltatókat
a `--provider` kapcsolóval lehet kiválasztani. Az asztali appban a kiválasztott szolgáltató az első, mögötte a
többi kulccsal rendelkező szolgáltató a failover lánc. Egy kérésnél végigmegy a listán: 429, 5xx, 4xx vagy hálózati
hiba esetén a következőre lép, és ha a stream már elkezdődött, azt már nem dobja el. A sikeres szolgáltató a lista
elejére kerül.

A config szerkeszthető kézzel is (`~/.minicode/config.json`):

```json
{
  "providers": [
    {
      "name": "groq",
      "base_url": "https://api.groq.com/openai/v1",
      "api_key_env": "GROQ_API_KEY",
      "model": "openai/gpt-oss-120b",
      "models": ["openai/gpt-oss-120b"]
    }
  ],
  "max_steps": 25,
  "approval": "ask"
}
```

- `api_key_env`: a környezeti változó neve (ez a javasolt).
- `api_key`: közvetlen kulcs a configban (a fájl jogosultsága 600-ra állítódik, de így is figyelj rá, ne commitold).
- `extra_headers`: további HTTP fejlécek, ha egy szolgáltató kér ilyet.
- Bármelyik OpenAI-kompatibilis szolgáltató hozzáadható a repó `providers/` oldalai alapján.

## Tesztek

A tesztek egy helyi, hamis OpenAI-kompatibilis szerverrel futnak, **kulcs és internet nélkül**:

```powershell
python -m unittest discover -s tests -v
```

Amit lefednek: agent ciklus tool-call-lal, több tool-call egy körben, hibás tool-argumentumok visszajelzése,
max lépésszám, 429/500 failover és streamelt delta-összefűzés, nem-streamelt JSON válasz, munkakönyvtár elhagyásának
blokkolása, `.git` védelme, write/read/edit roundtrip, keresés/lista, parancsfuttatás siker/hiba, readonly és
ask mód (tagadás, „mindig”), kontextus-trimmelés, CLI one-shot, hibás kulcs súgó, `--continue`, REPL parancsok.
Asztali app: katalógus (89 szolgáltató, 82 használható, 4 kulcs nélküli), régi config automatikus bővítése,
token nélküli kérés elutasítása (401), kulcs mentése/törlése a configba (a válaszban soha nem jelenik meg a kulcs),
szolgáltató/modell/mód váltás, fájllista és fájlolvasás (`..` és abszolút útvonal elutasítva), SSE chat tool-hívással,
engedélykérés elfogadása és elutasítása, kulcs nélküli szolgáltató hívása, beszélgetés törlése,
munkakönyvtár váltása (`/api/root`, `/api/pick-folder`, `last_root` mentése, hibás/megszakított választás,
váltás tiltása munka közben, a kapcsolat nem keveredik el hibás kérés után sem).
Windows exe körüli részek: mikor használható a natív ablak (`MINICODE_WINDOW=browser`, nem Windows, nincs pywebview),
hibaüzenet a stderr-re, érvényes ICO ikon, a `MiniCode.spec` minden felület-fájlt felsorol, az argumentum nélküli
indítás a munkakönyvtárral és `--app`-pal megy, a mentett `last_root`-ot használja, a natív mappaválasztó
a pywebview dialógusát részesíti előnyben, és van PowerShell-tartalék (`FolderBrowserDialog`).

## Ismert korlátok

- A **`MiniCode.exe` nincs kódaláírva**, ezért az első indításkor a SmartScreen piros „Windows protected your PC”
  ablakot mutathat („Unknown publisher”): kattints a *Run anyway* gombra, vagy töltsd le parancssorból (`curl.exe`),
  illetve oldd fel a fájlt (`Unblock-File`). A részletek és a kódaláírás lehetősége fentebb, a
  „Windows protected your PC” című részben vannak. A natív ablakhoz Edge WebView2 futtatókörnyezet kell
  (Windows 11-en és a frissített Windows 10-en alapból van); ha nincs, az app Edge/Chrome app-ablakkal próbálkozik.
- Az exe a fejlesztőgépen, WebView2 alatt, hamis LLM-mel lett végigtesztelve (indítás, ablak, 82 szolgáltató, chat,
  engedélykérés elfogadás/elutasítás, valódi fájl a lemezen, fájlnézet, tiszta kilépés az ablak bezárásakor).
  **Tiszta gépen (Python és WebView2 nélkül) nincs tesztelve**, és valódi szolgáltatóval sem.
- **Valódi szolgáltatón még nincs tesztelve** – a fejlesztőgépen nem volt beállítva egyetlen API-kulcs sem, ezért
  minden teszt a mock szerverrel futott. Az első valódi hívásnál érdemes figyelni a szolgáltató válaszát
  (pl. ha egy modell nem támogatja a tool-call-t, a failover a következőre lép).
- A 82 használható szolgáltató közül 6-nál (Bytez, AMD Token Lab, Tencent Cloud TokenHub, Upstage, Voyage AI, Mixedbread) a repó
  adatában nincs listázott chat-modell; ezeknél a modell azonosítóját kézzel kell beírni. Néhány szolgáltatónál
  (pl. embedding vagy hangmodellek) előfordulhat, hogy a kínált modell nem támogatja a tool-call-t.
- A katalógus 7 szolgáltatót nem tud közvetlenül hívni (nem OpenAI-kompatibilis vagy hiányzó base URL):
  Cloudflare Workers AI, Krafton Raon, IBM watsonx.ai, Modal, Cerebrium, Google Vertex AI Express Mode, Replicate.
  Ezek az asztali app bal oldalán külön felsorolva láthatók.
- Csak **OpenAI-kompatibilis** `/chat/completions` végpontok és **tool calling** támogatott. Az Anthropic natív
  API-ja (Claude Code-hoz) és az MCP szerverek nem.
- Nincs kép- és hangbemenet, nincs „plan mode”, nincs egyszerre több session (csak az utolsó), és nincs token-számlálás.
- A kontextus-trimmelés karakterekkel becsül, nem tokennel.
- `run_command` a Windowson `cmd.exe`-ben fut (`shell=True`); PowerShell parancsot így adj meg:
  `powershell -NoProfile -Command "..."`.

## Forrás és köszönet

- A szolgáltatói alapadatok (base URL-ek, ingyenes modellek, kulcsoldalak) a
  [RitOnchain/awesome-free-ai-apis](https://github.com/RitOnchain/awesome-free-ai-apis) repóból származnak
  (MIT + CC BY 4.0). A limitek és modellnevek gyorsan változnak: mindig a szolgáltató saját oldalán ellenőrizd őket.
- A MiniCode saját, független kód; nem áll kapcsolatban az OpenCode-dal.
