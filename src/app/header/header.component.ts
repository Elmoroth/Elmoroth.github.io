import { TitleCasePipe } from '@angular/common';
import {
  Component,
  ChangeDetectionStrategy,
  ElementRef,
  HostListener,
  computed,
  effect,
  inject,
  signal,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterModule } from '@angular/router';
import { filter, map } from 'rxjs';
import { BigmenuComponent } from '../bigmenu/bigmenu.component';
import { BigmenuService } from '../bigmenu/bigmenu.service';
import { CountComponent } from '../count/count.component';
import { TaxonFilterService } from '../taxon/taxon-filter.service';
import { EPOCH_KEYS, type EpochKey } from '../taxon/taxon.models';
import { TaxonStoreService } from '../taxon/taxon-store.service';
import { TaxonViewMode, TaxonViewService } from '../taxon/taxon-view.service';

@Component({
  selector: 'app-header',
  standalone: true,
  imports: [RouterModule, TitleCasePipe, BigmenuComponent, CountComponent],
  templateUrl: './header.component.html',
  styleUrls: ['./header.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class HeaderComponent {
  private readonly elementRef = inject(ElementRef);
  private readonly router = inject(Router);
  private readonly viewService = inject(TaxonViewService);
  readonly filterService = inject(TaxonFilterService);
  readonly store = inject(TaxonStoreService);
  readonly menuService = inject(BigmenuService);

  readonly epochKeys = EPOCH_KEYS;
  readonly isFossilMenuOpen = signal(false);
  readonly showFossils = this.filterService.showFossils;
  readonly epochFilters = this.filterService.epochFilters;
  readonly activeEpochCount = computed(
    () => this.epochKeys.filter((epoch) => this.epochFilters()[epoch]).length,
  );

  private readonly currentUrl = toSignal(
    this.router.events.pipe(
      filter((event): event is NavigationEnd => event instanceof NavigationEnd),
      map(() => this.router.url),
    ),
    { initialValue: this.router.url },
  );

  readonly isTreeRoute = computed(() => this.currentUrl().startsWith('/familytree'));
  readonly isListActive = computed(
    () => !this.isTreeRoute() && this.viewService.viewMode() === 'list',
  );
  readonly isCardsActive = computed(
    () => !this.isTreeRoute() && this.viewService.viewMode() === 'cards',
  );
  readonly rootSummary = this.store.rootSummary;
  readonly isMenuOpen = this.menuService.isOpen;

  constructor() {
    effect(() => this.store.setFilters(this.filterService.activeFilters()));
    void this.store.initialize().catch(() => undefined);
  }

  setView(mode: TaxonViewMode | 'tree'): void {
    this.closeMenu();
    this.closeFossilMenu();
    if (mode === 'tree') {
      void this.router.navigate(['/familytree']);
      return;
    }
    this.viewService.setViewMode(mode);
    void this.router.navigate(['/clade', this.store.mainRootId()]);
  }

  toggleMenu(): void {
    this.closeFossilMenu();
    this.menuService.toggle();
  }

  closeMenu(): void {
    this.menuService.close();
  }

  toggleFossilMenu(): void {
    this.closeMenu();
    this.isFossilMenuOpen.update((open) => !open);
  }

  closeFossilMenu(): void {
    this.isFossilMenuOpen.set(false);
  }

  toggleFossils(): void {
    this.filterService.toggleFossils();
  }

  toggleEpoch(epoch: EpochKey): void {
    this.filterService.toggleEpoch(epoch);
  }

  selectAllEpochs(selected: boolean): void {
    this.filterService.selectAllEpochs(selected);
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.closeFossilMenu();
  }

  @HostListener('document:click', ['$event'])
  onClickOutside(event: MouseEvent): void {
    if (!this.elementRef.nativeElement.contains(event.target as Node)) {
      this.closeFossilMenu();
    }
  }
}
