import { Injectable, computed, inject, signal } from '@angular/core';
import { Species } from '../species/species';
import { TaxonDataRepository } from './taxon-data.repository';
import {
  EPOCH_KEYS,
  type EpochFilters,
  TaxonCardGroup,
  TaxonCardItem,
  TaxonCardItemRef,
  TaxonCounts,
  TaxonMenuNode,
  TaxonRow,
  TaxonStructureNode,
} from './taxon.models';
import {
  isMenuTaxonRank,
  isSidebarTaxonRank,
  normalizeTaxonRank,
  taxonRankDepth,
} from './taxon-rank';

const ROOT_ID = 'root-aves';
const ALWAYS_VISIBLE_RANKS: ReadonlySet<string> = new Set(['order', 'family']);

function isAlwaysVisibleRank(rank: string): boolean {
  return ALWAYS_VISIBLE_RANKS.has(normalizeTaxonRank(rank));
}

@Injectable({ providedIn: 'root' })
export class TaxonStoreService {
  private readonly data = inject(TaxonDataRepository);

  private readonly nodesById = new Map<string, TaxonStructureNode>();
  private readonly idsByName = new Map<string, string>();
  private readonly childrenByParent = new Map<string, string[]>();

  private readonly revision = signal(0);
  private initialization?: Promise<void>;
  private countsCacheKey: string | null = null;
  private countsCache = new Map<string, TaxonCounts>();

  readonly rootId = signal(ROOT_ID);
  readonly mainRootId = signal(ROOT_ID);
  readonly activeTaxonId = signal<string | null>(null);
  readonly expandedTaxonIds = signal<ReadonlySet<string>>(new Set<string>());
  readonly filters = signal<EpochFilters | undefined>(undefined);
  readonly initialized = signal(false);
  readonly loading = signal(false);
  readonly error = signal<string | null>(null);

  readonly mainRows = computed(() => this.buildMainRows());
  readonly cardItems = computed(() => this.buildCardItemRefs());
  readonly sidebarRows = computed(() => this.buildSidebarRows());
  readonly sidebarSiblingRows = computed(() => this.buildSidebarSiblingRows());
  readonly sidebarVisibleId = computed(() => this.findVisibleSidebarTaxonId(this.activeTaxonId()));
  readonly sidebarVisibleRows = computed(() => this.buildSidebarVisibleRows());
  readonly sidebarVisibleSiblingRows = computed(() => this.buildSidebarVisibleSiblingRows());
  readonly sidebarBreadcrumb = computed(() => this.buildSidebarBreadcrumb());
  readonly sidebarActiveId = computed(() => this.findSidebarTaxonId(this.activeTaxonId()));
  readonly cardHeader = computed(() =>
    this.getSummary(this.sidebarActiveId() ?? this.mainRootId()),
  );
  readonly rootSummary = computed(() => this.getSummary(this.rootId()));
  readonly menuTree = computed(() => this.buildMenuTree());
  readonly visibleMenuTree = computed(() => this.buildVisibleMenuTree());

  initialize(): Promise<void> {
    if (!this.initialization) {
      this.initialization = this.load().catch((error: unknown) => {
        this.initialization = undefined;
        throw error;
      });
    }
    return this.initialization;
  }

  setMainRoot(idOrName: string): void {
    const id = this.resolveTaxonId(idOrName);
    if (!id) return;
    this.mainRootId.set(id);
    this.expandedTaxonIds.update((current) => new Set(current).add(id));
    this.touch();
  }

  setActiveTaxon(idOrName: string | null): void {
    if (!idOrName) {
      this.activeTaxonId.set(null);
      return;
    }
    const id = this.resolveTaxonId(idOrName);
    if (id) this.activeTaxonId.set(id);
  }

  setFilters(filters: EpochFilters | undefined): void {
    this.filters.set(filters);
  }

  resolveTaxonId(idOrName: string): string | null {
    if (this.nodesById.has(idOrName)) return idOrName;
    return this.idsByName.get(idOrName) ?? null;
  }

  getNode(id: string): TaxonStructureNode | undefined {
    return this.nodesById.get(id);
  }

  getChildren(id: string): TaxonStructureNode[] {
    return (this.childrenByParent.get(id) ?? [])
      .map((childId) => this.nodesById.get(childId))
      .filter((node): node is TaxonStructureNode => node !== undefined);
  }

  getAncestorIds(id: string): string[] {
    const result: string[] = [];
    const visited = new Set<string>();
    let current = this.nodesById.get(id);
    while (current && !visited.has(current.taxonId)) {
      result.unshift(current.taxonId);
      visited.add(current.taxonId);
      current = current.parentId ? this.nodesById.get(current.parentId) : undefined;
    }
    return result;
  }

  async toggleExpanded(id: string): Promise<void> {
    if (!this.nodesById.has(id)) return;
    const expanding = !this.expandedTaxonIds().has(id);
    this.expandedTaxonIds.update((current) => {
      const next = new Set(current);
      if (expanding) next.add(id);
      else next.delete(id);
      return next;
    });
    this.touch();
    if (expanding) {
      await this.ensureShardsForTaxa(this.childrenByParent.get(id) ?? []);
    }
  }

  async expandPath(idOrName: string): Promise<void> {
    const id = this.resolveTaxonId(idOrName);
    if (!id) return;
    const path = this.getAncestorIds(id);
    this.expandedTaxonIds.update((current) => {
      const next = new Set(current);
      path.forEach((pathId) => next.add(pathId));
      return next;
    });
    this.activeTaxonId.set(id);
    this.touch();

    const taxonIds = new Set<string>(path);
    path.forEach((pathId) => {
      (this.childrenByParent.get(pathId) ?? []).forEach((childId) => taxonIds.add(childId));
    });
    await this.ensureShardsForTaxa([...taxonIds]);
  }

  async ensureRowsLoaded(rows: TaxonRow[]): Promise<void> {
    await this.ensureShardsForTaxa(rows.map((row) => row.node.taxonId));
  }

  async ensureCardItemsLoaded(items: TaxonCardItem[]): Promise<void> {
    await this.ensureShardsForTaxa(items.flatMap((item) => item.taxonIds));
  }

  getCardGroup(id: string): TaxonCardGroup | null {
    const node = this.nodesById.get(id);
    if (!node || normalizeTaxonRank(node.rank) !== 'genus') return null;
    if (!this.includes(node, this.filters())) return null;
    const built = this.buildSpeciesView(id, true);
    return built ? { taxonId: id, genus: built.species, taxonIds: built.taxonIds } : null;
  }

  countsFor(id: string, filters: EpochFilters | undefined = this.filters()): TaxonCounts {
    const node = this.nodesById.get(id);
    if (!node) return { countExtant: 0, countExtinct: 0, countFossil: 0 };
    if (!filters) return this.staticCounts(node);
    return this.computeCounts(filters).get(id) ?? {
      countExtant: 0,
      countExtinct: 0,
      countFossil: 0,
    };
  }

  getSummary(id: string): Species | null {
    this.revision();
    const node = this.nodesById.get(id);
    if (!node) return null;
    const detail = this.data.getDetail(id);
    const counts = this.countsFor(id);
    return {
      ...detail,
      rank: node.rank,
      name: node.name,
      ...counts,
    } as Species;
  }

  private async load(): Promise<void> {
    this.loading.set(true);
    this.error.set(null);
    this.countsCacheKey = null;
    this.countsCache.clear();
    try {
      await this.loadCanonical();
      this.initialized.set(true);
      this.touch();
    } catch (error: unknown) {
      this.error.set(error instanceof Error ? error.message : 'Taxon data could not be loaded');
      throw error;
    } finally {
      this.loading.set(false);
    }
  }

  private async loadCanonical(): Promise<void> {
    const structure = await this.data.loadCanonical();
    this.nodesById.clear();
    this.childrenByParent.clear();
    this.idsByName.clear();

    for (const node of structure.taxa) {
      const normalized: TaxonStructureNode = {
        ...node,
        parentId: node.parentId ?? null,
        familyId: node.familyId ?? null,
        countExtant: node.countExtant ?? 0,
        countExtinct: node.countExtinct ?? 0,
        countFossil: node.countFossil ?? 0,
      };
      if (this.nodesById.has(normalized.taxonId)) {
        throw new Error(`Duplicate taxonId: ${normalized.taxonId}`);
      }
      this.nodesById.set(normalized.taxonId, normalized);
      if (!this.idsByName.has(normalized.name)) {
        this.idsByName.set(normalized.name, normalized.taxonId);
      }
      if (normalized.parentId) {
        const siblings = this.childrenByParent.get(normalized.parentId) ?? [];
        siblings.push(normalized.taxonId);
        this.childrenByParent.set(normalized.parentId, siblings);
      }
    }

    this.rootId.set(structure.rootId);
    this.mainRootId.set(structure.rootId);
    this.expandedTaxonIds.set(new Set<string>());
    this.activeTaxonId.set(null);
  }

  private async ensureShardsForTaxa(taxonIds: string[]): Promise<void> {
    const missingShardIds = new Set<string>();
    for (const id of taxonIds) {
      const node = this.nodesById.get(id);
      if (node && !this.data.hasDetail(id)) missingShardIds.add(node.shardId);
    }
    if (missingShardIds.size === 0) return;
    await Promise.all([...missingShardIds].map((shardId) => this.data.ensureShard(shardId)));
    this.touch();
  }

  private buildCardItemRefs(): TaxonCardItemRef[] {
    this.revision();
    const filters = this.filters();
    const refs: TaxonCardItemRef[] = [];
    const visited = new Set<string>();
    const genusDepth = taxonRankDepth('genus');

    const visit = (id: string, depth: number): void => {
      if (visited.has(id)) return;
      visited.add(id);
      const node = this.nodesById.get(id);
      if (!node || !this.includes(node, filters)) return;

      const rank = normalizeTaxonRank(node.rank);
      if (rank === 'genus') {
        refs.push({ taxonId: id, kind: 'genus', depth });
        return;
      }

      const rankDepth = taxonRankDepth(rank);
      if (genusDepth !== null && rankDepth !== null && rankDepth >= genusDepth) return;

      if (id !== this.mainRootId()) {
        refs.push({ taxonId: id, kind: 'clade', depth });
      }
      (this.childrenByParent.get(id) ?? []).forEach((childId) => visit(childId, depth + 1));
    };

    this.getScopeRoots().forEach((rootId) => visit(rootId, 0));
    return refs;
  }

  private getScopeRoots(): string[] {
    const scopeRoots = [this.mainRootId()];
    const included = new Set(scopeRoots);
    const visitedAncestors = new Set<string>();
    let current = this.nodesById.get(this.mainRootId());

    while (current?.parentId && !visitedAncestors.has(current.taxonId)) {
      visitedAncestors.add(current.taxonId);
      const siblings = this.childrenByParent.get(current.parentId) ?? [];
      const currentIndex = siblings.indexOf(current.taxonId);
      if (currentIndex >= 0) {
        siblings.slice(currentIndex + 1).forEach((siblingId) => {
          if (!included.has(siblingId)) {
            included.add(siblingId);
            scopeRoots.push(siblingId);
          }
        });
      }
      current = this.nodesById.get(current.parentId);
    }
    return scopeRoots;
  }

  private buildSpeciesView(
    id: string,
    includeChildren: boolean,
    building: ReadonlySet<string> = new Set<string>(),
  ): { species: Species; taxonIds: string[] } | null {
    if (building.has(id)) return null;
    const node = this.nodesById.get(id);
    if (!node || !this.includes(node, this.filters())) return null;
    const summary = this.getSummary(id);
    if (!summary) return null;

    const nextBuilding = new Set(building).add(id);
    const taxonIds = [id];
    const children: Species[] = [];
    const rank = normalizeTaxonRank(node.rank);
    if (includeChildren && rank !== 'species') {
      const allowedChildren = rank === 'subgenus' ? ['species'] : ['species', 'subgenus'];
      (this.childrenByParent.get(id) ?? []).forEach((childId) => {
        const child = this.nodesById.get(childId);
        if (!child || !allowedChildren.includes(normalizeTaxonRank(child.rank))) return;
        const built = this.buildSpeciesView(
          childId,
          normalizeTaxonRank(child.rank) === 'subgenus',
          nextBuilding,
        );
        if (built) {
          children.push(built.species);
          taxonIds.push(...built.taxonIds);
        }
      });
    }

    return { species: { ...summary, children }, taxonIds };
  }

  private buildMainRows(): TaxonRow[] {
    this.revision();
    const filters = this.filters();
    const counts = filters ? this.computeCounts(filters) : null;
    const expanded = this.expandedTaxonIds();
    const rows: TaxonRow[] = [];
    const visited = new Set<string>();

    const visit = (id: string, depth: number): void => {
      if (visited.has(id)) return;
      visited.add(id);
      const node = this.nodesById.get(id);
      if (!node || !this.includes(node, filters)) return;
      const childIds = this.childrenByParent.get(id) ?? [];
      const rowCounts = counts?.get(id) ?? this.staticCounts(node);
      rows.push({
        node,
        detail: this.data.getDetail(id),
        depth,
        hasChildren: childIds.length > 0,
        expanded: expanded.has(id),
        ...rowCounts,
      });
      if (expanded.has(id)) {
        childIds.forEach((childId) => visit(childId, depth + 1));
      }
    };

    this.getScopeRoots().forEach((rootId) => visit(rootId, 0));
    return rows;
  }

  private buildSidebarRows(): TaxonRow[] {
    this.revision();
    const activeId = this.activeTaxonId();
    if (!activeId) return [];
    const selectedId = this.findSidebarTaxonId(activeId);
    if (!selectedId) return [];

    const filters = this.filters();
    const counts = filters ? this.computeCounts(filters) : null;
    return this.getSidebarChildNodes(selectedId, filters).map((node) =>
      this.makeSidebarRow(node, filters, counts),
    );
  }

  private buildSidebarSiblingRows(): TaxonRow[] {
    this.revision();
    const activeId = this.activeTaxonId();
    if (!activeId) return [];
    const selectedId = this.findSidebarTaxonId(activeId);
    if (!selectedId) return [];
    const filters = this.filters();
    const counts = filters ? this.computeCounts(filters) : null;
    return this.getSidebarSiblingNodes(selectedId, filters).map((node) =>
      this.makeSidebarRow(node, filters, counts),
    );
  }

  private buildSidebarVisibleRows(): TaxonRow[] {
    this.revision();
    const activeId = this.activeTaxonId();
    if (!activeId) return [];
    const selectedId = this.findVisibleSidebarTaxonId(activeId);
    if (!selectedId) return [];

    const filters = this.filters();
    const counts = filters ? this.computeCounts(filters) : null;
    return this.getSidebarChildNodes(selectedId, filters)
      .map((node) => this.collapseSidebarNode(node, filters))
      .filter((node): node is TaxonStructureNode => node !== null)
      .map((node) => this.makeSidebarRow(node, filters, counts));
  }

  private buildSidebarVisibleSiblingRows(): TaxonRow[] {
    this.revision();
    const activeId = this.activeTaxonId();
    if (!activeId) return [];
    const selectedId = this.findSidebarTaxonId(activeId);
    if (!selectedId) return [];

    const filters = this.filters();
    const counts = filters ? this.computeCounts(filters) : null;
    return this.getSidebarSiblingNodes(selectedId, filters)
      .map((node) => this.collapseSidebarNode(node, filters))
      .filter((node): node is TaxonStructureNode => node !== null)
      .map((node) => this.makeSidebarRow(node, filters, counts));
  }

  private buildSidebarBreadcrumb(): TaxonStructureNode[] {
    this.revision();
    const activeId = this.activeTaxonId();
    if (!activeId) return [];
    const selectedId = this.findSidebarTaxonId(activeId);
    if (!selectedId) return [];

    return this.getAncestorIds(selectedId)
      .slice(0, -1)
      .map((id) => this.nodesById.get(id))
      .filter((node): node is TaxonStructureNode =>
        node !== undefined && isSidebarTaxonRank(node.rank),
      );
  }

  private getSidebarChildNodes(
    id: string,
    filters: EpochFilters | undefined,
  ): TaxonStructureNode[] {
    return (this.childrenByParent.get(id) ?? [])
      .map((childId) => this.nodesById.get(childId))
      .filter((node): node is TaxonStructureNode =>
        node !== undefined && this.includes(node, filters) && isSidebarTaxonRank(node.rank),
      );
  }

  private getSidebarSiblingNodes(
    selectedId: string,
    filters: EpochFilters | undefined,
  ): TaxonStructureNode[] {
    const selected = this.nodesById.get(selectedId);
    const siblingIds = selected?.parentId
      ? (this.childrenByParent.get(selected.parentId) ?? [])
      : [selectedId];
    return siblingIds
      .map((id) => this.nodesById.get(id))
      .filter((node): node is TaxonStructureNode =>
        node !== undefined && this.includes(node, filters) && isSidebarTaxonRank(node.rank),
      );
  }

  private collapseSidebarNode(
    node: TaxonStructureNode,
    filters: EpochFilters | undefined,
  ): TaxonStructureNode | null {
    let current: TaxonStructureNode | undefined = node;
    const visited = new Set<string>();
    while (current && !visited.has(current.taxonId)) {
      visited.add(current.taxonId);
      const children = this.getSidebarChildNodes(current.taxonId, filters);
      if (isAlwaysVisibleRank(current.rank) || children.length !== 1) return current;
      current = children[0];
    }
    return null;
  }

  private findVisibleSidebarTaxonId(activeId: string | null): string | null {
    this.revision();
    const selectedId = this.findSidebarTaxonId(activeId);
    if (!selectedId) return null;
    const selected = this.nodesById.get(selectedId);
    if (!selected) return null;
    return this.collapseSidebarNode(selected, this.filters())?.taxonId ?? null;
  }

  private makeSidebarRow(
    node: TaxonStructureNode,
    filters: EpochFilters | undefined,
    counts: Map<string, TaxonCounts> | null,
  ): TaxonRow {
    const hasChildren = (this.childrenByParent.get(node.taxonId) ?? []).some((childId) => {
      const child = this.nodesById.get(childId);
      return child !== undefined && isSidebarTaxonRank(child.rank) && this.includes(child, filters);
    });
    return {
      node,
      detail: this.data.getDetail(node.taxonId),
      depth: 0,
      hasChildren,
      expanded: false,
      ...(counts?.get(node.taxonId) ?? this.staticCounts(node)),
    };
  }

  private findSidebarTaxonId(activeId: string | null): string | null {
    let current = activeId ? this.nodesById.get(activeId) : undefined;
    const visited = new Set<string>();
    while (current && !visited.has(current.taxonId)) {
      if (isSidebarTaxonRank(current.rank)) return current.taxonId;
      visited.add(current.taxonId);
      current = current.parentId ? this.nodesById.get(current.parentId) : undefined;
    }
    return null;
  }

  private includes(node: TaxonStructureNode, filters: EpochFilters | undefined): boolean {
    if (!filters || (node.category ?? '').toUpperCase() !== 'FO') return true;
    if (!filters.showFossils) return false;
    return ((node.epochMask ?? 0) & this.selectedEpochMask(filters)) !== 0;
  }

  private selectedEpochMask(filters: EpochFilters): number {
    return EPOCH_KEYS.reduce(
      (mask, epoch) => mask | (filters.epochs[epoch] ? 1 << EPOCH_KEYS.indexOf(epoch) : 0),
      0,
    );
  }

  private computeCounts(filters: EpochFilters): Map<string, TaxonCounts> {
    const key = JSON.stringify(filters);
    if (this.countsCacheKey === key) return this.countsCache;

    const result = new Map<string, TaxonCounts>();
    const visit = (id: string): [number, number, number] => {
      const node = this.nodesById.get(id);
      if (!node || !this.includes(node, filters)) return [0, 0, 0];
      let own: [number, number, number] = [0, 0, 0];
      if (normalizeTaxonRank(node.rank) === 'species') {
        const category = (node.category ?? '').toUpperCase();
        if (category === 'FO') own = [0, 0, 1];
        else if (category === 'EX') own = [0, 1, 0];
        else own = [1, 0, 0];
      }
      const totals: [number, number, number] = [...own];
      (this.childrenByParent.get(id) ?? []).forEach((childId) => {
        const child = visit(childId);
        totals[0] += child[0];
        totals[1] += child[1];
        totals[2] += child[2];
      });
      result.set(id, {
        countExtant: totals[0],
        countExtinct: totals[1],
        countFossil: totals[2],
      });
      return totals;
    };
    visit(this.rootId());
    this.countsCacheKey = key;
    this.countsCache = result;
    return result;
  }

  private staticCounts(node: TaxonStructureNode): TaxonCounts {
    return {
      countExtant: node.countExtant,
      countExtinct: node.countExtinct,
      countFossil: node.countFossil,
    };
  }

  private buildMenuTree(): TaxonMenuNode[] {
    this.revision();
    const menuRootId = this.resolveTaxonId('Neornithes') ?? this.rootId();
    if (!this.nodesById.has(menuRootId)) return [];

    const filters = this.filters();
    const counts = filters ? this.computeCounts(filters) : null;
    const visited = new Set<string>();

    const buildNode = (id: string): TaxonMenuNode | null => {
      if (visited.has(id)) return null;
      const node = this.nodesById.get(id);
      if (!node || !isMenuTaxonRank(node.rank) || !this.includes(node, filters)) return null;
      visited.add(id);

      const rank = normalizeTaxonRank(node.rank);
      const isFamily = rank === 'family';
      const isFossilNode = (node.category ?? '').toUpperCase() === 'FO';
      const nodeCounts = counts?.get(id) ?? this.staticCounts(node);
      const total =
        nodeCounts.countExtant + nodeCounts.countExtinct + nodeCounts.countFossil;

      if (isFamily) {
        if (!isFossilNode && total === 0) return null;
        return {
          taxonId: node.taxonId,
          name: node.name,
          englishName: node.englishName ?? null,
          asset: node.asset ?? null,
          picture: node.picture ?? null,
          rank: node.rank,
          isFamily: true,
          isFossilOnly:
            isFossilNode || (nodeCounts.countExtant === 0 && nodeCounts.countExtinct === 0),
          ...nodeCounts,
          children: [],
        };
      }

      const children = (this.childrenByParent.get(id) ?? [])
        .map((childId) => buildNode(childId))
        .filter((child): child is TaxonMenuNode => child !== null);

      if (children.length === 0) return null;

      return {
        taxonId: node.taxonId,
        name: node.name,
        englishName: node.englishName ?? null,
        asset: node.asset ?? null,
        picture: node.picture ?? null,
        rank: node.rank,
        isFamily: false,
        isFossilOnly:
          isFossilNode || (nodeCounts.countExtant === 0 && nodeCounts.countExtinct === 0),
        ...nodeCounts,
        children,
      };
    };

    return (this.childrenByParent.get(menuRootId) ?? [])
      .map((childId) => buildNode(childId))
      .filter((child): child is TaxonMenuNode => child !== null);
  }

  private buildVisibleMenuTree(): TaxonMenuNode[] {
    this.revision();
    const collapse = (node: TaxonMenuNode): TaxonMenuNode => {
      let current = node;
      const visited = new Set<string>();
      while (
        current.children.length === 1 &&
        !isAlwaysVisibleRank(current.rank) &&
        !visited.has(current.taxonId)
      ) {
        visited.add(current.taxonId);
        current = current.children[0];
      }
      return { ...current, children: current.children.map(collapse) };
    };

    return this.menuTree().map(collapse);
  }

  private touch(): void {
    this.revision.update((value) => value + 1);
  }
}
