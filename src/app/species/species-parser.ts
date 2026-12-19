import { SheetCell, Species } from './species';

export const SPECIES_ROOT_NAME = 'Aves';

const COL = {
  RANK: 0,
  PARENT: 2,
  NAME: 3,
  GENUS: 10,
  SPECIES: 12,
  ENGLISH_NAME: 14,
  DUTCH_NAME: 15,
  CATEGORY: 16,
  CRETACEOUS: 17,
  PALEOCENE: 18,
  EOCENE: 19,
  OLIGOCENE: 20,
  MIOCENE: 21,
  PLIOCENE: 22,
  PLEISTOCENE: 23,
  HOLOCENE: 24,
  NOTES: 25,
  RANGE_SHORT: 26,
  RANGE_DESCRIPTION: 27,
  PICTURE: 28,
  ASSET: 29,
  EBIRD: 30,
  AUTHORITY: 31,
  PROTONYM: 32,
} as const;

export type SpeciesParseIssueCode =
  | 'missing-name'
  | 'duplicate-name'
  | 'missing-parent'
  | 'ambiguous-parent'
  | 'self-parent'
  | 'cycle';

export interface SpeciesParseIssue {
  code: SpeciesParseIssueCode;
  row: number;
  name: string;
  parent?: string;
  message: string;
}

export interface SpeciesParseResult {
  root: Species;
  issues: SpeciesParseIssue[];
}

interface ParserNode {
  row: number;
  value: Species;
  parent?: ParserNode;
}

/**
 * Parses the Google Sheets response, including its header row.
 *
 * All nodes are created before any parent is resolved. This makes the result
 * independent of row order. Nodes with an unresolved or ambiguous parent are
 * kept as children of Aves and reported in `issues` instead of being dropped.
 */
export function parseSpeciesSheet(
  rows: readonly (readonly SheetCell[])[],
): SpeciesParseResult {
  const rootNode: ParserNode = {
    row: 1,
    value: {
      name: SPECIES_ROOT_NAME,
      rank: 'Class',
      children: [],
      countExtant: 0,
      countExtinct: 0,
      countFossil: 0,
    },
  };
  const nodes: ParserNode[] = [];
  const nodesByName = new Map<string, ParserNode[]>();
  const issues: SpeciesParseIssue[] = [];

  const addIssue = (
    code: SpeciesParseIssueCode,
    row: number,
    name: string,
    parent: string,
    message: string,
  ): void => {
    issues.push({ code, row, name, parent: parent || undefined, message });
  };

  const registerNode = (node: ParserNode): void => {
    const name = node.value.name;
    const existing = nodesByName.get(name);
    if (existing) {
      existing.push(node);
      addIssue(
        'duplicate-name',
        node.row,
        name,
        node.value.parent ?? '',
        `Duplicate species name "${name}"; parent references may be ambiguous.`,
      );
      return;
    }
    nodesByName.set(name, [node]);
  };

  registerNode(rootNode);

  // Pass 1: create every node and index it by its normalized name.
  rows.slice(1).forEach((entry, index) => {
    const row = index + 2;
    const name = cellText(entry[COL.NAME]);
    if (!name) {
      if (entry.some((cell) => cellText(cell) !== '')) {
        addIssue('missing-name', row, '', '', 'Row skipped because its name is empty.');
      }
      return;
    }

    const rangeDescription = cellText(entry[COL.RANGE_DESCRIPTION]);
    const node: ParserNode = {
      row,
      value: {
        rank: cellText(entry[COL.RANK]),
        parent: cellText(entry[COL.PARENT]),
        name,
        genus: cellText(entry[COL.GENUS]),
        species: cellText(entry[COL.SPECIES]),
        englishName: cellText(entry[COL.ENGLISH_NAME]),
        nederlands: cellText(entry[COL.DUTCH_NAME]),
        category: cellText(entry[COL.CATEGORY]),
        cretaceous: isTrueCell(entry[COL.CRETACEOUS]),
        paleocene: isTrueCell(entry[COL.PALEOCENE]),
        eocene: isTrueCell(entry[COL.EOCENE]),
        oligocene: isTrueCell(entry[COL.OLIGOCENE]),
        miocene: isTrueCell(entry[COL.MIOCENE]),
        pliocene: isTrueCell(entry[COL.PLIOCENE]),
        pleistocene: isTrueCell(entry[COL.PLEISTOCENE]),
        holocene: isTrueCell(entry[COL.HOLOCENE]),
        authority: cellText(entry[COL.AUTHORITY]),
        notes: cellText(entry[COL.NOTES]),
        rangeShort: cellText(entry[COL.RANGE_SHORT]),
        rangeDescription,
        rangeDescriptionLines: rangeDescription ? [{ text: rangeDescription }] : undefined,
        picture: cellText(entry[COL.PICTURE]),
        asset: cellText(entry[COL.ASSET]),
        ebirdCode: cellText(entry[COL.EBIRD]),
        children: [],
        countExtant: 0,
        countExtinct: 0,
        countFossil: 0,
      },
    };
    nodes.push(node);
    registerNode(node);
  });

  // Pass 2: resolve parents only after the complete name index exists.
  for (const node of nodes) {
    const parentName = node.value.parent ?? '';
    let parent = rootNode;

    if (parentName) {
      const candidates = (nodesByName.get(parentName) ?? []).filter(
        (candidate) => candidate !== node,
      );

      if (candidates.length === 1) {
        parent = candidates[0];
      } else if (candidates.length > 1) {
        addIssue(
          'ambiguous-parent',
          node.row,
          node.value.name,
          parentName,
          `Parent "${parentName}" matches multiple nodes; attached to Aves.`,
        );
      } else {
        const code = parentName === node.value.name ? 'self-parent' : 'missing-parent';
        addIssue(
          code,
          node.row,
          node.value.name,
          parentName,
          `Parent "${parentName}" could not be resolved; attached to Aves.`,
        );
      }
    }

    if (parent !== rootNode && wouldCreateCycle(node, parent)) {
      addIssue(
        'cycle',
        node.row,
        node.value.name,
        parentName,
        `Parent reference creates a cycle; attached to Aves.`,
      );
      parent = rootNode;
    }

    node.parent = parent;
    node.value.parent = parent.value.name;
    parent.value.children ??= [];
    parent.value.children.push(node.value);
  }

  // Range descriptions need the completed parent links to find species ancestors.
  for (const node of nodes) {
    if (node.value.rank !== 'ssp' && node.value.rank !== 'group (monotypic)') {
      continue;
    }
    const speciesNode = findSpeciesAncestor(node.parent);
    const range = node.value.rangeDescription?.trim();
    if (speciesNode && range) {
      const lines = speciesNode.value.rangeDescriptionLines ?? (
        speciesNode.value.rangeDescription
          ? [{ text: speciesNode.value.rangeDescription }]
          : []
      );
      lines.push({ name: node.value.name, text: range });
      speciesNode.value.rangeDescriptionLines = lines;
    }
  }

  return { root: rootNode.value, issues };
}

function wouldCreateCycle(node: ParserNode, parent: ParserNode): boolean {
  const visited = new Set<ParserNode>();
  let current: ParserNode | undefined = parent;

  while (current) {
    if (current === node || visited.has(current)) {
      return true;
    }
    visited.add(current);
    current = current.parent;
  }
  return false;
}

function findSpeciesAncestor(node: ParserNode | undefined): ParserNode | undefined {
  const visited = new Set<ParserNode>();
  let current = node;

  while (current && !visited.has(current)) {
    if (current.value.rank === 'species') {
      return current;
    }
    visited.add(current);
    current = current.parent;
  }
  return undefined;
}

function cellText(value: SheetCell): string {
  return value == null ? '' : String(value).trim().replace(/\s+/g, ' ');
}

function isTrueCell(value: SheetCell): boolean {
  if (typeof value === 'boolean') {
    return value;
  }
  if (typeof value === 'string') {
    const clean = value.trim().toUpperCase();
    return clean === 'TRUE' || clean === '1' || clean === 'X';
  }
  if (typeof value === 'number') {
    return value === 1;
  }
  return false;
}
