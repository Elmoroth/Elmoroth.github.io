import { Component, computed, input, signal } from '@angular/core';
import { CountComponent } from '../count/count.component';
import { Species } from '../species/species';

@Component({
  selector: 'app-taxon-clade-header',
  standalone: true,
  imports: [CountComponent],
  templateUrl: './taxon-clade-header.component.html',
  styleUrl: './taxon-clade-header.component.css',
})
export class TaxonCladeHeaderComponent {
  readonly clade = input<Species | null>(null);
  private readonly expandedNotesFor = signal<string | null>(null);

  readonly notesExpanded = computed(() => {
    const clade = this.clade();
    return clade !== null && clade.name === this.expandedNotesFor();
  });

  toggleNotes(): void {
    const clade = this.clade();
    if (!clade) return;
    this.expandedNotesFor.set(this.notesExpanded() ? null : clade.name);
  }
}
