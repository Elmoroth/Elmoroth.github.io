import {
  Component,
  ElementRef,
  ViewChild,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { GenusblockComponent } from '../genusblock/genusblock.component';
import { CountComponent } from '../count/count.component';
import { Species } from '../species/species';
import { TaxonCardItem, TaxonCardItemRef } from './taxon.models';
import { TaxonStoreService } from './taxon-store.service';

@Component({
  selector: 'app-taxon-card-list',
  standalone: true,
  imports: [GenusblockComponent, CountComponent],
  templateUrl: './taxon-card-list.component.html',
  styleUrl: './taxon-card-list.component.css',
})
export class TaxonCardListComponent {
  private readonly store = inject(TaxonStoreService);

  readonly itemRefs = input.required<TaxonCardItemRef[]>();
  readonly header = input<Species | null>(null);
  readonly visibleItemsChange = output<TaxonCardItem[]>();
  readonly activeItemChange = output<string>();

  @ViewChild('viewport') private viewport?: ElementRef<HTMLDivElement>;

  private readonly pageSize = 12;
  private readonly visibleCount = signal(this.pageSize);
  private readonly expandedNotesFor = signal<string | null>(null);

  readonly notesExpanded = computed(() => {
    const header = this.header();
    return header !== null && header.name === this.expandedNotesFor();
  });

  readonly visibleRefs = computed(() => this.itemRefs().slice(0, this.visibleCount()));
  readonly visibleItems = computed<TaxonCardItem[]>(() => {
    const items: TaxonCardItem[] = [];
    const headerName = this.header()?.name;
    this.visibleRefs().forEach((ref) => {
      if (ref.kind === 'clade') {
        const clade = this.store.getSummary(ref.taxonId);
        if (clade && clade.name !== headerName) items.push({ ref, clade, taxonIds: [ref.taxonId] });
      } else {
        const group = this.store.getCardGroup(ref.taxonId);
        if (group) items.push({ ref, group, taxonIds: group.taxonIds });
      }
    });
    return items;
  });
  readonly hasMore = computed(() => this.visibleCount() < this.itemRefs().length);

  constructor() {
    effect(() => {
      const items = this.visibleItems();
      this.visibleItemsChange.emit(items);
    });
  }

  toggleNotes(): void {
    const header = this.header();
    if (!header) return;
    this.expandedNotesFor.set(this.notesExpanded() ? null : header.name);
  }

  onScroll(event: Event): void {
    const element = event.target as HTMLDivElement;
    this.emitActiveItem(element);
    if (element.scrollTop + element.clientHeight >= element.scrollHeight - 240) {
      this.loadMore();
    }
  }

  private emitActiveItem(viewport: HTMLDivElement): void {
    const viewportTop = viewport.getBoundingClientRect().top;
    const candidates = Array.from(
      viewport.querySelectorAll<HTMLElement>('[data-card-clade-id], [data-card-taxon-id]'),
    );
    const firstVisible = candidates.find(
      (candidate) => candidate.getBoundingClientRect().bottom > viewportTop,
    );
    const id =
      firstVisible?.getAttribute('data-card-clade-id') ??
      firstVisible?.getAttribute('data-card-taxon-id');
    if (id) this.activeItemChange.emit(id);
  }

  loadMore(): void {
    this.visibleCount.update((count) => Math.min(count + this.pageSize, this.itemRefs().length));
  }

  reset(): void {
    this.visibleCount.set(this.pageSize);
    this.expandedNotesFor.set(null);
    if (this.viewport) this.viewport.nativeElement.scrollTop = 0;
  }
}
