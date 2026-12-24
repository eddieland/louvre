// The page kept where it is under its reader as a version lands (ui/DESIGN.md, "Following").

import { useEffect, useEffectEvent, useLayoutEffect, useRef } from 'react'
import type { RefObject } from 'react'

/** How long the page is kept still from the landing, in milliseconds: past its comparison's coming. */
const LANDING_MS = 3000

/** Where the page stands, in pixels: how far down it the frame starts, and how much of that is questions. */
interface Stood {
    start: number
    asked: number
}

/**
 * Keep the lines of the page in `frameRef` where they are on the screen for a while as `latest` grows, whatever comes
 * above it: what comes is scrolled past. The browser does so by itself only some of the time, and never at a page's
 * top, so meanwhile it is told not to. The reader scrolls as they like: only what moves the frame down the page is
 * made up for. What is returned does the same from now, for a version whose changes are marked later than it lands.
 *
 * The questions, in `askedRef`, are to be seen: one that comes where the reader can see it stays there. And a click
 * ends it, as what opens then is what the reader opened.
 */
export function useStandStill(
    latest: number,
    frameRef: RefObject<HTMLElement | null>,
    askedRef: RefObject<HTMLElement | null>,
): () => void {
    // Where the page stood when last laid out: a version's own coming has moved it by the time it can be measured.
    const last = useRef<Stood | null>(null)
    const landed = useRef(latest)
    const stood = useRef<Stood | null>(null)
    const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
    const free = () => {
        clearTimeout(timer.current)
        stood.current = null
        document.documentElement.style.overflowAnchor = ''
    }
    const stand = (from: Stood | null) => {
        stood.current ??= from
        document.documentElement.style.overflowAnchor = 'none'
        clearTimeout(timer.current)
        timer.current = setTimeout(free, LANDING_MS)
    }
    const measure = useEffectEvent(() => {
        last.current = standing(frameRef.current, askedRef.current)
    })
    const keep = useEffectEvent(() => {
        if (latest > landed.current) {
            landed.current = latest
            stand(last.current)
        }
        measure()
        const [was, now] = [stood.current, last.current]
        if (was === null || now === null) {
            return
        }
        const come = now.asked - was.asked
        const start = was.start + (come !== 0 && inView(was.start) ? come : 0)
        // A page is scrolled by whole pixels, and only as far as it goes: what is left over waits for the next change.
        const moved = Math.abs(now.start - start) >= 1 ? scrolledBy(now.start - start) : 0
        stood.current = { start: start + moved, asked: now.asked }
    })
    useLayoutEffect(() => keep())
    const leave = useEffectEvent(free)
    useEffect(() => {
        const clicked = () => leave()
        // What the page's own parts open or load above the frame moves it with no render of the page.
        const sized = new ResizeObserver(() => measure())
        sized.observe(document.body)
        globalThis.addEventListener('click', clicked, { capture: true })
        return () => {
            sized.disconnect()
            globalThis.removeEventListener('click', clicked, { capture: true })
            leave()
        }
    }, [])
    return () => stand(standing(frameRef.current, askedRef.current))
}

/** Where the page stands now, wherever it is scrolled to, or null with no frame. */
function standing(frame: HTMLElement | null, asked: HTMLElement | null): Stood | null {
    // The questions' room is as far as what is after them, their margin in it.
    const after = asked?.nextElementSibling
    return frame && { start: topOf(frame), asked: asked && after ? topOf(after) - topOf(asked) : 0 }
}

/** How far down the page an element starts, in pixels. */
function topOf(element: Element): number {
    return element.getBoundingClientRect().top + scrollY
}

/** Whether the reader sees what is right above a place this far down the page. */
function inView(start: number): boolean {
    return start > scrollY
}

/** Scroll the page at once, and say how far it went. Not in the hook: compiled, it would read `scrollY` only once. */
function scrolledBy(top: number): number {
    const was = scrollY
    scrollBy({ top, behavior: 'instant' })
    return scrollY - was
}
