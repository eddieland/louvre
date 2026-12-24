// The version of each artifact the reader last saw in this tab, on its own page or on a board: what a board tells a new
// version by, and marks its changes since (ui/DESIGN.md, "Boards").

import { TAB } from '@/lib/trays'

/** Where the versions are kept: the tab's own storage, which a browser may refuse. */
type Kept = Pick<Storage, 'getItem' | 'setItem'>

/** The version of an artifact the reader last saw, or null for one not seen in this tab. */
export function lastSeen(artifactId: string, kept: Kept = TAB): number | null {
    try {
        const seen = Number(kept.getItem(keyOf(artifactId)))
        return Number.isInteger(seen) && seen > 0 ? seen : null
    } catch {
        return null
    }
}

/** Keep that the reader has seen a version of an artifact. */
export function saw(artifactId: string, version: number, kept: Kept = TAB): void {
    try {
        kept.setItem(keyOf(artifactId), String(version))
    } catch {
        // Nowhere to keep it: a board then says of no version that it is new.
    }
}

function keyOf(artifactId: string): string {
    return `louvre:seen:${artifactId}`
}
