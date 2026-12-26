import { Injectable, computed, signal } from '@angular/core';
import {
  DEFAULT_EPOCH_FILTERS,
  EPOCH_KEYS,
  type EpochFilters,
  type EpochKey,
} from './taxon.models';

@Injectable({ providedIn: 'root' })
export class TaxonFilterService {
  readonly showFossils = signal(DEFAULT_EPOCH_FILTERS.showFossils);
  readonly epochFilters = signal<EpochFilters['epochs']>({
    ...DEFAULT_EPOCH_FILTERS.epochs,
  });

  readonly activeFilters = computed<EpochFilters>(() => ({
    showFossils: this.showFossils(),
    epochs: this.epochFilters(),
  }));

  toggleFossils(): void {
    this.showFossils.update((show) => !show);
  }

  toggleEpoch(epoch: EpochKey): void {
    this.epochFilters.update((state) => ({
      ...state,
      [epoch]: !state[epoch],
    }));
  }

  selectAllEpochs(selected: boolean): void {
    this.epochFilters.set(
      EPOCH_KEYS.reduce((state, epoch) => {
        state[epoch] = selected;
        return state;
      }, {} as EpochFilters['epochs']),
    );
  }
}
