// How Louvre writes times, version numbers, and where an artifact came from.

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
    ['year', 365 * 24 * 3600],
    ['month', 30 * 24 * 3600],
    ['week', 7 * 24 * 3600],
    ['day', 24 * 3600],
    ['hour', 3600],
    ['minute', 60],
]
const RELATIVE = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })

/** Say how long ago an ISO 8601 time was, such as "3 hours ago", or "just now" within a minute. */
export function ago(iso: string, now: number = Date.now()): string {
    const seconds = Math.round((Date.parse(iso) - now) / 1000)
    for (const [unit, size] of UNITS) {
        if (Math.abs(seconds) >= size) {
            return RELATIVE.format(Math.trunc(seconds / size), unit)
        }
    }
    return 'just now'
}

const CLOCK = new Intl.DateTimeFormat('en', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })

/** Say when an ISO 8601 time was on the reader's clock, such as "14:32". */
export function clock(iso: string): string {
    return CLOCK.format(new Date(iso))
}

const DAY = new Intl.DateTimeFormat('en', { day: 'numeric', month: 'long' })
const DATE = new Intl.DateTimeFormat('en', { day: 'numeric', month: 'long', year: 'numeric' })

/**
 * Say when an ISO 8601 time was, to be read later too: "at 14:32", or "on December 23 at 14:32" on another day, with
 * its year if another.
 */
export function moment(iso: string, now: number = Date.now()): string {
    const [then, today] = [new Date(iso), new Date(now)]
    if (then.toDateString() === today.toDateString()) {
        return `at ${clock(iso)}`
    }
    const day = then.getFullYear() === today.getFullYear() ? DAY : DATE
    return `on ${day.format(then)} at ${clock(iso)}`
}

const NUMERALS: [number, string][] = [
    [1000, 'M'],
    [900, 'CM'],
    [500, 'D'],
    [400, 'CD'],
    [100, 'C'],
    [90, 'XC'],
    [50, 'L'],
    [40, 'XL'],
    [10, 'X'],
    [9, 'IX'],
    [5, 'V'],
    [4, 'IV'],
    [1, 'I'],
]

/** Write a version's number in roman numerals, as its pill shows it (ui/DESIGN.md, "Chrome"). */
export function roman(n: number): string {
    let left = n
    let out = ''
    for (const [value, numeral] of NUMERALS) {
        while (left >= value) {
            out += numeral
            left -= value
        }
    }
    return out || String(n)
}

/** The origin keys that name where an artifact came from, the most telling first. */
const ORIGIN_KEYS = ['canopy.ticket', 'ticket', 'canopy.report', 'canopy.repo', 'repo']

/** Name where an artifact came from by its origin: its ticket, say, or null when its origin is empty. */
export function provenance(origin: Record<string, string>): string | null {
    return provenancePair(origin)?.[1] ?? null
}

/** The origin pair that names where an artifact came from, as `provenance` names it, or null for an empty origin. */
export function provenancePair(origin: Record<string, string>): [string, string] | null {
    const key = ORIGIN_KEYS.find((k) => origin[k]) ?? Object.keys(origin).toSorted()[0]
    const value = key === undefined ? undefined : origin[key]
    return key === undefined || value === undefined ? null : [key, value]
}

/** Say how many of a thing there are, as "1 thread" or "3 threads". */
export function count(n: number, one: string, many = `${one}s`): string {
    return `${n} ${n === 1 ? one : many}`
}

/**
 * Say a point as Louvre quotes one, its latitude then its longitude to five places, and how sure a reading of it is,
 * such as "38.71238° N, 9.13987° W, within 12 m": the words the server gives a thread there.
 */
export function whereSaid([lon, lat]: readonly [number, number], accuracy: number | null): string {
    const north = `${Math.abs(lat).toFixed(5)}° ${lat >= 0 ? 'N' : 'S'}`
    const point = `${north}, ${Math.abs(lon).toFixed(5)}° ${lon >= 0 ? 'E' : 'W'}`
    return accuracy === null ? point : `${point}, within ${Math.ceil(accuracy).toLocaleString('en')} m`
}
