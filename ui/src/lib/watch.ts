// Hearing of a change to an artifact or a board as it lands, while its page is open (ui/DESIGN.md, "Following"): the
// page asks the server to answer once something has changed since what it last knew, reads just that again, and asks
// once more. Its polls stay as they were, for what the server cannot hear of, so nothing here need succeed.

import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent } from 'react'

import { ApiError, request, THREADS_POLL } from '@/lib/api'

/** What an artifact's page reads of it, apart from the rest, and a board's page all at once (louvre.core.watch). */
export type Part = 'artifact' | 'threads' | 'presence' | 'decisions' | 'board'

/** What a page watches: an artifact, or a board with all its frames. */
export type Watchable = 'artifact' | 'board'

/** The server's answer to a watch. */
export interface Watched {
    /** What to watch from next. */
    token: string
    /** The parts that changed; none when nothing did in the time. */
    changed: Part[]
    /** Whether the server let the page wait: false when too many wait already, or it is stopping. */
    held: boolean
}

/** How a watch reaches the server, the page, and the clock. */
export interface Watching {
    /** What is watched: read again when the reader may no longer read it, for the page to find out. */
    what: Watchable
    /** The token to watch from. */
    since: string
    /** Ends the watch, and the question it has open. */
    signal: AbortSignal
    /** Ask the server what has changed since a token; it answers once something has, or after a while. */
    ask: (since: string) => Promise<Watched>
    /** Read again what changed, given the token to watch from next; done once it is read. */
    onChange: (changed: readonly Part[], token: string) => Promise<unknown>
    /** Wait, in milliseconds. */
    pause: (ms: number) => Promise<void>
    /** The time, in milliseconds. */
    now: () => number
}

/** The most watches one browser holds, over all its pages, as each keeps a connection and it opens only six to one
 *  server that speaks HTTP/1.1, as `louvre up` does: past those, a comment would wait for a watch to end. */
export const PLACES = 3
/** How long the page waits before it asks again after a change, doubling while they come at once, in milliseconds: a
 *  burst of them, or a server that calls everything changed each time, is read at a bounded rate. */
export const FIRST_PAUSE = 250
/** The longest it waits after one, in milliseconds. What changes in a pause is told at once after it, which reads as
 *  more of the burst, so an agent's steady calls take the pause to its bound and keep it there: it is no longer than a
 *  reader may be left behind the agent they are talking with. */
export const LONGEST_PAUSE = 1000
/** How long an answer takes to come when changes are no longer coming at once, in milliseconds. */
export const SETTLED = 1000

/** How long the page waits after a failed watch, doubling with each until the longest, in milliseconds. */
export const FIRST_BACKOFF = 1000
/** The longest it waits after one. */
export const LONGEST_BACKOFF = 60_000
/** The statuses of what the reader may not read: signed out, out of their reach, or gone. */
const REFUSED: ReadonlySet<number> = new Set([401, 403, 404])
/** What each part is read by: the key of its queries, for an artifact or a board. */
const KEYS: Record<Part, (id: string) => string[]> = {
    artifact: (id) => ['artifact', id],
    threads: (id) => ['threads', id],
    presence: (id) => ['presence', id],
    // Every list of them, as a decision answered here changes how many await the reader, in the header.
    decisions: () => ['decisions'],
    board: (id) => ['board', id],
}

/** Watch an artifact or a board until told to stop. */
export async function watch({ what, since, signal, ask, onChange, pause, now }: Watching): Promise<void> {
    let token = since
    let failed = 0
    let rush = 0
    const stopped = () => signal.aborted
    while (!stopped()) {
        let wait = 0
        // What is being read again. The next question waits for it, as its answer would start the read over: on a slow
        // connection, one that keeps being started over never lands.
        let reading: Promise<unknown> | undefined
        const asked = now()
        try {
            // oxlint-disable-next-line eslint/no-await-in-loop -- one question at a time, each from the last's answer
            const said = await ask(token)
            if (stopped()) {
                return
            }
            failed = 0
            token = said.token
            if (said.changed.length > 0) {
                reading = onChange(said.changed, token)
                rush = now() - asked < SETTLED ? rush + 1 : 0
                wait = Math.min(FIRST_PAUSE * 2 ** rush, LONGEST_PAUSE)
            } else {
                rush = 0
            }
            if (!said.held) {
                wait = THREADS_POLL
            }
        } catch (error) {
            if (stopped()) {
                return
            }
            if (error instanceof ApiError && REFUSED.has(error.status)) {
                // Archived, or the reader signed out: the page finds out as it reads the artifact again, and ends its
                // watch unless the artifact was restored by then.
                reading = onChange([what], token)
                wait = THREADS_POLL
            } else {
                wait = Math.min(FIRST_BACKOFF * 2 ** failed, LONGEST_BACKOFF)
                failed++
            }
        }
        if (wait > 0) {
            // oxlint-disable-next-line eslint/no-await-in-loop -- as above
            await Promise.all([reading, pause(wait)])
        }
    }
}

/**
 * Keep one watch on an artifact, or on a board, while its page is shown and the browser has a place for it, from the
 * token its first read gave, and read again what changes. With no token, there is none: not read yet, no longer to be
 * read, or from a server that lets no page wait.
 */
export function useWatch(what: Watchable, id: string, token: string | null | undefined): void {
    const client = useQueryClient()
    const from = useEffectEvent(() => token ?? '')
    const enabled = Boolean(token)
    useEffect(() => {
        if (!enabled) {
            return
        }
        let since = from()
        let running: AbortController | null = null
        const sync = () => {
            if (document.visibilityState === 'hidden' || !(sharesPlaces() || document.hasFocus())) {
                running?.abort()
                running = null
            } else if (!running) {
                const { signal } = (running = new AbortController())
                void watch({
                    what,
                    since,
                    signal,
                    ask: (last) =>
                        placed(last, () =>
                            request<Watched>(
                                'GET',
                                `/api/${what}s/${encodeURIComponent(id)}/watch?since=${encodeURIComponent(last)}`,
                                undefined,
                                signal,
                            ),
                        ),
                    onChange: (changed, next) => {
                        since = next
                        return Promise.all(
                            changed.map((part) => client.invalidateQueries({ queryKey: KEYS[part](id) })),
                        )
                    },
                    pause: (ms) => paused(ms, signal),
                    now: () => performance.now(),
                })
            }
        }
        sync()
        document.addEventListener('visibilitychange', sync)
        window.addEventListener('focus', sync)
        window.addEventListener('blur', sync)
        return () => {
            document.removeEventListener('visibilitychange', sync)
            window.removeEventListener('focus', sync)
            window.removeEventListener('blur', sync)
            running?.abort()
        }
    }, [client, enabled, id, what])
}

/**
 * Whether this browser's pages can share out its places among them, by the Web Locks API. They cannot at a plain HTTP
 * address (`louvre up --listen`), so there only the page with the focus watches, which is one at most.
 */
function sharesPlaces(): boolean {
    return 'locks' in navigator
}

/** Ask in one of the browser's places; with none free, answer as a server that lets no more pages wait. */
async function placed(since: string, ask: () => Promise<Watched>): Promise<Watched> {
    if (!sharesPlaces()) {
        return ask()
    }
    for (let n = 0; n < PLACES; n++) {
        // oxlint-disable-next-line eslint/no-await-in-loop -- one place at a time, as the first free is enough
        const said = await navigator.locks.request(`louvre-watch-${n}`, { ifAvailable: true }, (place) =>
            place ? ask() : null,
        )
        if (said) {
            return said
        }
    }
    return { token: since, changed: [], held: false }
}

/** Wait `ms`, or until `signal` ends it. */
function paused(ms: number, signal: AbortSignal): Promise<void> {
    return new Promise((resolve) => {
        const done = () => {
            clearTimeout(timer)
            signal.removeEventListener('abort', done)
            resolve()
        }
        const timer = setTimeout(done, ms)
        signal.addEventListener('abort', done)
    })
}
