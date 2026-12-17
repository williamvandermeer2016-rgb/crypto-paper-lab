# Crypto Paper Lab — volledige projectoverdracht

**Eigenaar:** William van der Meer | **Stand van overdracht:** 11 december 2026 | **Taal:** Nederlands | **Tijdzone:** Europe/Amsterdam.

## UPDATE 11 december 2026 (Claude) — lees dit eerst

- **Render-database onherstelbaar vol:** status available maar 100% van 1 GB; verbinding weigert met `FATAL: could not write init file: No space left on device`. Database daarna weer op Suspend. Free DB vervalt 6 jan 2027. William koos (optie B) om verder te gaan vanaf backup 8 dec 18:33 UTC; ~3 dagen papertrading na die backup is verloren. Geen betaalde upgrade gedaan.
- **Commit `e280599`:** `PAUSE_SCANNER=yes` (Render env staat op yes) start alleen dashboard/export, geen scanner.
- **Nieuwe architectuur (lokale modus):** als `DB_PATH` gezet is, gebruikt `render_app.py` een gewoon SQLite-bestand (WAL) op schijf; `save()` is alleen commit. Geen PostgreSQL-blob meer. Zonder `DB_PATH` werkt de oude Render/PostgreSQL-modus ongewijzigd. Webserver nu waitress (fallback Flask).
- **`storage.py` bewaarbeleid** (max 1x/uur, na elke tick): afwijzingen 48u, `buy`-signalen 30d, eerst als dagtelling in `research_signal_daily`; research_market 48u; research_equity 7d volledig, daarna 1 per bot per uur; all-time max DD vooraf in `research_dd` (dashboard gebruikt `storage.max_dd`). Trades/accounts/positions/state nooit aangeraakt. VACUUM max 1x/dag in lokale modus.
- **`seed/paper_seed.sqlite`:** backup 8 dec na bewaarbeleid + VACUUM: 14,7 MB → 143 KB; 11 accounts, 8 posities, 92 tradeboekingen, 705 equity-regels identiek; integrity ok; 24.186 signalen als dagtellingen bewaard. Wordt bij eerste start gekopieerd naar `DB_PATH` als daar nog geen database staat (nooit overschreven).
- **Hosting gepland: Oracle Cloud Always Free** (Ubuntu 24.04, A1.Flex 1 OCPU/6 GB of E2.1.Micro). `deploy/setup.sh`: venv, systemd-dienst `crypto-paper-lab`, instellingen in `~/.cpl.env` (chmod 600, nooit in Git), auto-update van GitHub main elke 5 min (`deploy/update.sh`), dagelijkse backup 03:15 UTC naar `~/cpl-backups` (14 dagen) + Telegram-document (`deploy/backup.sh`), dashboard via Caddy op `https://<ip-met-streepjes>.sslip.io`. Repo-toegang via read-only deploy key.
- **Getest (in cloud-werkruimte, niet op server):** 11 unittests OK; lokale modus: seed-kopie, init, retention, alle dashboardpagina's 200, export-zip, 401 zonder login. **Niet getest:** live Kraken-tick (Kraken niet bereikbaar vanuit werkruimte), setup.sh op echte Oracle-server, Caddy/HTTPS, Telegram-backup.
- Open posities uit 8 dec worden bij herstart tegen actuele koersen beoordeeld (stop/target kan direct raken).
- **Eerste echte backtest (11 dec, Claude):** data Binance spot USDT 1m (`fetch_history.py`, 12 mnd dec 2025–nov 2026 BTC/ETH/SOL/XRP/LINK, 0 gaten). Engine versneld (cache + bisect in `tiktok_strategies.py`; uitkomsten byte-identiek geverifieerd op 15-daagse set) maar 1 jaar kost ~2u/kern → volledige jaarrun afgebroken op verzoek William. Gedraaid: okt 2026 en nov 2026 apart (210u warm-up, €1.000 per bot, fee 0,4% + slippage 0,05% per kant). Resultaat `results/backtest_okt_nov_2026.csv` (`analyze_backtest.py`). Alle strategieën die handelden verloren in beide maanden; benchmark −11,9% (okt) / −22,2% (nov) = dalende markt; hoogfrequente modellen (TJR, Virgin, Clarity, MultiFactor) −40 tot −64% met fees €265–512 per €1.000; winrates 2–21%. 8 modellen (o.a. ORB, MeanReversion, Grid, Soup, EMA100, AMN, AMAS) 0 trades in beide maanden → implementatie/filters controleren. Niet conclusief: 2 maanden, alleen dalende markt, long-only. Volgende: jaarrun op server, kostengevoeligheid (0,1%/0,25% fee), onderzoek 0-trade-modellen.
- **GitHub Actions-modus (11 dec, Claude):** Render-limiet op en Oracle-aanmelding mislukt (support-incident 261211-001376, wachten). Tussenoplossing: `.github/workflows/paper-tick.yml` draait elke 5 min (`*/5`, GitHub kan vertragen) één scan via `gh_tick.py` → `render_app.run_tick()` in lokale modus. Database `state/paper.sqlite` tussen runs in Actions-cache (`paperdb-<run_id>`, restore op prefix); fallback branch `data`, anders seed. Dagelijks na 03:00 UTC één backup (orphan, force-push) op branch `data` met `paper.sqlite` + `daily_report.txt`. Telegram via repo-secrets TELEGRAM_TOKEN/TELEGRAM_CHAT_ID. Repo moet openbaar zijn voor onbeperkte gratis minuten; geen secrets in repo (geschiedenis gecontroleerd). Geen dashboard in deze modus.
- **Live instapprijs (11 dec):** live entries gebruiken nu de actuele Kraken-ask op het moment van uitvoeren (`bot.live_prices`, fallback slotkoers) i.p.v. de slotkoers van de laatste candle; ORB/TikTok-scan gebruikt een verse klok na het ophalen i.p.v. af te breken bij >5 min. Backtests ongewijzigd (volgende open).
- **Volgende stappen:** 1) Oracle-server live + controle eerste scans/Telegram; 2) Render-webservice en -database verwijderen na bevestiging; 3) historische backtests 19 strategieën met echte data; 4) 5-secondenmodus onderzoeken.

## 0. Opdracht voor Claude (of een andere AI)

Lees deze overdracht, de cumulatieve broncode en de meest recente backup voordat je wijzigingen voorstelt. Dit is een bestaand Python-project, geen nieuw te starten project. Help William stap voor stap, liefst met directe links en concrete instructies; hij wil niet zelf Python hoeven schrijven. Lever bij codewijzigingen een volledig cumulatief ZIP-pakket of duidelijk gemarkeerde gewijzigde bestanden en een installatiehandleiding. Bewaar bestaande strategieën, saldi, open posities, transacties en historische resultaten. Geen echte orders, geen hefboom, uitsluitend virtueel geld. Maak geen nieuwe database of service en verwijder geen bestaande gegevens zonder expliciet overleg. Houd kosten zo laag mogelijk; vraag toestemming voordat een betaalde dienst wordt gekozen. Werk eerst het huidige databaseprobleem af, daarna historische backtests, vervolgens uitbreiding en optimalisatie. Behandel alle TikTok-modellen als toetsbare reconstructies, niet als bewezen winstgevende modellen. Gebruik de code als bron van waarheid voor geïmplementeerde regels. Vermeld aannames, onzekerheden en tests die niet zijn uitgevoerd. Geef nooit voor alsof een live deploy of echte backtest is uitgevoerd als dat niet zo is.

## 1. Doel en achtergrond

William wil een onafhankelijk onderzoeksplatform voor cryptotradingstrategieën. Elke strategie heeft een eigen virtueel startkapitaal van €1.000, eigen posities, historie en resultaten. Eerst de originele strategie zo nauwkeurig mogelijk reproduceren, dan objectief vergelijken en eventueel een geoptimaliseerde variant apart toevoegen. Geen dubbele bots als de handelsregels wezenlijk gelijk zijn. Varianten met wezenlijk andere instap-/exitregels mogen afzonderlijk worden getest. Nieuwe video's worden regelmatig aangeleverd. De huidige toepassing is spot/long-only; bearish voorbeelden zijn soms gespiegeld naar longlogica en zijn dus niet exact dezelfde strategie als in de video. Later kan een afzonderlijke virtuele long/short-onderzoeksmodus worden overwogen, niet ongemerkt in het bestaande spotmodel.

Gewenste KPI's: netto rendement, gerealiseerde/on-gerealiseerde P&L, aantal gesloten trades, winrate, profit factor, maximale drawdown, fees, open posities, equitycurve, vergelijking met Buy & Hold, resultaten per munt/tijdstip/marktregime. Zowel historische backtests als voorwaartse papertrading; resultaten na kosten, geen fictieve fills. Voorlopig geen echt geld.

## 2. Live omgeving en installatiegeschiedenis

- GitHub privé-repository: https://github.com/williamvandermeer2016-rgb/crypto-paper-lab (branch main).
- Directe uploadpagina: https://github.com/williamvandermeer2016-rgb/crypto-paper-lab/upload/main
- Render webservice `crypto-paper-lab`: https://dashboard.render.com/web/srv-dcbfj5bl550s73cevp50
- Logs: https://dashboard.render.com/web/srv-dcbfj5bl550s73cevp50/logs
- Dashboard: https://crypto-paper-lab.onrender.com ; /markets, /trades, /results, /export. /health is publiek; HTTP 200 zegt alleen dat webservice bereikbaar is, niet dat de scanner of database werkt.
- PostgreSQL `crypto-paper-database`: https://dashboard.render.com/d/dpg-dcbfccafngtc73bv3q4g-a ; PostgreSQL 18, Frankfurt, oorspronkelijk Free. Eerder getoonde vervaldatum 6 januari 2027; actuele status en datum controleren. Eerder genoemde gratis opslag 1 GB en looptijd 30 dagen; verifieer actuele providerregels voordat je kosten of herstelopties adviseert.
- Webservice Free, Python, één instance, automatische deploy via main, build `pip install -r requirements.txt`, start `python render_app.py`, health check `/health`. Gratis webservice kan slapen; geen gegarandeerde 24/7 werking. Geen kunstmatige keepalive.
- Omgevingsvariabelen: DATABASE_URL (interne PostgreSQL URL), DASHBOARD_PASSWORD, TELEGRAM_TOKEN, TELEGRAM_CHAT_ID; ALLOW_NEW_PAPER_ACCOUNT alleen bewust `yes` bij een nieuwe test. PORT door Render. Dashboard HTTP Basic username `william`. Geen wachtwoorden, tokens, database-URL met credentials in chat/GitHub. Laat deze instellingen ongemoeid bij normale codeupdate.
- Lokaal Windows: Python, `py -3` in terminal; lokale database `paper.sqlite`; gebruik nooit lokale en cloudworker tegelijk voor dezelfde portefeuille.
- Deploygeschiedenis: V3.0 `5ac47cb`, dashboard V3.1 `e332fdc`, eerdere upload `7a6e486`, cumulatieve update `e19e274`. Laatst door gebruiker bevestigde live commit: `e19e274` op 8 december 2026 om ca. 19:21 NL (deployment 55 sec, auto-deploy). Dit is geen actuele live verificatie op 11 december.
- William heeft de cumulatieve ZIP uitgepakt, alle 19 bestanden in de root van de bestaande GitHub repo geüpload en direct gecommit op main. Render auto-deploy geslaagd. Geen eerdere tussenversies afzonderlijk geïnstalleerd. Laatste cumulatieve ZIP vervangt eerdere ORB- en Strategy Lab-pakketten.

## 3. Bronbestanden en architectuur (opnieuw gecontroleerd bij overdracht)

De daadwerkelijke cumulatieve ZIP bevat 19 bestanden: bot.py, render_app.py, orb.py, tiktok_strategies.py, extra_strategies.py, backtest.py, backtest_orb.py, backtest_tiktok.py, import_database.py, telegram_link.py, requirements.txt, test_orb.py, test_tiktok.py, test_extra.py, README.md, LEESMIJ_V3.txt, LEESMIJ_ORB.txt, LEESMIJ_STRATEGY_LAB.txt, LEESMIJ_CUMULATIEF.txt. Dependencies Flask>=3,<4; psycopg[binary]>=3.2,<4; tzdata>=2025.1.

**Cruciaal: PostgreSQL bevat geen gewone afzonderlijke tabellen met trades en signalen!** De huidige architectuur gebruikt een volledige SQLite-database als één `bytea`-snapshot in PostgreSQL. Dit is geverifieerd in render_app.py:

```sql
CREATE TABLE IF NOT EXISTS paper_snapshot (id integer PRIMARY KEY, payload bytea NOT NULL);
```

`load()` leest id=1 uit PostgreSQL, schrijft de bytes naar `/tmp/crypto_paper.sqlite`, opent SQLite. `save(db)` doet db.commit(), db.serialize(), en PostgreSQL `INSERT INTO paper_snapshot VALUES(1,%s) ON CONFLICT(id) DO UPDATE SET payload=EXCLUDED.payload`. De worker doet dit na iedere tick. `notify()` kan daarnaast na iedere succesvolle Telegram-trademelding en periodieke rapportmelding opnieuw de hele snapshot schrijven. Dashboard leest de gecommitte snapshot en deserialiseert naar SQLite in memory. Export doet hetzelfde onder een threadlock; als scan bezig is kan export HTTP 503 geven. Flask-ontwikkelserver, achtergrondthread in hetzelfde proces; één instance vereist. Geen betrouwbare productiearchitectuur. `import_database.py` controleert SQLite-integriteit en INSERT een snapshot in een lege database; overschrijft een bestaande snapshot niet. Bij bestaande database niet opnieuw importeren zonder gecontroleerd herstelplan.

SQLite-tabellen:
- accounts(bot PK,cash,peak,day,day_equity)
- positions(bot,coin PK,qty,entry,cost,stop,target,opened)
- trades(id PK,bot,coin,side,ts,price,qty,fee,pnl,reason)
- state(key PK,value): onder meer scanmarkers, prijzen, benchmark, Telegram cursors
- research_signals(ts,bot,coin PK,status,details JSON tekst)
- research_equity(ts,bot PK,equity,drawdown)
- research_market(ts,coin PK,details JSON tekst; indicatoren/prijs, geen volledige ruwe 1m OHLCV-historie)

`bot.py` gebruikt publieke Kraken REST OHLC, AssetPairs en Ticker. Vaste BTC ETH SOL XRP LINK + tot 35 EUR-paren op omzet (>=€100.000) en spread <=0,3%, plus reeds aangehouden munten. Stablecoinfilter is een vaste set die EURCV niet bevat. Dashboard top20-lijst is statisch. Geen Kraken private API of echte orders. Candleformaat [UTC Unix start,open,high,low,close,volume], laatste onvoltooide candle uitgesloten. Legacy data 15m/60m, min 210 candles per timeframe. Nieuwe 5m-bots delen marktdata. Legacy scan per 15 min, worker streeft 5m ticks na; een langere API-scan kan ticks overslaan. `live_tick()` doet eerst legacy indien nodig, dan orb.live_scan met verse klok. API errors/gaten moeten zichtbaar blijven; geen verzonnen trades. Stop/target-conflict binnen candle: conservatief stop eerst. Live fill benadert laatste gesloten candle plus slippage, backtest volgende open. Dagverliesgrens is een entryfilter, geen gegarandeerde harde verliesgrens.

## 4. Strategiecatalogus — 19 strategieën + benchmark

| Nr | Naam | Status volgens cumulatieve code | Kern |
|---|---|---|---|
| 1 | Trend | Live + backtest | 1h EMA20>50>200, ADX>25, 15m MACD positief kruis |
| 2 | Breakout | Live + backtest | 15m close boven vorige 20 highs, volume>1,5x, 1h boven EMA50 |
| 3 | MeanReversion | Live + backtest | ADX<25, RSI kruist 30 omhoog, vorige close onder Bollinger onderband, target middenband |
| 4 | Grid | Live + backtest | ADX<20, 48 eerdere 1h candles range, vier stappen, terugkeer onder eerste gridniveau, target volgende niveau |
| 5 | MultiFactor | Live + backtest | Minstens 4/5: EMA20>50, RSI45–65, MACD>0, volume>1,2x, 24h return boven BTC |
| 6 | Momentum | Live + backtest | Volume>=2x, 1h koersstijging>=1,5%, 15m close boven vorige 20 closes, 1h boven EMA50, RSI55–80 |
| 7 | TradeWithPat ORB | Live + backtest | NY 15m opening range, 5m breakout, EMA200, flip zone retest |
| 8 | Pat Extreme SR | Live + backtest | Extreme steun/weerstand, kleine candle gevolgd door grote omkeercandle, target tegenoverliggende zone |
| 9 | Soup 8AM IFVG | Alleen backtest | 08:00 NY 1h range, 1m sweep + inverse FVG, doel andere rangegrens |
| 10 | SLC Structure | Live + backtest | Structure, Level, Confirmation; 15m pivots, 5m reactie |
| 11 | TJR Liquidity | Alleen backtest | Sessie/1h/4h liquidity, 5m BOS/IFVG, 5m EQ/FVG, 1m BOS/IFVG |
| 12 | Pat EMA100 | Live + backtest | 5m EMA100, demandzone/pivot, bullish bevestiging, eerstvolgende weerstand |
| 13 | Clarity Liquidity Sweep | Alleen backtest | 15m sweep, 5m bullish FVG retest |
| 14 | Erick Range Breakout | Alleen backtest | NY range, eerste close erboven, geen EMA/retest |
| 15 | Pat ORB IFVG | Alleen backtest | NY ORB, breakout en bullish IFVG |
| 16 | AMN Structure Fibonacci | Alleen backtest | Structure break, Fibonacci pullback |
| 17 | QuantBuilder NY EMA12 | Alleen backtest | Eerste 5m close NY boven EMA12, stop onder eerste candle, trailing |
| 18 | AMAS Fibonacci | Alleen backtest | Fibonacci 50–62% terugval, vorige high als target |
| 19 | Virgin Liquidity S&D | Alleen backtest | 15m sweep van vergelijkbare lows, demandzone en bullish reactie |
| — | Benchmark | Live + backtest | Buy & Hold, BTC/ETH/SOL (controleer exacte allocatie in bot.py) |

Legacy standaard stop 1,5 ATR behalve afwijkende stop in MeanReversion/Grid. Raadpleeg actuele functies voor exacte exit- en budgetlogica. Alle genoemde strategieën bestaan in de gezamenlijke historische backtest; tien zijn live geconfigureerd en negen alleen historisch. De twee 1m-strategieën zijn niet live vanwege cadans/API-belasting. De zeven laatste modellen zijn bewust alleen backtest tot beoordeling. Niet beweren dat 19 bots al live draaien.

Algemene testinstellingen: €1.000 per account, fee 0,40% per zijde en slippage 0,05% per zijde, 1% equity risico per positie, max drie open posities, dagverliesfilter 3%, minimum budget €10, netto R:R >=2 (Erick 1R en Quant trailing als uitzonderingen). Controleer legacy code en uitzonderingen. Geen echte orders, leverage of shorts. Kosten/slippage zijn simulatieparameters, geen gegarandeerde huidige Kraken-tarieven.

### ORB: precieze geïmplementeerde interpretatie

Video: XAU/USD, 09:30 Eastern, eerste 15m high/low incl wicks, 5m close buiten range, EMA200, flip zone retest, stop buiten zone, target op koersniveau. Crypto-adaptatie long-only. `America/New_York` voorkomt DST-fouten. Eigen parameters volgens LEESMIJ_ORB: EMA200 op 5m; zone +/-15% opening-rangebreedte rond bevestigde lokale top nabij range-high (of range-high fallback); stop zone-low min 5% rangebreedte; retest binnen 12 candles, wick raakt zone maar breekt ondergrens niet, bullish close boven zone en EMA; breakout vervalt bij close terug in range of onder EMA. Target dichtstbijzijnde bevestigde swing high boven signaalprijs uit laatste 24h, pivot twee candles links/rechts (alleen bekende candles); geen target = geen trade. Entries tot 12:30 NY, ook weekends. Open posities blijven bewaakt buiten sessie. Video specificeerde niet alle parameters; dit zijn testkeuzes.

### Verdere eigen modelaannames (volgens meegeleverde handleidingen)

- Extreme SR: 48 candles, ATR-drempels voor kleine/grote candle.
- Soup: NY tijd, 3 uur entryvenster, 30 min sweepvenster, IFVG = close door bearish gap.
- SLC: bevestigde 15m swing highs/lows, 5m reactie op laatste swing low, vorige swing high als target.
- TJR: beperkte historische vensters, sessieproxy eerste NY uur, vooraf bekende niveaus, 2R netto doel en ATR buffer.
- EMA100: bevestigde pivot low nabij EMA, ATR-tolerantie, bullish bevestiging, eerstvolgende bekende weerstand.
- Clarity: vijf eerdere 15m candles als liquiditeitsproxy; 2R netto.
- Erick: 09:30 NY 15m range, eerste close erboven, stop onder range, 1R netto.
- Pat ORB IFVG: bullish IFVG na breakout, close boven range, stop recente zes candles, 2R netto; exacte entry/fib niet volledig gereconstrueerd.
- AMN: 50–62% zone, bevestigde pivot, ATR-drempels, bullish close, vorige high als doel.
- Quant: trailing naar EMA12 op gesloten candles, geen vaste TP; hoge target-sentinel in database is geen werkelijk prijsdoel.
- AMAS: eigen pivot- en bullish bevestigingsregels.
- Virgin: enkelvoudige 2R netto exit in plaats van gedeeltelijke exits uit video.

## 5. Video's en deduplicatie

Oorspronkelijke link: https://www.tiktok.com/@tradewithpat/video/7699093794787970322?lang=nl-NL ; Download.mp4 en Download (2).mp4 (ondertitelde versie) zijn dezelfde ORB-bron. Geen volledige betrouwbare audiotranscriptie gemaakt. Eerdere analyses op frames/zichtbare ondertiteling; code is een reconstructie. Heranalyseer originele video als exacte regels belangrijk zijn.

| Video | Eerdere classificatie | Besluit |
|---|---|---|
| 3 | Trade with Pat Extreme Support & Resistance | toegevoegd |
| 4 | Trade with Pat Caveman ORB | overlap ORB, niet apart; filterloze variant eventueel later |
| 5 | The Soup Room 8 AM Liquidity Sweep + IFVG | toegevoegd |
| 6 | Structure Level Confirmation | toegevoegd |
| 7 | TJR Liquidity Sweep + BOS/FVG | toegevoegd |
| 8 | Trade with Pat EMA100 + Supply & Demand | toegevoegd |
| 9 | Craigtradez How to Start Day Trading | algemene uitleg, geen zelfstandige strategie vastgesteld |
| 10 | Rashysk Trading Beginner Course | idem |
| 12 | TradingClarity 15m Liquidity Sweep + Imbalance | toegevoegd |
| 13 | Erick Jablonski Simple Range Breakout | toegevoegd |
| 14 | Trade with Pat ORB + IFVG | toegevoegd |
| 15 | TJR Support & Resistance Flip | overlap |
| 16 | AMN Structure & Fibonacci Retracement | toegevoegd |
| 17 | TheQuantBuilder NY Open EMA12 | toegevoegd |
| 18 | AMAS Fibonacci 50–62% | toegevoegd |
| 19 | Virgin Trading Liquidity Sweep + Supply Zone | toegevoegd |
| 20 | Break & Retest + Candlestick Confirmation | overlap SLC/15 |

Geen video 11 aangeleverd in deze chat. Claims van 982% (17) en 97,63% winrate (19) zijn niet geverifieerd en mogen niet als bewijs worden gebruikt. Namen/classificaties uit eerdere analyse, niet opnieuw audiovisueel geverifieerd bij deze overdracht.

## 6. Gecontroleerde backups en resultaten

Beide ZIP-bestanden opnieuw geopend en SQLite `PRAGMA integrity_check` uitgevoerd: beide `ok`. Backup vóór update `paper_research.zip`: 14.561.280 bytes SQLite, 7 accounts, 8 open posities, 92 tradeboekingen, 23.496 signalen, 686 equitymetingen, 3.916 market records. Backup na update `paper_research (1).zip`: export 8 december 2026 18:33 UTC (19:33 NL), 14.745.600 bytes SQLite, 11 accounts, 8 posities, 92 tradeboekingen, 24.220 signalen, 705 equitymetingen, 3.956 market records. Beide bevatten daily_report.txt, trades.csv, signals.csv, performance.csv, market_data.csv, positions.csv, paper.sqlite. 92 is BUY+SELL boekingen, niet 92 gesloten trades. 42 SELL/gesloten posities. Deze exports zijn oud en niet bewezen volledig ten opzichte van de huidige cloudstand.

Laatste geverifieerde rapport (8 december, niet actuele stand 11 december):

| Bot | Waarde EUR | Rendement | Gesloten | Netto gerealiseerd | Winrate | Profit factor | Max DD % | Fees EUR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| MeanReversion | 1000 | 0% | 0 | 0 | – | – | 0 | 0 |
| Grid | 1000 | 0% | 0 | 0 | – | – | 0 | 0 |
| TradeWithPat ORB | 1000 | 0% | 0 | 0 | – | – | 0 | 0 |
| Pat Extreme SR | 1000 | 0% | 0 | 0 | – | – | 0 | 0 |
| SLC Structure | 1000 | 0% | 0 | 0 | – | – | 0 | 0 |
| Pat EMA100 | 1000 | 0% | 0 | 0 | – | – | 0 | 0 |
| Benchmark | 994.35 | -0.57% | 0 | 0 | – | – | 4.77 | 3.59 |
| Momentum | 987.09 | -1.29% | 8 | -25.57 | 25% | 0.55 | 5.34 | 31.57 |
| Trend | 962.47 | -3.75% | 7 | -38.65 | 14.29% | 0.30 | 5.39 | 27.64 |
| MultiFactor | 948.99 | -5.10% | 14 | -51.01 | 14.29% | 0.42 | 5.67 | 46.65 |
| Breakout | 948.37 | -5.16% | 13 | -51.04 | 15.38% | 0.28 | 5.94 | 38.06 |

Totaal €10.841,27 / €11.000, -€158,73 (-1,44%), gerealiseerd -€166,27, fees €147,51 (som rapport), 42 gesloten, 8 open. 7 winnaars / 35 verliezers (uit winrates/aantallen); onvoldoende steekproef voor conclusies over winstgevendheid. Nieuwe bots hadden ieder 121 signalen: ORB 121 outside_session, Extreme en SLC 121 no_signal, EMA100 119 no_signal + 2 reward_too_low. Er waren 484 nieuwe modelbeoordelingen; verder 240 extra legacybeoordelingen. In de export stonden vijfminutenslots 19:20/25/30 volgens eerdere analyse. Candle-/slottijd is niet automatisch werkelijke uitvoertijd; eerste slot kan voor deploy liggen. Geen nieuwe bot had een positie geopend, dus end-to-end entry/exit nog niet bewezen. Dashboard en legacy scan werkten na deployment; 19:30:08 marktscan 40 EUR-paren in logs. HTTP 401 vóór login, 404 favicon, 503 export tijdens scan gevolgd door 200 waren geen bewijs van een kritieke fout. Flask development warning is op termijn te verbeteren.

## 7. Huidige storing — hoogste prioriteit

Op 9 december stuurde William screenshots: Render e-mail meldde PostgreSQL >90% opslaggebruik, bij overschrijding wordt database geschorst; dashboard Trades toont `Stored data is temporarily unavailable.` en `Scan did not finish: OperationalError`. Exacte huidige status/gebruik, PostgreSQL-foutmelding en cloudtabelgroottes onbekend. Niet aannemen dat database daadwerkelijk geschorst is voordat dit is gecontroleerd. De laatste backup is van vóór de storing.

**Belangrijke nieuwe verificatie bij overdracht:** in de SQLite backup na update neemt research_signals 12.054.528 bytes aan tabelpagina's + 716.800 bytes index in; research_market 1.806.336 + 77.824 bytes index; research_equity 28.672 + 20.480 bytes index; trades slechts 12.288 bytes. Signalen inclusief index ~86,6% van het 14,75 MB bestand. De oude code herhaalt dezelfde indicator-JSON per munt per bot en bewaart ook alle afwijzingen. Bij 40 paren en 24h ononderbroken scannen: 6*40*96=23.040 legacy beoordelingen/dag; 4*40*288=46.080 extra; samen 69.120/dag (3x). Werkelijke aantal varieert. Ruwe snapshots groeien, maar het gemeten exportbestand is veel kleiner dan 1 GB. **Mogelijk grote aanvullende oorzaak is PostgreSQL MVCC/TOAST-bloat**: iedere vijf minuten een volledige steeds grotere bytea updaten, soms extra per Telegram-melding. Oude versies, TOAST, indexen en eventueel WAL/overhead kunnen ruimte innemen. Dat is een hypothese, nog niet gemeten in Render. Alleen SQLite-rijen verwijderen kan onvoldoende zijn. SQLite DELETE laat bovendien vrije pagina's staan totdat VACUUM of een compacte backup wordt gemaakt. PostgreSQL gewone VACUUM maakt ruimte herbruikbaar maar verkleint doorgaans niet het fysieke bestand; VACUUM FULL vereist lock en extra ruimte, dus nooit blind uitvoeren bij een bijna volle database.

### Veilige herstelvolgorde

1. Open database-dashboard en logs, controleer status (available/suspended), storageverbruik, vervaldatum, foutdetails. Vraag screenshot zonder secrets. Controleer of live worker nog schrijft. Stop/pauzeer de worker via een ondersteunde Render-optie of gecontroleerde maintenance-code vóór herstel; verifieer gevolgen voor gratis service en data. Geen blinde resume/redeploy-loop.
2. Als verbinding mogelijk: maak eerst verse, consistente backup van `paper_snapshot` id=1 (lokaal privé, integriteitscheck), liefst ook ondersteunde providerbackup. Vergelijk met oude backup (trades, accounts, state, posities, timestamps). Bewaar meerdere versies. Als DB onbereikbaar is: providerondersteuning/herstelopties bekijken; geen verwijdering of reset. Oude backup terugzetten kan recente trades verliezen; alleen expliciet overeengekomen na vergelijking.
3. Meet read-only PostgreSQL gebruik met onderstaande voorbeelden als verbinding toegestaan is. Meet lokale SQLite via dbstat. Controleer ook langlopende transacties en autovacuum. Deel geen URL/wachtwoord.

```sql
SELECT pg_size_pretty(pg_database_size(current_database()));
SELECT pg_size_pretty(pg_total_relation_size('paper_snapshot'));
SELECT octet_length(payload) FROM paper_snapshot WHERE id=1;
SELECT relname,n_live_tup,n_dead_tup,last_autovacuum,last_autoanalyze
FROM pg_stat_user_tables WHERE relname='paper_snapshot';
SELECT pg_size_pretty(pg_total_relation_size(reltoastrelid))
FROM pg_class WHERE oid='paper_snapshot'::regclass AND reltoastrelid<>0;
```

4. Ontwerp structurele fix op een kopie: voorkeur directe genormaliseerde PostgreSQL-tabellen met incrementele inserts/updates en transacties, in plaats van gehele SQLite-blob. Dit is een ingrijpende migratie; test compatibiliteit en backtestpad apart, bewaar IDs en state, check aantallen/totalen. Goedkope tijdelijke optie: minder en compacte snapshots, alleen als state veranderd is, maximaal één consistente write per tick waar mogelijk, geen blob-save per Telegram-bericht; crashconsistentie en dubbele notificaties controleren. Compressie kan helpen maar lost MVCC en onbeperkte groei niet alleen op. Nooit PostgreSQL tabellen met namen research_signals etc. direct DELETE'en in huidige architectuur: die bestaan binnen SQLite payload.
5. Retentiebeleid implementeren vóór heractivering: trades, posities, accounts, state, dagelijkse KPI/equity en all-time drawdown permanent behouden. Afwijzingen maximaal 48h of dagelijkse tellingen per bot/coin/status; relevante signalen 30d; research_market 48h (samenvatting/indicatoren, geen volledige OHLC); intraday equity 7d plus permanente dagelijkse aggregatie. Voor dashboardgrafieken 30d en max DD eerst duurzame aggregatie aanleggen, anders raakt historie kwijt of veranderen cijfers. Archiveer te verwijderen records vooraf indien nuttig; historische backtestdata buiten operationele DB. Dedupe indicatoren per candle/coin. Log niet onbeperkt alle no_signal records. Opslagcontrole 60/75/85%, één waarschuwing per overschrijding, hysterese; bij druk stoppen met niet-essentiële logging/nieuwe entries, essentiële state en exits beschermen voor zover opslag mogelijk is. Automatische opschoning testen; SQLite compacter maken op veilige kopie. Geen delete/vacuum op volle cloud zonder backup en capaciteitscheck.
6. Test herstel/migratie lokaal met kopie van beide backups: invariant cash, posities, trades, IDs, peak/drawdown, benchmarkmarker, scanmarkers, Telegram cursors; vergelijk vóór/na. Simuleer databasefout/restart/duplicate candle, opslaggroei en bewaartermijnen. Voeg echte foutdetails aan logs toe zonder secrets; health onderscheid web bereikbaar vs laatste geslaagde scan/persist.
7. Pas als backup, ruimte en fix geverifieerd zijn: gecontroleerde heractivering of deploy. Check nieuwe scan, dashboard, geen dubbele orders, nieuwste opgeslagen tijd, opslaggroei. Bij open nieuwe-modelposities niet blind terugrollen naar oude versie die die exits niet kent. Als gratis tier ongeschikt is: bespreek gratis lokale uitvoering/andere provider of betaald alternatief met werkelijke kosten; geen automatische aankoop. Plan vóór vervaldatum van Free DB een duurzame oplossing.

## 8. Backtests: nog NIET uitgevoerd met echte marktdata

Meegeleverde handleidingen vermelden 11 lokale technische tests geslaagd voor cumulatief pakket; eerdere 8 tests en synthetische smoke-test (geen gesloten trades). Deze claims komen uit eerdere oplevering; bij overdracht niet opnieuw uitgevoerd. Geen live cloudtest door AI, wel door gebruiker bevestigde deploy/dashboard en export. Geen echte historische winstclaim. Nieuwe bots alleen signalen geobserveerd, nog geen fills. Herhaal tests na wijziging.

Windows terminal in uitgepakte codemap:

```powershell
py -3 -m pip install -r requirements.txt
py -3 -m unittest test_orb test_tiktok test_extra -v
py -3 backtest_tiktok.py data_1m --out backtest_results
```

Data: CSV per munt `BTC.csv`, `ETH.csv`, `SOL.csv` verplicht voor benchmark, andere EUR-paren optioneel. Kolommen `time,open,high,low,close,volume`; Unix UTC seconden aanvang 1m candle, aaneengesloten, geldige OHLCV. >210 uur gemeenschappelijke warm-up plus testperiode. Liefst 12–24 maanden. Geen echte koershistorie in pakket of operationele exports; verkrijg uit betrouwbare historische bron en check Kraken REST OHLC-beperkingen, gaten en kosten. `backtest_tiktok.py` gebruikt SQLite in-memory, aggregeert 1m naar 5m/15m/1h, start 210h na gezamenlijke start, volgende open als executieprijs. 1m fast bots, 5m overige en ORB, 15m legacy. Output CSVs en daily_report.txt. Geheugen/tijd kunnen bij langere periode hoog oplopen; eerst korte echte smoke-test, daarna efficiënte streaming/periodieke aggregatie. Legacy alleen: `py -3 backtest.py candles --out backtest_results`; ORB alleen: `py -3 backtest_orb.py candles5m --out orb_backtest_results`. Zie README's voor details.

Onderzoeksopzet: identieke periode/coinselectie/fee/slippage, geen look-ahead of survivorship bias (vaste coinlijst is huidige beperking), out-of-sample, meerdere marktregimes, voldoende transacties, gevoeligheid voor kosten/parameters, benchmark. Onderzoek waarom vroege winrates laag zijn, fees hoog, Grid/MeanReversion geen trades. Niet zomaar alle stops aanpassen op twee dagen data. Originele strategieën behouden, geoptimaliseerde varianten apart met naam/versie. Test uitvoerbaarheid van zeer korte timeframes en netto reward. Controleer open posities aan eind (niet geforceerd gesloten) en vergelijk equity incl mark-to-market. Review de backtestengine grondig voor lange historische run; geen gegarandeerde foutloze resultaten.

## 9. Gewenste roadmap na herstel

P0: diagnose/herstel database, backup, opslagarchitectuur, duurzame retentie, duidelijke health/logs, test van volledige buy/sell flow. P1: betrouwbare 1m EUR-historie en historische backtests van alle 19, resultatenrapport incl kosten en benchmark. P2: dashboard profit factor, fees, netto/bruto resultaten, coin/tijdstip, strategieversies, storage en scanstatus. P3: alle geschikte 19 strategieën papertraden indien data/cadans/compute dit toelaten; 1m-modellen niet op 5m scannen alsof dat gelijkwaardig is. Shared candles/cache, rate limits en stablecoin EURCV filter, dynamische universe, datagatenbeheer. P4: nieuwe video's, deduplicatie, aparte optimalisatievarianten, walk-forward tests. Gratis kosten en betrouwbare 24/7 werking zijn mogelijk strijdige eisen; benoem dat.

## 10. Werkafspraken voor wisselen tussen ChatGPT en Claude

Gebruik dit Markdown-bestand als levende overdracht. Werk na elke wijziging bij: datum, laatste live commit, bestandspakket, strategiecatalogus/status, relevante logregels, backuplocatie/tijdstip, testresultaten (synthetisch vs echte markt), openstaande problemen, volgende actie. Upload laatste GitHub ZIP als werkelijke broncode afwijkt van meegeleverd pakket. Vraag William niet opnieuw om reeds bekende service-IDs. Laat nooit een oude ZIP over een nieuwere live versie deployen zonder diff. Houd secrets buiten overdracht. Bij nieuwe code: volledige zip, tests, diff/changed files, rollbackplan en concrete GitHub/Render instructies. Controleer of downloadlinks werken. Geen achtergrondwerk beloven zonder beschikbare functionaliteit. William wil kunnen wisselen zodra gebruikslimiet bereikt is; de overdracht moet onafhankelijk van chatgeschiedenis bruikbaar zijn.

## 11. Wijziging 13 dec 2026 (branch `verbeteringen-kosten-en-rapport`)

Diagnose (database-backup 13-12 04:26 UTC): de 10 strategieën zonder trades zijn niet kapot. Grid, MeanReversion, Pat EMA100, Pat Extreme SR en SLC Structure vinden soms een setup, maar het koersdoel ligt vaak maar 0,1–0,6% boven de instap; bij 0,4% fee + 0,05% slippage per kant wordt dat terecht afgekeurd (`reward_too_low`). ORB handelt alleen rond NY-open; Turtle/RevXL en de ETF-bots wachten op zeldzame dag-signalen.

Wat is toegevoegd:
- **Lage-kosten-varianten**: elke legacy-bot en elke live TikTok-bot heeft een kopie met naam `<bot> 0,1%` (0,1% fee per kant, zelfde slippage, zelfde signalen). Originelen ongewijzigd. Varianten starten op de dag van deploy met €1.000, dus vergelijk ze met de verandering van het origineel vanaf die dag. Code: `bot.LOW_FEE`, `bot.base_name()`, `bot.fee_for()`.
- **Reden-kolom** in het rapport (Telegram/daily_report): meest voorkomende status per bot (laatste 4 uur; dag/ETF-bots: hun eigen ritme), plus `LET OP: geen scan sinds X u` als een bot te lang niets logt (2 u; dagtrend 30 u; ETF 4 dagen).
- **Levensteken** `checked` (coin `*`) voor ETF- en dagtrend-bots bij elke verwerkte dagcandle; bewaard 30 dagen (`storage.KEEP_ALWAYS`).
- Test: `test_low_fee.py`. Alle tests slagen.

Nog niet gedaan (bewust): MultiFactor-afkoeling na verlies; geen strategie-instellingen aangepast.

## 12. Batch 5 (15 dec 2026)

Video's 30-38 beoordeeld (zie LEESMIJ_BATCH5.txt). Twee nieuwe backtest-only strategieën in `batch5_strategies.py`: **Fitz 8AM ORB** en **Fitz 18:00 ORB** (bron: fitztradez). Overige video's overlappen met bestaande strategieën of bevatten geen regels. Totaal nu 40 strategienamen (legacy + ORB + TikTok). PR #2 (lage-kosten-varianten, reden-kolom, levensteken) is op 15 dec gemerged.

## 13. Render-account 'Gewoon_William' en Telegram-backup (16 dec 2026)

Tweede Render-workspace (Gewoon_William) draait `crypto-paper-lab` (https://crypto-paper-lab-xwhg.onrender.com) met eigen gratis Postgres `crypto-paper-lab-db` (Frankfurt, verloopt 14-01-2027), `ALLOW_NEW_PAPER_ACCOUNT=yes` (verse start 16-12), eigen Telegram-bot 'Crypto Lab Vriend'. William geeft aan dat deze bot nu de hoofdbron is; GitHub-bot blijft parallel als reserve. Nieuw: `render_app.daily_backup()` stuurt in Render-modus 1x/dag na 03:00 NL een gzip-kopie van de database naar Telegram (`telegram_link.send_document`). Terugzetten: LEESMIJ_BACKUP.txt. Test: test_backup.py.

## 14. Render-opslag gerepareerd (16 dec 2026)

Probleem: in Render-modus schreef elke scan (elke 5 min) de volledige SQLite-database ongecomprimeerd naar PostgreSQL. Dode tuple-versies → ~600 MB/dag → gratis Postgres (1 GB, 256 MB RAM) liep vol en weigerde verbindingen ('Scan did not finish: OperationalError'; dubbele Telegram-berichten omdat 'verzonden' niet kon worden opgeslagen).
Oplossing (`render_app.py`): database leeft in /tmp zolang het proces draait; alleen bij start gelezen uit Postgres; terugschrijven gzip-gecomprimeerd en hooguit elke `PG_PUSH_SECONDS` (standaard 1800) + bij SIGTERM; `VACUUM` na elke push en `VACUUM FULL` bij start. Gemeten: 1,6 MB tabel na een dag vs 622 MB oud. Oude ongecomprimeerde snapshots blijven leesbaar. Risico: bij harde crash max ~30 min verlies. Test: `test_render_storage.py` (vereist `TEST_PG_URL`).

## 15. BTC-filter-varianten (16 dec 2026)

Nieuwe live bots `Trend +BTC`, `Breakout +BTC`, `Momentum +BTC`, `MultiFactor +BTC`: zelfde signalen en kosten (0,4%) als het origineel, maar nieuwe aankopen alleen als de laatste BTC-uurslot boven het gemiddelde van de laatste 200 uursloten staat (`bot.btc_uptrend`). Anders status `btc_filter` ("wacht: BTC onder gemiddelde"); open posities lopen gewoon af. Idee uit video 34 ('4h-timeframe') / analyse dat actieve bots in dalende markt steeds opnieuw instappen. Starten met €1.000 vanaf deploy. Test: test_btc_filter.py.

## 16. SHORT-varianten (16 dec 2026, alleen papier)

`<strategie> SHORT` voor strategieën waarvan de bron zelf een verkoopkant toont: TradeWithPat ORB (live, 5m), Soup 8AM IFVG, TJR Liquidity, TJR NY Open (1m → alleen backtest, net als de long-versie). Fitz ORB volgt zodra PR #3 (batch 5) gemerged is.
Werkwijze (`tiktok_strategies.setup`): candles spiegelen (x → K/x, hoog↔laag, K=2·prijs²), bestaande long-regels draaien op het spiegelbeeld, stop/doel terugvertalen. Boekhouding (`bot.short`/`bot.cover`): onderpand = budget, geen hefboom; zelfde fee/slippage + financieringskosten `FUNDING_8H`=0,01% per 8 uur. Trades: side SHORT/COVER; rapporten tellen SELL én COVER. Geen 0,1%-varianten voor shorts. Test: test_short.py.

- 16 dec: PR #3 (batch 5) bijgewerkt op main; Fitz 8AM ORB en Fitz 18:00 ORB kregen ook een SHORT-variant (backtest-only, net als de long-versie). Totaal 46 strategienamen.

## 17. Jaar-backtest en nieuwe richting (17 dec 2026)

Intraday-backtest 12 mnd (dec 2025–nov 2026, 5 munten, 46 strategieën, fee 0/0,1/0,4%): vrijwel alles verliest ook bij 0% kosten → strategieprobleem, geen kostenprobleem. Enige consistente (zoek+controle, 0%): Soup 8AM IFVG SHORT (niet meer bij 0,1%). Benchmark −40% dat jaar.
Dag-backtest (`backtest_daily.py`, 20 munten Binance USDT, 2019–nov 2026, controle vanaf 2023): langzaam trendvolgen positief, vooral minder diepe dalen (Turtle 20/10 −40% max vs vasthouden −83%); in controleperiode wint BTC vasthouden op rendement. Kanttekening: survivorship bias (huidige grote munten).
Gekozen richting (William): C = A (langzaam trendvolgen, hoofdproject) + B (Soup SHORT klein op papier).
Nieuw live: `daily_live.py` ('Turtle 20/10 (19 munten)', 'Top-5 momentum + BTC', zelfde regels als backtest_daily, 1x per dag na 00:05 UTC, Kraken EUR, geen BNB) en `fast_live.py` ('Soup 8AM IFVG SHORT' op 1m, alleen 08–12 NY of met open positie, haalt gemiste minuten in met tik.cycle). Backtest-workflow: mode intraday (kwartalen parallel + analyse) of dag. Tests: test_backtest_daily.py, test_daily_fast_live.py.

## 18. Opruimen en robuustheidscontrole (17 dec 2026)
- Live draaien nu alleen: Benchmark, Turtle 20/10 (19 munten), Top-5 momentum + BTC, Turtle Donchian Dag, RevXL Dagtrend, ETF-bots, Soup 8AM IFVG SHORT.
- De snelle 15m/5m-strategieen (legacy, 0,1%, +BTC, ORB, Pat, TJR, ...) staan alleen nog in backtests. Terugzetten: env-variabele `LIVE_INTRADAY=1`.
- Zonder de zware scan houdt `bot.refresh_prices` de koersen bij (2 Kraken-verzoeken).
- Scanfouten komen nu in de logs (`Scanfout: ...`) en als Telegram-melding (`LET OP | scanfout bij ...`), hooguit 1x per 6 uur per soort.
- Dag-backtest met brede set van 34 munten, inclusief ingestorte/verdwenen munten (LUNA tot 2022-05, FTT, WAVES, XMR, MATIC, EOS, ...). 0,1% kosten:
  - Turtle 20/10: +47%/jr, max daling -41%, controle (2023+) +22%/jr. Turtle 30/15 en 55/20 bijna gelijk -> robuust voor instellingen.
  - Top-5 momentum + BTC: +81%/jr maar controle maar +4%/jr en max daling -63% -> fragiel, hing vooral op 2021.
  - BTC vasthouden: controle +39%/jr, nog steeds het beste in de controleperiode.
