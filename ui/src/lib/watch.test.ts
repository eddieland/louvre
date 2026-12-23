import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, renderHook } from '@testing-library/react'
import { createElement } from 'react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, THREADS_POLL } from './api'
import { FIRST_BACKOFF, LONGEST_BACKOFF, useWatch, watch } from './watch'
import type { Part, Watched } from './watch'

/** Watch a server that gives `answers` in turn, an error thrown, and stop as the page asks for one more. */
async function watched(...answers: (Watched | Error)[]) {
    const stop = new AbortController()
    const asked: string[] = []
    const pauses: number[] = []
    const heard: (readonly Part[])[] = []
    const left = [...answers]
    await watch({
        since: 't0',
        signal: stop.signal,
        ask: (since) => {
            asked.push(since)
            const answer = left.shift()
            if (answer === undefined) {
                stop.abort()
                return Promise.reject(new DOMException('stopped', 'AbortError'))
            }
            return answer instanceof Error ? Promise.reject(answer) : Promise.resolve(answer)
        },
        onChange: (changed) => void heard.push(changed),
        pause: (ms) => {
            pauses.push(ms)
            return Promise.resolve()
        },
    })
    return { asked, pauses, heard }
}

const none = (token: string): Watched => ({ token, changed: [], held: true })

/** The page's watches as a browser would make them: each question open until it is answered or ended. */
function server() {
    const open = new Set<string>()
    let made = 0
    const fetched = vi.fn<(path: string, init: RequestInit) => Promise<Response>>((path, init) => {
        made++
        open.add(path)
        return new Promise<Response>((_resolve, reject) => {
            init.signal?.addEventListener('abort', () => {
                open.delete(path)
                reject(new DOMException('stopped', 'AbortError'))
            })
        })
    })
    vi.stubGlobal('fetch', fetched)
    return { open, made: () => made }
}

const client = new QueryClient()

function Wrapper({ children }: { children: ReactNode }) {
    return createElement(QueryClientProvider, { client }, children)
}

/** An artifact's page, which had `token` from its first read. */
function page(id: string, token: string | null) {
    return renderHook((given: { id: string; token: string | null }) => useWatch(given.id, given.token), {
        wrapper: Wrapper,
        initialProps: { id, token },
    })
}

function show(state: DocumentVisibilityState) {
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
    document.dispatchEvent(new Event('visibilitychange'))
}

describe('watch', () => {
    it('asks from the token the last answer gave, at once, and says what changed', async () => {
        const found = await watched(none('t0'), { token: 't1', changed: ['threads'], held: true })

        expect(found.asked).toEqual(['t0', 't0', 't1'])
        expect(found.heard).toEqual([['threads']])
        expect(found.pauses).toEqual([])
    })

    it('waits as long as a poll when the server lets it wait no more', async () => {
        const found = await watched({ token: 't0', changed: [], held: false })

        expect(found.pauses).toEqual([THREADS_POLL])
    })

    it('waits longer after each failure, to a bound, and afresh after an answer', async () => {
        const down = new TypeError('Failed to fetch')
        const found = await watched(...Array.from({ length: 8 }, () => down), none('t0'), down)

        expect(found.pauses.slice(0, 3)).toEqual([FIRST_BACKOFF, 2 * FIRST_BACKOFF, 4 * FIRST_BACKOFF])
        expect(found.pauses[7]).toBe(LONGEST_BACKOFF)
        expect(found.pauses[8]).toBe(FIRST_BACKOFF)
        expect(new Set(found.asked)).toEqual(new Set(['t0']))
    })

    it('stops when the reader may not read it, and has the page find out', async () => {
        const found = await watched(new ApiError(404, 'not_found', 'no artifact'), none('t0'))

        expect(found.asked).toEqual(['t0'])
        expect(found.heard).toEqual([['artifact']])
    })

    it('says nothing of an answer that comes once it is told to stop', async () => {
        const stop = new AbortController()
        const onChange = vi.fn<(changed: readonly Part[]) => void>()

        await watch({
            since: 't0',
            signal: stop.signal,
            ask: () => {
                stop.abort()
                return Promise.resolve({ token: 't1', changed: ['artifact'], held: true })
            },
            onChange,
            pause: () => Promise.resolve(),
        })

        expect(onChange).not.toHaveBeenCalled()
    })
})

describe('useWatch', () => {
    afterEach(() => {
        cleanup()
        vi.unstubAllGlobals()
        vi.restoreAllMocks()
    })

    it('holds one watch while the page is shown, and none once its tab is hidden or it is left', () => {
        const { open, made } = server()
        const shown = page('a_1', 't0')
        // A poll brings the artifact's token again; the watch open goes on from its own.
        shown.rerender({ id: 'a_1', token: 't1' })
        expect([...open]).toEqual(['/api/artifacts/a_1/watch?since=t0'])
        expect(made()).toBe(1)

        show('hidden')
        expect(open.size).toBe(0)
        show('visible')
        expect(open.size).toBe(1)

        shown.rerender({ id: 'a_2', token: 't5' })
        expect([...open]).toEqual(['/api/artifacts/a_2/watch?since=t5'])
        shown.unmount()
        expect(open.size).toBe(0)
    })

    it('holds none where the server lets no page wait', () => {
        const { made } = server()
        page('a_1', null)

        expect(made()).toBe(0)
    })
})
