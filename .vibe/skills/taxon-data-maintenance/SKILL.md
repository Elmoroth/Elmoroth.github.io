---
name: taxon-data-maintenance
description: Laad deze skill bij onderhoud van vogeltaxonomie, Google Sheet-pulls, data-qualitycontroles, pipeline-validatie en publicatie in deze repository.
user-invocable: true
---

# Taxon Data Maintenance

Gebruik deze skill voor onderhoud van de taxonomische dataset en de bijbehorende pipeline in deze repository.

## Werkwijze

1. **Kies eerst controle of publicatie.**
   - Voor een Windows-doubleclickflow: gebruik `publiceer-data.cmd` alleen als de gebruiker publicatie en deploy expliciet heeft gevraagd. De launcher valideert eerst zonder assets te wijzigen, toont de rapporten en vraagt daarna om expliciete bevestiging vóór publicatie, tests, build en deploy.
   - Voor een controle zonder publicatie: gebruik `scripts.data.pipeline` met een bestaande snapshot en een aparte outputmap:
     ```bash
     python -m scripts.data.pipeline \
       --avilist /pad/naar/AviList.xlsx \
       --clements /pad/naar/Clements.xlsx \
       --sheet /pad/naar/sheet-snapshot.json \
       --output-dir /tmp/avestaxo-pipeline
     ```
     Voeg `--angular-tests` en/of `--build` toe voor de extra controles.
   - Voor een verse Google Sheet-pull plus checks: gebruik `scripts.data.pull_and_check` met `--avilist`, `--clements` en `--output-dir`. Het commando leest `speciesApiUrl` intern en bewaart een eerdere snapshot als `.previous.json`.

2. **Controleer de invoer.**
   - AviList- en Clements-werkbladen worden standaard op prefix geselecteerd, bijvoorbeeld `AviList v2026` of `Clements v2027`. Bij meerdere matches of een afwijkende naam gebruik je `--avilist-sheet` en/of `--clements-sheet` met de exacte werkbladnaam.
   - De preflight controleert bestanden, snapshotstructuur en pad-overlap. Gebruik niet de repository-root of `src/assets/taxon` als outputmap.

3. **Beoordeel de resultaten.**
   - Controleer `validation.json`, `review.csv`, `data-quality-audit.json` en `pipeline-manifest.json`; vergelijk issue-aantallen met de vorige run.
   - Onderscheid gegevensfouten van taxonomische splits/lumps en legitieme naamverschillen tussen checklists.
   - Rapporteer wat is verbeterd, welke problemen blijven en waar de rapporten staan.
   - De app gebruikt de canonieke assets in `src/assets/taxon`; er is geen stille fallback naar de oude Google Sheet-parser.

4. **Publiceer alleen expliciet.**
   - `--publish` zonder `--yes` is een dry-run en wijzigt de assets niet.
   - Echte assetpublicatie vereist `--publish --yes`; deploy wordt door de pipeline zelf niet uitgevoerd.
   - Valideer bestaande assets zonder externe exports met `npm run validate:data`.

## Deploy-checklist

- Deploy alleen na expliciete vraag, vanaf de gecommitte en gepushte branch die gepubliceerd moet worden.
- Controleer `git status`, voer `npm ci` en `npm run deploy` uit en controleer de predeploy `build:prod`-output.
- Haal na publicatie `origin/gh-pages` op en noteer de SHA. Bij alleen configuratiewijzigingen kan de SHA ongewijzigd blijven als de assets identiek zijn.
- Controleer live `/`, `/404.html`, de JS-assets en een onbekende route (HTTP 404).
- Rapporteer commit, deploystatus en live-controles; bewaar de vorige `gh-pages`-SHA als rollbackreferentie.

## Randvoorwaarden

- Commit geen ruwe sheet-snapshots, API-sleutels of `.env`-bestanden.
- Wijzig de Google Sheet of live data niet zonder expliciete autorisatie.
- Corrigeer taxonomische keuzes niet automatisch op basis van een naam- of subspecies-match.
- Kolom D is de canonieke sheetnaam, G de AviList-naam en H de Clements-naam. Gebruik D als fallback alleen wanneer beide checklistkolommen leeg zijn.
- Behandel `group (monotypic)` als subspecies-equivalent; behandel `group (polytypic)` als een apart groepsconcept.
