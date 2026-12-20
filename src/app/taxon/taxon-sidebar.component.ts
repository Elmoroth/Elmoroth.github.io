import {
  afterRenderEffect,
  Component,
  computed,
  ElementRef,
  QueryList,
  ViewChildren,
  input,
  output,
  signal,
} from '@angular/core';
import { CountComponent } from '../count/count.component';
import { TaxonRow, TaxonStructureNode } from './taxon.models';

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
  readonly breadcrumb = input.required<TaxonStructureNode[]>();
  readonly activeTaxonId = input<string | null>(null);
  readonly selectedTaxonId = input<string | null>(null);
  readonly select = output<string>();

  readonly showSiblings = signal(true);
  readonly visibleSiblingRows = computed(() => {
    const rows = this.siblingRows();
    return this.showSiblings()
      ? rows
      : rows.filter((row) => row.node.taxonId === this.selectedTaxonId());
  });

  @ViewChildren('sidebarRow') private rowElements?: QueryList<ElementRef<HTMLButtonElement>>;
  @ViewChildren('breadcrumbItem') private breadcrumbElements?: QueryList<ElementRef<HTMLButtonElement>>;

  constructor() {
    afterRenderEffect(() => {
      this.rows();
      this.breadcrumb();
      const activeId = this.activeTaxonId();
      const selectedId = this.selectedTaxonId();
      setTimeout(() => {
        if (activeId && this.scrollRowIntoView(activeId)) return;
        if (selectedId) this.scrollBreadcrumbIntoView(selectedId);
      });
    });
  }

  toggleSiblings(): void {
    this.showSiblings.update((show) => !show);
  }

  private scrollRowIntoView(taxonId: string): boolean {
    const element = this.rowElements?.find(
      (ref) => ref.nativeElement.dataset['taxonId'] === taxonId,
    );
    if (!element) return false;
    element.nativeElement.scrollIntoView({ block: 'nearest' });
    return true;
  }

  private scrollBreadcrumbIntoView(taxonId: string): void {
    const element = this.breadcrumbElements?.find(
      (ref) => ref.nativeElement.dataset['taxonId'] === taxonId,
    );
    element?.nativeElement.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
}
