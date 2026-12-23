// Hearing of a change to an artifact as it lands, while its page is open (ui/DESIGN.md, "Following"): the page asks
// the server to answer once something has changed since what it last knew, reads just that again, and asks once more.
// Its polls stay as they were, for what the server cannot hear of, so nothing here need succeed.

import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent } from 'react'

import { ApiError, request, THREADS_POLL } from '@/lib/api'

/** What the page reads of an artifact, apart from the rest (louvre.core.watch.Part). */
export type Part = 'artifact' | 'threads' | 'presence' | 'decisions'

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
    /** The token to watch from. */
    since: string
    /** Ends the watch, and the question it has open. */
    signal: AbortSignal
    /** Ask the server what has changed since a token; it answers once something has, or after a while. */
    ask: (since: string) => Promise<Watched>
    /** Read again what changed, given the token to watch from next. */
    onChange: (changed: readonly Part[], token: string) => void
    /** Wait, in milliseconds. */
    pause: (ms: number) => Promise<void>
}

/** How long the page waits after a failed watch, doubling with each until the longest, in milliseconds. */
export const FIRST_BACKOFF = 1000
/** The longest it waits after one. */
export const LONGEST_BACKOFF = 60_000
/** The statuses of an artifact the reader may not read: signed out, out of their reach, or gone. */
const REFUSED: ReadonlySet<number> = new Set([401, 403, 404])
/** What each part is read by: the key of its queries, for an artifact. */
const KEYS: Record<Part, (id: string) => string[]> = {
    artifact: (id) => ['artifact', id],
    threads: (id) => ['threads', id],
    presence: (id) => ['presence', id],
    // Every list of them, as a decision answered here changes how many await the reader, in the header.
    decisions: () => ['decisions'],
}

/** Watch an artifact until told to stop, or until the server says the reader may not read it. */
export async function watch({ since, signal, ask, onChange, pause }: Watching): Promise<void> {
    let token = since
    let failed = 0
    const stopped = () => signal.aborted
    while (!stopped()) {
        let wait = 0
        try {
            // oxlint-disable-next-line eslint/no-await-in-loop -- one question at a time, each from the last's answer
            const said = await ask(token)
            if (stopped()) {
                return
            }
            failed = 0
            token = said.token
            if (said.changed.length > 0) {
                onChange(said.changed, token)
            }
            wait = said.held ? 0 : THREADS_POLL
        } catch (error) {
            if (stopped()) {
                return
            }
            if (error instanceof ApiError && REFUSED.has(error.status)) {
                // Archived, or the reader signed out: the page finds out as it reads the artifact again.
                onChange(['artifact'], token)
                return
            }
            wait = Math.min(FIRST_BACKOFF * 2 ** failed, LONGEST_BACKOFF)
            failed++
        }
        if (wait > 0) {
            // oxlint-disable-next-line eslint/no-await-in-loop -- as above
            await pause(wait)
        }
    }
}

/**
 * Keep one watch on an artifact while its page is shown, from the token its first read gave, and read again what
 * changes. With no token yet, or from a server that lets no page wait, there is none.
 */
export function useWatch(id: string, token: string | null | undefined): void {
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
            if (document.visibilityState === 'hidden') {
                running?.abort()
                running = null
            } else if (!running) {
                const { signal } = (running = new AbortController())
                void watch({
                    since,
                    signal,
                    ask: (last) =>
                        request<Watched>(
                            'GET',
                            `/api/artifacts/${encodeURIComponent(id)}/watch?since=${encodeURIComponent(last)}`,
                            undefined,
                            signal,
                        ),
                    onChange: (changed, next) => {
                        since = next
                        for (const part of changed) {
                            void client.invalidateQueries({ queryKey: KEYS[part](id) })
                        }
                    },
                    pause: (ms) => paused(ms, signal),
                })
            }
        }
        sync()
        document.addEventListener('visibilitychange', sync)
        return () => {
            document.removeEventListener('visibilitychange', sync)
            running?.abort()
        }
    }, [client, enabled, id])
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
