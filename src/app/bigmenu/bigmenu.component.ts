import {
  Component,
  ChangeDetectionStrategy,
  ElementRef,
  HostListener,
  computed,
  inject,
  signal,
} from '@angular/core';
import { Router, RouterModule } from '@angular/router';
import { CountComponent } from '../count/count.component';
import { TaxonStoreService } from '../taxon/taxon-store.service';
import { TaxonMenuNode } from '../taxon/taxon.models';
import { BigmenuService } from './bigmenu.service';

export interface BigmenuTreeRow {
  node: TaxonMenuNode;
  depth: number;
  expanded: boolean;
  hasChildren: boolean;
}

export interface BigmenuSearchRow {
  node: TaxonMenuNode;
  path: string;
}

@Component({
  selector: 'app-bigmenu',
  standalone: true,
  imports: [RouterModule, CountComponent],
  templateUrl: './bigmenu.component.html',
  styleUrls: ['./bigmenu.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class BigmenuComponent {
  private readonly elementRef = inject(ElementRef);
  private readonly router = inject(Router);
  private readonly store = inject(TaxonStoreService);
  readonly menuService = inject(BigmenuService);

  readonly query = signal('');
  readonly loading = this.store.loading;
  readonly error = this.store.error;
  readonly menuTree = this.store.menuTree;

  private readonly expansionOverrides = signal<ReadonlyMap<string, boolean>>(new Map());
  private readonly expandAllState = signal<boolean | null>(null);

  readonly normalizedQuery = computed(() => this.query().trim().toLowerCase());
  readonly isSearching = computed(() => this.normalizedQuery().length > 0);

  readonly treeRows = computed<BigmenuTreeRow[]>(() => {
    const rows: BigmenuTreeRow[] = [];
    const overrides = this.expansionOverrides();
    const expandAll = this.expandAllState();

    const visit = (nodes: TaxonMenuNode[], depth: number): void => {
      for (const node of nodes) {
        const hasChildren = node.children.length > 0;
        const expanded = hasChildren
          ? (overrides.get(node.taxonId) ?? expandAll ?? depth < 1)
          : false;
        rows.push({ node, depth, expanded, hasChildren });
        if (expanded) {
          visit(node.children, depth + 1);
        }
      }
    };

    visit(this.menuTree(), 0);
    return rows;
  });

  readonly searchRows = computed<BigmenuSearchRow[]>(() => {
    const term = this.normalizedQuery();
    if (!term) return [];

    const matches: { row: BigmenuSearchRow; score: number }[] = [];
    const visit = (nodes: TaxonMenuNode[], ancestors: string[]): void => {
      for (const node of nodes) {
        const nameLower = node.name.toLowerCase();
        const englishLower = (node.englishName ?? '').toLowerCase();
        const rankLower = node.rank.toLowerCase();
        if (
          nameLower.includes(term) ||
          englishLower.includes(term) ||
          rankLower.includes(term)
        ) {
          let score = 3;
          if (nameLower === term || englishLower === term) score = 0;
          else if (nameLower.startsWith(term) || englishLower.startsWith(term)) score = 1;
          else if (nameLower.includes(term) || englishLower.includes(term)) score = 2;
          matches.push({
            row: {
              node,
              path: ancestors.join(' › '),
            },
            score,
          });
        }
        if (node.children.length > 0) {
          visit(node.children, [...ancestors, node.name]);
        }
      }
    };

    visit(this.menuTree(), []);
    matches.sort((a, b) => {
      if (a.score !== b.score) return a.score - b.score;
      if (a.row.node.isFamily !== b.row.node.isFamily) {
        return a.row.node.isFamily ? -1 : 1;
      }
      return a.row.node.name.localeCompare(b.row.node.name);
    });
    return matches.map((entry) => entry.row);
  });

  readonly familyCount = computed(() => {
    let count = 0;
    const visit = (nodes: TaxonMenuNode[]): void => {
      for (const node of nodes) {
        if (node.isFamily) count++;
        else visit(node.children);
      }
    };
    visit(this.menuTree());
    return count;
  });

  onSearchInput(event: Event): void {
    this.query.set((event.target as HTMLInputElement).value);
  }

  clearSearch(event?: MouseEvent): void {
    event?.stopPropagation();
    this.query.set('');
  }

  onSearchKeydown(event: KeyboardEvent): void {
    if (event.key === 'Enter') {
      const first = this.searchRows()[0];
      if (first) {
        event.preventDefault();
        this.openClade(first.node.taxonId);
      }
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      if (this.query()) this.clearSearch();
      else this.menuService.close();
    }
  }

  toggleNode(nodeId: string, currentlyExpanded: boolean): void {
    this.expansionOverrides.update((current) => {
      const next = new Map(current);
      next.set(nodeId, !currentlyExpanded);
      return next;
    });
  }

  expandAll(): void {
    this.expansionOverrides.set(new Map());
    this.expandAllState.set(true);
  }

  collapseAll(): void {
    this.expansionOverrides.set(new Map());
    this.expandAllState.set(false);
  }

  openClade(taxonId: string): void {
    this.menuService.close();
    void this.router.navigate(['/clade', taxonId]);
  }

  thumbnailUrl(node: TaxonMenuNode): string | null {
    if (!node.isFamily) return null;
    if (node.asset) {
      return `https://cdn.download.ams.birds.cornell.edu/api/v1/asset/${node.asset}/160`;
    }
    if (node.picture) {
      return `/assets/pics/${node.picture}`;
    }
    return null;
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.menuService.close();
  }

  /** Listens for clicks anywhere in the document */
  @HostListener('document:click', ['$event'])
  onClickOutside(event: MouseEvent): void {
    const clickedInside = this.elementRef.nativeElement.contains(event.target as Node);
    if (!clickedInside) {
      this.menuService.close();
    }
  }
}
