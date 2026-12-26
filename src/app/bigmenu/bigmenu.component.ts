import {
  afterRenderEffect,
  Component,
  ChangeDetectionStrategy,
  ElementRef,
  HostListener,
  QueryList,
  ViewChildren,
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
  cladeEndBefore: boolean;
  cladeEndDepth: number;
  cladeEndPreviousId: string;
  cladeEndNodes: TaxonMenuNode[];
}

interface BigmenuAncestorContext {
  node: TaxonMenuNode;
  depth: number;
  children: TaxonMenuNode[];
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
  readonly visibleMenuTree = this.store.visibleMenuTree;

  private readonly expansionOverrides = signal<ReadonlyMap<string, boolean>>(new Map());
  private readonly expandAllState = signal<boolean>(true);

  @ViewChildren('treeRow') private rowElements?: QueryList<ElementRef<HTMLElement>>;

  constructor() {
    afterRenderEffect(() => {
      this.updateCladeEndWidths(this.treeRows());
    });
  }

  readonly normalizedQuery = computed(() => this.query().trim().toLowerCase());
  readonly isSearching = computed(() => this.normalizedQuery().length > 0);

  readonly treeRows = computed<BigmenuTreeRow[]>(() => {
    const rows: BigmenuTreeRow[] = [];
    const contexts = new Map<string, BigmenuAncestorContext[]>();
    const overrides = this.expansionOverrides();
    const expandAll = this.expandAllState();

    const visit = (
      nodes: TaxonMenuNode[],
      depth: number,
      ancestors: BigmenuAncestorContext[],
    ): void => {
      for (const node of nodes) {
        const hasChildren = node.children.length > 0;
        const expanded = hasChildren
          ? (overrides.get(node.taxonId) ?? expandAll)
          : false;
        const previousRow = rows[rows.length - 1];
        const followsDeeperRow = previousRow ? depth < previousRow.depth : false;
        const isCladeEnd = followsDeeperRow && !hasChildren;
        let cladeEndDepth = depth;
        let cladeEndPreviousId = '';
        const cladeEndNodes: TaxonMenuNode[] = [];

        if (isCladeEnd && previousRow) {
          cladeEndDepth = previousRow.depth;
          cladeEndPreviousId = previousRow.node.taxonId;
          const candidates = new Map<string, TaxonMenuNode>();
          const addCandidate = (candidate: TaxonMenuNode): void => {
            if (!candidates.has(candidate.taxonId)) {
              candidates.set(candidate.taxonId, candidate);
            }
          };

          addCandidate(previousRow.node);
          const previousAncestors = contexts.get(previousRow.node.taxonId) ?? [];
          for (const ancestor of previousAncestors) {
            if (ancestor.depth < depth) continue;
            addCandidate(ancestor.node);
            for (const child of ancestor.children) addCandidate(child);
          }
          candidates.delete(node.taxonId);
          cladeEndNodes.push(...candidates.values());
        }

        contexts.set(node.taxonId, ancestors);
        rows.push({
          node,
          depth,
          expanded,
          hasChildren,
          cladeEndBefore: isCladeEnd,
          cladeEndDepth,
          cladeEndPreviousId,
          cladeEndNodes,
        });
        if (expanded) {
          visit(node.children, depth + 1, [
            ...ancestors,
            { node, depth, children: node.children },
          ]);
        }
      }
    };

    visit(this.visibleMenuTree(), 0, []);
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

  private updateCladeEndWidths(rows: BigmenuTreeRow[]): void {
    const elements = this.rowElements?.toArray() ?? [];
    if (!elements.length) return;
    const elementsById = new Map(
      elements.map((ref) => [ref.nativeElement.dataset['taxonId'], ref.nativeElement] as const),
    );

    for (const row of rows) {
      if (!row.cladeEndBefore) continue;
      const currentElement = elementsById.get(row.node.taxonId);
      const dash = currentElement?.previousElementSibling?.querySelector<HTMLElement>(
        '.clade-end-dash',
      );
      if (!dash) continue;

      const previousElement = elementsById.get(row.cladeEndPreviousId);
      const previousPicture =
        previousElement?.querySelector<HTMLElement>('.row-thumb') ??
        previousElement?.querySelector<HTMLElement>('.row-link');
      const start = previousPicture?.getBoundingClientRect().left;
      if (start === undefined) {
        dash.style.width = '0px';
        continue;
      }

      let end = start;
      for (const candidate of row.cladeEndNodes) {
        const candidateElement = elementsById.get(candidate.taxonId);
        const textParts = candidateElement?.querySelectorAll<HTMLElement>(
          '.row-name, .row-english, .row-rank',
        );
        for (const part of Array.from(textParts ?? [])) {
          end = Math.max(end, part.getBoundingClientRect().right);
        }
      }
      dash.style.width = `${Math.max(0, end - start)}px`;
    }
  }

  rowPaddingLeft(depth: number): number {
    return 8 + (depth > 10 ? 10 : depth) * 14;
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
