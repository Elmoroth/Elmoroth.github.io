import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Input,
  OnDestroy,
  Renderer2,
  inject,
} from '@angular/core';
import { Species } from '../species/species';

@Component({
  standalone: true,
  selector: 'app-range',
  templateUrl: './range.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrls: ['./range.component.css']
})
export class RangeComponent implements OnDestroy {
  @Input() speciesTree!: Species;

  private readonly elementRef: ElementRef<HTMLElement> = inject(ElementRef);
  private readonly renderer = inject(Renderer2);
  private readonly listeners: Array<() => void> = [];
  private tooltip?: HTMLElement;

  constructor() {
    // Scroll events do not bubble, so listen in the capture phase to also
    // close tooltips inside the card and virtual-list scroll containers.
    this.listeners.push(
      this.renderer.listen(
        'document',
        'scroll',
        (event: Event) => {
          if (event.target !== this.tooltip) this.closeTooltip();
        },
        { capture: true },
      ),
      this.renderer.listen('window', 'resize', () => this.closeTooltip()),
    );
  }

  openTooltip(): void {
    const anchor = this.elementRef.nativeElement;
    const tooltip = anchor.querySelector<HTMLElement>('.rangetooltip');
    if (!tooltip) return;

    this.tooltip = tooltip;
    tooltip.classList.add('rangetooltip--open');
    this.positionTooltip(anchor, tooltip);
  }

  closeTooltip(): void {
    const tooltip = this.tooltip;
    this.tooltip = undefined;
    if (!tooltip) return;

    tooltip.classList.remove('rangetooltip--open', 'rangetooltip--below');
    for (const property of [
      'position',
      'top',
      'bottom',
      'left',
      'right',
      'transform',
      'margin-bottom',
      'max-width',
      'max-height',
      'overflow-y',
      '--range-arrow-left',
    ]) {
      tooltip.style.removeProperty(property);
    }
  }

  ngOnDestroy(): void {
    this.closeTooltip();
    this.listeners.forEach((removeListener) => removeListener());
  }

  private positionTooltip(anchor: HTMLElement, tooltip: HTMLElement): void {
    const view = anchor.ownerDocument.defaultView;
    if (!view) return;

    // Measure the unpositioned tooltip before applying fixed coordinates.
    tooltip.style.position = 'absolute';
    tooltip.style.top = '';
    tooltip.style.bottom = '';
    tooltip.style.left = '';
    tooltip.style.right = '';
    tooltip.style.transform = '';
    tooltip.style.marginBottom = '';
    tooltip.style.maxHeight = '';
    tooltip.style.overflowY = '';
    tooltip.classList.remove('rangetooltip--below');

    const margin = view.innerWidth <= 700 ? 16 : 8;
    const gap = 10;
    tooltip.style.maxWidth = `${Math.max(0, view.innerWidth - margin * 2)}px`;

    const width = tooltip.offsetWidth;
    const height = tooltip.offsetHeight;
    const anchorRect = anchor.getBoundingClientRect();
    const anchorCenter = anchorRect.left + anchorRect.width / 2;
    const maxLeft = Math.max(margin, view.innerWidth - width - margin);
    const left = Math.min(Math.max(anchorCenter - width * 0.3, margin), maxLeft);
    const arrowMargin = Math.min(16, width / 2);
    const arrowLeft = Math.min(
      Math.max(anchorCenter - left, arrowMargin),
      Math.max(arrowMargin, width - arrowMargin),
    );

    const header = anchor.ownerDocument.querySelector('app-header');
    const topBoundary = Math.max(margin, (header?.getBoundingClientRect().bottom ?? 0) + margin);
    const spaceAbove = Math.max(0, anchorRect.top - topBoundary);
    const spaceBelow = Math.max(0, view.innerHeight - anchorRect.bottom - margin);
    const placeAbove = spaceAbove >= height + gap || spaceAbove >= spaceBelow;
    const available = Math.max(0, (placeAbove ? spaceAbove : spaceBelow) - gap);
    const visibleHeight = Math.min(height, available);

    tooltip.style.position = 'fixed';
    tooltip.style.left = `${left}px`;
    tooltip.style.right = 'auto';
    tooltip.style.top = `${placeAbove ? anchorRect.top - gap - visibleHeight : anchorRect.bottom + gap}px`;
    tooltip.style.bottom = 'auto';
    tooltip.style.transform = 'none';
    tooltip.style.marginBottom = '0';
    tooltip.style.setProperty('--range-arrow-left', `${arrowLeft}px`);
    tooltip.classList.toggle('rangetooltip--below', !placeAbove);

    if (available < height) {
      tooltip.style.maxHeight = `${available}px`;
      tooltip.style.overflowY = 'auto';
    }
  }
}
