import { Species } from '../species/species';

export interface EpochFilters {
  showFossils: boolean;
  epochs: {
    cretaceous: boolean;
    paleocene: boolean;
    eocene: boolean;
    oligocene: boolean;
    miocene: boolean;
    pliocene: boolean;
    pleistocene: boolean;
    holocene: boolean;
  };
}

export type EpochKey = keyof EpochFilters['epochs'];

export const EPOCH_KEYS: readonly EpochKey[] = [
  'cretaceous',
  'paleocene',
  'eocene',
  'oligocene',
  'miocene',
  'pliocene',
  'pleistocene',
  'holocene',
];

export interface TaxonStructureNode {
  taxonId: string;
  parentId: string | null;
  rank: string;
  name: string;
  shardId: string;
  familyId: string | null;
  category?: string | null;
  epochMask?: number;
  countExtant: number;
  countExtinct: number;
  countFossil: number;
}

export interface TaxonStructurePayload {
  version: number;
  rootId: string;
  taxa: TaxonStructureNode[];
}

export interface TaxonDetail extends Partial<Species> {
  taxonId: string;
}

export interface TaxonShard {
  version: number;
  rootId: string;
  taxa: TaxonDetail[];
}

export interface ShardManifestEntry {
  taxonId?: string;
  shardId: string;
  rootId?: string;
  parentId?: string | null;
  familyId?: string | null;
  name?: string;
  rank?: string;
  file: string;
  taxonCount: number;
  bytes?: number;
}

export interface ShardManifest {
  version: number;
  entries: ShardManifestEntry[];
}

export interface TaxonCounts {
  countExtant: number;
  countExtinct: number;
  countFossil: number;
}

export interface TaxonRow extends TaxonCounts {
  node: TaxonStructureNode;
  detail?: TaxonDetail;
  depth: number;
  hasChildren: boolean;
  expanded: boolean;
}

export interface TaxonCardGroup {
  taxonId: string;
  genus: Species;
  taxonIds: string[];
}

export type TaxonCardItemKind = 'clade' | 'genus';

export interface TaxonCardItemRef {
  taxonId: string;
  kind: TaxonCardItemKind;
  depth: number;
}

export interface TaxonCardItem {
  ref: TaxonCardItemRef;
  clade?: Species;
  group?: TaxonCardGroup;
  taxonIds: string[];
}
