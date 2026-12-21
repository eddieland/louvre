// What a catalogue's URL asks of it (ui/DESIGN.md, "Catalogue"), checked, as a URL is anyone's to write.

/** The most characters a search may hold, as the API takes it (louvre.core.search.MAX_QUERY). */
export const MAX_QUERY = 200

/** What a catalogue's URL asks of it. */
export interface CatalogueSearch {
    /** The origin pairs every artifact listed holds, such as its ticket. */
    origin?: Record<string, string>
    /** The words every artifact listed holds, in its title, its words, or its comments. */
    q?: string
}

/**
 * Read a catalogue's search: an origin that is an object of strings, with a pair or more, or none at all; and words
 * to search for, none when blank or past the most a search holds.
 */
export function catalogueSearch(search: Record<string, unknown>): CatalogueSearch {
    const origin = originOf(search.origin)
    const q = typeof search.q === 'string' ? search.q.trim() : ''
    return {
        ...(origin === undefined ? {} : { origin }),
        ...(q === '' || q.length > MAX_QUERY ? {} : { q }),
    }
}

function originOf(origin: unknown): Record<string, string> | undefined {
    if (typeof origin !== 'object' || origin === null || Array.isArray(origin)) {
        return undefined
    }
    const pairs: [string, string][] = []
    for (const [key, value] of Object.entries(origin)) {
        if (typeof value !== 'string') {
            return undefined
        }
        pairs.push([key, value])
    }
    return pairs.length === 0 ? undefined : Object.fromEntries(pairs)
}

/** Whether an artifact's origin holds every pair of a filter, as the server's `origin @>` does. */
export function holds(origin: Record<string, string>, filter: Record<string, string>): boolean {
    return Object.entries(filter).every(([key, value]) => origin[key] === value)
}

/**
 * The origin pairs a list of origins carries, with how many carry each, the most first, then by key and value: at most
 * as many as the catalogue offers (louvre.core.store.MOST_ORIGINS).
 */
export function originsOf(
    origins: Record<string, string>[],
    most = 8,
): { key: string; value: string; artifacts: number }[] {
    const counted = new Map<string, { key: string; value: string; artifacts: number }>()
    for (const origin of origins) {
        for (const [key, value] of Object.entries(origin)) {
            const id = `${key}\u0000${value}`
            const seen = counted.get(id)
            counted.set(id, { key, value, artifacts: (seen?.artifacts ?? 0) + 1 })
        }
    }
    return [...counted.values()].toSorted((a, b) => byUse(a, b)).slice(0, most)
}

function byUse(a: { key: string; value: string; artifacts: number }, b: typeof a): number {
    if (a.artifacts !== b.artifacts) {
        return b.artifacts - a.artifacts
    }
    return a.key === b.key ? a.value.localeCompare(b.value, 'en') : a.key.localeCompare(b.key, 'en')
}
