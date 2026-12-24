// What a version that landed changed out of the reader's view: how much is above it and how much below, for the page to
// say and to go to when they ask, never by itself (ui/DESIGN.md, "Following").

import { useEffect, useEffectEvent, useState } from 'react'
import type { RefObject } from 'react'

import type { Place } from '@/bridge/protocol'

/** How long the page is still before what it shows counts as seen, in milliseconds. */
const STILL = 150
/** What the edges of the screen hide of a passage, in pixels: nearly all of its line, and what is said at the foot. */
const HEAD = 8
const FOOT = 56

/** The changes out of view, by the way to them, each way the nearest first. */
export interface Outside {
    /** Those above. */
    above: string[]
    /** Those below. */
    below: string[]
}

/** Part the passages into those above the view, those below it, and those in it, in the frame's own pixels. */
export function partOf(
    places: Readonly<Record<string, Place>>,
    ids: readonly string[],
    view: Place,
): Outside & { within: string[] } {
    const parts = { above: [] as string[], below: [] as string[], within: [] as string[] }
    const placed = ids.flatMap((id) => (places[id] ? [{ id, at: places[id] }] : []))
    for (const { id, at } of placed.toSorted((a, b) => a.at.top - b.at.top)) {
        const where = at.bottom < view.top + HEAD ? 'above' : at.top > view.bottom - FOOT ? 'below' : 'within'
        parts[where].push(id)
    }
    return { ...parts, above: parts.above.toReversed() }
}

/** What a page tells of the version that landed, for what it changed out of view. */
export interface Landing {
    /** The landing and what it is compared with, or null for none: another one starts again. */
    key: string | null
    /** Its changes that the page has placed, by id. */
    ids: readonly string[]
    /** Where each is, in the frame's pixels. */
    places: Readonly<Record<string, Place>>
    /** The frame they are in. */
    frameRef: RefObject<HTMLIFrameElement | null>
    /** What covers the foot of the screen, such as a narrow screen's sheet while it is open, or null. */
    cover: () => HTMLElement | null
}

/** What is out of view now and not seen since the version landed, and what was out of view as it did. */
interface Found extends Outside {
    key: string
    /** The changes that have been in view, the page still. */
    seen: ReadonlySet<string>
    /** What a screen reader is told, once: how much was above and below at first. */
    said: string
}

/** Say how much is out of view, such as "2 changes above, 1 below", or nothing when all of it is in view. */
export function outsideSaid({ above, below }: Outside): string {
    const counted = [above.length > 0 ? 'above' : '', below.length > 0 ? 'below' : ''].filter(Boolean)
    return counted
        .map((way, i) => {
            const n = way === 'above' ? above.length : below.length
            return `${String(n)}${i === 0 ? ` change${n === 1 ? '' : 's'}` : ''} ${way}`
        })
        .join(', ')
}

/**
 * Follow which of a landing's changes the reader has not had in view, as they scroll: null with no landing, or before
 * its changes are placed.
 */
export function useOutside({ key, ids, places, frameRef, cover }: Landing): (Outside & { said: string }) | null {
    const [found, setFound] = useState<Found | null>(null)
    const look = useEffectEvent(() => {
        const frame = frameRef.current?.getBoundingClientRect()
        if (key === null || !frame || ids.length === 0) {
            return
        }
        const foot = innerHeight - (cover()?.offsetHeight ?? 0)
        const parts = partOf(places, ids, { top: -frame.top, bottom: foot - frame.top })
        setFound((was) => {
            const before = was?.key === key ? was : null
            const seen = new Set([...(before?.seen ?? []), ...parts.within])
            const above = parts.above.filter((id) => !seen.has(id))
            const below = parts.below.filter((id) => !seen.has(id))
            const same = before && String([above, below]) === String([before.above, before.below])
            return same && seen.size === before.seen.size
                ? before
                : { key, seen, above, below, said: before?.said ?? outsideSaid({ above, below }) }
        })
    })
    useEffect(() => {
        if (key === null) {
            return
        }
        let still = setTimeout(look)
        const moved = () => {
            clearTimeout(still)
            still = setTimeout(look, STILL)
        }
        globalThis.addEventListener('scroll', moved, { passive: true })
        globalThis.addEventListener('resize', moved)
        return () => {
            clearTimeout(still)
            globalThis.removeEventListener('scroll', moved)
            globalThis.removeEventListener('resize', moved)
        }
        // oxlint-disable-next-line react/exhaustive-effect-dependencies -- a page laid out again is looked at again
    }, [key, places, ids.length])
    return found?.key === key ? found : null
}
