import { TestBed } from '@angular/core/testing';
import { RangeComponent } from './range.component';

describe('RangeComponent', () => {
  it('renders HTML from sheet data as text instead of creating elements', () => {
    TestBed.configureTestingModule({ imports: [RangeComponent] });
    const fixture = TestBed.createComponent(RangeComponent);
    const html = '<img src=x onerror="alert(1)">';
    fixture.componentInstance.speciesTree = {
      rank: 'species',
      name: 'Species',
      rangeDescription: html,
      rangeDescriptionLines: [{ text: html }],
    };

    fixture.detectChanges();

    const tooltip = fixture.nativeElement.querySelector('.rangetooltip') as HTMLElement | null;
    expect(tooltip).not.toBeNull();
    expect(tooltip?.querySelector('img')).toBeNull();
    expect(tooltip?.textContent).toContain(html);
  });

  it('opens with fixed positioning and closes on mouse leave or scroll', () => {
    TestBed.configureTestingModule({ imports: [RangeComponent] });
    const fixture = TestBed.createComponent(RangeComponent);
    fixture.componentInstance.speciesTree = {
      rank: 'species',
      name: 'Species',
      rangeDescription: 'Range',
    };
    fixture.detectChanges();

    const anchor = fixture.nativeElement.querySelector('.rangeblock') as HTMLElement;
    const tooltip = fixture.nativeElement.querySelector('.rangetooltip') as HTMLElement;

    anchor.dispatchEvent(new MouseEvent('mouseenter'));
    expect(tooltip.classList.contains('rangetooltip--open')).toBeTrue();
    expect(tooltip.style.position).toBe('fixed');

    anchor.dispatchEvent(new MouseEvent('mouseleave'));
    expect(tooltip.classList.contains('rangetooltip--open')).toBeFalse();
    expect(tooltip.style.position).toBe('');

    anchor.dispatchEvent(new MouseEvent('mouseenter'));
    tooltip.dispatchEvent(new Event('scroll'));
    expect(tooltip.classList.contains('rangetooltip--open')).toBeTrue();

    document.dispatchEvent(new Event('scroll'));
    expect(tooltip.classList.contains('rangetooltip--open')).toBeFalse();
  });
});
