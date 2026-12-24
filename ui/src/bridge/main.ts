// The bridge: the one script Louvre adds to an artifact's page, at its end, inside the sandboxed frame.
//
// It reads the page's text as the server does (./text), finds each thread's passage in it, and marks it with the CSS
// Custom Highlight API, which paints over the page's own text and changes none of its markup. It tells the page that
// frames it where each passage is and how tall the page is, so the frame grows to the page and the margin sets each
// thread level with its passage, and it quotes what the reader selects as an anchor. The page it was added to keeps
// working as its author wrote it; the bridge's only elements, a stylesheet and the threads' numbers, are marked
// data-louvre, and the text skips them.
//
// On a map drawn by Louvre's map kit, a thread may be on a place rather than words, and so may a decision's option;
// while versions are compared, the features the later one changed are lit there. The kit and the bridge speak by
// events on the document: the kit says what the reader tapped (louvre:pick), where each place's mark sits
// (louvre:spots), and which one was tapped (louvre:click); the bridge says which places and changes to mark
// (louvre:marks), and which to show, panning and zooming the map to it (louvre:show). The bridge passes on what the
// kit says as it does a selection, and trusts it no further (D008).
//
// It also passes on what the page's own scripts threw, and the loads the page's policy refused, which a line before
// them kept (louvre.web.app.WATCH), so Louvre can tell the page's agent (louvre.core.page_errors). The page's scripts
// could report the same themselves: it is the page's word about itself, and no more.
//
// In edit mode (./editing) the reader changes the page itself, and what the page's clicks and keys do is the editor's.

import { CHANNEL, KEYS, mapPlaceOf, pageErrorOf } from './protocol'
import type { Colors, FromBridge, MapChange, MapPlace, Mark, Place, Selected, ToBridge } from './protocol'
import { controlOf, CONTROLS, controlWords, ELEMENTS, labelOf, nameOf, wordsOf } from './elements'
import { editingOf } from './editing'
import { locate, quote, readText } from './text'
import type { Anchor, PageText } from './text'

/** The most characters of a passage, as the server's MAX_EXACT. */
const MAX_EXACT = 4000
/** How many layouts in a row may grow the page with the frame before the page is taken to fill whatever it is given. */
const RUNAWAY = 3

function own(element: Element): boolean {
    return element instanceof HTMLElement && 'louvre' in element.dataset
}

/** A place's thread, as the bridge asks the map kit to mark it. */
interface PlaceMark {
    /** The thread's id, or a draft's. */
    id: string
    /** Its number in the margin, or null. */
    n: number | null
    /** Open, resolved, a draft, or a decision's option, which the kit draws only while it is lit. */
    state: Mark['state']
    /** Whether it is active or hovered. */
    lit: boolean
    /** Where it is. */
    place: MapPlace
}

/** A feature a later version changed, as the bridge asks the map kit to light it. */
interface ChangeMark extends MapChange {
    /** The change's id, as the margin's note has it. */
    mark: string
    /** Whether it is active or hovered. */
    lit: boolean
}

/**
 * A color the bridge was given, the change token, at its full strength as `#rrggbb`, for the lines of a map: its red,
 * green, and blue, its alpha left off.
 */
function opaque(color: string): string {
    if (color.startsWith('#')) {
        return color.slice(0, 7)
    }
    const parts = (color.match(/[\d.]+/gu) ?? []).slice(0, 3).map(Number)
    return parts.length === 3 ? `#${parts.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}` : color
}

function finite(value: unknown): value is number {
    return typeof value === 'number' && Number.isFinite(value)
}

/** Read what the kit says the reader picked on a map, or null when it says nothing the bridge can pass on. */
function pickOf(detail: unknown): Selected | null {
    if (typeof detail !== 'object' || detail === null) {
        return null
    }
    const { place, words, top, bottom, left, right } = detail as Record<string, unknown>
    const read = mapPlaceOf(place)
    if (!read || typeof words !== 'string' || !words) {
        return null
    }
    if (!finite(top) || !finite(bottom) || !finite(left) || !finite(right)) {
        return null
    }
    return { anchor: { exact: words, prefix: '', suffix: '' }, place: read, top, bottom, left, right, label: null }
}

/** Where the kit says each place's thread sits: on a map element, from its top, as the page last laid it out. */
interface Spots {
    /** The map's element. */
    map: Element
    /** Each thread's spot, from the map's top. */
    at: Record<string, Place>
}

/** Read where the kit says each place's thread sits, or null when it says nothing the bridge can use. */
function spotsOf(detail: unknown): Spots | null {
    if (typeof detail !== 'object' || detail === null) {
        return null
    }
    const { map, spots } = detail as Record<string, unknown>
    if (!(map instanceof Element) || typeof spots !== 'object' || spots === null) {
        return null
    }
    const at: Record<string, Place> = {}
    for (const [id, spot] of Object.entries(spots)) {
        const { top, bottom } = (spot ?? {}) as Record<string, unknown>
        if (finite(top) && finite(bottom)) {
            at[id] = { top, bottom }
        }
    }
    return { map, at }
}

function start(): void {
    const host = globalThis.parent
    if (host === globalThis.window) {
        // Opened alone, not in Louvre's frame: there is nothing to tell.
        return
    }
    const send = (message: FromBridge) => host.postMessage(message, '*')
    // What the page threw before the bridge ran, kept by the watch, then each as it comes.
    const seen = globalThis as { louvreErrors?: unknown; louvreReport?: unknown }
    const reportError = (value: unknown) => {
        const error = pageErrorOf(value)
        if (error) {
            send({ channel: CHANNEL, type: 'error', error })
        }
    }
    if (Array.isArray(seen.louvreErrors)) {
        for (const kept of seen.louvreErrors as unknown[]) {
            reportError(kept)
        }
    }
    seen.louvreReport = reportError
    const doc = document
    const editing = editingOf({ doc, send, moved: () => refresh(false) })
    const sheet = doc.createElement('style')
    sheet.dataset['louvre'] = ''
    const numbers = doc.createElement('div')
    numbers.dataset['louvre'] = ''
    numbers.setAttribute('aria-hidden', 'true')
    numbers.style.cssText = 'position:absolute;top:0;left:0;width:0;height:0;pointer-events:none;z-index:2147483647'
    ;((doc.body as HTMLElement | null) ?? doc.documentElement).append(sheet, numbers)

    // The page's text as it is now: null once its nodes or words changed, until it is asked for.
    let read: PageText | null = null
    const text = () => (read ??= readText(doc.documentElement, own))
    let marks: Mark[] = []
    let active: string | null = null
    let hover: string | null = null
    let colors: Colors | null = null
    let ranges = new Map<string, Range>()
    let lastHeight = 0
    let lastViewport = 0
    let growing = 0
    let pending = 0
    let reread = false
    // Where each place's thread sits on a map, as the kit last said; and whether what is selected is a place.
    let spots: Spots | null = null
    let picked = false
    // Whether the page has made an answer of the click it is hearing.
    let answered = false

    const passage = (anchor: Anchor): Range | null => {
        const at = locate(text().text, anchor)
        return at === null ? null : text().range(at, at + anchor.exact.length)
    }

    const locateAll = () => {
        ranges = new Map()
        for (const mark of marks) {
            if (mark.place || mark.change) {
                continue
            }
            const range = editing.place(mark.anchor) ?? passage(mark.anchor)
            if (range) {
                ranges.set(mark.id, range)
            }
        }
    }

    const paint = () => {
        if (colors) {
            const css =
                `::highlight(louvre-rest){background-color:${colors.rest}}` +
                `::highlight(louvre-strong){background-color:${colors.strong}}` +
                `::highlight(louvre-resolved){background-color:${colors.resolved}}` +
                `::highlight(louvre-change){background-color:${colors.change}}` +
                `::highlight(louvre-change-strong){background-color:${colors.changeStrong}}` +
                `::highlight(louvre-working){text-decoration:underline 2px ${colors.accent}}` +
                'html[data-louvre-pointer],html[data-louvre-pointer] *{cursor:pointer!important}'
            // Written only when it changes: the browser styles the whole page again for it, on every key typed.
            if (sheet.textContent !== css) {
                sheet.textContent = css
            }
        }
        const rest: Range[] = []
        const strong: Range[] = []
        const resolved: Range[] = []
        const change: Range[] = []
        const changeStrong: Range[] = []
        const working: Range[] = []
        const shown: [Mark, Range][] = []
        for (const mark of marks) {
            const range = ranges.get(mark.id)
            if (!range || mark.state === 'removed') {
                continue
            }
            const lit = mark.id === active || mark.id === hover
            if (mark.state === 'resolved') {
                if (lit) {
                    resolved.push(range)
                }
            } else if (mark.state === 'change') {
                ;(lit ? changeStrong : change).push(range)
            } else if (mark.state === 'passage') {
                if (lit) {
                    strong.push(range)
                }
            } else {
                ;(lit ? strong : rest).push(range)
            }
            if (mark.working) {
                working.push(range)
            }
            shown.push([mark, range])
        }
        if ('highlights' in CSS) {
            CSS.highlights.set('louvre-rest', new Highlight(...rest))
            const lit = new Highlight(...strong)
            lit.priority = 1
            CSS.highlights.set('louvre-strong', lit)
            CSS.highlights.set('louvre-resolved', new Highlight(...resolved))
            CSS.highlights.set('louvre-change', new Highlight(...change))
            const changeLit = new Highlight(...changeStrong)
            changeLit.priority = 1
            CSS.highlights.set('louvre-change-strong', changeLit)
            const under = new Highlight(...working)
            under.priority = 2
            CSS.highlights.set('louvre-working', under)
        }
        const placed: HTMLElement[] = []
        for (const [mark, range] of shown) {
            const rects = [...range.getClientRects()]
            const [first, last] = [rects[0], rects.at(-1)]
            const dot = mark.working && first ? disc(range, first) : null
            if (dot) {
                placed.push(dot)
            }
            if (mark.n === null || !last) {
                continue
            }
            const n = doc.createElement('span')
            n.textContent = String(mark.n)
            n.style.cssText =
                `position:absolute;left:${last.right + scrollX + 1}px;top:${last.top + scrollY - 6}px;` +
                `font:600 11px/1 system-ui,sans-serif;color:${colors?.accent ?? 'inherit'}`
            placed.push(n)
        }
        numbers.replaceChildren(...placed)
        const onMaps: PlaceMark[] = []
        const changes: ChangeMark[] = []
        for (const mark of marks) {
            const lit = mark.id === active || mark.id === hover
            if (mark.place) {
                onMaps.push({ id: mark.id, n: mark.n, state: mark.state, lit, place: mark.place })
            } else if (mark.change) {
                changes.push({ ...mark.change, mark: mark.id, lit })
            }
        }
        const hue = colors ? opaque(colors.change) : ''
        doc.dispatchEvent(new CustomEvent('louvre:marks', { detail: { marks: onMaps, changes, hue } }))
    }

    // The disc beside a passage an agent is at work on: level with its first line, before the block that holds it, and
    // clear of a list's bullets, a quote's rule, and a table's other cells. None where the page has no margin for it.
    const disc = (range: Range, first: DOMRect): HTMLElement | null => {
        let block = range.startContainer.parentElement
        while (block?.parentElement && /^(?:inline|contents)/u.test(getComputedStyle(block).display)) {
            block = block.parentElement
        }
        for (let outer = block; outer; outer = outer.parentElement?.closest('ul,ol,table,blockquote') ?? null) {
            block = outer
        }
        // A block broken across columns has a box in each: the one its first line is in.
        const box = [...(block?.getClientRects() ?? [])].find((b) => b.left <= first.left && first.left <= b.right)
        const left = Math.min(first.left, box?.left ?? first.left) + scrollX
        if (left < 8) {
            return null
        }
        const dot = doc.createElement('span')
        dot.style.cssText =
            `position:absolute;left:${Math.max(0, left - 15)}px;` +
            `top:${first.top + scrollY + first.height / 2 - 3.5}px;width:7px;height:7px;border-radius:50%;` +
            `background:${colors?.accent ?? 'currentColor'}`
        return dot
    }

    const measure = (): number => {
        const body = doc.body as HTMLElement | null
        if (!body) {
            return doc.documentElement.scrollHeight
        }
        const style = getComputedStyle(body)
        const box = body.getBoundingClientRect()
        const bottom = box.bottom + scrollY + Number.parseFloat(style.marginBottom)
        return Math.ceil(Math.max(bottom, body.scrollHeight))
    }

    const report = () => {
        let height = measure()
        // A page sized to the viewport (min-height: 100vh and a margin, say) grows each time the frame does. When it
        // has grown with the frame RUNAWAY times in a row, it keeps the height it has.
        const viewport = innerHeight
        if (height > lastHeight && viewport > lastViewport && height - viewport === lastHeight - lastViewport) {
            growing++
        } else if (height !== lastHeight) {
            growing = 0
        }
        if (growing >= RUNAWAY) {
            height = lastHeight
        }
        lastHeight = height
        lastViewport = viewport
        const places: Record<string, Place> = {}
        if (spots?.map.isConnected) {
            const top = spots.map.getBoundingClientRect().top + scrollY
            for (const [id, spot] of Object.entries(spots.at)) {
                places[id] = { top: top + spot.top, bottom: top + spot.bottom }
            }
        }
        for (const [id, range] of ranges) {
            const rects = [...range.getClientRects()]
            const first = rects[0]
            const last = rects.at(-1)
            if (first && last) {
                places[id] = { top: first.top + scrollY, bottom: last.bottom + scrollY }
            }
        }
        send({ channel: CHANNEL, type: 'layout', height, places, ...('LouvreMap' in globalThis && { map: true }) })
    }

    const refresh = (again: boolean) => {
        if (again) {
            reread = true
            read = null
        }
        if (pending !== 0) {
            return
        }
        pending = requestAnimationFrame(() => {
            pending = 0
            if (reread) {
                reread = false
                editing.settle()
                // Settling may have drawn on it. While the reader edits, the marks follow the words as published, and
                // nothing reads the page's text anew for each key.
                read = null
                locateAll()
            }
            paint()
            report()
            editing.draw()
        })
    }

    const hit = (x: number, y: number): string | null => {
        for (const mark of marks) {
            const range = ranges.get(mark.id)
            // Neither a decision's passage nor a removal (the word beside it, never painted) is what the reader
            // points at.
            if (!range || mark.state === 'passage' || mark.state === 'removed') {
                continue
            }
            for (const rect of range.getClientRects()) {
                if (x >= rect.left - 1 && x <= rect.right + 1 && y >= rect.top - 1 && y <= rect.bottom + 1) {
                    return mark.id
                }
            }
        }
        return null
    }

    globalThis.addEventListener('message', (event: MessageEvent<unknown>) => {
        const data = event.data
        if (event.source !== host || typeof data !== 'object' || data === null || !('channel' in data)) {
            return
        }
        if (data.channel !== CHANNEL) {
            return
        }
        const message = data as ToBridge
        if (message.type === 'clear-selection') {
            getSelection()?.removeAllRanges()
            return
        }
        if (message.type === 'show') {
            doc.dispatchEvent(new CustomEvent('louvre:show', { detail: { id: message.id } }))
            return
        }
        if (message.type !== 'marks') {
            editing.hear(message)
            return
        }
        marks = message.marks
        active = message.active
        hover = message.hover
        colors = message.colors
        locateAll()
        paint()
        report()
    })

    doc.addEventListener('selectionchange', () => {
        requestAnimationFrame(() => {
            const now = selected()
            // A tap on a map collapses the selection as it picks a place: the place stays picked.
            if (now || !picked) {
                picked = false
                send({ channel: CHANNEL, type: 'selection', selected: now })
            }
        })
    })

    doc.addEventListener('louvre:pick', (event) => {
        const pick = pickOf((event as CustomEvent<unknown>).detail)
        picked = pick !== null
        send({ channel: CHANNEL, type: 'selection', selected: pick })
    })
    doc.addEventListener('louvre:spots', (event) => {
        spots = spotsOf((event as CustomEvent<unknown>).detail)
        report()
    })
    // An answer from the page's own controls: `louvre.answer(question, answer)`, or the event it sends. It becomes a
    // draft in the margin the person sends or discards, on the question's words where they are on the page.
    doc.addEventListener('louvre:answer', (event) => {
        const { question, answer } = ((event as CustomEvent<unknown>).detail ?? {}) as Record<string, unknown>
        if (typeof question !== 'string' || typeof answer !== 'string') {
            return
        }
        answered = true
        const words = question.trim().replaceAll(/\s+/gu, ' ')
        const at = words ? locate(text().text, { exact: words, prefix: '', suffix: '' }) : null
        const anchor = at === null ? null : quote(text().text, at, at + words.length)
        send({ channel: CHANNEL, type: 'answer', answer: { question: words, answer, anchor } })
    })
    Object.assign(globalThis, {
        louvre: {
            answer: (question: string, answer: string) =>
                doc.dispatchEvent(new CustomEvent('louvre:answer', { detail: { question, answer } })),
        },
    })
    doc.addEventListener('louvre:click', (event) => {
        const { id } = ((event as CustomEvent<unknown>).detail ?? {}) as Record<string, unknown>
        send({ channel: CHANNEL, type: 'click', id: typeof id === 'string' ? id : null })
    })

    const selected = (): Selected | null => {
        const selection = getSelection()
        if (!selection || selection.isCollapsed || selection.rangeCount === 0) {
            return null
        }
        const range = selection.getRangeAt(0)
        const span = text().span(range)
        if (!span) {
            return null
        }
        const box = range.getBoundingClientRect()
        const anchor = span.end - span.start > MAX_EXACT ? null : quote(text().text, span.start, span.end)
        return {
            anchor,
            place: null,
            top: box.top + scrollY,
            bottom: box.bottom + scrollY,
            left: box.left,
            right: box.right,
            label: null,
        }
    }

    // A click on a figure, an image, a chart, or a table cell selects its words, as a reader selecting them would: a
    // cell's own, a figure's caption, or an SVG's text, quoted with the text either side, which tells two like cells
    // apart (REQUIREMENTS U20). One with no words on the page passes on its label instead, for a comment on the page.
    const elementSelected = (target: Element): Selected | null => {
        if (target.closest(CONTROLS)) {
            return null
        }
        const found = target.closest(ELEMENTS)
        if (!found || own(found)) {
            return null
        }
        const element = found.closest('svg') ?? found
        return quoted(element.getBoundingClientRect(), wordsOf(element), labelOf(element))
    }

    // An element by the words that quote it, or with none on the page, by its label; null with neither.
    const quoted = (box: DOMRect, words: Element | null, label: string | null): Selected | null => {
        const range = doc.createRange()
        if (words) {
            range.selectNodeContents(words)
        }
        const span = words ? text().span(range) : null
        const at = { top: box.top + scrollY, bottom: box.bottom + scrollY, left: box.left, right: box.right }
        if (span && span.end > span.start && span.end - span.start <= MAX_EXACT) {
            return { anchor: quote(text().text, span.start, span.end), place: null, ...at, label: null }
        }
        return label ? { anchor: null, place: null, ...at, label } : null
    }

    // A press of a control does what the page made it do, first and alone; then the control is there to comment on,
    // by its words, or by what it was called when the press changed them or took it away. It is heard before the page
    // hears it, as a page may keep a click to itself. A click a script makes is no press, and one the page made an
    // answer of has its draft already.
    globalThis.addEventListener(
        'click',
        (event) => {
            const target = event.isTrusted && event.target instanceof Element ? event.target : null
            const control = target && controlOf(target)
            const pressed = target?.closest(CONTROLS)
            const before = pressed?.getBoundingClientRect()
            if (
                !control ||
                !pressed ||
                !before ||
                before.width === 0 ||
                own(control) ||
                control.closest('.maplibregl-map') ||
                doc.documentElement.dataset['louvreEdit'] !== undefined ||
                getSelection()?.isCollapsed === false ||
                hit(event.clientX, event.clientY) !== null
            ) {
                return
            }
            const name = nameOf(control)
            answered = false
            setTimeout(() => {
                const same = control.isConnected && nameOf(control) === name
                const after = pressed.getBoundingClientRect()
                const words = same ? controlWords(control) : null
                const offered = quoted(after.width === 0 ? before : after, words, name)
                if (offered && !answered) {
                    picked = true
                    send({ channel: CHANNEL, type: 'selection', selected: { ...offered, label: name } })
                }
            })
        },
        { capture: true },
    )

    doc.addEventListener('click', (event) => {
        if (getSelection()?.isCollapsed === false) {
            return
        }
        if (event.target instanceof Element && event.target.closest('.maplibregl-map')) {
            // The map kit says what a tap on a map picked, or which thread it was on.
            return
        }
        if (picked) {
            picked = false
            send({ channel: CHANNEL, type: 'selection', selected: null })
        }
        const id = hit(event.clientX, event.clientY)
        const element = id === null && event.target instanceof Element ? elementSelected(event.target) : null
        if (element) {
            picked = true
            send({ channel: CHANNEL, type: 'selection', selected: element })
        }
        const link = event.target instanceof Element ? event.target.closest('a[href]') : null
        if (id === null && link instanceof HTMLAnchorElement && !link.getAttribute('href')?.startsWith('#')) {
            // A link leaves the frame for a tab of its own, never replacing the artifact in Louvre's page.
            link.target = '_blank'
            link.rel = 'noopener noreferrer'
        }
        send({ channel: CHANNEL, type: 'click', id })
    })

    let hoverFrame = 0
    doc.addEventListener('pointermove', (event) => {
        if (hoverFrame !== 0 || event.pointerType !== 'mouse') {
            return
        }
        hoverFrame = requestAnimationFrame(() => {
            hoverFrame = 0
            const id = hit(event.clientX, event.clientY)
            if (id !== hover) {
                hover = id
                if (id === null) {
                    delete doc.documentElement.dataset['louvrePointer']
                } else {
                    doc.documentElement.dataset['louvrePointer'] = ''
                }
                send({ channel: CHANNEL, type: 'hover', id })
            }
        })
    })
    doc.addEventListener('pointerleave', () => {
        delete doc.documentElement.dataset['louvrePointer']
        send({ channel: CHANNEL, type: 'hover', id: null })
    })

    doc.addEventListener('keydown', (event) => {
        const target = event.target instanceof Element ? event.target : null
        if (
            event.metaKey ||
            event.ctrlKey ||
            event.altKey ||
            target?.closest('input, textarea, select, [contenteditable]')
        ) {
            return
        }
        const key = KEYS.find((k) => k === event.key)
        if (key) {
            if (key === 'c') {
                event.preventDefault()
            }
            send({ channel: CHANNEL, type: 'key', key })
        }
    })

    new ResizeObserver(() => refresh(false)).observe(doc.documentElement)
    const body = doc.body as HTMLElement | null
    if (body) {
        new ResizeObserver(() => refresh(false)).observe(body)
    }
    new MutationObserver((records) => {
        if (records.some((r) => !(r.target instanceof Element && own(r.target)) && !numbers.contains(r.target))) {
            editing.touched()
            refresh(true)
        }
    }).observe(doc.documentElement, { childList: true, characterData: true, subtree: true })
    globalThis.addEventListener('load', () => refresh(true))
    void doc.fonts.ready.then(() => refresh(false))
    send({ channel: CHANNEL, type: 'ready' })
    report()
}

start()
