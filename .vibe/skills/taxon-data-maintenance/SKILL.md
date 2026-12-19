---
name: taxon-data-maintenance
description: Laad deze skill bij algemeen onderhoud van vogeltaxonomie, Google Sheet-pulls en data-qualitycontroles in deze repository.
user-invocable: true
---

# Taxon Data Maintenance

Gebruik deze skill voor algemeen onderhoud van de taxonomische dataset in deze repository.

## Werkwijze

1. **Haal een verse snapshot op wanneer daarom wordt gevraagd.**
   - Lees de bestaande `speciesApiUrl` uit `src/environments/environment.development.ts` of `src/environments/environment.ts`.
   - Gebruik de URL alleen intern; toon geen API-sleutel, query-string met credentials of `.env`-inhoud.
   - Schrijf de response naar een nieuw tijdelijk bestand en controleer dat de JSON een niet-lege `values`-array bevat.
   - Behoud de vorige snapshot voor vergelijking.

2. **Draai de controles.**
   - Python-tests:
     ```bash
     python -m unittest scripts.data.test_audit_sources scripts.data.test_build_dataset scripts.data.test_review_queue
     ```
   - Draai daarna de audit, datasetgeneratie en reviewqueue met de lokale AviList-/Clements-bestanden en de nieuwe sheet-snapshot. De exacte argumenten staan in `scripts/data/README.md`.
   - Draai de Angular-tests wanneer app-gedrag of sheet-structuur relevant is. Als ChromeHeadless niet beschikbaar is, gebruik een geïnstalleerde browserbinary via `CHROME_BIN` in plaats van iets te installeren zonder overleg.

3. **Beoordeel de resultaten.**
   - Vergelijke issue-aantallen met de vorige run.
   - Controleer `validation.json`, `review.csv` en de audit-output.
   - Onderscheid gegevensfouten van taxonomische splits/lumps en legitieme naamverschillen tussen checklists.
   - Rapporteer wat is verbeterd, welke problemen blijven en waar de rapporten staan.

## Randvoorwaarden

- Commit geen ruwe sheet-snapshots, API-sleutels of `.env`-bestanden.
- Wijzig de Google Sheet of live data niet zonder expliciete autorisatie.
- Corrigeer taxonomische keuzes niet automatisch op basis van een naam- of subspecies-match.
- Kolom D is de canonieke sheetnaam, G de AviList-naam en H de Clements-naam. Gebruik D als fallback alleen wanneer beide checklistkolommen leeg zijn.
- Behandel `group (monotypic)` als subspecies-equivalent; behandel `group (polytypic)` als een apart groepsconcept.
