# MiniCode – állapot és jegyzetek

Rövid munkanapló arról, mi készült el, mi van folyamatban, és mi az, ami nem végezhető el innen.

## 0.4.0 (kiadás még nincs; Windowson és valódi szolgáltatóval nincs kipróbálva)

- **Helyi AI-k felismerése:** Ollama, LM Studio, llama.cpp, Jan (`127.0.0.1`), induláskor. A kiválasztásuk kézi.
  Az eszközhívás a helyi modelltől függ.
- **Saját utasítások:** asztali app (bal panel), CLI (`extra_instructions` a config.json-ban), webes demó.
- **Képgenerálás** (`generate_image` eszköz): a config.json-ban `image_provider` (szolgáltató azonosítója) és
  `image_model` kell. Csak OpenAI-kompatibilis `/images/generations` végponttal működik; álszerverrel tesztelve.
- Nincs kész: videó- és hanggenerálás, failover-beállítás a felületen.

## Kész (app-v0.3.0)

- **Munkakönyvtár-választó** (v0.2.0): felső sáv *📁 Mappa választása…* natív Windows dialógus (pywebview → PowerShell
  `FolderBrowserDialog` → tkinter tartalék), jobb panel *📁 Mappa*, kézi útvonal, `--root`, a választás a configba
  mentődik (`last_root`), és a következő indításkor azt nyitja meg. Munka közben a váltás tiltott.
- **Egyéb (nem chat) modellek** (v0.3.0): a katalógus kép, videó, hang, átírás, embedding, OCR, moderáció és rerank
  modelljei névvel és azonosítóval a szolgáltató adatlapján (37 modell, 15 szolgáltatónál). Ezek külön végponton
  érhetők el, az agent nem hívja őket automatikusan.
- **SmartScreen-tájékoztató** + opcionális kódaláírás a workflow-ban (`WIN_CERT_PFX` titok esetén).

## Ami innen nem végezhető el

- **Fiók- és API-kulcs-regisztráció** a felhasználó e-mail-címére: a szolgáltatók oldalán e-mail-visszaigazolás,
  jelszó, captcha és a felhasználó saját azonosítása kell hozzá. A kulcsokat csak a felhasználó írhatja be
  az appba; azok a gépén, a `%USERPROFILE%\.minicode\config.json` fájlban tárolódnak.
- **Gmail-fiók létrehozása** és jelszó megadása a chatben: nem megengedett és technikailag sem lehetséges innen
  (telefonos visszaigazolás, captcha). A felhasználó maga hozhat létre egy külön postafiókot, ha szeretne.
- **Jailbreak-útmutatók** modellekhez: nem kerülnek be az appba – sértik a szolgáltatók használati feltételeit,
  és a kulcs/fiók letiltásához vezethetnek. Helyette a felület a hivatalos „Kérdés / Auto / Csak olvasás” módokat
  és az engedélykártyákat kínálja.

## Ötletek a következő körre

- Egyéni rendszerprompt-kiegészítés (saját utasítások) a configban – legális módja a modell viselkedésének hangolására.
- Kép/videó generálás külön eszközként (a katalógus `other_model_list` adataira építve).
- Több szolgáltató együttes használata (failover) beállítása a felületen.
