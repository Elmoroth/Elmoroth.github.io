import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { environment } from '../../environments/environment';
import { SheetCell, Species } from './species';
import { EpochFilters, SpeciesService } from './species.service';

const HEADER = Array<SheetCell>(33).fill('');

function row(options: {
  rank: string;
  parent: string;
  name: string;
  category?: string;
  cretaceous?: SheetCell;
}): SheetCell[] {
  const result = Array<SheetCell>(33).fill('');
  result[0] = options.rank;
  result[2] = options.parent;
  result[3] = options.name;
  result[16] = options.category ?? '';
  result[17] = options.cretaceous ?? '';
  return result;
}

function filters(showFossils: boolean): EpochFilters {
  return {
    showFossils,
    epochs: {
      cretaceous: true,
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

describe('SpeciesService', () => {
  let service: SpeciesService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        SpeciesService,
      ],
    });
    service = TestBed.inject(SpeciesService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  function flushSpecies(...rows: SheetCell[][]): void {
    httpMock.expectOne(environment.speciesApiUrl).flush({
      range: '',
      majorDimension: 'ROWS',
      values: [HEADER, ...rows],
    });
  }

  it('returns null when a directly requested fossil is filtered out', () => {
    let result: Species | null | undefined;
    service.getSpeciesByMain('Fossil', filters(false)).subscribe((value) => (result = value));

    flushSpecies(
      row({ rank: 'species', parent: 'Aves', name: 'Fossil', category: 'FO', cretaceous: 'X' }),
    );

    expect(result).toBeNull();
  });

  it('returns the fossil when fossils and its epoch are enabled', () => {
    let result: Species | null | undefined;
    service.getSpeciesByMain('Fossil', filters(true)).subscribe((value) => (result = value));

    flushSpecies(
      row({ rank: 'species', parent: 'Aves', name: 'Fossil', category: 'FO', cretaceous: 'X' }),
    );

    expect(result?.name).toBe('Fossil');
    expect(result?.countFossil).toBe(1);
  });
});
