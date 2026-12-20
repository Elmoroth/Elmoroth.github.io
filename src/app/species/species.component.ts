import { TitleCasePipe } from '@angular/common';
import {
  Component,
  OnDestroy,
  OnInit,
  ViewChild,
  computed,
  effect,
  inject,
  signal,
} from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { Subscription } from 'rxjs';
import { TaxonStoreService } from '../taxon/taxon-store.service';
import {
  TaxonVisibleRange,
  VirtualTaxonListComponent,
} from '../taxon/virtual-taxon-list.component';
import { TaxonSidebarComponent } from '../taxon/taxon-sidebar.component';
import { TaxonCardListComponent } from '../taxon/taxon-card-list.component';
import { TaxonCardItem } from '../taxon/taxon.models';
import { SpeciesblockComponent } from '../speciesblock/speciesblock.component';
import { EpochFilters } from './species.service';

export type EpochKey = keyof EpochFilters['epochs'];
export type TaxonViewMode = 'cards' | 'list';

export const EPOCH_KEYS: EpochKey[] = [
  'cretaceous',
  'paleocene',
  'eocene',
  'oligocene',
  'miocene',
  'pliocene',
  'pleistocene',
  'holocene',
];

@Component({
  selector: 'app-species',
  standalone: true,
  imports: [
    TitleCasePipe,
    VirtualTaxonListComponent,
    TaxonSidebarComponent,
    TaxonCardListComponent,
    SpeciesblockComponent,
  ],
  templateUrl: './species.component.html',
  styleUrl: './species.component.css',
})
export class SpeciesComponent implements OnInit, OnDestroy {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private routeSubscription?: Subscription;

  readonly store = inject(TaxonStoreService);
  @ViewChild(VirtualTaxonListComponent) private virtualList?: VirtualTaxonListComponent;
  @ViewChild(TaxonCardListComponent) private cardList?: TaxonCardListComponent;

  readonly epochKeys = EPOCH_KEYS;
  readonly viewMode = signal<TaxonViewMode>('cards');
  readonly showTreeSidebar = signal(true);
  readonly showFossils = signal(true);
  readonly showEpochMenu = signal(false);
  readonly loadError = signal<string | null>(null);

  readonly epochFilters = signal<EpochFilters['epochs']>({
    cretaceous: false,
    paleocene: false,
    eocene: false,
    oligocene: false,
    miocene: false,
    pliocene: false,
    pleistocene: true,
    holocene: true,
  });

  readonly activeFilters = computed<EpochFilters>(() => ({
    showFossils: this.showFossils(),
    epochs: this.epochFilters(),
  }));
  readonly activeSpecies = computed(() => {
    const id = this.store.activeTaxonId();
    return id ? this.store.getSummary(id) : null;
  });

  constructor() {
    effect(() => this.store.setFilters(this.activeFilters()));
  }

  ngOnInit(): void {
    this.routeSubscription = this.route.paramMap.subscribe((params) => {
      const id = params.get('id');
      void this.openClade(id ?? this.store.rootId());
    });
  }

  ngOnDestroy(): void {
    this.routeSubscription?.unsubscribe();
  }

  async openClade(idOrName: string): Promise<void> {
    this.loadError.set(null);
    try {
      await this.store.initialize();
      const id = this.store.resolveTaxonId(idOrName);
      if (!id) throw new Error(`Clade with id "${idOrName}" not found`);
      this.store.setMainRoot(id);
      this.cardList?.reset();
      await this.store.expandPath(id);
      this.store.setActiveTaxon(id);
      setTimeout(() => {
        const activeId = this.store.activeTaxonId();
        if (activeId) this.virtualList?.scrollToTaxon(activeId);
      });
    } catch (error: unknown) {
      this.loadError.set(error instanceof Error ? error.message : 'Clade could not be loaded');
    }
  }

  async navigateToClade(idOrName: string): Promise<void> {
    this.loadError.set(null);
    try {
      await this.store.initialize();
      const id = this.store.resolveTaxonId(idOrName);
      if (!id) throw new Error(`Clade with id "${idOrName}" not found`);
      if (this.route.snapshot.paramMap.get('id') === id) {
        await this.openClade(id);
      } else {
        await this.router.navigate(['/clade', id]);
      }
    } catch (error: unknown) {
      this.loadError.set(error instanceof Error ? error.message : 'Clade could not be loaded');
    }
  }

  setViewMode(mode: TaxonViewMode): void {
    this.viewMode.set(mode);
  }

  onCardItemsVisible(items: TaxonCardItem[]): void {
    void this.store.ensureCardItemsLoaded(items).catch((error: unknown) => {
      this.loadError.set(error instanceof Error ? error.message : 'Shard could not be loaded');
    });
  }

  toggleTreeSidebar(): void {
    this.showTreeSidebar.update((visible) => !visible);
  }

  toggleFossils(): void {
    this.showFossils.update((show) => {
      if (show) this.showEpochMenu.set(false);
      return !show;
    });
  }

  toggleEpochMenu(): void {
    this.showEpochMenu.update((open) => !open);
  }

  toggleEpoch(epoch: EpochKey): void {
    this.epochFilters.update((state) => ({
      ...state,
      [epoch]: !state[epoch],
    }));
  }

  selectAllEpochs(selected: boolean): void {
    this.epochFilters.set(
      this.epochKeys.reduce((state, epoch) => {
        state[epoch] = selected;
        return state;
      }, {} as EpochFilters['epochs']),
    );
  }

  toggleRow(id: string): void {
    this.store.setActiveTaxon(id);
    void this.store.toggleExpanded(id).catch((error: unknown) => {
      this.loadError.set(error instanceof Error ? error.message : 'Shard could not be loaded');
    });
  }

  selectMainRow(id: string): void {
    this.store.setActiveTaxon(id);
  }

  onVisibleRange(range: TaxonVisibleRange): void {
    const rows = this.store.mainRows();
    void this.store.ensureRowsLoaded(rows.slice(range.start, range.end)).catch((error: unknown) => {
      this.loadError.set(error instanceof Error ? error.message : 'Shard could not be loaded');
    });
  }
}
