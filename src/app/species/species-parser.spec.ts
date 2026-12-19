import { SheetCell } from './species';
import { parseSpeciesSheet } from './species-parser';

const HEADER = Array<SheetCell>(33).fill('');

interface RowOptions {
  rank?: string;
  parent?: string;
  name?: string;
  rangeDescription?: string;
  cretaceous?: SheetCell;
}

function row(options: RowOptions = {}): SheetCell[] {
  const result = Array<SheetCell>(33).fill('');
  result[0] = options.rank ?? '';
  result[2] = options.parent ?? '';
  result[3] = options.name ?? '';
  result[17] = options.cretaceous ?? '';
  result[27] = options.rangeDescription ?? '';
  return result;
}

function parse(...rows: SheetCell[][]) {
  return parseSpeciesSheet([HEADER, ...rows]);
}

describe('parseSpeciesSheet', () => {
  it('links children before parents and normalizes names', () => {
    const result = parse(
      row({ rank: 'species', parent: ' Genus ', name: ' Genus   species ' }),
      row({ rank: 'genus', parent: 'Aves', name: 'Genus' }),
    );

    expect(result.issues).toEqual([]);
    const genus = result.root.children?.[0];
    expect(genus?.name).toBe('Genus');
    expect(genus?.children?.[0].name).toBe('Genus species');
  });

  it('keeps an unresolved node under Aves and reports the issue', () => {
    const result = parse(row({ rank: 'species', parent: 'Missing', name: 'Orphan' }));

    expect(result.root.children?.length).toBe(1);
    expect(result.root.children?.[0].parent).toBe('Aves');
    expect(result.issues.some((issue) => issue.code === 'missing-parent' && issue.row === 2)).toBe(true);
  });

  it('skips rows without a name and reports them', () => {
    const result = parse(
      row({ rank: 'species', parent: 'Aves', name: ' ' }),
      row({ rank: 'genus', parent: 'Aves', name: 'Genus' }),
    );

    expect(result.root.children?.map((node) => node.name)).toEqual(['Genus']);
    expect(result.issues.some((issue) => issue.code === 'missing-name' && issue.row === 2)).toBe(true);
  });

  it('preserves duplicate child nodes instead of overwriting them', () => {
    const result = parse(
      row({ rank: 'genus', parent: 'Aves', name: 'Genus' }),
      row({ rank: 'species', parent: 'Genus', name: 'Genus species' }),
      row({ rank: 'species', parent: 'Genus', name: 'Genus species' }),
    );

    expect(result.root.children?.[0].children?.length).toBe(2);
    expect(result.issues.some((issue) => issue.code === 'duplicate-name')).toBe(true);
  });

  it('uses the root fallback for an ambiguous parent', () => {
    const result = parse(
      row({ rank: 'genus', parent: 'Aves', name: 'Duplicate' }),
      row({ rank: 'genus', parent: 'Aves', name: 'Duplicate' }),
      row({ rank: 'species', parent: 'Duplicate', name: 'Child' }),
    );

    const child = result.root.children?.find((node) => node.name === 'Child');
    expect(child?.parent).toBe('Aves');
    expect(result.issues.some((issue) => issue.code === 'ambiguous-parent')).toBe(true);
  });

  it('breaks parent cycles instead of recursing forever', () => {
    const result = parse(
      row({ rank: 'genus', parent: 'B', name: 'A' }),
      row({ rank: 'genus', parent: 'A', name: 'B' }),
    );

    expect(result.issues.some((issue) => issue.code === 'cycle')).toBe(true);
    expect(result.root.children?.length).toBeGreaterThan(0);
  });

  it('adds subspecies ranges after all parent links are available', () => {
    const result = parse(
      row({
        rank: 'ssp',
        parent: 'Genus species',
        name: 'Genus species subsp',
        rangeDescription: 'Range',
      }),
      row({ rank: 'species', parent: 'Genus', name: 'Genus species', rangeDescription: 'Own range' }),
      row({ rank: 'genus', parent: 'Aves', name: 'Genus' }),
    );

    const species = result.root.children?.[0].children?.[0];
    expect(species?.name).toBe('Genus species');
    expect(species?.rangeDescription).toBe('Own range');
    expect(species?.rangeDescriptionLines).toEqual([
      { text: 'Own range' },
      { name: 'Genus species subsp', text: 'Range' },
    ]);
  });

  it('parses boolean-like epoch cells', () => {
    const result = parse(
      row({ rank: 'species', parent: 'Aves', name: 'Species', cretaceous: 'X' }),
    );

    expect(result.root.children?.[0].cretaceous).toBe(true);
  });
});
