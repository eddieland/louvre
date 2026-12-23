// The trays of a reader's edits to one artifact, one for each version of it they changed, kept through a reload of the
// tab (REQUIREMENTS U22). The bridge reports changes faster than the page renders, so the newest tray is here, and a
// component reads it as it reads any store.

import { EMPTY, keyOf, restore, restoreSend, save, saveSend, sendKeyOf } from '@/lib/edits'
import type { Send, Tray } from '@/lib/edits'

/** What a reader has not sent on one version: their changes, and the note they were writing. */
export interface Unsent {
    /** The changes, with their undo and redo. */
    tray: Tray
    /** The note. */
    note: string
}

/** An artifact's trays, by version. */
export interface Trays {
    /** What is unsent on a version now. */
    get: (version: number) => Unsent
    /** Keep what is unsent on a version, all of it or some of it. */
    set: (version: number, unsent: Partial<Unsent>) => void
    /** What was sent and never answered, which may have arrived: the same until it is settled, or null. */
    pending: () => Send | null
    /** Keep what is about to be sent, before it is, or, null, no longer, now that it is answered. */
    hold: (send: Send | null) => void
    /** Hear of every change, until the function returned is called. */
    subscribe: (listener: () => void) => () => void
}

/** The tab's own storage, asked for only when used: a browser may refuse even that, which `restore` and `save` take. */
export const TAB: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> = {
    getItem: (key) => sessionStorage.getItem(key),
    setItem: (key, value) => sessionStorage.setItem(key, value),
    removeItem: (key) => sessionStorage.removeItem(key),
}

/** The trays open in this tab, by whose they are and of what. */
const OPEN = new Map<string, Trays>()

/**
 * A reader's trays of one artifact in this tab, the same ones each time its page is opened: a send still on its way as
 * the reader leaves the page and comes back is answered in the tray they come back to.
 */
export function traysIn(tab: string): Trays {
    const trays = OPEN.get(tab) ?? traysOf(tab, TAB)
    OPEN.set(tab, trays)
    return trays
}

/** Keep an artifact's trays, read back from `storage` and written to it as they change. */
export function traysOf(artifactId: string, storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>): Trays {
    const kept = new Map<number, Unsent>()
    const listeners = new Set<() => void>()
    const get = (version: number): Unsent => {
        const known = kept.get(version)
        if (known) {
            return known
        }
        const { tray, note } = restore(storage, keyOf(artifactId, version))
        const read = { tray: tray.changes.length > 0 ? tray : EMPTY, note }
        kept.set(version, read)
        return read
    }
    const tell = () => {
        for (const listener of listeners) {
            listener()
        }
    }
    let sending = restoreSend(storage, sendKeyOf(artifactId))
    return {
        get,
        set(version, unsent) {
            const now = { ...get(version), ...unsent }
            kept.set(version, now)
            save(storage, keyOf(artifactId, version), now.tray, now.note)
            tell()
        },
        pending: () => sending,
        hold(send) {
            sending = send
            saveSend(storage, sendKeyOf(artifactId), send)
            tell()
        },
        subscribe(listener) {
            listeners.add(listener)
            return () => void listeners.delete(listener)
        },
    }
}
