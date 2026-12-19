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
});
