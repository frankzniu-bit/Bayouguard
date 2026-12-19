/* Features whose data the backend doesn't serve yet. Their fallbacks are
 * sample numbers, which a flood-safety app shouldn't show to real users, so
 * they stay hidden until the endpoint is live. Flip one to true once its
 * endpoint ships (see FRONTEND_STATUS.md). */

export const FEATURES = {
  /** Hourly risk chart on the result page and inspector (GET /forecast). */
  forecastChart: false,
  /** Road closures map layer (GET /roads). */
  roadsLayer: false,
  /** Community reports layer and "Report flooding here" (GET/POST /reports). */
  communityReports: false,
} as const;
