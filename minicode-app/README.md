# MiniCode – OpenCode-szerű kódoló agent a terminálba, ingyenes AI API-kkal

A MiniCode egy saját használatra szánt, parancssori kódoló agent (hasonló az OpenCode-hoz):
a terminálban adsz neki egy feladatot, ő pedig **fájlokat olvas/ír/szerkeszt, keres és parancsokat futtat**
a munkakönyvtáradban – a válaszokat pedig az [awesome-free-ai-apis](../repo) repóban összegyűjtött
**ingyenes, OpenAI-kompatibilis** szolgáltatóktól kéri (Groq, Google AI Studio, OpenRouter, Z.AI, NVIDIA NIM, OVH).

Csak a Python szabványos könyvtárát használja: **nincs `pip install`, nincs külső függőség.**

## Mit tud

- **Interaktív REPL** (`›` prompt) vagy **egyéni feladat** (`python -m minicode "Írj egy snake játékot"`).
- **Eszközök:** `list_files`, `read_file`, `write_file`, `edit_file`, `search_files`, `run_command`.
- **Streamelt válasz**, és a tool-call-ok darabonkénti összefűzése az SSE folyamból.
- **Failover:** ha az egyik szolgáltató 429/5xx/hálózati hibát ad, automatikusan a következőre vált, és
  a sikeres szolgáltatót előre teszi a listában.
- **Engedélyezési módok:** `ask` (minden íráshoz/parancshoz kérdez), `auto`, `readonly`.
- **Biztonság:** az eszközök a munkakönyvtárra vannak zárva (nem lehet `..`-tal kiszökni), a `.git` nem módosítható,
  az API-kulcsok soha nem kerülnek ki a kimenetre.
- **Session mentés:** a beszélgetés a `~/.minicode/sessions/last.json`-ba mentődik, `--continue`-val folytatható.
- **Kontextus-kezelés:** ha a beszélgetés túl hosszú, a legrégebbi üzenetek kidobódnak (a tool-hívások párban maradnak).

## Gyors indítás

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

2. Állítsd be a kulcsot a PowerShellben (a `"a_kulcsod"` helyére a saját kulcsodat írd – chatbe ne!), majd indítsd újra a terminált:

   ```powershell
   [Environment]::SetEnvironmentVariable("GROQ_API_KEY", "a_kulcsod", "User")
   ```

   Csak az adott ablakra: `$env:GROQ_API_KEY = "a_kulcsod"`. (cmd.exe: `set GROQ_API_KEY=a_kulcsod`.)

3. Indítsd el a munkakönyvtáradból:

   ```powershell
   python -m minicode
   ```

Első futáskor létrejön a `~/.minicode/config.json` a presetekkel. Ha egy szolgáltatónak sincs kulcsa,
a program kiírja, melyik környezeti változóba mit kell tenni. `python -m minicode --init` csak létrehozza a configot,
`--providers` pedig kilistázza a szolgáltatókat és a kulcsok állapotát.

## Használat

```powershell
python -m minicode                              # interaktív REPL
python -m minicode "Adj hozzá teszteket a tools.py-hoz"   # egyéni feladat, utána kilép
python -m minicode --readonly "Magyarázd el, mit csinál az agent.py"  # csak olvashat
python -m minicode --provider google "..."     # ezzel a szolgáltatóval kezdjen
python -m minicode --model gemini-3.1-flash-lite "..."
python -m minicode -c                            # az utolsó beszélgetés folytatása
python -m minicode -y "..."                     # engedélykérdezés nélkül (auto mód)
```

| Kapcsoló | Jelentés |
|---|---|
| `--config <fájl>` | Másik config fájl (alap: `~/.minicode/config.json`, vagy `MINICODE_CONFIG`) |
| `--provider <név>` | Ezzel a szolgáltatóval kezdjen (`groq`, `google`, `openrouter`, `zai`, `nvidia`, `ovh`) |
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
minicode/
  __main__.py   python -m minicode belépési pont
  cli.py        argumentumok, REPL, session mentés/betöltés, /parancsok
  agent.py      agent ciklus (LLM -> tool call -> tool eredmény -> ismét), system prompt, kontextus-trimmelés
  llm.py        OpenAI-kompatibilis kliens: SSE stream, tool-call összefűzés, failover
  tools.py      eszközök + JSON sémák, útvonal- és engedélyellenőrzés
  config.py     presetek, config betöltés/mentés
  ui.py         színek, streamelt kiírás, állapotsor, engedélykérés
tests/
  mock_server.py  hamis OpenAI-kompatibilis szerver (scriptelt válaszok, 429/500 szimuláció)
  test_agent.py   22 teszt
```

### Hogyan választ szolgáltatót

A config `providers` listája egyben **failover sorrend** is. Csak azok a szolgáltatók indulnak, amelyeknek van kulcsa
(környezeti változó vagy `api_key` a configban). Egy kérésnél végigmegy a listán: 429, 5xx, 4xx vagy hálózati hiba esetén
a következőre lép, és ha a stream már elkezdődött, azt már nem dobja el. A sikeres szolgáltató a lista elejére kerül.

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

## Ismert korlátok

- **Valódi szolgáltatón még nincs tesztelve** – a fejlesztőgépen nem volt beállítva egyetlen API-kulcs sem, ezért
  minden teszt a mock szerverrel futott. Az első valódi hívásnál érdemes figyelni a szolgáltató válaszát
  (pl. ha egy modell nem támogatja a tool-call-t, a failover a következőre lép).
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
