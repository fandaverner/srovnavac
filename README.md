# Hlídač cen

Webová stránka, která každý den sleduje ceny elektroniky a spotřebního zboží
v českých e-shopech, ukazuje historii cen a upozorní na **neobvyklé slevy**
(i s obrázkem produktu).

Běží zdarma na GitHubu: sběr dat obstarává GitHub Actions, web je na GitHub Pages
a data se ukládají přímo do repozitáře jako JSON.

## Co umí

* **Sledování tří druhů**
  * **Kategorie**: odkaz na výpis kategorie (např. `https://www.datart.cz/mobilni-telefony.html`).
    Sbírají se produkty z prvních N stránek.
  * **Konkrétní produkt**: odkaz na stránku produktu v libovolném e-shopu, který uvádí cenu
    ve strukturovaných datech schema.org (Datart, Alza a většina dalších).
  * **Model**: klíčová slova, např. `galaxy s25 256gb`, volitelně slova k vyloučení (`fe kryt`)
    a maximální cena. Model se hledá ve všech sledovaných kategoriích a produktech, takže
    když sledujete „Mobilní telefony“ na Datartu i Alze, vidíte cenu modelu v obou obchodech.
* **Detekce neobvyklých slev**: viz níže.
* **Historie cen**: graf pro každý produkt a pro celé sledování (6 nejlevnějších nabídek).
* **Upozornění e-mailem**: když se najde neobvyklá sleva, workflow založí issue
  „Neobvyklé slevy …“ a GitHub vám pošle e-mail (stačí mít zapnuté sledování repozitáře).

## Jak se pozná neobvyklá sleva

Hlídač nevěří „původní ceně“, kterou ukazuje obchod (ta bývá nafouknutá). Porovnává
s vlastní historií, kterou si sám nasbíral:

1. **Základ** je medián ceny za posledních 30 dní.
2. **Pokles** je to, o kolik % je dnešní cena pod základem.
3. **Volatilita** je robustní odchylka (MAD) ceny za 90 dní. Produkt, jehož cena běžně
   skáče o ±10 %, potřebuje větší pokles než produkt se stabilní cenou.
4. Sleva je neobvyklá, když **pokles ≥ max(minimum %, 3 × volatilita)** a cena je zároveň
   **nejnižší za 30 dní**, takže „sleva“ po předchozím zdražení se nepočítá.

Výchozí prahy (`config/settings.json`):

| Typ sledování | Minimální pokles | Volatilita |
| --- | --- | --- |
| Kategorie | 15 % | ano (3×) |
| Produkt, model | 5 % | ne: hlásí každé zlevnění od 5 % |

U každého sledování lze práh přepsat (`min_drop_pct`). Dokud má produkt méně než
5 dní historie, porovnává se jen s předchozím měřením a výsledek je označen
„krátká historie“.

**Delší historie.** Ceny se ukládají bez omezení (`data/products/*.json`), 30 dní je jen
okno pro „běžnou cenu“. U každé slevy se navíc uvádí, jestli je cena nejnižší za 90 dní
nebo za celou dobu sledování, a když produkt za poslední rok stál už méně, upozornění to
řekne („pozor, 12. 3. stál jen 15 990 Kč“), protože pak jde spíš o návrat k běžné akční ceně.

**Cena napříč obchody.** Sleva v jednom obchodě nemusí být výhodná, když je jinde levněji.
Hlídač páruje stejné modely z různých obchodů (`collector/catalog.py`): značka, druh zboží,
model, kapacita a varianta (Wi-Fi / Cellular, velikost hodinek), přednostně podle EAN, pokud
ho obchod publikuje. Barva se nerozlišuje, příslušenství a neznámé značky se nepárují.
U každé slevy je pak „Nejlevněji ze 3 obchodů“, nebo „Pozor: v datart.cz je stejný model
ještě levněji“.

**Stav každého produktu** po sběru: nový, beze změny, zlevnil, zdražil, vyprodáno (když obchod
dostupnost uvádí ve strukturovaných datech), *v posledním sběru nenalezen* (kategorie prošla,
ale produkt v ní chyběl) a *stahování selhalo* (kategorie se nenačetla, cena je z posledního
úspěšného sběru). Vyprodané produkty slevu nehlásí.

**Změna stránky obchodu.** Hlídač si pamatuje, kolik produktů každá kategorie vracela
(`data/counts.json`). Když jich najednou najde méně než polovinu obvyklého počtu, nebo se
načte méně stránek, než je nastaveno, ukáže na webu upozornění „Možná změna stránky obchodu“.

## Přidání sledování

Na webu v záložce **Sledování** vyplňte formulář. Otevře se GitHub s předvyplněným
issue; po kliknutí na **Create** ho workflow `watch-issue.yml` zpracuje: upraví
`config/watches.json`, issue zavře a hned spustí sběr cen. Zpracují se jen issue
od vlastníka nebo spolupracovníků repozitáře, takže cizí lidé vám sledování měnit nemohou.

Sledování jde upravit i ručně v `config/watches.json`:

```json
[
  { "id": "w-datart-mobily", "type": "category", "name": "Mobily – Datart",
    "url": "https://www.datart.cz/mobilni-telefony.html", "pages": 3 },
  { "id": "w-s25", "type": "model", "name": "Galaxy S25 256 GB",
    "keywords": "galaxy s25 256gb", "exclude": "fe", "max_price": 23000 },
  { "id": "w-pixel", "type": "product", "name": "Pixel 10",
    "url": "https://www.alza.cz/…-d123456.htm", "min_drop_pct": 3 }
]
```

## Zprovoznění (jednou)

1. **Settings → Pages → Build and deployment → Source: GitHub Actions.**
2. Nastav sběr z vlastního počítače, viz [níže](#sběr-z-vlastního-počítače).
3. **Actions → Denní sběr cen → Run workflow** spustí první sběr hned
   (jinak se spustí sám každé ráno v 5:17).
4. Web poběží na `https://<uživatel>.github.io/srovnavac/`.

## Ohleduplnost k e-shopům

* Sběrač **respektuje `robots.txt`** (i se zástupnými znaky). Proto se nestahují výsledky
  vyhledávání, které Alza i Datart robotům zakazují, ale kategorie a produkty ano.
* Mezi požadavky na stejný obchod čeká 4–6 s a stahuje jen jednou denně.
* Představuje se vlastním user-agentem s odkazem na tento repozitář.
* Ceny bere ze strukturovaných dat (schema.org JSON-LD), která obchody publikují právě
  pro vyhledávače a srovnávače. Pro Alzu a Datart jsou navíc záložní parsery výpisů.

## Obchody, které fungují i ze serverů GitHubu

Ověřeno 3. 12. 2026 přímo na GitHub Actions:

| Obchod | Ze serverů GitHubu | Poznámka |
| --- | --- | --- |
| Mobil Pohotovost (mp.cz) | ✅ | ceny doplňuje JavaScript, vykresluje se v prohlížeči; `?quality=novy` = jen nové kusy |
| iStyle (istyle.cz) | ❌ | od 4. 12. 2026 trvale vrací 429 (příliš mnoho požadavků), vyřazeno |
| Comfor (comfor.cz) | ✅ | telefony, tablety, hodinky, notebooky, sluchátka, monitory |
| Xzone (xzone.cz) | ✅ | konzole a hry (výpis PS5 konzolí zatím ceny nenačte) |
| Softcom (softcom.cz) | ✅ | telefony, notebooky, tablety, hodinky, konzole |
| K24 (k24.cz) | ✅ | tablety, monitory, sluchátka |
| Huramobil (huramobil.cz) | ✅ | mobilní telefony |
| iMobily (imobily.eu) | ✅ | mobilní telefony, výpis obsahuje i starší a použité modely |
| FotoŠkoda (fotoskoda.cz) | ✅ | fotoaparáty |
| Kávovary.cz | ✅ | kávovary, bere se cena s DPH |
| Datart, Alza | ❌ blokují | fungují ze sběru na vlastním počítači |
| Heureka, Allegro/CZC, Smarty, Planeo, TS Bohemia, Electroworld, Mall, OnlineShop, EuroKing, Kaufland, iWant | ❌ blokují | 403 nebo ochrana proti robotům |
| Mironet, Megapixel | ❌ | chtějí captchu |
| Suntech | ❌ | robots.txt zakazuje kategorie |
| ExaSoft | ❌ | chyba SSL certifikátu |
| AB COM, GM Electronic, 100Mega | ⚠️ | velkoobchod nebo bez cen ve výpisu |
| ElektroCZ, ETA, Bohemia Computers | ⚠️ | nevhodné výpisy (vestavné spotřebiče, chybějící kategorie, hlavně příslušenství) |
| Kasa, Euronics, 4home | ⚠️ | odpoví, ale ceny se v prohlížeči nenačtou |
| Notino, Decathlon, Sportisimo, Rohlík, Lékárna.cz, Pilulka, Mountfield, BScom | ❌ blokují | ochrana proti robotům (Cloudflare) |

Když běžné stažení stránky projde, ale nejsou v ní ceny, sběrač ji automaticky
vykreslí v prohlížeči (Playwright) a ceny najde podle karet produktů: blok
s odkazem, obrázkem a cenou v Kč, přeškrtnuté ceny, splátky a „ušetříte“ ignoruje.
Vykresluje se jen první stránka kategorie, proto se vyplatí sledovat i podkategorie
(např. jednotlivé značky).

## Sběr z vlastního počítače

Datart, Alza, Heureka, Allegro a další velké obchody **blokují servery GitHubu**
(timeout nebo 403). Z běžné domácí sítě fungují. Proto může sběr běžet na tvém
počítači přes **GitHub self-hosted runner**: malý program od GitHubu, který si
úlohy vyzvedává sám, takže nic neotevíráš do internetu. Plánování, web
i upozornění zůstávají na GitHubu.

Když bude počítač v 5:17 vypnutý, úloha počká ve frontě a spustí se, jakmile
ho zapneš (nejpozději do 24 hodin).

### 1. Zabezpečení (nejdřív!)

Repozitář je veřejný. Aby cizí člověk nemohl přes pull request spustit kód
na tvém počítači:

**Settings → Actions → General → Approval for running fork pull request workflows
from contributors → „Require approval for all external contributors“** → Save.

Sběr se na runneru spouští jen z větve `main` (plán, ruční spuštění nebo tvoje
sledování), nikdy z cizího pull requestu.

### 2. Instalace runneru (asi 5 minut)

1. **Settings → Actions → Runners → New self-hosted runner**, vyber svůj systém.
2. Spusť příkazy ze stránky (Download a Configure). Na všechny otázky stačí Enter.
   * **Windows:** při otázce *„Would you like to run the runner as service?“* odpověz `Y`,
     runner pak běží sám i po restartu.
   * **macOS / Linux:** po konfiguraci spusť `./svc.sh install` a `./svc.sh start`.
3. Runner se objeví v seznamu se stavem **Idle**.

Python instalovat nemusíš, workflow si ho stáhne sám. Potřebuješ jen **Git**
(na Windows [Git for Windows](https://git-scm.com/download/win), na macOS a Linuxu
bývá předinstalovaný).

### 3. Přepnout sběr na runner

**Settings → Secrets and variables → Actions → Variables → New repository variable**

* Name: `COLLECT_RUNNER`
* Value: `self-hosted`

Pak **Actions → Denní sběr cen → Run workflow**. Na webu by měl zmizet žlutý pruh
s chybami. Návrat na servery GitHubu: proměnnou smaž.

## Lokální spuštění

```bash
pip install -r requirements.txt
python -m collector.run            # stáhne ceny a přepočítá data
python -m pytest                   # testy
# náhled webu
mkdir -p _site && cp -r site/. _site/ && cp -r data _site/data && python -m http.server -d _site
```

## Struktura

```
collector/        sběr cen (fetch, robots.txt, extrakce, detekce anomálií)
scripts/          zpracování issue s požadavkem na sledování
config/           sledování a nastavení
data/index.json   aktuální přehled pro web
data/alerts.json  historie upozornění
data/counts.json  počty produktů v kategoriích (hlídání změn stránek)
data/products/    historie cen jednotlivých produktů
site/             statický web (HTML + JS, Chart.js)
.github/workflows denní sběr, nasazení webu, zpracování sledování, testy
```
