// Comments on an element of a page, a figure, an image, a chart, or a table cell (REQUIREMENTS U20): which elements a
// click selects, and the words it quotes them by, which stay words, as every anchor is (REQUIREMENTS L2).

import { MAX_LABEL } from './protocol'

/** What a click selects the words of: a figure, an image, a chart, or a table cell. */
export const ELEMENTS = 'td, th, figure, img, picture, svg, canvas, video'
/** What a click on works as the page made it, and selects nothing: a link, a control, or what is edited. */
export const CONTROLS = 'a[href], button, input, select, textarea, label, summary, [role="button"], [contenteditable]'

/** The element whose words a clicked element is quoted by: a cell's own, a figure's caption, or its own; or none. */
export function wordsOf(element: Element): Element | null {
    if (element.matches('td, th')) {
        return element
    }
    const caption = element.closest('figure')?.querySelector('figcaption')
    if (caption?.textContent.trim()) {
        return caption
    }
    return element.localName === 'svg' && element.textContent.trim() ? element : null
}

/** An element's own label, for one with no words on the page: its alt, aria-label, or title. */
export function labelOf(element: Element): string | null {
    const titled = element.localName === 'svg' ? element.querySelector(':scope > title')?.textContent : null
    const label =
        element.getAttribute('alt') ?? element.getAttribute('aria-label') ?? titled ?? element.getAttribute('title')
    const words = label?.trim().replaceAll(/\s+/gu, ' ') ?? ''
    return words ? words.slice(0, MAX_LABEL) : null
}
