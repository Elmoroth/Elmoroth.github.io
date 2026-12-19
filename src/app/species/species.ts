export type SheetCell = string | number | boolean | null | undefined;

export interface RangeDescriptionLine {
  name?: string;
  text: string;
}

export interface Species {
  rank: string;
  parent?: string;
  name: string;
  genus?: string;
  species?: string;
  englishName?: string;
  nederlands?: string;
  category?: string;

  // Geological Epoch Flags
  cretaceous?: boolean;
  paleocene?: boolean;
  eocene?: boolean;
  oligocene?: boolean;
  miocene?: boolean;
  pliocene?: boolean;
  pleistocene?: boolean;
  holocene?: boolean;

  authority?: string;
  notes?: string;
  rangeShort?: string;
  rangeDescription?: string;
  rangeDescriptionLines?: RangeDescriptionLine[];
  picture?: string;
  asset?: string;
  ebirdCode?: string;
  children?: Species[];
  countExtant?: number;
  countExtinct?: number;
  countFossil?: number;
}

export interface Clade {
  name: string;
  rank: string;
}

export interface GoogleSheetResult {
  range: string;
  majorDimension: string;
  values: SheetCell[][];
}
