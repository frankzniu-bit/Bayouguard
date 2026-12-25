'use client';

/* Risk score as a semicircle: 0-100 maps to 0-180°. The arc sweeps in once
 * when a score arrives; its colour eases over 600 ms when the tier changes. */

import type { DriveVerdict, RiskSnapshot } from '@/lib/types';
import { TIER_COLOR, TIER_INK } from '@/lib/theme';
import { useI18n } from '@/lib/i18n';
import { riskSentence } from '@/lib/describe';
import { forecastOutranksScore } from '@/lib/drive';
import { TierBadge } from './parts';

const ARC = 'M 12 64 A 52 52 0 0 1 116 64';

export default function RiskArc({ risk, drive, large = false }: { risk: RiskSnapshot; drive: DriveVerdict; large?: boolean }) {
  const { t, num } = useI18n();
  const sentence = riskSentence(risk, t, num);
  const age = risk.readingAgeMin;
  const ageText =
    age == null ? null : age >= 120 ? t('risk.ageHours', { hours: num(age / 60, 0) }) : t('risk.ageMinutes', { minutes: age });
  return (
    <section
      role="status"
      aria-live="polite"
      aria-label={t('insp.scoreAria', { score: risk.score, tier: t(`tier.${risk.tier}`), source: t(`riskSource.${risk.source}`) })}
    >
      <div className="flex items-end gap-4">
        <div className="relative h-[72px] w-[128px] shrink-0">
          <svg viewBox="0 0 128 72" className="h-full w-full" aria-hidden>
            <path d={ARC} fill="none" stroke="rgb(var(--ob-border-rgb))" strokeWidth="10" strokeLinecap="round" />
            <path
              key={risk.address}
              className="arc-sweep"
              d={ARC}
              fill="none"
              strokeWidth="10"
              strokeLinecap="round"
              pathLength={1}
              style={{
                stroke: TIER_COLOR[risk.tier],
                strokeDasharray: `${Math.max(0.02, risk.score / 100)} 1`,
                transition: 'stroke 600ms ease-out, stroke-dasharray 600ms ease-out',
              }}
            />
          </svg>
          <span
            className="absolute inset-x-0 bottom-0 text-center font-mono text-[2.125rem] font-semibold leading-none tabular"
            style={{ color: TIER_INK[risk.tier], transition: 'color 600ms ease-out' }}
          >
            {risk.score}
          </span>
        </div>
        <div className="min-w-0 pb-0.5">
          <TierBadge tier={risk.tier} />
          <p className="mt-1.5 text-[0.8125rem] text-ob-muted">{t('insp.scoreOf')}</p>
        </div>
      </div>
      {forecastOutranksScore(risk.tier, drive) && (
        <p className={`mt-2 font-medium leading-snug text-ob-text ${large ? 'text-[1.0625rem]' : 'text-[0.875rem]'}`}>{t('risk.forecastStricter')}</p>
      )}
      <p className={`mt-2 font-medium text-ob-muted ${large ? 'text-[0.9375rem]' : 'text-[0.75rem]'}`}>{t(`riskSource.${risk.source}`)}</p>
      <p className={`mt-2 leading-relaxed text-ob-text ${large ? 'text-[1.0625rem]' : 'text-[0.875rem]'}`} title={risk.backendMessage}>
        {sentence}
      </p>
      {ageText && (
        <p
          className={`mt-1 ${risk.staleReading ? 'font-medium' : 'text-ob-muted'} ${large ? 'text-[0.9375rem]' : 'text-[0.75rem]'}`}
          style={risk.staleReading ? { color: TIER_INK.MEDIUM } : undefined}
        >
          {ageText}
        </p>
      )}
    </section>
  );
}
