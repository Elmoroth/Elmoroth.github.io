# Data-audit

Deze eerste stap maakt geen wijzigingen aan de app of de live data. Het script leest lokale bestanden en produceert een JSON-rapport.

## Invoer

- Een AviList `.xlsx`-export met het werkblad `AviList v2026`.
- Een Clements `.xlsx`-export met het werkblad `Clements v2026`.
- Een lokale JSON-snapshot van de huidige Google Sheet-response (`values`).

In de sheet is kolom G (`AviList`) de AviList-naam en kolom H (`Clements`) de Clements-naam. De generator gebruikt deze kolommen voor bron-specifieke matching; kolom D (`Name`) blijft de canonieke sheetnaam. Als beide checklistkolommen leeg zijn, wordt D als fallback gebruikt. Als slechts één checklistkolom is ingevuld, wordt die andere bron niet op D gegokt.

De snapshot wordt expliciet als argument meegegeven. Er staat geen API-sleutel in het script en ruwe snapshots worden niet gecommit.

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
- `clades/index.json` en `clades/*.json`: family-gebaseerde hybride shards en hun manifest.

Grote databestanden worden compact weggeschreven. Families zijn de voorkeur als shard-root; te grote family-segmenten worden recursief gesplitst. Elke shard blijft binnen `max-shard-size` taxa en, indien opgegeven, `max-shard-bytes`. Een afzonderlijke taxon kan de byte-limiet niet verder splitsen. De root heeft een eigen singleton-shard zodat elke `shardId` een geldig manifestitem heeft. Deze generator publiceert nog niets; kopieer de output naar `src/assets/taxon/` om de app de bestanden te laten gebruiken.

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
