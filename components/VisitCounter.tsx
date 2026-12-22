'use client';

/* Counts page visits with Vercel Web Analytics. Page URLs carry the address
 * someone looked up, so everything after the path is dropped before sending. */

import { Analytics, type BeforeSendEvent } from '@vercel/analytics/next';

const withoutAddress = (event: BeforeSendEvent) => ({ ...event, url: event.url.split(/[?#]/)[0] });

export default function VisitCounter() {
  return <Analytics beforeSend={withoutAddress} />;
}
