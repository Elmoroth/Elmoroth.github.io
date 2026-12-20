import { Component, ChangeDetectionStrategy, computed, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterModule } from '@angular/router';
import { filter, map } from 'rxjs';
import { BigmenuComponent } from '../bigmenu/bigmenu.component';
import { BigmenuService } from '../bigmenu/bigmenu.service';
import { CountComponent } from '../count/count.component';
import { TaxonStoreService } from '../taxon/taxon-store.service';

@Component({
  selector: 'app-header',
  standalone: true,
  imports: [RouterModule, BigmenuComponent, CountComponent],
  templateUrl: './header.component.html',
  styleUrls: ['./header.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class HeaderComponent {
  private readonly router = inject(Router);
  readonly store = inject(TaxonStoreService);
  readonly menuService = inject(BigmenuService);

  private readonly currentUrl = toSignal(
    this.router.events.pipe(
      filter((event): event is NavigationEnd => event instanceof NavigationEnd),
      map(() => this.router.url),
    ),
    { initialValue: this.router.url },
  );

  readonly isTreeRoute = computed(() => this.currentUrl().startsWith('/familytree'));
  readonly rootSummary = this.store.rootSummary;
  readonly isMenuOpen = this.menuService.isOpen;

  constructor() {
    void this.store.initialize().catch(() => undefined);
  }

  toggleMenu(): void {
    this.menuService.toggle();
  }

  closeMenu(): void {
    this.menuService.close();
  }
}
