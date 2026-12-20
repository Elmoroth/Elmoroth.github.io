import { Injectable, signal } from '@angular/core';

export type TaxonViewMode = 'cards' | 'list';

@Injectable({ providedIn: 'root' })
export class TaxonViewService {
  readonly viewMode = signal<TaxonViewMode>('cards');

  setViewMode(mode: TaxonViewMode): void {
    this.viewMode.set(mode);
  }
}
