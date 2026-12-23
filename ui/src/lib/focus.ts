// Focus that is never lost: when the control a reader is on goes away, the focus goes to what took its place.

import { useLayoutEffect, useRef } from 'react'
import type { FocusEvent, RefObject } from 'react'

/** What a region is given to keep the focus inside it. */
export interface KeptFocus {
    /** The region, which takes the focus itself when it has no row left: it needs a tabindex of -1. */
    ref: RefObject<HTMLElement | null>
    /** The focus came into it. */
    onFocus: (event: FocusEvent) => void
    /** The focus left it. */
    onBlur: () => void
}

/**
 * Keep the focus in a region whose controls come and go: a control that goes while it has the focus passes it to the
 * same control of the row now in its place, else of the last row, else to the region. A row is an `li`. Without this
 * the browser puts the focus back at the top of the page, and a keyboard or a screen reader loses its place.
 */
export function useKeptFocus(): KeptFocus {
    const ref = useRef<HTMLElement>(null)
    // Where the focus is, by row, or null while it is not here. React says nothing of a blur its own removal causes, so
    // a control that went is one this still holds.
    const held = useRef<number | null>(null)
    useLayoutEffect(() => {
        const region = ref.current
        const active = document.activeElement
        if (held.current === null || !region || (active !== null && active !== document.body)) {
            return
        }
        const rows = [...region.querySelectorAll('li')]
        const row = held.current < 0 ? undefined : (rows[held.current] ?? rows.at(-1))
        const next = row?.querySelector<HTMLElement>('[data-row-action]') ?? region
        next.focus()
    })
    return {
        ref,
        onFocus: (event) => {
            const row = event.target.closest('li')
            held.current = row ? [...(ref.current?.querySelectorAll('li') ?? [])].indexOf(row) : -1
        },
        onBlur: () => {
            held.current = null
        },
    }
}
