'use client';

/* Emergency shelters open now, nearest first, from FEMA. When none are listed,
 * or we can't check, the page says which of the two it is and shows possible
 * venues clearly marked as not confirmed: a shelter must never look open when
 * nobody has said it is. */

import dynamic from 'next/dynamic';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import PageShell from '../PageShell';
import Skeleton from '../Skeleton';
import { useI18n, type MsgKey } from '@/lib/i18n';
import { useEndpoint } from '@/lib/useEndpoint';
import { readLastSearch, readSaved, type SavedAddress } from '@/lib/savedAddress';
import { haversine } from '@/lib/geo';
import type { Shelter } from '@/lib/contract';
import { SHELTER_VENUES } from '@/lib/shelterVenues';
import { TIER_INK, TIER_TINT } from '@/lib/theme';

const ShelterMap = dynamic(() => import('../ShelterMap'), {
  ssr: false,
  loading: () => <Skeleton className="h-full w-full" />,
});

const REFRESH_MS = 5 * 60_000;

type Filter = 'open' | 'pets' | 'accessible';
const FILTERS: Array<{ key: Filter; label: MsgKey }> = [
  { key: 'open', label: 'shelters.filter.open' },
  { key: 'pets', label: 'shelters.filter.pets' },
  { key: 'accessible', label: 'shelters.filter.accessible' },
];

const STATUS_TONE: Record<Shelter['status'], 'LOW' | 'MEDIUM' | 'HIGH'> = { open: 'LOW', full: 'MEDIUM', closed: 'HIGH' };

function Badge({ status }: { status: Shelter['status'] }) {
  const { t } = useI18n();
  const tone = STATUS_TONE[status];
  return (
    <span
      className="inline-flex shrink-0 items-center rounded-full px-2.5 py-1 text-[0.75rem] font-semibold"
      style={{ color: TIER_INK[tone], background: TIER_TINT[tone] }}
    >
      {t(`shelter.status.${status}`)}
    </span>
  );
}

function PawIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <ellipse cx="7" cy="8" rx="2" ry="2.6" />
      <ellipse cx="12" cy="6" rx="2" ry="2.6" />
      <ellipse cx="17" cy="8" rx="2" ry="2.6" />
      <path d="M12 11c-3 0-6 4-6 6.5 0 1.6 1.3 2.5 3 2.5 1.2 0 2-.6 3-.6s1.8.6 3 .6c1.7 0 3-.9 3-2.5C18 15 15 11 12 11z" />
    </svg>
  );
}

function AccessIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="4.5" r="1.8" fill="currentColor" />
      <path d="M12 7.5v6h5l2 5M12 10.5h5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M9 11.5a5 5 0 1 0 6.5 6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

function nearestFirst<T extends { name: string; lat: number | null; lng: number | null }>(
  list: readonly T[],
  origin: SavedAddress | null,
  locale: string,
): Array<{ s: T; miles: number | null }> {
  return list
    .map((s) => ({
      s,
      miles:
        origin?.lat != null && origin.lng != null && s.lat != null && s.lng != null
          ? haversine(origin.lat, origin.lng, s.lat, s.lng)
          : null,
    }))
    .sort((a, b) =>
      a.miles != null && b.miles != null
        ? a.miles - b.miles
        : Number(a.miles == null) - Number(b.miles == null) || a.s.name.localeCompare(b.s.name, locale),
    );
}

function PlaceCard({
  name,
  address,
  miles,
  badge,
  children,
}: {
  name: string;
  address: string;
  miles: number | null;
  badge?: ReactNode;
  children?: ReactNode;
}) {
  const { t, num } = useI18n();
  return (
    <li className="rounded-xl border border-ob-border bg-ob-surface p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[1rem] font-semibold leading-snug text-ob-text">{name}</h3>
          <p className="mt-0.5 text-[0.875rem] text-ob-muted">{address}</p>
          {miles != null && (
            <p className="mt-0.5 text-[0.875rem] text-ob-text">{t('shelters.distance', { miles: num(miles, 1) })}</p>
          )}
        </div>
        {badge}
      </div>
      {children}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <a
          href={`https://maps.google.com/maps?daddr=${encodeURIComponent(address)}`}
          target="_blank"
          rel="noreferrer"
          className="ml-auto flex h-11 items-center rounded-lg bg-ob-accent px-4 text-[0.875rem] font-semibold text-ob-onaccent hover:brightness-110"
        >
          {t('shelters.directions')}
        </a>
      </div>
    </li>
  );
}

export default function SheltersView() {
  const { t, time, when, locale } = useI18n();
  const { data, checkedAt, lastChecked, loading, error, retry } = useEndpoint<Shelter[]>('/api/shelters');
  const [filters, setFilters] = useState<ReadonlySet<Filter>>(new Set());
  const [view, setView] = useState<'list' | 'map'>('list');
  const [origin, setOrigin] = useState<SavedAddress | null>(null);

  useEffect(() => {
    const saved = readSaved();
    setOrigin(saved?.lat != null ? saved : readLastSearch());
  }, []);

  useEffect(() => {
    const id = setInterval(retry, REFRESH_MS);
    return () => clearInterval(id);
  }, [retry]);

  const toggle = (f: Filter) =>
    setFilters((prev) => {
      const next = new Set(prev);
      if (next.has(f)) next.delete(f);
      else next.add(f);
      return next;
    });

  const shown = useMemo(() => {
    const list = (data ?? []).filter(
      (s) =>
        (!filters.has('open') || s.status === 'open') &&
        (!filters.has('pets') || s.petFriendly) &&
        (!filters.has('accessible') || s.accessible),
    );
    return nearestFirst(list, origin, locale);
  }, [data, filters, origin, locale]);
  const venues = useMemo(() => nearestFirst(SHELTER_VENUES, origin, locale), [origin, locale]);

  const firstLoad = loading && !data;
  const listed = (data?.length ?? 0) > 0;
  const pins = useMemo(
    () =>
      listed
        ? shown.flatMap(({ s }) => (s.lat != null && s.lng != null ? [{ ...s, lat: s.lat, lng: s.lng }] : []))
        : SHELTER_VENUES,
    [listed, shown],
  );

  return (
    <PageShell>
      <h1 className="text-[1.625rem] font-semibold tracking-[-0.01em] text-ob-text">{t('shelters.title')}</h1>
      <p className="mt-1 text-[0.9375rem] text-ob-muted">
        {origin ? t('shelters.sortedFrom', { address: origin.label }) : t('shelters.sortedHint')}
      </p>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        {listed && (
          <>
            <button
              type="button"
              aria-pressed={filters.size === 0}
              onClick={() => setFilters(new Set())}
              className={`h-11 rounded-full border px-4 text-[0.875rem] font-semibold transition-colors ${
                filters.size === 0 ? 'border-ob-accent bg-ob-accent text-ob-onaccent' : 'border-ob-border bg-ob-surface text-ob-accent hover:bg-ob-bg'
              }`}
            >
              {t('shelters.filter.all')}
            </button>
            {FILTERS.map((f) => (
              <button
                key={f.key}
                type="button"
                aria-pressed={filters.has(f.key)}
                onClick={() => toggle(f.key)}
                className={`h-11 rounded-full border px-4 text-[0.875rem] font-semibold transition-colors ${
                  filters.has(f.key) ? 'border-ob-accent bg-ob-accent text-ob-onaccent' : 'border-ob-border bg-ob-surface text-ob-accent hover:bg-ob-bg'
                }`}
              >
                {t(f.label)}
              </button>
            ))}
          </>
        )}
        <div role="group" aria-label={t('shelters.viewAs')} className="ml-auto flex rounded-full border border-ob-border bg-ob-surface p-1">
          {(['list', 'map'] as const).map((v) => (
            <button
              key={v}
              type="button"
              aria-pressed={view === v}
              onClick={() => setView(v)}
              className={`h-9 rounded-full px-3 text-[0.8125rem] font-semibold ${view === v ? 'bg-ob-accent text-ob-onaccent' : 'text-ob-muted hover:text-ob-text'}`}
            >
              {t(v === 'list' ? 'shelters.list' : 'shelters.map')}
            </button>
          ))}
        </div>
      </div>

      {firstLoad ? (
        <div className="mt-4 flex flex-col gap-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-32" />
          ))}
        </div>
      ) : (
        <>
          <section aria-live="polite" className="mt-4 rounded-xl border border-ob-border bg-ob-surface p-4">
            {error ? (
              <>
                <p className="text-[1rem] font-semibold text-ob-text">
                  {t('shelters.error')}{' '}
                  <button type="button" onClick={retry} className={`text-ob-accent hover:underline ${loading ? 'opacity-60' : ''}`}>
                    {t('action.retry')}
                  </button>
                </p>
                {data && lastChecked && (
                  <p className="mt-1 text-[0.9375rem] leading-relaxed text-ob-text">{t('shelters.lastChecked', { time: when(lastChecked) })}</p>
                )}
              </>
            ) : (
              <>
                {!listed && <p className="text-[1rem] font-semibold text-ob-text">{t('shelters.none.title')}</p>}
                {checkedAt && <p className="text-[0.875rem] text-ob-muted">{t('shelters.fema', { time: time(checkedAt) })}</p>}
              </>
            )}
            <p className="mt-1 text-[0.9375rem] leading-relaxed text-ob-text">
              {t('shelters.alsoCheck')}{' '}
              <a href="https://www.readyharris.org" target="_blank" rel="noreferrer" className="font-semibold text-ob-accent underline">
                readyharris.org
              </a>{' '}
              {t('shelters.orRedCross')}{' '}
              <a href="tel:+18007332767" className="whitespace-nowrap font-semibold text-ob-accent underline">
                1-800-733-2767
              </a>
              .
            </p>
          </section>

          {view === 'map' && (
            <div className="mt-4 h-[50vh] overflow-hidden rounded-xl border border-ob-border">
              <ShelterMap shelters={pins} />
            </div>
          )}

          {!listed ? (
            <section className="mt-6">
              <h2 className="text-[1.125rem] font-semibold text-ob-text">{t('shelters.venues.title')}</h2>
              <p className="mt-1 text-[0.9375rem] text-ob-text">{t('shelters.venues.body')}</p>
              <ul className="mt-3 flex flex-col gap-3">
                {venues.map(({ s, miles }) => (
                  <PlaceCard key={s.id} name={s.name} address={s.address} miles={miles} />
                ))}
              </ul>
            </section>
          ) : shown.length === 0 ? (
            <p className="mt-6 text-[0.9375rem] text-ob-muted">{t('shelters.noMatch')}</p>
          ) : (
            <ul className="mt-4 flex flex-col gap-3">
              {shown.map(({ s, miles }) => {
                const pct = s.capacity && s.occupancy != null ? Math.min(100, Math.round((s.occupancy / s.capacity) * 100)) : null;
                return (
                  <PlaceCard key={s.id} name={s.name} address={s.address} miles={miles} badge={<Badge status={s.status} />}>
                    <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[0.875rem] text-ob-text">
                      <li className={`flex items-center gap-1.5 ${s.petFriendly ? '' : 'text-ob-muted'}`}>
                        <PawIcon />
                        {t(s.petFriendly == null ? 'shelters.petsUnknown' : s.petFriendly ? 'shelters.pets' : 'shelters.noPets')}
                      </li>
                      <li className={`flex items-center gap-1.5 ${s.accessible ? '' : 'text-ob-muted'}`}>
                        <AccessIcon />
                        {t(s.accessible == null ? 'shelters.accessUnknown' : s.accessible ? 'shelters.accessible' : 'shelters.notAccessible')}
                      </li>
                    </ul>
                    {pct != null && s.capacity && s.occupancy != null ? (
                      <div className="mt-3">
                        <div className="flex justify-between text-[0.8125rem] text-ob-muted">
                          <span>{t('shelters.capacity')}</span>
                          <span className="font-mono tabular text-ob-text">
                            {s.occupancy.toLocaleString(locale)} / {s.capacity.toLocaleString(locale)}
                          </span>
                        </div>
                        <div className="mt-1 h-2 overflow-hidden rounded-full bg-ob-bg2" role="img" aria-label={t('shelters.capacityAria', { pct })}>
                          <div className="h-full rounded-full bg-ob-accent" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    ) : s.occupancy != null ? (
                      <p className="mt-2 text-[0.875rem] text-ob-text">{t('shelters.occupancy', { count: s.occupancy.toLocaleString(locale) })}</p>
                    ) : s.capacity ? (
                      <p className="mt-2 text-[0.875rem] text-ob-text">{t('shelters.room', { count: s.capacity.toLocaleString(locale) })}</p>
                    ) : null}
                  </PlaceCard>
                );
              })}
            </ul>
          )}
        </>
      )}
    </PageShell>
  );
}
