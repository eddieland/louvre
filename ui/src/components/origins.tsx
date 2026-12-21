import { Link } from '@tanstack/react-router'

import type { OriginFilter } from '@/lib/api'

/** What an origin filter row lists, and where its links go. */
export interface OriginFiltersProps {
    /** The pairs to offer, the most used first. */
    origins: OriginFilter[]
    /** Whether each pair says how many artifacts carry it: a catalogue's does, the inbox's does not. */
    counted?: boolean
}

/**
 * The origin pairs a list's artifacts carry, each a link to the same page filtered by it, such as one repository's
 * artifacts (ui/DESIGN.md, "Catalogue"). Nothing when there are none.
 */
export function OriginFilters({ origins, counted = true }: OriginFiltersProps) {
    if (origins.length === 0) {
        return null
    }
    return (
        <nav className="origin-filters" aria-label="Filter by where artifacts came from">
            {origins.map((origin) => (
                <Link
                    key={`${origin.key}\u0000${origin.value}`}
                    to="."
                    search={{ origin: { [origin.key]: origin.value } }}
                    className="origin-filter"
                    title={`Every artifact whose ${origin.key} is ${origin.value}`}
                >
                    {origin.value}
                    {counted ? <span className="text-muted"> {origin.artifacts}</span> : null}
                </Link>
            ))}
        </nav>
    )
}
