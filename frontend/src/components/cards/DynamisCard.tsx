import type { EcoNode } from '../../App';

interface Props {
  node: EcoNode;
  themeColor: string;
  mobile?: boolean;
  t: (key: string, vars?: Record<string, string | number>, defaultValue?: string) => string;
}

const VIOLET = '#7c5cff';

function gb(v?: number | null): string {
  return typeof v === 'number' ? `${v % 1 === 0 ? v.toFixed(0) : v.toFixed(1)} GB` : '—';
}

/** DYNAMIS panel: every connected provider computer with its card, engine and models. */
export default function DynamisCard({ node, themeColor, t }: Props) {
  const live = node.dynamis_live;
  if (!live) {
    return (
      <div className="mb-4" onClick={(e) => e.stopPropagation()}>
        <div
          className="px-3 py-2 rounded-sm text-[11px] font-mono leading-relaxed"
          style={{ background: VIOLET + '12', border: `1px solid ${VIOLET}44`, color: VIOLET }}
        >
          {t('dynamis.unreachable', undefined, 'The DYNAMIS server is not answering. No provider list is shown.')}
        </div>
      </div>
    );
  }
  const providers = Array.isArray(live.providers) ? live.providers : [];
  const fee = typeof live.fee_bps === 'number' ? `${(live.fee_bps / 100).toFixed(live.fee_bps % 100 ? 1 : 0)} %` : '—';

  return (
    <div className="mb-4" onClick={(e) => e.stopPropagation()}>
      <div
        className="mb-3 px-3 py-2 rounded-sm text-[11px] font-mono"
        style={{ background: '#00000030', border: `1px solid ${themeColor}33` }}
      >
        <div className="text-white/70 mb-1">
          {t('dynamis.role', undefined, 'GPUs and models shared by their owners')}
        </div>
        <div className="text-white/45">
          {t(
            'dynamis.how',
            undefined,
            'Each provider keeps one outbound tunnel; buyers use a model on its card or rent the card for minutes. The provider sees the requests sent to it.',
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-1.5 mb-3">
        <div className="px-2 py-1.5 rounded-sm bg-white/5 text-[11px] font-mono">
          <span className="text-white/40">{t('dynamis.version', undefined, 'Version')}:</span>{' '}
          <span style={{ color: themeColor }}>{live.version || '—'}</span>
        </div>
        <div className="px-2 py-1.5 rounded-sm bg-white/5 text-[11px] font-mono">
          <span className="text-white/40">{t('dynamis.fee', undefined, 'Fee')}:</span>{' '}
          <span style={{ color: themeColor }}>{fee}</span>
          {live.payments === 'off' ? (
            <span className="text-white/35"> · {t('dynamis.payments_off', undefined, 'pilot, free')}</span>
          ) : null}
        </div>
      </div>

      <div className="text-[10px] font-mono uppercase tracking-wider text-white/40 mb-1">
        {t('dynamis.providers', { n: providers.length }, 'Providers online: {{n}}')}
      </div>
      <div className="space-y-1.5 mb-3 max-h-64 overflow-y-auto">
        {providers.length > 0 ? (
          providers.map((p, i) => (
            <div key={p.id || i} className="px-2 py-1.5 rounded-sm bg-white/5 text-[11px] font-mono">
              <div className="flex items-center gap-1.5">
                <span className="text-white/75 truncate">{p.name || p.id}</span>
                <span className="ml-auto" style={{ color: p.reserved ? '#f59e0b' : themeColor }}>
                  {p.reserved ? t('dynamis.rented', undefined, 'rented') : p.status || '—'}
                </span>
              </div>
              <div className="mt-0.5 text-[10px] text-white/50">
                {p.gpu || '—'} · {gb(p.vram_gb)}
                {p.unified ? ` ${t('dynamis.unified', undefined, 'unified')}` : ''}
                {typeof p.bandwidth_gbs === 'number' ? ` · ${p.bandwidth_gbs} GB/s` : ''}
              </div>
              <div className="text-[10px] text-white/40">
                {[p.engine, p.os].filter(Boolean).join(' · ') || '—'}
                {typeof p.price_per_m === 'number'
                  ? ` · $${p.price_per_m.toFixed(3)} ${t('dynamis.per_m', undefined, 'per 1M output tokens')}`
                  : ''}
              </div>
              {Array.isArray(p.models) && p.models.length > 0 ? (
                <div className="mt-1 flex flex-wrap gap-1">
                  {p.models.map((m) => (
                    <span
                      key={m.id}
                      className="px-1.5 py-0.5 rounded-sm text-[10px]"
                      style={{ background: VIOLET + '1c', color: m.loaded ? '#e9e4ff' : '#b9adff' }}
                      title={m.loaded ? t('dynamis.loaded', undefined, 'loaded in GPU memory') : undefined}
                    >
                      {m.kind === 'embed' ? '⌁ ' : ''}
                      {m.id}
                    </span>
                  ))}
                </div>
              ) : null}
            </div>
          ))
        ) : (
          <div className="text-white/40 text-[11px] font-mono">
            {t('dynamis.none', undefined, 'No provider computer is connected right now.')}
          </div>
        )}
      </div>

      {live.dashboard_url ? (
        <a
          href={live.dashboard_url}
          target="_blank"
          rel="noreferrer"
          className="block px-3 py-2 rounded-sm text-xs font-mono transition-colors hover:brightness-110"
          style={{ backgroundColor: themeColor + '1e', border: `1px solid ${themeColor}55`, color: themeColor }}
        >
          {t('dynamis.open_dashboard', undefined, 'Open the DYNAMIS dashboard')} ↗
        </a>
      ) : null}
    </div>
  );
}
