import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { TaxonMenuNode } from '../taxon/taxon.models';
import { TaxonStoreService } from '../taxon/taxon-store.service';
import { BigmenuComponent } from './bigmenu.component';
import { BigmenuService } from './bigmenu.service';

function menuNode(taxonId: string, children: TaxonMenuNode[] = []): TaxonMenuNode {
  return {
    taxonId,
    name: taxonId,
    rank: 'Clade',
    isFamily: false,
    isFossilOnly: false,
    countExtant: 0,
    countExtinct: 0,
    countFossil: 0,
    children,
  };
}

describe('BigmenuComponent', () => {
  it('marks only higher-level transitions to a non-expandable next row', () => {
    const tree = [
      menuNode('Pelecaniformes', [
        menuNode('Pelecanoidea', [
          menuNode('Balaenicipitidae'),
          menuNode('Scopidae'),
          menuNode('Pelecanidae'),
        ]),
        menuNode('Ardeidae'),
      ]),
      menuNode('ExpandableRoot', [
        menuNode('Leaf', [
          menuNode('DeepLeaf'),
        ]),
      ]),
    ];

    TestBed.configureTestingModule({
      imports: [BigmenuComponent],
      providers: [
        provideRouter([]),
        BigmenuService,
        {
          provide: TaxonStoreService,
          useValue: {
            loading: signal(false),
            error: signal(null),
            menuTree: signal(tree),
            visibleMenuTree: signal(tree),
          },
        },
      ],
    });

    const component = TestBed.createComponent(BigmenuComponent).componentInstance;
    const rows = component.treeRows();

    expect(
      rows.map((row) => ({
        taxonId: row.node.taxonId,
        depth: row.depth,
        cladeEndBefore: row.cladeEndBefore,
      })),
    ).toEqual([
      { taxonId: 'Pelecaniformes', depth: 0, cladeEndBefore: false },
      { taxonId: 'Pelecanoidea', depth: 1, cladeEndBefore: false },
      { taxonId: 'Balaenicipitidae', depth: 2, cladeEndBefore: false },
      { taxonId: 'Scopidae', depth: 2, cladeEndBefore: false },
      { taxonId: 'Pelecanidae', depth: 2, cladeEndBefore: false },
      { taxonId: 'Ardeidae', depth: 1, cladeEndBefore: true },
      { taxonId: 'ExpandableRoot', depth: 0, cladeEndBefore: false },
      { taxonId: 'Leaf', depth: 1, cladeEndBefore: false },
      { taxonId: 'DeepLeaf', depth: 2, cladeEndBefore: false },
    ]);

    const ardeidae = rows.find((row) => row.node.taxonId === 'Ardeidae');
    expect(ardeidae?.cladeEndDepth).toBe(2);
    expect(ardeidae?.cladeEndPreviousId).toBe('Pelecanidae');
    expect(ardeidae?.cladeEndNodes.map((node) => node.taxonId)).toEqual([
      'Pelecanidae',
      'Pelecanoidea',
      'Balaenicipitidae',
      'Scopidae',
    ]);
  });
});
