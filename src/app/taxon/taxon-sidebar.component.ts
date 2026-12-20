import {
  afterRenderEffect,
  Component,
  ElementRef,
  QueryList,
  ViewChildren,
  input,
  output,
} from '@angular/core';
import { CountComponent } from '../count/count.component';
import { TaxonRow } from './taxon.models';

@Component({
  selector: 'app-taxon-sidebar',
  standalone: true,
  imports: [CountComponent],
  templateUrl: './taxon-sidebar.component.html',
  styleUrl: './taxon-sidebar.component.css',
})
export class TaxonSidebarComponent {
  readonly rows = input.required<TaxonRow[]>();
  readonly siblingRows = input.required<TaxonRow[]>();
  readonly activeTaxonId = input<string | null>(null);
  readonly selectedTaxonId = input<string | null>(null);
  readonly select = output<string>();

  @ViewChildren('sidebarRow') private rowElements?: QueryList<ElementRef<HTMLButtonElement>>;

  constructor() {
    afterRenderEffect(() => {
      this.rows();
      const activeId = this.activeTaxonId();
      setTimeout(() => {
        if (activeId) this.scrollRowIntoView(activeId);
      });
    });
  }

  private scrollRowIntoView(taxonId: string): void {
    const element = this.rowElements?.find(
      (ref) => ref.nativeElement.dataset['taxonId'] === taxonId,
    );
    element?.nativeElement.scrollIntoView({ block: 'nearest' });
  }
}
