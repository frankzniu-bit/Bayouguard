/* "Is it safe to drive?" — the worst answer any of our sources supports.
 * The risk score alone only reads the nearest bayou sensor, so official
 * alerts, the 6-hour outlook and missing data can each make it stricter;
 * nothing can make it calmer. Pure function. */

import type { NwsAlert } from './nws';
import { RAIN_WARNING_IN } from './outlook';
import type { DriveVerdict, Outlook, Tier } from './types';

export interface DriveInputs {
  tier: Tier;
  outlook?: Outlook;
  /** Null when NWS couldn't be reached. */
  alerts: NwsAlert[] | null;
  /** False when the score rests on a stuck sensor or on demo data. */
  currentReading: boolean;
}

export function driveVerdict({ tier, outlook, alerts, currentReading }: DriveInputs): DriveVerdict {
  if (alerts?.some((a) => a.level === 'warning')) return { state: 'NO', reason: 'nws' };
  if (tier === 'HIGH' || tier === 'CRITICAL') return { state: 'NO', reason: 'sensor' };
  if (alerts && alerts.length > 0) return { state: 'CAUTION', reason: 'nws' };
  if (!currentReading) return { state: 'CAUTION', reason: 'unverified' };
  if (tier === 'MEDIUM') return { state: 'CAUTION', reason: 'sensor' };
  // Heavy rain floods streets even where the bayou has plenty of room.
  if (outlook && (outlook.level === 'WARNING' || outlook.rain6 >= RAIN_WARNING_IN)) {
    return { state: 'CAUTION', reason: 'outlook' };
  }
  return { state: 'YES', reason: 'sensor' };
}

/** Tier for the "what to do now" list, so it never reads calmer than the verdict. */
export function actionTier(tier: Tier, drive: DriveVerdict): Tier {
  if (tier === 'CRITICAL' || tier === 'HIGH') return tier;
  if (drive.state === 'NO') return 'HIGH';
  return drive.state === 'CAUTION' ? 'MEDIUM' : tier;
}
