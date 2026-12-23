// The outlines edit mode draws over a page: what the pointer is on, and what is selected. They are Louvre's own
// elements, beside the page's body and never in it, so nothing of the page moves for them.

import type { EditColors } from './edits'

/** How far outside its element an outline is drawn, in pixels. */
const GAP = 3

/** The outlines over a page. */
export interface Outlines {
    /** Draw them where the elements are now, or none for null. */
    draw: (hovered: Element | null, selected: Element | null, colors: EditColors) => void
    /** Take them off the page. */
    remove: () => void
}

/** Put the outlines on a page, drawn over nothing yet. */
export function outlinesOn(doc: Document): Outlines {
    const layer = doc.createElement('div')
    layer.dataset['louvre'] = ''
    layer.setAttribute('aria-hidden', 'true')
    layer.style.cssText = 'all:initial;position:fixed;top:0;left:0;pointer-events:none;z-index:2147483647'
    const box = () => {
        const drawn = doc.createElement('div')
        drawn.style.cssText = 'all:initial;position:fixed;box-sizing:border-box;border-radius:3px;pointer-events:none'
        layer.append(drawn)
        return drawn
    }
    const [hover, select] = [box(), box()]
    doc.documentElement.append(layer)

    const place = (drawn: HTMLElement, element: Element | null, width: number, { accent, paper }: EditColors) => {
        drawn.style.display = element ? 'block' : 'none'
        if (!element) {
            return
        }
        const { top, right, bottom, left } = element.getBoundingClientRect()
        const x = Math.max(left - GAP, 0)
        const y = Math.max(top - GAP, 0)
        drawn.style.left = `${x}px`
        drawn.style.top = `${y}px`
        drawn.style.width = `${Math.min(right + GAP, doc.documentElement.clientWidth) - x}px`
        drawn.style.height = `${bottom + GAP - y}px`
        drawn.style.border = `${width}px solid ${accent}`
        // A line of the page's paper either side keeps the accent seen on any color the artifact has.
        drawn.style.boxShadow = `0 0 0 1px ${paper}, inset 0 0 0 1px ${paper}`
    }

    return {
        draw(hovered, selected, colors) {
            place(hover, hovered === selected ? null : hovered, 1, colors)
            place(select, selected, 2, colors)
        },
        remove: () => layer.remove(),
    }
}
