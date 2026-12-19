'use client';

/* Official NWS flood-related alerts for the address, above BayouGuard's own
 * answer: an official warning outranks our model. Silent while loading, when
 * there are none, and when NWS can't be reached. */

import { useI18n } from '@/lib/i18n';
import { useEndpoint } from '@/lib/useEndpoint';
import type { NwsAlert, NwsLevel } from '@/lib/nws';

const TONE: Record<NwsLevel, { ink: string; tint: string }> = {
  warning: { ink: 'var(--tier-high-ink)', tint: 'var(--tier-high-tint)' },
  watch: { ink: 'var(--tier-med-ink)', tint: 'var(--tier-med-tint)' },
  advisory: { ink: 'var(--tier-med-ink)', tint: 'var(--tier-med-tint)' },
};

export default function NwsAlerts({ center, large }: { center: { lat: number; lng: number } | null; large?: boolean }) {
  const { t, locale } = useI18n();
  const { data } = useEndpoint<NwsAlert[]>(center ? `/api/nws-alerts?lat=${center.lat}&lng=${center.lng}` : null);
  if (!data || data.length === 0) return null;

  const until = (iso: string) =>
    new Date(iso).toLocaleString(locale, { weekday: 'short', hour: 'numeric', minute: '2-digit' });

  return (
    <section role="alert" aria-label={t('nws.title')} className="flex flex-col gap-2">
      {data.map((a) => {
        const tone = TONE[a.level];
        return (
          <div key={a.id} className="rounded-lg border-l-4 px-4 py-3" style={{ borderColor: tone.ink, background: tone.tint }}>
            <p className="flex flex-wrap items-center gap-2 text-[0.8125rem] font-medium text-ob-text">
              <span
                className="rounded-full px-2 py-0.5 text-[0.75rem] font-semibold text-white"
                style={{ background: tone.ink }}
              >
                {t(`nws.level.${a.level}`)}
              </span>
              {t('nws.title')}
            </p>
            <p
              className={`mt-1 font-semibold leading-snug ${large ? 'text-[1.375rem]' : 'text-[1.0625rem]'}`}
              style={{ color: tone.ink }}
            >
              {a.event}
            </p>
            {a.until && <p className="mt-0.5 text-[0.9375rem] text-ob-text">{t('nws.until', { time: until(a.until) })}</p>}
            {a.level === 'warning' && <p className="mt-1 text-[0.9375rem] font-medium text-ob-text">{t('nws.outranks')}</p>}
            <p className="mt-1 text-[0.8125rem] text-ob-muted">
              {a.sender} ·{' '}
              <a href={a.url} target="_blank" rel="noreferrer" className="font-semibold text-ob-accent underline-offset-2 hover:underline">
                {t('nws.details')}
              </a>
            </p>
          </div>
        );
      })}
    </section>
  );
}
