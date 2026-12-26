import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { environment } from '../../environments/environment';
import {
  TaxonRow,
  TaxonStructureNode,
  TaxonStructurePayload,
  type EpochFilters,
} from './taxon.models';
import { TaxonStoreService } from './taxon-store.service';

const BASE = environment.taxonDataBaseUrl;

function node(
  taxonId: string,
  parentId: string | null,
  rank: string,
  name: string,
  shardId: string,
  extra: Partial<TaxonStructureNode> = {},
): TaxonStructureNode {
  return {
    taxonId,
    parentId,
    rank,
    name,
    shardId,
    familyId: null,
    countExtant: 0,
    countExtinct: 0,
    countFossil: 0,
    ...extra,
  };
}

const STRUCTURE: TaxonStructurePayload = {
  version: 1,
  rootId: 'root-aves',
  taxa: [
    node('root-aves', null, 'Class', 'Aves', 'root-aves', { countExtant: 1, countFossil: 1 }),
    node('order-1', 'root-aves', 'Order', 'Order A', 'order-1', { countExtant: 1, countFossil: 1 }),
    node('family-1', 'order-1', 'Family', 'Family A', 'family-1', { countExtant: 1, countFossil: 1 }),
    node('subtribe-1', 'family-1', 'Subtribe', 'Subtribe A', 'subtribe-1', { countExtant: 1, countFossil: 1 }),
    node('genus-1', 'subtribe-1', 'Genus', 'Genus A', 'genus-1', { countExtant: 1, countFossil: 1 }),
    node('species-1', 'genus-1', 'species', 'Species A', 'genus-1', {
      category: 'LC',
      epochMask: 0,
      countExtant: 1,
    }),
    node('species-2', 'genus-1', 'species', 'Species B', 'genus-1', {
      category: 'FO',
      epochMask: 1,
      countFossil: 1,
    }),
  ],
};

const MANIFEST = {
  version: 1,
  entries: ['root-aves', 'order-1', 'family-1', 'subtribe-1', 'genus-1'].map((id) => ({
    shardId: id,
    file: `${id}.json`,
    taxonCount: 1,
  })),
};

describe('TaxonStoreService', () => {
  let service: TaxonStoreService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        TaxonStoreService,
      ],
    });
    service = TestBed.inject(TaxonStoreService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  async function initializeCanonical(
    structure: TaxonStructurePayload = STRUCTURE,
    manifest: typeof MANIFEST = MANIFEST,
  ): Promise<void> {
    const initialization = service.initialize();
    httpMock.expectOne(`${BASE}structure.json`).flush(structure);
    httpMock.expectOne(`${BASE}clades/index.json`).flush(manifest);
    await initialization;
  }

  function filters(showFossils: boolean, cretaceous = false): EpochFilters {
    return {
      showFossils,
      epochs: {
        cretaceous,
        paleocene: false,
        eocene: false,
        oligocene: false,
        miocene: false,
        pliocene: false,
        pleistocene: false,
        holocene: false,
      },
    };
  }

  it('derives a sidebar capped at subtribe from the active genus', async () => {
    await initializeCanonical();
    expect(service.rootSummary()?.name).toBe('Aves');
    service.setActiveTaxon('genus-1');

    expect(service.sidebarActiveId()).toBe('subtribe-1');
    expect(service.sidebarRows()).toEqual([]);
    expect(service.sidebarBreadcrumb().map((node) => node.name)).toEqual([
      'Aves',
      'Order A',
      'Family A',
    ]);
    expect(service.sidebarSiblingRows().map((row) => row.node.name)).toEqual(['Subtribe A']);
  });

  it('shows direct child clades in the sidebar without passing subtribe', async () => {
    await initializeCanonical();
    service.setActiveTaxon('family-1');

    expect(service.sidebarRows().map((row) => row.node.name)).toEqual(['Subtribe A']);
    expect(service.sidebarBreadcrumb().map((node) => node.name)).toEqual(['Aves', 'Order A']);
    expect(service.sidebarSiblingRows().map((row) => row.node.name)).toEqual(['Family A']);

    service.setActiveTaxon('subtribe-1');
    expect(service.sidebarRows()).toEqual([]);
    expect(service.sidebarRows().some((row) => row.node.name === 'Genus A')).toBeFalse();
  });

  it('deduplicates concurrent requests for the same shard', async () => {
    await initializeCanonical();
    const taxon = service.getNode('genus-1')!;
    const row: TaxonRow = {
      node: taxon,
      depth: 0,
      hasChildren: false,
      expanded: false,
      countExtant: 1,
      countExtinct: 0,
      countFossil: 1,
    };

    const first = service.ensureRowsLoaded([row]);
    const second = service.ensureRowsLoaded([row]);
    const request = httpMock.expectOne(`${BASE}clades/genus-1.json`);
    request.flush({
      version: 1,
      rootId: 'genus-1',
      taxa: [{ taxonId: 'genus-1', rank: 'genus', name: 'Genus A' }],
    });
    await Promise.all([first, second]);

    expect(service.getSummary('genus-1')?.name).toBe('Genus A');
  });

  it('builds hierarchical card items on demand and applies filters', async () => {
    await initializeCanonical();
    service.setMainRoot('root-aves');

    expect(
      service.cardItems().map((item) => ({
        taxonId: item.taxonId,
        kind: item.kind,
        depth: item.depth,
      })),
    ).toEqual([
      { taxonId: 'order-1', kind: 'clade', depth: 1 },
      { taxonId: 'family-1', kind: 'clade', depth: 2 },
      { taxonId: 'subtribe-1', kind: 'clade', depth: 3 },
      { taxonId: 'genus-1', kind: 'genus', depth: 4 },
    ]);
    const group = service.getCardGroup('genus-1');
    expect(group?.genus.children?.map((species) => species.name)).toEqual([
      'Species A',
      'Species B',
    ]);
    expect(group?.taxonIds).toEqual(['genus-1', 'species-1', 'species-2']);

    service.setFilters(filters(false));
    expect(service.getCardGroup('genus-1')?.genus.children?.map((species) => species.name)).toEqual([
      'Species A',
    ]);
  });

  it('continues card items into following sibling clades', async () => {
    const scopedStructure: TaxonStructurePayload = {
      ...STRUCTURE,
      taxa: [
        ...STRUCTURE.taxa,
        node('order-2', 'root-aves', 'Order', 'Order B', 'order-2'),
        node('genus-2', 'order-2', 'Genus', 'Genus B', 'genus-2'),
      ],
    };
    const scopedManifest: typeof MANIFEST = {
      version: 1,
      entries: [
        ...MANIFEST.entries,
        { shardId: 'order-2', file: 'order-2.json', taxonCount: 1 },
        { shardId: 'genus-2', file: 'genus-2.json', taxonCount: 1 },
      ],
    };
    await initializeCanonical(scopedStructure, scopedManifest);
    service.setMainRoot('order-1');

    expect(service.cardItems().slice(-2)).toEqual([
      { taxonId: 'order-2', kind: 'clade', depth: 0 },
      { taxonId: 'genus-2', kind: 'genus', depth: 1 },
    ]);
    expect(service.mainRows().at(-1)?.node.taxonId).toBe('order-2');

    service.setActiveTaxon('order-1');
    expect(service.sidebarRows().map((row) => row.node.name)).toEqual(['Family A']);
    expect(service.sidebarSiblingRows().map((row) => row.node.name)).toEqual(['Order A', 'Order B']);
    expect(service.sidebarBreadcrumb().map((node) => node.name)).toEqual(['Aves']);

    service.setMainRoot('subtribe-1');
    expect(service.cardItems().slice(-2)).toEqual([
      { taxonId: 'order-2', kind: 'clade', depth: 0 },
      { taxonId: 'genus-2', kind: 'genus', depth: 1 },
    ]);
    expect(service.mainRows().at(-1)?.node.taxonId).toBe('order-2');
  });

  it('uses structure metadata for fossil filtering and counts', async () => {
    await initializeCanonical();
    service.setMainRoot('genus-1');
    service.setFilters(filters(false));

    expect(service.mainRows().map((row) => row.node.name)).toEqual(['Genus A', 'Species A']);
    expect(service.countsFor('genus-1').countFossil).toBe(0);

    service.setFilters(filters(true, true));
    expect(service.mainRows().map((row) => row.node.name)).toEqual([
      'Genus A',
      'Species A',
      'Species B',
    ]);
    expect(service.countsFor('genus-1').countFossil).toBe(1);
  });

  it('resolves taxon names through the index', async () => {
    await initializeCanonical();

    expect(service.resolveTaxonId('Genus A')).toBe('genus-1');
    expect(service.resolveTaxonId('Unknown taxon')).toBeNull();
  });

  it('rejects duplicate canonical taxon IDs', async () => {
    const duplicateStructure: TaxonStructurePayload = {
      ...STRUCTURE,
      taxa: [...STRUCTURE.taxa, STRUCTURE.taxa[1]],
    };
    const initialization = service.initialize();
    httpMock.expectOne(`${BASE}clades/index.json`).flush(MANIFEST);
    httpMock.expectOne(`${BASE}structure.json`).flush(duplicateStructure);

    await expectAsync(initialization).toBeRejectedWithError(/Duplicate taxonId/);
  });

  it('builds a canonical menu tree down to family and filters fossil clades', async () => {
    const menuStructure: TaxonStructurePayload = {
      version: 1,
      rootId: 'root-aves',
      taxa: [
        node('root-aves', null, 'Class', 'Aves', 'root-aves', { countExtant: 1, countFossil: 1 }),
        node('order-live', 'root-aves', 'Order', 'Live Order', 'order-live', { countExtant: 1 }),
        node('family-live', 'order-live', 'Family', 'Live Family', 'family-live', { countExtant: 1 }),
        node('subfamily-live', 'family-live', 'Subfamily', 'Ignored Subfamily', 'family-live', {
          countExtant: 1,
        }),
        node('species-live', 'subfamily-live', 'species', 'Live Species', 'family-live', {
          category: 'LC',
          countExtant: 1,
        }),
        node('order-fossil', 'root-aves', 'Order', 'Fossil Order', 'order-fossil', {
          countFossil: 1,
        }),
        node('family-fossil', 'order-fossil', 'Family', 'Fossil Family', 'family-fossil', {
          category: 'FO',
          epochMask: 1,
          countFossil: 1,
        }),
        node('species-fossil', 'family-fossil', 'species', 'Fossil Species', 'family-fossil', {
          category: 'FO',
          epochMask: 1,
          countFossil: 1,
        }),
      ],
    };
    const menuManifest: typeof MANIFEST = {
      version: 1,
      entries: ['root-aves', 'order-live', 'family-live', 'order-fossil', 'family-fossil'].map(
        (id) => ({ shardId: id, file: `${id}.json`, taxonCount: 1 }),
      ),
    };
    await initializeCanonical(menuStructure, menuManifest);

    expect(service.menuTree().map((item) => item.name)).toEqual(['Live Order', 'Fossil Order']);
    expect(service.menuTree()[0].children[0].name).toBe('Live Family');
    expect(service.menuTree()[0].children[0].children).toEqual([]);

    service.setFilters(filters(false));
    expect(service.menuTree().map((item) => item.name)).toEqual(['Live Order']);

    service.setFilters(filters(true, false));
    expect(service.menuTree().map((item) => item.name)).toEqual(['Live Order']);

    service.setFilters(filters(true, true));
    expect(service.menuTree().map((item) => item.name)).toEqual(['Live Order', 'Fossil Order']);
    expect(service.menuTree()[1].isFossilOnly).toBeTrue();
  });

  it('starts the menu tree at Neornithes when present', async () => {
    const neornithesStructure: TaxonStructurePayload = {
      version: 1,
      rootId: 'root-aves',
      taxa: [
        node('root-aves', null, 'Class', 'Aves', 'root-aves', { countExtant: 2 }),
        node('stem', 'root-aves', 'Clade', 'Ornithothoraces', 'stem', { countExtant: 2 }),
        node('neornithes', 'stem', 'Clade', 'Neornithes', 'neornithes', { countExtant: 2 }),
        node('paleo', 'neornithes', 'Superorder', 'Paleognathae', 'paleo', { countExtant: 1 }),
        node('fam-p', 'paleo', 'Family', 'Struthionidae', 'fam-p', { countExtant: 1 }),
        node('neo', 'neornithes', 'Superorder', 'Neognathae', 'neo', { countExtant: 1 }),
        node('fam-n', 'neo', 'Family', 'Anatidae', 'fam-n', { countExtant: 1 }),
      ],
    };
    const neornithesManifest: typeof MANIFEST = {
      version: 1,
      entries: ['root-aves', 'stem', 'neornithes', 'paleo', 'fam-p', 'neo', 'fam-n'].map(
        (id) => ({ shardId: id, file: `${id}.json`, taxonCount: 1 }),
      ),
    };
    await initializeCanonical(neornithesStructure, neornithesManifest);

    expect(service.menuTree().map((item) => item.name)).toEqual(['Paleognathae', 'Neognathae']);
  });

  it('hides single-child parents in the visible menu tree but keeps orders and families', async () => {
    const structure: TaxonStructurePayload = {
      version: 1,
      rootId: 'root-aves',
      taxa: [
        node('root-aves', null, 'Class', 'Aves', 'root-aves'),
        node('order-branch', 'root-aves', 'Order', 'Branching Order', 'order-branch'),
        node('family-a', 'order-branch', 'Family', 'Family A', 'family-a', { countExtant: 1 }),
        node('family-b', 'order-branch', 'Family', 'Family B', 'family-b', { countExtant: 1 }),
        node('clade-chain', 'root-aves', 'Clade', 'Single Clade', 'clade-chain'),
        node('order-chain', 'clade-chain', 'Order', 'Single Order', 'order-chain'),
        node('family-c', 'order-chain', 'Family', 'Family C', 'family-c', { countExtant: 1 }),
      ],
    };
    await initializeCanonical(structure, { version: 1, entries: [] });

    expect(service.menuTree().map((item) => item.name)).toEqual([
      'Branching Order',
      'Single Clade',
    ]);
    expect(service.visibleMenuTree().map((item) => item.name)).toEqual([
      'Branching Order',
      'Single Order',
    ]);
    expect(service.visibleMenuTree()[0].children.map((item) => item.name)).toEqual([
      'Family A',
      'Family B',
    ]);
    expect(service.visibleMenuTree()[1].children.map((item) => item.name)).toEqual([
      'Family C',
    ]);
  });

  it('hides single-child parents in the visible sidebar but keeps orders and families', async () => {
    const structure: TaxonStructurePayload = {
      version: 1,
      rootId: 'root-aves',
      taxa: [
        node('root-aves', null, 'Class', 'Aves', 'root-aves'),
        node('order-branch', 'root-aves', 'Order', 'Branching Order', 'order-branch'),
        node('family-a', 'order-branch', 'Family', 'Family A', 'family-a'),
        node('subtribe-a', 'family-a', 'Subtribe', 'Subtribe A', 'subtribe-a'),
        node('family-b', 'order-branch', 'Family', 'Family B', 'family-b'),
        node('subtribe-b', 'family-b', 'Subtribe', 'Subtribe B', 'subtribe-b'),
        node('clade-chain', 'root-aves', 'Clade', 'Single Clade', 'clade-chain'),
        node('order-chain', 'clade-chain', 'Order', 'Single Order', 'order-chain'),
        node('family-c', 'order-chain', 'Family', 'Family C', 'family-c'),
        node('subtribe-c', 'family-c', 'Subtribe', 'Subtribe C', 'subtribe-c'),
      ],
    };
    await initializeCanonical(structure, { version: 1, entries: [] });

    service.setActiveTaxon('family-a');
    expect(service.sidebarVisibleId()).toBe('family-a');
    expect(service.sidebarVisibleSiblingRows().map((row) => row.node.name)).toEqual([
      'Family A',
      'Family B',
    ]);
    expect(service.sidebarVisibleRows().map((row) => row.node.name)).toEqual(['Subtribe A']);

    service.setActiveTaxon('order-branch');
    expect(service.sidebarVisibleId()).toBe('order-branch');
    expect(service.sidebarVisibleRows().map((row) => row.node.name)).toEqual([
      'Family A',
      'Family B',
    ]);
    expect(service.sidebarVisibleSiblingRows().map((row) => row.node.name)).toEqual([
      'Branching Order',
      'Single Order',
    ]);
  });

  it('reports canonical load errors without using the legacy sheet', async () => {
    const initialization = service.initialize();
    httpMock.expectOne(`${BASE}clades/index.json`).flush(MANIFEST);
    httpMock.expectOne(`${BASE}structure.json`).error(new ProgressEvent('error'));

    await expectAsync(initialization).toBeRejected();

    expect(service.error()).not.toBeNull();
    httpMock.expectNone(environment.speciesApiUrl);
  });
});
