import { isSidebarTaxonRank } from './taxon-rank';

describe('taxon rank sidebar rules', () => {
  it('allows generic clades and subtribe but stops at genus', () => {
    expect(isSidebarTaxonRank('Clade')).toBeTrue();
    expect(isSidebarTaxonRank('Subtribe')).toBeTrue();
    expect(isSidebarTaxonRank('Genus')).toBeFalse();
    expect(isSidebarTaxonRank('Species')).toBeFalse();
  });
});
