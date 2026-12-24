import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, renderHook } from '@testing-library/react'
import { createElement } from 'react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, THREADS_POLL } from './api'
import { FIRST_BACKOFF, FIRST_PAUSE, LONGEST_BACKOFF, LONGEST_PAUSE, PLACES, SETTLED, useWatch, watch } from './watch'
import type { Part, Watched } from './watch'

/** An answer that takes a while to come, in milliseconds. */
interface Late {
    after: number
    answer: Watched
}

/** Watch a server that gives `answers` in turn, an error thrown, and stop as the page asks for one more. */
async function watched(...answers: (Watched | Late | Error)[]) {
    const stop = new AbortController()
    const asked: string[] = []
    const pauses: number[] = []
    const heard: (readonly Part[])[] = []
    const left = [...answers]
    let time = 0
    await watch({
        what: 'artifact',
        since: 't0',
        signal: stop.signal,
        ask: (since) => {
            asked.push(since)
            const answer = left.shift()
            if (answer === undefined) {
                stop.abort()
                return Promise.reject(new DOMException('stopped', 'AbortError'))
            }
            if (answer instanceof Error) {
                return Promise.reject(answer)
            }
            time += 'after' in answer ? answer.after : 0
            return Promise.resolve('after' in answer ? answer.answer : answer)
        },
        onChange: (changed) => Promise.resolve(heard.push(changed)),
        pause: (ms) => {
            pauses.push(ms)
            time += ms
            return Promise.resolve()
        },
        now: () => time,
    })
    return { asked, pauses, heard }
}

const none = (token: string): Watched => ({ token, changed: [], held: true })
const threads = (token: string): Watched => ({ token, changed: ['threads'], held: true })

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
    vi.stubGlobal('navigator', { locks: places() })
    return { open, made: () => made }
}

/** The browser's locks, each held until what took it is done. */
function places() {
    const held = new Set<string>()
    return {
        request: async (name: string, _options: LockOptions, take: (lock: object | null) => unknown) => {
            if (held.has(name)) {
                return take(null)
            }
            held.add(name)
            try {
                return await take({ name })
            } finally {
                held.delete(name)
            }
        },
    }
}

const client = new QueryClient()

function Wrapper({ children }: { children: ReactNode }) {
    return createElement(QueryClientProvider, { client }, children)
}

/** An artifact's page, which had `token` from its first read. */
function page(id: string, token: string | null) {
    return renderHook((given: { id: string; token: string | null }) => useWatch('artifact', given.id, given.token), {
        wrapper: Wrapper,
        initialProps: { id, token },
    })
}

function show(state: DocumentVisibilityState) {
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
    document.dispatchEvent(new Event('visibilitychange'))
}

describe('watch', () => {
    it('asks from the token the last answer gave, and says what changed', async () => {
        const found = await watched(none('t0'), { after: SETTLED, answer: threads('t1') })

        expect(found.asked).toEqual(['t0', 't0', 't1'])
        expect(found.heard).toEqual([['threads']])
        expect(found.pauses).toEqual([FIRST_PAUSE])
    })

    it('asks less often while changes keep coming at once, but never waits over a second', async () => {
        const found = await watched(...Array.from({ length: 12 }, (_, n) => threads(`t${n}`)))

        expect(found.pauses).toEqual([2 * FIRST_PAUSE, ...Array.from({ length: 11 }, () => LONGEST_PAUSE)])
        expect(LONGEST_PAUSE).toBeLessThanOrEqual(1000)
    })

    it('asks again only once what changed is read, however slow the connection', async () => {
        const stop = new AbortController()
        const slow = new EventTarget()
        const reading = new Promise((resolve) => {
            slow.addEventListener('read', resolve)
        })
        const ask = vi.fn<(since: string) => Promise<Watched>>((since) => {
            if (since === 't1') {
                stop.abort()
            }
            return Promise.resolve(threads('t1'))
        })
        const pause = vi.fn<(ms: number) => Promise<void>>(() => Promise.resolve())
        const done = watch({
            what: 'artifact',
            since: 't0',
            signal: stop.signal,
            ask,
            onChange: () => reading,
            pause,
            now: () => 0,
        })

        await vi.waitFor(() => expect(pause).toHaveBeenCalled())
        expect(ask).toHaveBeenCalledTimes(1)
        slow.dispatchEvent(new Event('read'))
        await done
        expect(ask).toHaveBeenCalledTimes(2)
    })

    it('is quick again once changes stop coming at once', async () => {
        const burst = [threads('t1'), threads('t2'), threads('t3')]
        const later = { after: SETTLED, answer: threads('t4') }

        expect((await watched(...burst, later)).pauses.at(-1)).toBe(FIRST_PAUSE)
        expect((await watched(...burst, none('t3'), threads('t4'))).pauses.at(-1)).toBe(2 * FIRST_PAUSE)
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

    it('has the page find out when the reader may not read it, and asks again no sooner than a poll', async () => {
        const found = await watched(new ApiError(404, 'not_found', 'no artifact'), none('t0'))

        expect(found.heard).toEqual([['artifact']])
        // Restored before the page found out, it is watched again.
        expect(found.asked).toEqual(['t0', 't0', 't0'])
        expect(found.pauses).toEqual([THREADS_POLL])
    })

    it('says nothing of an answer that comes once it is told to stop', async () => {
        const stop = new AbortController()
        const onChange = vi.fn<(changed: readonly Part[]) => Promise<void>>(() => Promise.resolve())

        await watch({
            what: 'artifact',
            since: 't0',
            signal: stop.signal,
            ask: () => {
                stop.abort()
                return Promise.resolve({ token: 't1', changed: ['artifact'], held: true })
            },
            onChange,
            pause: () => Promise.resolve(),
            now: () => 0,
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

    it('holds one watch while the page is shown, and none once its tab is hidden or it is left', async () => {
        const { open, made } = server()
        const shown = page('a_1', 't0')
        // A poll brings the artifact's token again; the watch open goes on from its own.
        shown.rerender({ id: 'a_1', token: 't1' })
        expect([...open]).toEqual(['/api/artifacts/a_1/watch?since=t0'])
        expect(made()).toBe(1)

        show('hidden')
        expect(open.size).toBe(0)
        show('visible')
        await vi.waitFor(() => expect(open.size).toBe(1))

        shown.rerender({ id: 'a_2', token: 't5' })
        await vi.waitFor(() => expect(open.size).toBe(1))
        expect([...open]).toEqual(['/api/artifacts/a_2/watch?since=t5'])
        shown.unmount()
        expect(open.size).toBe(0)
    })

    it('watches a board as it does an artifact, and reads it again when it is refused', async () => {
        const { open } = server()
        renderHook(() => useWatch('board', 'b_1', 't0'), { wrapper: Wrapper })
        expect([...open]).toEqual(['/api/boards/b_1/watch?since=t0'])

        cleanup()
        const read = vi.spyOn(client, 'invalidateQueries')
        vi.stubGlobal('fetch', () =>
            Promise.resolve(Response.json({ code: 'not_found', message: '' }, { status: 404 })),
        )
        renderHook(() => useWatch('board', 'b_1', 't0'), { wrapper: Wrapper })
        await vi.waitFor(() => expect(read).toHaveBeenCalledWith({ queryKey: ['board', 'b_1'] }))
    })

    it('holds none where the server lets no page wait, nor while the artifact is refused', async () => {
        const { open, made } = server()
        const shown = page('a_1', null)
        expect(made()).toBe(0)

        shown.rerender({ id: 'a_1', token: 't1' })
        await vi.waitFor(() => expect([...open]).toEqual(['/api/artifacts/a_1/watch?since=t1']))
        shown.rerender({ id: 'a_1', token: null })
        expect(open.size).toBe(0)
        // It comes back, and is watched from what the page read then.
        shown.rerender({ id: 'a_1', token: 't2' })
        await vi.waitFor(() => expect([...open]).toEqual(['/api/artifacts/a_1/watch?since=t2']))
    })

    it('leaves connections free of watches, however many pages are shown', async () => {
        const { made } = server()
        for (let n = 0; n < 2 * PLACES; n++) {
            page(`a_${n}`, 't0')
        }
        await vi.waitFor(() => expect(made()).toBe(PLACES))
        await new Promise<void>((resolve) => {
            setTimeout(resolve, 0)
        })

        expect(made()).toBe(PLACES)
    })

    it('watches from the page with the focus alone where the browser shares no places', () => {
        const { open } = server()
        // As at a plain HTTP address.
        vi.stubGlobal('navigator', {})
        const focus = vi.spyOn(document, 'hasFocus').mockReturnValue(false)
        page('a_1', 't0')
        expect(open.size).toBe(0)

        focus.mockReturnValue(true)
        globalThis.dispatchEvent(new Event('focus'))
        expect(open.size).toBe(1)
        // The artifact's own frame has it, which is in the page.
        globalThis.dispatchEvent(new Event('blur'))
        expect(open.size).toBe(1)

        focus.mockReturnValue(false)
        globalThis.dispatchEvent(new Event('blur'))
        expect(open.size).toBe(0)
    })
})
