import { Injectable, computed, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../environments/environment';
import { Species } from '../species/species';
import { SpeciesService, type EpochFilters } from '../species/species.service';
import {
  ShardManifest,
  ShardManifestEntry,
  TaxonCardGroup,
  TaxonCardItem,
  TaxonCardItemRef,
  TaxonCounts,
  TaxonDetail,
  TaxonRow,
  TaxonShard,
  TaxonStructureNode,
  TaxonStructurePayload,
} from './taxon.models';
import { isSidebarTaxonRank, normalizeTaxonRank, taxonRankDepth } from './taxon-rank';

const ROOT_ID = 'root-aves';
const LEGACY_SHARD_ID = 'legacy';
const EPOCH_KEYS: (keyof EpochFilters['epochs'])[] = [
  'cretaceous',
  'paleocene',
  'eocene',
  'oligocene',
  'miocene',
  'pliocene',
  'pleistocene',
  'holocene',
];

@Injectable({ providedIn: 'root' })
export class TaxonStoreService {
  private readonly http = inject(HttpClient);
  private readonly legacySpecies = inject(SpeciesService);

  private readonly nodesById = new Map<string, TaxonStructureNode>();
  private readonly childrenByParent = new Map<string, string[]>();
  private readonly detailsById = new Map<string, TaxonDetail>();
  private readonly manifestByShard = new Map<string, ShardManifestEntry>();
  private readonly loadedShards = new Set<string>();
  private readonly pendingShards = new Map<string, Promise<void>>();

  private readonly revision = signal(0);
  private initialization?: Promise<void>;
  private legacyMode = false;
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
  readonly cardHeader = computed(() => this.getSummary(this.mainRootId()));
  readonly sidebarRows = computed(() => this.buildSidebarRows());
  readonly sidebarSiblingRows = computed(() => this.buildSidebarSiblingRows());
  readonly sidebarBreadcrumb = computed(() => this.buildSidebarBreadcrumb());
  readonly sidebarActiveId = computed(() => this.findSidebarTaxonId(this.activeTaxonId()));
  readonly rootSummary = computed(() => this.getSummary(this.rootId()));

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
    for (const node of this.nodesById.values()) {
      if (node.name === idOrName) return node.taxonId;
    }
    return null;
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
    const detail = this.detailsById.get(id);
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
      try {
        await this.loadCanonical();
      } catch {
        await this.loadLegacy();
      }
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
    const base = environment.taxonDataBaseUrl;
    const [structure, manifest] = await Promise.all([
      firstValueFrom(this.http.get<TaxonStructurePayload>(`${base}structure.json`)),
      firstValueFrom(this.http.get<ShardManifest>(`${base}clades/index.json`)),
    ]);

    this.nodesById.clear();
    this.childrenByParent.clear();
    this.detailsById.clear();
    this.manifestByShard.clear();
    this.loadedShards.clear();
    this.legacyMode = false;

    for (const node of structure.taxa) {
      const normalized: TaxonStructureNode = {
        ...node,
        parentId: node.parentId ?? null,
        familyId: node.familyId ?? null,
        countExtant: node.countExtant ?? 0,
        countExtinct: node.countExtinct ?? 0,
        countFossil: node.countFossil ?? 0,
      };
      this.nodesById.set(normalized.taxonId, normalized);
      if (normalized.parentId) {
        const siblings = this.childrenByParent.get(normalized.parentId) ?? [];
        siblings.push(normalized.taxonId);
        this.childrenByParent.set(normalized.parentId, siblings);
      }
    }
    for (const entry of manifest.entries) {
      const shardId = entry.shardId ?? entry.taxonId;
      if (shardId) this.manifestByShard.set(shardId, { ...entry, shardId });
    }

    this.rootId.set(structure.rootId);
    this.mainRootId.set(structure.rootId);
    this.expandedTaxonIds.set(new Set<string>());
    this.activeTaxonId.set(null);
  }

  private async loadLegacy(): Promise<void> {
    const root = await firstValueFrom(this.legacySpecies.getSpeciesByMain('Aves'));
    if (!root) throw new Error('The legacy taxon tree is empty');

    this.nodesById.clear();
    this.childrenByParent.clear();
    this.detailsById.clear();
    this.manifestByShard.clear();
    this.loadedShards.clear();
    this.legacyMode = true;
    let nextId = 0;

    const visit = (species: Species, parentId: string | null): string => {
      const id = parentId === null ? ROOT_ID : `legacy-${nextId++}`;
      const node: TaxonStructureNode = {
        taxonId: id,
        parentId,
        rank: species.rank,
        name: species.name,
        shardId: LEGACY_SHARD_ID,
        familyId: null,
        category: species.category,
        epochMask: EPOCH_KEYS.reduce(
          (mask, epoch) => mask | (species[epoch] ? 1 << EPOCH_KEYS.indexOf(epoch) : 0),
          0,
        ),
        countExtant: species.countExtant ?? 0,
        countExtinct: species.countExtinct ?? 0,
        countFossil: species.countFossil ?? 0,
      };
      this.nodesById.set(id, node);
      if (parentId) {
        const siblings = this.childrenByParent.get(parentId) ?? [];
        siblings.push(id);
        this.childrenByParent.set(parentId, siblings);
      }
      const { children: _children, ...detail } = species;
      this.detailsById.set(id, { ...detail, taxonId: id });
      for (const child of species.children ?? []) visit(child, id);
      return id;
    };
    visit(root, null);

    for (const node of this.nodesById.values()) {
      let current: TaxonStructureNode | undefined = node;
      const visited = new Set<string>();
      while (current && !visited.has(current.taxonId)) {
        visited.add(current.taxonId);
        if (normalizeTaxonRank(current.rank) === 'family') {
          node.familyId = current.taxonId;
          break;
        }
        current = current.parentId ? this.nodesById.get(current.parentId) : undefined;
      }
    }

    this.manifestByShard.set(LEGACY_SHARD_ID, {
      shardId: LEGACY_SHARD_ID,
      file: '',
      taxonCount: this.nodesById.size,
    });
    this.loadedShards.add(LEGACY_SHARD_ID);
    this.rootId.set(ROOT_ID);
    this.mainRootId.set(ROOT_ID);
    this.expandedTaxonIds.set(new Set<string>());
    this.activeTaxonId.set(null);
  }

  private async ensureShardsForTaxa(taxonIds: string[]): Promise<void> {
    const missingShardIds = new Set<string>();
    for (const id of taxonIds) {
      const node = this.nodesById.get(id);
      if (node && !this.detailsById.has(id)) missingShardIds.add(node.shardId);
    }
    await Promise.all([...missingShardIds].map((shardId) => this.ensureShard(shardId)));
  }

  private ensureShard(shardId: string): Promise<void> {
    if (this.loadedShards.has(shardId) || this.legacyMode) return Promise.resolve();
    const pending = this.pendingShards.get(shardId);
    if (pending) return pending;

    const entry = this.manifestByShard.get(shardId);
    if (!entry) return Promise.reject(new Error(`Unknown shard: ${shardId}`));

    const request = firstValueFrom(
      this.http.get<TaxonShard>(
        `${environment.taxonDataBaseUrl}clades/${entry.file}`,
      ),
    )
      .then((shard) => {
        for (const detail of shard.taxa) {
          if (detail.taxonId) this.detailsById.set(detail.taxonId, detail);
        }
        this.loadedShards.add(shardId);
        this.touch();
      })
      .finally(() => this.pendingShards.delete(shardId));
    this.pendingShards.set(shardId, request);
    return request;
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
        detail: this.detailsById.get(id),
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
    return (this.childrenByParent.get(selectedId) ?? [])
      .map((childId) => this.nodesById.get(childId))
      .filter((node): node is TaxonStructureNode =>
        node !== undefined && this.includes(node, filters) && isSidebarTaxonRank(node.rank),
      )
      .map((node) => this.makeSidebarRow(node, filters, counts));
  }

  private buildSidebarSiblingRows(): TaxonRow[] {
    this.revision();
    const activeId = this.activeTaxonId();
    if (!activeId) return [];
    const selectedId = this.findSidebarTaxonId(activeId);
    if (!selectedId) return [];
    const selected = this.nodesById.get(selectedId);
    const siblingIds = selected?.parentId
      ? (this.childrenByParent.get(selected.parentId) ?? [])
      : [selectedId];

    const filters = this.filters();
    const counts = filters ? this.computeCounts(filters) : null;
    return siblingIds
      .map((id) => this.nodesById.get(id))
      .filter((node): node is TaxonStructureNode =>
        node !== undefined && this.includes(node, filters) && isSidebarTaxonRank(node.rank),
      )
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
      detail: this.detailsById.get(node.taxonId),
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

  private touch(): void {
    this.revision.update((value) => value + 1);
  }
}
