// Comments on an element of a page, a figure, an image, a chart, a table cell, or a control (REQUIREMENTS U20): which
// elements a click selects, and the words it quotes them by, which stay words, as every anchor is (REQUIREMENTS L2).

import { MAX_LABEL } from './protocol'

/** What a click selects the words of: a figure, an image, a chart, or a table cell. */
export const ELEMENTS = 'td, th, figure, img, picture, svg, canvas, video'
/** What a click on works as the page made it: a link, a control, or what is edited. */
export const CONTROLS =
    'a[href], button, input, select, textarea, label, summary, [contenteditable], ' +
    '[role="button"], [role="tab"], [role="switch"], [role="checkbox"], [role="radio"], [role="menuitem"]'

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
    return (
        cut(
            element.getAttribute('alt') ??
                element.getAttribute('aria-label') ??
                titled ??
                element.getAttribute('title'),
        ) || null
    )
}

/**
 * The control a click pressed, a label's being its field, or null for none to comment on: what is edited is the
 * reader's own words, and a link to another page leaves for it.
 */
export function controlOf(target: Element): Element | null {
    const control = target.closest(CONTROLS)
    const leaves = control?.matches('a[href]:not([href^="#"], [href^="javascript:"])')
    if (control === null || leaves || control.matches('[contenteditable]')) {
        return null
    }
    return control instanceof HTMLLabelElement && control.control ? control.control : control
}

/** The element whose words a control is quoted by: its own, or its label's for a field, whose own are its value. */
export function controlWords(control: Element): Element | null {
    if (!isField(control)) {
        return control
    }
    const label = control.labels?.[0]
    return label && !label.querySelector(INNER) ? label : null
}

/** What a control is called: its own words, or its field's, or the label it has in their place; null for nothing. */
export function nameOf(control: Element): string | null {
    if (!isField(control)) {
        return cut(control.textContent) || labelOf(control)
    }
    const { labels } = control
    const pressed = control instanceof HTMLInputElement && ['button', 'submit', 'reset'].includes(control.type)
    return (
        (pressed ? cut(control.value) : cut(labels?.[0] && besideFields(labels[0]))) ||
        labelOf(control) ||
        cut(control.getAttribute('placeholder')) ||
        null
    )
}

function isField(control: Element): control is HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement {
    return control.matches('input, select, textarea')
}

/** What has words of its own inside a label, such as every option of a choice. */
const INNER = 'select, textarea, button'

/** A label's words, without those of a field inside it. */
function besideFields(label: Element): string {
    const copy = label.cloneNode(true) as Element
    copy.querySelectorAll(INNER).forEach((field) => field.remove())
    return copy.textContent
}

/** Words on one line, no longer than a label may be; empty for none. */
function cut(words: string | null | undefined): string {
    return words?.trim().replaceAll(/\s+/gu, ' ').slice(0, MAX_LABEL) ?? ''
}
