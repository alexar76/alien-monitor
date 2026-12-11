/**
 * The DYNAMIS card lists every connected provider computer with its GPU, engine and models, shows the
 * buyer's price and the fee, and says plainly when nobody is connected or the server is not answering.
 */

import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import type { EcoNode } from '../App';
import DynamisCard from '../components/cards/DynamisCard';
import en from '../i18n/locales/en.json';
import ru from '../i18n/locales/ru.json';
import es from '../i18n/locales/es.json';
import fr from '../i18n/locales/fr.json';
import zh from '../i18n/locales/zh.json';

const t = (_k: string, vars?: Record<string, string | number>, d?: string) =>
  (d || '').replace(/\{\{(\w+)\}\}/g, (_, k) => String(vars?.[k] ?? ''));

function node(live?: EcoNode['dynamis_live']): EcoNode {
  return {
    id: 'dynamis', label: 'DYNAMIS', group: 'infra', icon: 'gpu', description: '',
    metrics: { providers: live?.providers?.length ?? 0 }, status: 'active', color: '#7c5cff',
    position: { x: 0, y: 0, z: 0 }, url: 'https://dynamis.modelmarket.dev', dynamis_live: live,
  } as EcoNode;
}

describe('DynamisCard', () => {
  it('lists a provider with its card, engine, models and the buyer price', () => {
    render(<DynamisCard themeColor="#7c5cff" t={t} node={node({
      version: '0.1.0', fee_bps: 1000, payments: 'off', dashboard_url: 'https://dynamis.modelmarket.dev/',
      providers: [{ id: 'p1', name: 'Alex Mac M4 (pilot)', status: 'serving', gpu: 'Apple M4', vram_gb: 24,
        bandwidth_gbs: 120, unified: true, engine: 'lmstudio', os: 'darwin/arm64', price_per_m: 0.1,
        models: [{ id: 'qwen3.8-27b-mlx', kind: 'chat', loaded: true }, { id: 'nomic-embed', kind: 'embed' }] }],
    })} />);
    expect(screen.getByText('Alex Mac M4 (pilot)')).toBeTruthy();
    expect(screen.getByText(/Apple M4 · 24 GB unified · 120 GB\/s/)).toBeTruthy();
    expect(screen.getByText(/lmstudio · darwin\/arm64 · \$0\.100/)).toBeTruthy();
    expect(screen.getByText('qwen3.8-27b-mlx')).toBeTruthy();
    expect(screen.getByText('10 %')).toBeTruthy();
    expect(screen.getByText('Providers online: 1')).toBeTruthy();
  });

  it('says so when nobody is connected and when the server is silent', () => {
    const { unmount } = render(<DynamisCard themeColor="#7c5cff" t={t} node={node({ providers: [] })} />);
    expect(screen.getByText(/No provider computer is connected/)).toBeTruthy();
    unmount();
    render(<DynamisCard themeColor="#7c5cff" t={t} node={node(undefined)} />);
    expect(screen.getByText(/not answering/)).toBeTruthy();
  });

  it('has every string in all five languages', () => {
    const keys = Object.keys(en.dynamis);
    for (const loc of [ru.dynamis, es.dynamis, fr.dynamis, zh.dynamis]) {
      expect(Object.keys(loc).sort()).toEqual([...keys].sort());
    }
  });
});
