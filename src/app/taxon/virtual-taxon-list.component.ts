import {
  AfterViewInit,
  Component,
  ElementRef,
  HostListener,
  ViewChild,
  computed,
  effect,
  input,
  output,
  signal,
} from '@angular/core';
import { CountComponent } from '../count/count.component';
import { TaxonRow } from './taxon.models';

export interface TaxonVisibleRange {
  start: number;
  end: number;
}

@Component({
  selector: 'app-virtual-taxon-list',
  standalone: true,
  imports: [CountComponent],
  templateUrl: './virtual-taxon-list.component.html',
  styleUrl: './virtual-taxon-list.component.css',
})
export class VirtualTaxonListComponent implements AfterViewInit {
  readonly rows = input.required<TaxonRow[]>();
  readonly activeTaxonId = input<string | null>(null);
  readonly toggle = output<string>();
  readonly select = output<string>();
  readonly activeTaxonChange = output<string>();
  readonly visibleRangeChange = output<TaxonVisibleRange>();

  @ViewChild('viewport') private viewport?: ElementRef<HTMLDivElement>;

  readonly rowHeight = 48;
  readonly overscan = 4;
  private readonly scrollTop = signal(0);
  private readonly viewportHeight = signal(600);

  readonly start = computed(() =>
    Math.max(0, Math.floor(this.scrollTop() / this.rowHeight) - this.overscan),
  );
  readonly end = computed(() =>
    Math.min(
      this.rows().length,
      Math.ceil((this.scrollTop() + this.viewportHeight()) / this.rowHeight) + this.overscan,
    ),
  );
  readonly visibleRows = computed(() => this.rows().slice(this.start(), this.end()));

  constructor() {
    effect(() => {
      this.rows();
      this.start();
      this.end();
      this.visibleRangeChange.emit({ start: this.start(), end: this.end() });
    });
  }

  ngAfterViewInit(): void {
    this.updateViewportHeight();
  }

  @HostListener('window:resize')
  onResize(): void {
    this.updateViewportHeight();
  }

  onScroll(event: Event): void {
    const top = (event.target as HTMLDivElement).scrollTop;
    this.scrollTop.set(top);
    this.emitActiveTaxon(top);
  }

  scrollToTaxon(taxonId: string): void {
    const index = this.rows().findIndex((row) => row.node.taxonId === taxonId);
    if (!this.viewport || index < 0) return;
    const top = index * this.rowHeight;
    this.viewport.nativeElement.scrollTop = top;
    this.scrollTop.set(top);
    this.emitActiveTaxon(top);
  }

  private emitActiveTaxon(top: number): void {
    const rows = this.rows();
    if (!rows.length) return;
    const index = Math.min(Math.floor(top / this.rowHeight), rows.length - 1);
    const row = rows[Math.max(0, index)];
    if (row) this.activeTaxonChange.emit(row.node.taxonId);
  }

  private updateViewportHeight(): void {
    const height = this.viewport?.nativeElement.clientHeight;
    if (height) this.viewportHeight.set(height);
  }
}
