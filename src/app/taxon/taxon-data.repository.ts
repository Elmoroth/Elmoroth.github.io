import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../environments/environment';
import {
  ShardManifest,
  ShardManifestEntry,
  TaxonDetail,
  TaxonShard,
  TaxonStructurePayload,
} from './taxon.models';

@Injectable({ providedIn: 'root' })
export class TaxonDataRepository {
  private readonly http = inject(HttpClient);
  private readonly base = environment.taxonDataBaseUrl;
  private readonly detailsById = new Map<string, TaxonDetail>();
  private readonly manifestByShard = new Map<string, ShardManifestEntry>();
  private readonly loadedShards = new Set<string>();
  private readonly pendingShards = new Map<string, Promise<void>>();

  async loadCanonical(): Promise<TaxonStructurePayload> {
    const [structure, manifest] = await Promise.all([
      firstValueFrom(this.http.get<TaxonStructurePayload>(`${this.base}structure.json`)),
      firstValueFrom(this.http.get<ShardManifest>(`${this.base}clades/index.json`)),
    ]);
    if (!Array.isArray(structure?.taxa) || !Array.isArray(manifest?.entries)) {
      throw new Error('Invalid canonical taxon data: expected taxa and shard entries');
    }

    this.detailsById.clear();
    this.manifestByShard.clear();
    this.loadedShards.clear();
    this.pendingShards.clear();
    for (const entry of manifest.entries) {
      const shardId = entry.shardId ?? entry.taxonId;
      if (shardId) this.manifestByShard.set(shardId, { ...entry, shardId });
    }
    return structure;
  }

  getDetail(id: string): TaxonDetail | undefined {
    return this.detailsById.get(id);
  }

  hasDetail(id: string): boolean {
    return this.detailsById.has(id);
  }

  ensureShard(shardId: string): Promise<void> {
    if (this.loadedShards.has(shardId)) return Promise.resolve();
    const pending = this.pendingShards.get(shardId);
    if (pending) return pending;

    const entry = this.manifestByShard.get(shardId);
    if (!entry) return Promise.reject(new Error(`Unknown shard: ${shardId}`));

    const request = firstValueFrom(
      this.http.get<TaxonShard>(`${this.base}clades/${entry.file}`),
    )
      .then((shard) => {
        for (const detail of shard.taxa) {
          if (detail.taxonId) this.detailsById.set(detail.taxonId, detail);
        }
        this.loadedShards.add(shardId);
      })
      .finally(() => this.pendingShards.delete(shardId));
    this.pendingShards.set(shardId, request);
    return request;
  }
}
