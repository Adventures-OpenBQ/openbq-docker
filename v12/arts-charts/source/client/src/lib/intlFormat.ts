// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

const held = new Map<string, Intl.DateTimeFormat>();

/**
 * One `Intl.DateTimeFormat` per locale and options, made once. Making a formatter costs far more than using one, and
 * the card's chrome asked for several on every render -- which, on a live chart, is every trade.
 */
export function dateFormat(locale: string | undefined, options: Intl.DateTimeFormatOptions = {}): Intl.DateTimeFormat {
  const key = `${locale ?? ""}|${JSON.stringify(options)}`;
  let format = held.get(key);
  if (format === undefined) held.set(key, format = new Intl.DateTimeFormat(locale, options));
  return format;
}
