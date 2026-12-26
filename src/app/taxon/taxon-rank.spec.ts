import { isMenuTaxonRank, isSidebarTaxonRank } from './taxon-rank';

describe('taxon rank sidebar rules', () => {
  it('allows generic clades and subtribe but stops at genus', () => {
    expect(isSidebarTaxonRank('Clade')).toBeTrue();
    expect(isSidebarTaxonRank('Subtribe')).toBeTrue();
    expect(isSidebarTaxonRank('Genus')).toBeFalse();
    expect(isSidebarTaxonRank('Species')).toBeFalse();
  });

  it('allows clades down to family in the index menu', () => {
    expect(isMenuTaxonRank('Class')).toBeTrue();
    expect(isMenuTaxonRank('Superorder')).toBeTrue();
    expect(isMenuTaxonRank('Family')).toBeTrue();
    expect(isMenuTaxonRank('Subfamily')).toBeFalse();
    expect(isMenuTaxonRank('Genus')).toBeFalse();
    expect(isMenuTaxonRank('Species')).toBeFalse();
  });
});
