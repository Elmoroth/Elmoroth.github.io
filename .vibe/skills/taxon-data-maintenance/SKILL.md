---
name: taxon-data-maintenance
description: Laad deze skill bij algemeen onderhoud van vogeltaxonomie, Google Sheet-pulls en data-qualitycontroles in deze repository.
user-invocable: true
---

# Taxon Data Maintenance

Gebruik deze skill voor algemeen onderhoud van de taxonomische dataset in deze repository.

## Werkwijze

1. **Gebruik het geautomatiseerde commando voor pull + checks.**
   ```bash
   python -m scripts.data.pull_and_check \
     --avilist /pad/naar/AviList.xlsx \
     --clements /pad/naar/Clements.xlsx \
     --output-dir /tmp/avestaxo-check
   ```
   - Het commando leest `speciesApiUrl` intern, haalt een nieuwe snapshot op, bewaart de vorige en draait Python-tests, audit, datasetgeneratie en reviewqueue.
   - Voeg `--angular-tests` toe voor de Angular-tests; gebruik `--chrome-bin` als ChromeHeadless niet beschikbaar is.
   - Toon geen API-sleutel of credentials en commit geen ruwe snapshots.

2. **Beoordeel de resultaten.**
   - Vergelijk issue-aantallen met de vorige run en controleer `validation.json`, `review.csv` en de audit-output.
   - Onderscheid gegevensfouten van taxonomische splits/lumps en legitieme naamverschillen tussen checklists.
   - Rapporteer wat is verbeterd, welke problemen blijven en waar de rapporten staan.

## Randvoorwaarden

- Commit geen ruwe sheet-snapshots, API-sleutels of `.env`-bestanden.
- Wijzig de Google Sheet of live data niet zonder expliciete autorisatie.
- Corrigeer taxonomische keuzes niet automatisch op basis van een naam- of subspecies-match.
- Kolom D is de canonieke sheetnaam, G de AviList-naam en H de Clements-naam. Gebruik D als fallback alleen wanneer beide checklistkolommen leeg zijn.
- Behandel `group (monotypic)` als subspecies-equivalent; behandel `group (polytypic)` als een apart groepsconcept.
