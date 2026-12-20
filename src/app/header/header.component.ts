import { Component, ChangeDetectionStrategy, inject } from '@angular/core';
import { RouterModule } from '@angular/router';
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
  readonly store = inject(TaxonStoreService);
  readonly menuService = inject(BigmenuService);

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