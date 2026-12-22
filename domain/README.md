# Ingyenes domain a MiniCode oldalának

Az oldal jelenleg innen érhető el: <https://testfiok.github.io/idk/>. Ez a mappa ahhoz kell, hogy
`minicode`-os, ingyenes címre kerüljön – a domain regisztrálásához a te GitHub-fiókodra van szükség,
ezért a fájlok itt elő vannak készítve, csak be kell fejezni a lépéseket.

Állapot (2026-12-23):

| Név | Szabad? | Megjegyzés |
| --- | --- | --- |
| `minicode.pages.dev` | igen (nincs DNS rekord) | **Ajánlott út.** Cloudflare Pages, azonnal éles, automatikus HTTPS, nem kell jóváhagyás. |
| `minicode.is-a.dev` | igen (nincs a regiszterben) | Ingyenes, de GitHub pull requestet kell beadni, és a szabályzatuk kizárja az „AI agent/chatbot” oldalakat – a jóváhagyás bizonytalan. |
| `minicode.netlify.app`, `minicode.vercel.app`, `minicode.js.org`, `minicode.duckdns.org`, `minicode.eu.org` | nem | Foglaltak. |

## 1. út (ajánlott): Cloudflare Pages → `https://minicode.pages.dev`

1. Nyisd meg a <https://dash.cloudflare.com/> oldalt, jelentkezz be (GitHub-fiókkal is lehet), majd a bal menüben:
   **Compute (Workers) → Workers & Pages → Create → Pages → Connect to Git**.
2. Engedélyezd a Cloudflare számára a `Testfiok/idk` repót, és válaszd ki.
3. A beállítások:
   - Project name: `minicode` (ebből lesz a `minicode.pages.dev` cím)
   - Production branch: `main`
   - Framework preset: `None`
   - Build command: hagyd üresen
   - Build output directory: `minicode-site`
4. **Save and Deploy.** Pár másodperc múlva az oldal a <https://minicode.pages.dev/> címen lesz, és minden
   `main`-be pusholt változásnál automatikusan frissül.

Ha a `minicode` projektnév foglalt lenne, válassz hasonlót (pl. `minicode-app` → `minicode-app.pages.dev`).

## 2. út: is-a.dev → `https://minicode.is-a.dev`

Ez egy pull request a nyilvános [is-a.dev regiszterbe](https://github.com/is-a-dev/register).
A szabályzatuk szerint az oldalnak szoftverfejlesztéssel kell kapcsolatosnak lennie, nem kereskedelmi
célúnak kell lennie, és **nem fogadnak el „AI agent/chatbot” oldalakat** – a MiniCode egy AI kódoló
agent, ezért előfordulhat, hogy elutasítják. Érdemes lehet úgy bemutatni, hogy nyílt forráskódú
fejlesztői eszköz (telepíthető asztali app + terminál program), amely ingyenes AI API-kat használ.

1. Nyisd meg a GitHubon a <https://github.com/is-a-dev/register> repót, és kattints a **Fork** gombra
   (a fork a te `Testfiok/register` repódba kerül).
2. A forkban a `domains/` mappában: **Add file → Create new file**, a fájl neve `minicode.json`.
3. Másold bele az [is-a.dev/minicode.json](is-a.dev/minicode.json) tartalmát, és **cseréld ki** a
   `<IDE_AZ_EMAIL_CIMEDET>` helyőrzőt a GitHub-fiókodhoz tartozó e-mail-címre (kötelező elérhetőség).
4. **Commit changes** (a fork `main` ágára), majd **Contribute → Open pull request**.
5. A leírásba másold be az alábbiakat (a sablon megjegyzéseit ne töröld):

```markdown
- [x] <!-- TOS --> I **agree** to the [Terms of Service](https://is-a.dev/terms).
- [x] <!-- DOMAIN_STRUCTURE --> My file is following the [domain structure](https://docs.is-a.dev/domain-structure/).
- [x] <!-- WEBSITE_REACHABLE --> My website is **reachable** and **completed**.
- [x] <!-- SOFTWARE_RELATED --> My website is **software development** related.
- [x] <!-- NON_COMMERCIAL --> My website is **not for commercial use**.
- [x] <!-- CONTACT_INFO --> I have provided sufficient contact information in the `owner` key.
- [x] <!-- WEBSITE_LINK --> I have provided a link to my website below.

# Website Preview

<!-- WEBSITE_PREVIEW_START -->
https://testfiok.github.io/idk/
<!-- WEBSITE_PREVIEW_END -->

# Website Purpose

<!-- WEBSITE_PURPOSE_START -->
MiniCode is a free, open-source developer tool: a coding agent for Windows and the terminal, powered by free AI APIs. The website documents how to install and use it, includes a browser demo and lists free AI API providers.
<!-- WEBSITE_PURPOSE_END -->
```

(A `# Requirements` fejlécet és a sablon fejléceit hagyd úgy, ahogy a GitHub automatikusan beilleszti;
csak a fenti részt illeszd be a megfelelő helyére.)

6. Ha a pull requestet elfogadják és merge-elik (DNS pár perc alatt frissül), akkor kell a GitHub Pages-t
   a domainhez kötni:
   - másold a [is-a.dev/CNAME](is-a.dev/CNAME) fájlt a `minicode-site/CNAME` helyre (a `pages.yml`
     workflow `main`-re pusholáskor átviszi a `gh-pages` ágra),
   - vagy a GitHubon: **Testfiok/idk → Settings → Pages → Custom domain** → `minicode.is-a.dev` → **Save**,
   - majd pipáld be az **Enforce HTTPS**-t.

   Csak a sikeres jóváhagyás **után** csináld ezt, különben a `testfiok.github.io/idk/` addig egy nem
   létező oldalra irányítana.

## Megjegyzés

- A saját gépeden a Cloudflare Pages projektnév és az is-a.dev PR is a te fiókodhoz tartozik, ezért
  ezeket a lépéseket neked kell megtenned – a repóban lévő fájlok csak az előkészített tartalmat adják.
- A `minicode.pages.dev` és a `minicode.is-a.dev` szabad állapota 2026-12-23-i ellenőrzésen alapul;
  ha időközben elfoglalták, a fenti leírás szerint válassz másik nevet (Cloudflare) vagy másik
  végződést.
