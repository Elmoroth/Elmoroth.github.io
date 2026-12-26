# Data-audit

Deze eerste stap maakt geen wijzigingen aan de app of de live data. Het script leest lokale bestanden en produceert een JSON-rapport.

## Invoer

- Een AviList `.xlsx`-export. Standaard wordt een uniek werkblad automatisch geselecteerd op de prefix `AviList`, bijvoorbeeld `AviList v2026` of `AviList v2027`.
- Een Clements `.xlsx`-export. Standaard wordt een uniek werkblad automatisch geselecteerd op de prefix `Clements`, bijvoorbeeld `Clements v2026` of `Clements v2027`.

Een exacte werkbladnaam heeft altijd voorrang. Bij meerdere matches, of een afwijkende naam, gebruik `--avilist-sheet "exacte-naam"` en/of `--clements-sheet "exacte-naam"`. Deze opties werken in `audit_sources.py`, `build_dataset.py`, `pull_and_check.py` en `pipeline.py`.
- Een lokale JSON-snapshot van de huidige Google Sheet-response (`values`).

In de sheet is kolom G (`AviList`) de AviList-naam en kolom H (`Clements`) de Clements-naam. De generator gebruikt deze kolommen voor bron-specifieke matching; kolom D (`Name`) blijft de canonieke sheetnaam. Als beide checklistkolommen leeg zijn, wordt D als fallback gebruikt. Als slechts één checklistkolom is ingevuld, wordt die andere bron niet op D gegokt.

De snapshot wordt expliciet als argument meegegeven. Er staat geen API-sleutel in het script en ruwe snapshots worden niet gecommit.

## Geautomatiseerde pull + check

Het snelste commando haalt een verse snapshot op en draait daarna de Python-tests, audit, datasetgeneratie en reviewqueue:

```bash
python -m scripts.data.pull_and_check \
  --avilist /pad/naar/AviList.xlsx \
  --clements /pad/naar/Clements.xlsx \
  --output-dir /tmp/avestaxo-check
```

Standaard wordt de snapshot naar `<output-dir>/sheet-snapshot.json` geschreven; een eerdere snapshot wordt als `<name>.previous.json` bewaard. De outputmap heeft standaard een tijdelijke locatie. Er worden geen wijzigingen aan de Google Sheet of live data gemaakt.

Optionele flags:

- `--angular-tests` voor de Angular-tests;
- `--chrome-bin /pad/naar/browser` als ChromeHeadless niet beschikbaar is;
- `--skip-python-tests` voor een snellere controle zonder unit tests;
- `--snapshot /pad/naar/snapshot.json` en `--environment /pad/naar/environment.ts` voor aangepaste locaties.

De Python-tests omvat ook `scripts.data.test_pull_and_check`:

```bash
python -m unittest scripts.data.test_audit_sources scripts.data.test_build_dataset scripts.data.test_review_queue scripts.data.test_pull_and_check scripts.data.test_pipeline scripts.data.test_publish
```

## Volledige pipeline automatiseren

Gebruik `scripts.data.pipeline` voor één commando van tests en audit tot datasetgeneratie, reviewqueue, provenance en optionele Angular-controles:

```bash
python -m scripts.data.pipeline \
  --avilist /pad/naar/AviList.xlsx \
  --clements /pad/naar/Clements.xlsx \
  --sheet /pad/naar/sheet-snapshot.json \
  --output-dir /tmp/avestaxo-pipeline \
  --angular-tests \
  --build
```

- `--sheet` gebruikt een bestaande lokale snapshot en is het beste voor reproduceerbare runs. Laat dit argument weg om een verse snapshot op te halen via `--environment` (standaard `environment.development.ts`).
- `--angular-tests` draait Karma/ChromeHeadless na de datageneratie.
- `--build` draait daarna de production Angular-build met de root-base href `/` voor deze GitHub Pages user-site.
- `--max-shard-size` en `--max-shard-bytes` worden aan de datasetgenerator doorgegeven.
- `--publish` is standaard een **dry-run**: er worden geen assetbestanden aangepast. Voor een echte publicatie moet ook `--yes` worden meegegeven: `--publish --yes`.
- Echte publicatie gebeurt pas na validatie naar `src/assets/taxon/`. Publicatie behoudt ongerelateerde assetbestanden en verwijdert alleen verouderde shards die in het vorige shardmanifest stonden. Deploy wordt niet uitgevoerd.
- De preflight controleert vóór de run of de XLSX-/JSON-bestanden bestaan, of de snapshot geldige `values`-data heeft en of output- en assetpaden niet overlappen. Gebruik een aparte outputmap; de repository-root en `src/assets/taxon` worden geweigerd.

Voor een echte publicatie is de bevestiging expliciet:

```bash
npm run pipeline -- \
  --avilist /pad/naar/AviList.xlsx \
  --clements /pad/naar/Clements.xlsx \
  --sheet /pad/naar/sheet-snapshot.json \
  --output-dir /tmp/avestaxo-pipeline \
  --publish --yes
```

De pipeline schrijft `pipeline-manifest.json` met SHA-256-hashes van de drie inputs en alle datasetoutputs, plus een deterministische `datasetId`. De ruwe sheet-snapshot blijft in de outputmap en wordt niet naar de app-assets gekopieerd.

Valideer de ingecheckte app-assets zonder externe XLSX-bestanden:

```bash
npm run validate:data
# of expliciet provenance verplicht:
python -m scripts.data.pipeline --validate-assets src/assets/taxon --require-provenance
```

De GitHub Actions-workflow in `.github/workflows/ci.yml` draait bij pushes en pull requests de Python-tests, assetvalidatie, Angular-tests en production build. Externe XLSX-bestanden en Google-credentials zijn niet nodig voor deze CI-controles; een volledige datageneratie blijft een lokale of expliciet geconfigureerde pipeline-run.

## Dubbelklik publiceren (Windows)

Dubbelklik op [`publiceer-data.cmd`](../../publiceer-data.cmd) in de repository-root. De launcher gebruikt een Python-kern voor veilige padverwerking en vraagt waar nodig om invoer.

1. De launcher toont de laatst gevalideerde paden als voorstel. Druk **Enter** om het voorstel te accepteren of typ een ander pad. Bij de sheet-snapshot typ je `verse` voor een verse Google Sheet-pull; zonder voorstel is Enter ook een verse pull. De suggesties staan in het gitignored bestand `.pipeline-paths.json`.
2. De launcher draait eerst de datavalidatie **zonder** `src/assets/taxon` te wijzigen en toont de rapporten.
3. Pas na jouw expliciete `j`/`ja` volgt publicatie, Angular-tests, production build en deploy naar GitHub Pages branch `gh-pages`.
4. Bij een pipeline- of buildfout wordt de deploy niet gestart. Bij een deployfout wordt de foutmelding getoond en blijft de console open. Als de build na publicatie mislukt, kunnen lokale assets al zijn gewijzigd; controleer dan de meldingen voordat je opnieuw probeert.

Optionele omgevingsvariabelen:

- `AVILIST_XLSX` en `CLEMENTS_XLSX`: inputpaden, zodat de prompts kunnen worden overgeslagen.
- `SHEET_SNAPSHOT`: lokale snapshot; leeg betekent een verse pull.
- `CHROME_BIN`: browser voor ChromeHeadless; anders zoekt de launcher Chrome/Edge automatisch.
- `DEPLOY_BRANCH`: standaard `gh-pages`.
- `PIPELINE_OUTPUT_DIR`: locatie voor rapporten en snapshots.

Vereist zijn Python 3, Node.js/npm/npx, Git met `user.name`, `user.email` en een `origin`-remote, plus een geïnstalleerde Angular-omgeving (`npm ci`). De launcher gebruikt de bestaande `angular-cli-ghpages`-flow; hij voert zelf geen deploy uit tijdens tests.

## Uitvoeren

```bash
python scripts/data/audit_sources.py \
  --avilist /pad/naar/AviList.xlsx \
  --clements /pad/naar/Clements.xlsx \
  --sheet /pad/naar/sheet-snapshot.json \
  --output /tmp/data-audit.json
```

Zonder `--output` wordt het rapport naar stdout geschreven.

## Gecontroleerd

- Rij- en rank-aantallen per bron.
- Dekking van avibase-id’s voor species en subspecies.
- Dubbele id’s en namen.
- Fossielrijen in de huidige sheet (`category = FO`).
- Matches via genormaliseerde namen in AviList en Clements.
- Voorbeeld van ongematchte fossielen voor handmatige review.
- `clementsNameAudit`: niet-lege H-namen die niet in de Clements-export voorkomen. `likelyOutdated` markeert gevallen waarin D of G wél in die export voorkomt; dit is een reviewsignaal, geen automatische correctie.
- `missingFromBothExports`: checklist-gekoppelde soorten, ondersoorten en monotypische groepen die in geen van beide exports voorkomen. Fossielen en `undescribed form`/`sp. nov`-rijen worden overgeslagen. Ook dit is een reviewsignaal; synoniemen worden niet automatisch samengevoegd.
- `avilistSubspeciesCoverage`: elke AviList-rij met rank `subspecies` of `ssp` moet in de spreadsheet voorkomen met een compatibele rank en de AviList-naam in kolom G. Kolom D wordt alleen als fallback gebruikt als zowel G als H leeg is. Missing rijen bevatten het export-rijnummer en een reason (`not-in-sheet`, `rank-mismatch` of `empty-name`).
- `clementsGroupCoverage`: elke Clements-rij met rank `group (monotypic)` of `group (polytypic)` moet in de spreadsheet voorkomen. Monotypische groepen gebruiken directe H-naammatching; polytypische groepen kunnen ook via een exacte gelijkheid van de onderliggende ondersoorten worden herkend, omdat de sheet daar vaak een Engelstalige groepsnaam gebruikt. De D-fallbackregel is hetzelfde als hierboven. `matchCounts` onderscheidt `direct-name` en `member-set`.

De aantallen `avilistSubspeciesMissingFromSheet` en `clementsGroupsMissingFromSheet` staan ook in de samenvatting van `pull_and_check`. `direct-name` omvat beide directe bronnaammatching en de gedocumenteerde D-fallback. Deze controles zijn reviewsignalen en veroorzaken geen automatische sheetcorrecties.

Dit is een audit, nog geen migrateer- of publicatiestap. De volgende stap is een canoniek model met stabiele `taxonId`- en `parentId`-velden.

## Canonieke dataset genereren

```bash
python -m scripts.data.build_dataset \
  --avilist /pad/naar/AviList.xlsx \
  --clements /pad/naar/Clements.xlsx \
  --sheet /pad/naar/sheet-snapshot.json \
  --output-dir /tmp/canonical-data \
  --max-shard-size 2000
```

De output bevat:

- `taxa.json`: canonieke platte taxonlijst voor validatie.
- `structure.json`: compacte navigatiestructuur met `taxonId`, `parentId`, `rank`, `name`, `shardId`, `familyId`, filtermetadata en voorgerekende tellingen.
- `crosswalk.json`: matching, kandidaten en matchstatus per huidige rij.
- `summary.json`: tellingen en aviBase-dekking.
- `validation.json`: structurele en bronconflicten, inclusief `missing-nominate-subspecies` wanneer een species met `ssp`/monotypische kinds geen nominate-ondersoort (`species + soort epithet`) heeft. Custom/undescribed forms worden overgeslagen; dit is een reviewsignaal, geen automatische correctie.
- `name-ending-mismatch`: D, G en H verschillen alleen in een `-us`/`-a`/`-um`-uitgang. Dit markeert mogelijke geslachtsooreenkomst-fouten voor review; de generator kiest geen juiste vorm automatisch.
- `clades/index.json` en `clades/*.json`: family-gebaseerde hybride shards en hun manifest. Species-detailshards bevatten `rangeDescriptionLines` met de eigen range en de ranges van `ssp` en `group (monotypic)`; `group (polytypic)` wordt niet meegenomen.

Grote databestanden worden compact weggeschreven. Families zijn de voorkeur als shard-root; te grote family-segmenten worden recursief gesplitst. Elke shard blijft binnen `max-shard-size` taxa en, indien opgegeven, `max-shard-bytes`. Een afzonderlijke taxon kan de byte-limiet niet verder splitsen. De root heeft een eigen singleton-shard zodat elke `shardId` een geldig manifestitem heeft. Deze generator publiceert nog niets. Gebruik de volledige pipeline met `--publish` voor een gevalideerde publicatie naar `src/assets/taxon/`, of kopieer de output handmatig als je alleen de generator wilt gebruiken.

## Reviewqueue maken

```bash
python -m scripts.data.review_queue \
  --canonical-dir /tmp/canonical-data \
  --avilist /pad/naar/AviList.xlsx \
  --clements /pad/naar/Clements.xlsx \
  --sheet /pad/naar/sheet-snapshot.json \
  --output-dir /tmp/canonical-data
```

Dit maakt `review.json` en `review.csv`. De queue bevat alleen problemen uit `validation.json`, met bronbestanden, rijen, kandidaten en een suggested action. De canonieke dataset wordt niet aangepast.

## Subspecies-evidence

Bij een conflict tussen twee aviBase-id’s vergelijkt de generator de huidige ondersoorten met de ondersoorten van elke kandidaat. `group (monotypic)` wordt genormaliseerd naar `subspecies` voor matching en evidence, omdat zo’n groep exact één ondersoort bevat. `group (polytypic)` blijft een apart groepsconcept en wordt niet als één ondersoort behandeld.

De evidence bevat `currentBySource` voor de G/H-namen en `unmappedCurrent` voor kind-rijen zonder naam in de betreffende checklistkolom. Een exacte match wordt daarom niet gesuggereerd wanneer een kind niet aan die bron is gekoppeld.

De generator verandert nog geen status automatisch op basis van subspecies, ook niet bij een exacte match. De evidence staat in `crosswalk.json` en `review.json`; conflicten blijven tot de taxonomische concepten en de bronprioriteit zijn reviewed.

## App-datacontract

De Angular-store leest `assets/taxon/structure.json` en `assets/taxon/clades/index.json`. Detail-shards worden pas opgevraagd wanneer zichtbare of uitgeklapte knopen ze nodig hebben. De hoofdflow gebruikt de volledige hiërarchie; de orientatiesidebar gebruikt dezelfde structuur maar toont alleen subtribe en hoger. Bij het openen van een genus of species markeert de sidebar de dichtstbijzijnde voorouder op subtribe-niveau of hoger. De sidebar heeft een klikbare breadcrumb tot het bovenliggende niveau. Daaronder staan siblings en de huidige clade in boomvolgorde; de huidige clade is opengeklapt om directe onderliggende clades te tonen. Siblings kunnen worden verborgen. De diepgraadsgrens blijft maximaal subtribe.

De clade-component biedt een keuze tussen **Kaarten** en **Lijst**. Kaarten behouden de tussenclades binnen de gekozen clade als geneste koppen en gebruiken de bestaande genus-/speciescomponenten erbinnen; zichtbare blokken worden incrementeel geladen. Bij het einde van een clade gaan de volgende sibling-clades in dezelfde scrollstroom verder. De lijst gebruikt de virtual viewport.

Zolang de gegenereerde bestanden niet zijn gepubliceerd, valt de store terug op de bestaande Google Sheet-parser. `--max-shard-bytes` is een optionele extra limiet naast `--max-shard-size`.
