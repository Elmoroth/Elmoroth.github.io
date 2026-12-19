import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map, shareReplay } from 'rxjs';
import { environment } from '../../environments/environment';
import { GoogleSheetResult, Species } from './species';
import { parseSpeciesSheet } from './species-parser';

export interface EpochFilters {
  showFossils: boolean;
  epochs: {
    cretaceous: boolean; paleocene: boolean; eocene: boolean;
    oligocene: boolean; miocene: boolean; pliocene: boolean;
    pleistocene: boolean; holocene: boolean;
  };
}

@Injectable({ providedIn: 'root' })
export class SpeciesService {
  private readonly http = inject(HttpClient);
  private readonly url = environment.speciesApiUrl;

  // Cache the fully constructed, unfiltered tree structure
  private cachedTree$?: Observable<Species>;

  /**
   * Fetches data ONCE and builds the complete tree.
   * Caches the resulting root object.
   */
  private getBaseTree(): Observable<Species> {
    if (!this.cachedTree$) {
      this.cachedTree$ = this.http.get<GoogleSheetResult>(this.url).pipe(
        map(data => parseSpeciesSheet(data.values ?? []).root),
        shareReplay(1)
      );
    }
    return this.cachedTree$;
  }

  /**
   * Returns a deeply filtered clone of the specific clade requested.
   */
  getSpeciesByMain(id: string, filters?: EpochFilters): Observable<Species | null> {
    return this.getBaseTree().pipe(
      map(root => {
        const match = this.searchTreeForClade(root, id);
        if (!match) throw new Error(`Clade with id "${id}" not found`);

        // Deep clone & filter only the requested subset
        const filteredClade = this.cloneAndFilterSubtree(match, filters);

        if (filteredClade) {
          this.countChildren(filteredClade);
        }

        return filteredClade;
      })
    );
  }

  /**
   * Deep clones the tree recursively, omitting nodes that fail the filter.
   */
  private cloneAndFilterSubtree(node: Species, filters?: EpochFilters): Species | null {
    if (!this.shouldIncludeSpecies(node, filters)) {
      return null;
    }

    const clonedNode = { ...node, children: [] as Species[] };

    if (node.children) {
      for (const child of node.children) {
        const filteredChild = this.cloneAndFilterSubtree(child, filters);
        if (filteredChild) {
          clonedNode.children.push(filteredChild);
        }
      }
    }

    return clonedNode;
  }

  private shouldIncludeSpecies(species: Species, filters?: EpochFilters): boolean {
    if (species.category !== 'FO') return true;
    if (!filters || !filters.showFossils) return false;

    const e = filters.epochs;
    return (
      (e.cretaceous && Boolean(species.cretaceous)) ||
      (e.paleocene && Boolean(species.paleocene)) ||
      (e.eocene && Boolean(species.eocene)) ||
      (e.oligocene && Boolean(species.oligocene)) ||
      (e.miocene && Boolean(species.miocene)) ||
      (e.pliocene && Boolean(species.pliocene)) ||
      (e.pleistocene && Boolean(species.pleistocene)) ||
      (e.holocene && Boolean(species.holocene))
    );
  }

  private searchTreeForClade(species: Species | null, match: string): Species | null {
    if (!species) return null;
    if (species.name === match) return species;
    if (species.children) {
      for (const child of species.children) {
        const found = this.searchTreeForClade(child, match);
        if (found) return found;
      }
    }
    return null;
  }

  private countChildren(species: Species): void {
    species.countFossil = 0;
    species.countExtinct = 0;
    species.countExtant = 0;

    if (species.rank === 'species') {
      if (species.category === 'FO') species.countFossil = 1;
      else if (species.category === 'EX') species.countExtinct = 1;
      else species.countExtant = 1;
    } else if (species.children) {
      for (const child of species.children) {
        this.countChildren(child);
        species.countFossil += child.countFossil ?? 0;
        species.countExtinct += child.countExtinct ?? 0;
        species.countExtant += child.countExtant ?? 0;
      }
    }
  }
}
