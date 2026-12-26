const RANK_DEPTH: Readonly<Record<string, number>> = {
  class: 0,
  clade: 1,
  superorder: 1,
  order: 2,
  suborder: 3,
  infraorder: 4,
  parvorder: 5,
  superfamily: 6,
  epifamily: 7,
  family: 8,
  subfamily: 9,
  tribe: 10,
  subtribe: 11,
  genus: 12,
  subgenus: 13,
  species: 14,
  subspecies: 15,
};

const RANK_ALIASES: Readonly<Record<string, string>> = {
  ssp: 'subspecies',
  'group (monotypic)': 'subspecies',
  'group (polytypic)': 'subspecies',
};

export function normalizeTaxonRank(rank: string | null | undefined): string {
  const normalized = (rank ?? '').trim().toLowerCase().replace(/[\s_]+/g, ' ');
  return RANK_ALIASES[normalized] ?? normalized;
}

export function taxonRankDepth(rank: string | null | undefined): number | null {
  return RANK_DEPTH[normalizeTaxonRank(rank)] ?? null;
}

/** Subtribe is the deepest rank allowed in the orientation sidebar. */
export function isSidebarTaxonRank(rank: string | null | undefined): boolean {
  const depth = taxonRankDepth(rank);
  const genusDepth = taxonRankDepth('genus');
  return depth !== null && genusDepth !== null && depth < genusDepth;
}

/** Family is the deepest rank allowed in the clade index menu. */
export function isMenuTaxonRank(rank: string | null | undefined): boolean {
  const depth = taxonRankDepth(rank);
  const familyDepth = taxonRankDepth('family');
  return depth !== null && familyDepth !== null && depth <= familyDepth;
}
