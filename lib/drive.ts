/* "Is it safe to drive?" — the worst answer any of our sources supports.
 * The risk score alone only reads the nearest bayou sensor, so official
 * alerts, our own forecast, the 6-hour outlook and missing data can each make
 * it stricter. One thing can make it calmer: our forecast can turn a HIGH
 * sensor's NO into CAUTION, never YES, when every other source is known to be
 * quiet. Pure function. */

import type { NwsAlert } from './nws';
import { RAIN_WARNING_IN } from './outlook';
import { TIER_RANK } from './theme';
import type { DriveVerdict, Outlook, SecondOpinion, Tier } from './types';

export interface DriveInputs {
  tier: Tier;
  outlook?: Outlook;
  /** Null when NWS couldn't be reached. */
  alerts: NwsAlert[] | null;
  /** False when the score rests on a stuck sensor or on demo data. */
  currentReading: boolean;
  /** Our own forecast for the scored gauge; null when there is none to use. */
  ours?: SecondOpinion | null;
  /** The backend itself scored a recent, dated reading, and its trend and the
   * rain ahead are known. Without them the outlook assumes no rise and no rain. */
  allSourcesKnown?: boolean;
}

export function driveVerdict({ tier, outlook, alerts, currentReading, ours, allSourcesKnown }: DriveInputs): DriveVerdict {
  if (alerts?.some((a) => a.level === 'warning')) return { state: 'NO', reason: 'nws' };
  if (
    tier === 'HIGH' &&
    ours === 'calm' &&
    currentReading &&
    allSourcesKnown &&
    alerts?.length === 0 &&
    // Not just "no WARNING": a WATCH means rain that matters is on its way.
    outlook?.level === 'CLEAR'
  ) {
    return { state: 'CAUTION', reason: 'forecast' };
  }
  if (tier === 'HIGH' || tier === 'CRITICAL') return { state: 'NO', reason: 'sensor' };
  // After the sensor: the words for a forecast are hedged, and must not replace firmer ones.
  if (ours === 'likely') return { state: 'NO', reason: 'forecast' };
  if (ours === 'held') return { state: 'NO', reason: 'held' };
  if (alerts && alerts.length > 0) return { state: 'CAUTION', reason: 'nws' };
  if (!currentReading) return { state: 'CAUTION', reason: 'unverified' };
  if (tier === 'MEDIUM') return { state: 'CAUTION', reason: 'sensor' };
  // Heavy rain floods streets even where the bayou has plenty of room.
  if (outlook && (outlook.level === 'WARNING' || outlook.rain6 >= RAIN_WARNING_IN)) {
    return { state: 'CAUTION', reason: 'outlook' };
  }
  // Last, so a caution people get without our forecast keeps its own reason.
  // Over flood-watch level, but the sensor above still has room before it floods.
  if (ours === 'flooding') return { state: 'CAUTION', reason: 'highWater' };
  if (ours === 'possible') return { state: 'CAUTION', reason: 'possible' };
  return { state: 'YES', reason: 'sensor' };
}

/** Tier for the "what to do now" list, so it matches the verdict and never reads calmer. */
export function actionTier(tier: Tier, drive: DriveVerdict): Tier {
  if (tier === 'CRITICAL') return tier;
  if (drive.state === 'NO') return 'HIGH';
  return drive.state === 'CAUTION' ? 'MEDIUM' : tier;
}

/** Whether our forecast alone made the verdict stricter than the score beside it, which can't see it. */
export function forecastOutranksScore(tier: Tier, drive: DriveVerdict): boolean {
  const ours = drive.reason === 'forecast' || drive.reason === 'held' || drive.reason === 'possible';
  return ours && TIER_RANK[actionTier(tier, drive)] > TIER_RANK[tier];
}
