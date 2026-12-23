// Editing one element's words in place (REQUIREMENTS U22): plain text only, on one line, so a new line ends it. The
// browser does the typing; this keeps what goes in to words, and keeps its own steps to undo, since the browser's would
// reach past this edit into one before it.

import { MAX_AFTER } from './edits'

/** How long a pause starts a new step to undo, in milliseconds. */
const PAUSE = 600

/** Where a pointer was, from the frame's top left. */
export interface Point {
    /** From the left. */
    x: number
    /** From the top. */
    y: number
}

/** An element's words being edited in place. */
export interface Typing {
    /** Take what the browser is about to do: false for a new line, which ends the edit. */
    before: (event: InputEvent) => boolean
    /** Put plain text in at the caret, as a paste does. */
    insert: (text: string) => void
    /** Give the words the focus again, the caret where it was in them though the page moved their element. */
    focus: () => void
    /** Hear that the caret may have moved. */
    moved: () => void
    /** The words before the caret, as it last was in the element. */
    left: () => string
    /** Undo or redo a step of this edit: false with none left. */
    step: (which: 'undo' | 'redo') => boolean
    /** End it, and leave the element as it was but for its words. */
    stop: () => void
}

/** What an element's words were at one step, and where the caret was. */
interface Step {
    restore: () => void
    caret: [Node, number] | null
}

/** What an element held at one time. */
export interface Kept {
    /** The words of each text in it. */
    texts: ReadonlyMap<Node, string>
    /** The nodes in it, and in each element inside it. */
    parents: ReadonlyMap<Node, readonly ChildNode[]>
    /** Put exactly those back: the same nodes, so the page's own listeners on them stay. */
    restore: () => void
}

/** Keep every node inside an element and its text as they are now. */
export function keep(root: Node): Kept {
    const texts = new Map<CharacterData, string>()
    const parents = new Map<Element, readonly ChildNode[]>()
    const walk = (node: Node) => {
        if (node instanceof Element) {
            const children = [...node.childNodes]
            parents.set(node, children)
            for (const child of children) {
                walk(child)
            }
        } else if (node instanceof CharacterData) {
            texts.set(node, node.data)
        }
    }
    walk(root)
    const restore = () => {
        for (const [parent, children] of parents) {
            const now = parent.childNodes
            if (now.length !== children.length || children.some((child, i) => child !== now[i])) {
                parent.replaceChildren(...children)
            }
        }
        for (const [text, data] of texts) {
            if (text.data !== data) {
                text.data = data
            }
        }
    }
    return { texts, parents, restore }
}

/**
 * Start editing an element's words, or go on with it in the one the page's scripts drew in its place. The caret is at
 * `at`: a point, just after some words, or for null their end. `changed` hears of each change.
 */
export function typeIn(host: HTMLElement, at: Point | string | null, changed: () => void): Typing {
    const doc = host.ownerDocument
    const was = host.getAttribute('contenteditable')
    const steps: Record<'undo' | 'redo', Step[]> = { undo: [], redo: [] }
    let last = 0
    let left = ''

    host.setAttribute('contenteditable', 'plaintext-only')
    if (host.contentEditable !== 'plaintext-only') {
        host.setAttribute('contenteditable', 'true')
    }
    host.dataset['louvreText'] = ''
    // One gone on with does not take the focus back into the frame.
    if (typeof at !== 'string' || doc.hasFocus()) {
        host.focus({ preventScroll: true })
    }
    const selection = doc.getSelection()
    const caret = typeof at === 'string' ? caretAfter(host, at) : at && caretAt(doc, at)
    if (caret && host.contains(caret[0])) {
        selection?.collapse(...caret)
    } else {
        selection?.selectAllChildren(host)
        selection?.collapseToEnd()
    }

    const moved = () => {
        const node = selection?.focusNode
        if (node && host.contains(node)) {
            const before = doc.createRange()
            before.selectNodeContents(host)
            before.setEnd(node, selection.focusOffset)
            left = before.toString()
        }
    }
    moved()
    const now = (): Step => {
        const node = selection?.focusNode
        const { restore } = keep(host)
        return { restore, caret: node && host.contains(node) ? [node, selection.focusOffset] : null }
    }
    const remember = (fresh: boolean) => {
        const time = performance.now()
        if (fresh || time - last > PAUSE || steps.undo.length === 0) {
            steps.undo.push(now())
        }
        steps.redo = []
        last = time
    }

    return {
        before(event) {
            const { inputType } = event
            const put = inputType.startsWith('insert') ? (event.data?.length ?? 1) : 0
            const long = put > 0 && host.textContent.length + put > MAX_AFTER
            if (long || /^insert(?:Paragraph|LineBreak|FromDrop)|^deleteByDrag|^format|^history/u.test(inputType)) {
                event.preventDefault()
                return inputType !== 'insertParagraph'
            }
            remember(event.data === ' ')
            return true
        },
        insert(text) {
            const words = text.replaceAll(/\s+/gu, ' ').slice(0, Math.max(MAX_AFTER - host.textContent.length, 0))
            const range = selection && selection.rangeCount > 0 ? selection.getRangeAt(0) : null
            if (!range || !words || !host.contains(range.commonAncestorContainer)) {
                return
            }
            remember(true)
            range.deleteContents()
            const { startContainer: node, startOffset: offset } = range
            if (node instanceof Text) {
                node.insertData(offset, words)
                selection?.collapse(node, offset + words.length)
            } else {
                const put = doc.createTextNode(words)
                range.insertNode(put)
                selection?.collapse(put, words.length)
            }
            changed()
        },
        focus() {
            const node = selection?.focusNode
            const back = node && host.contains(node) ? null : caretAfter(host, left)
            host.focus({ preventScroll: true })
            if (back) {
                selection?.collapse(...back)
            }
        },
        moved,
        left: () => left,
        step(which) {
            const step = steps[which].pop()
            if (!step) {
                return false
            }
            steps[which === 'undo' ? 'redo' : 'undo'].push(now())
            step.restore()
            if (step.caret) {
                selection?.collapse(...step.caret)
            }
            last = 0
            changed()
            return true
        },
        stop() {
            selection?.removeAllRanges()
            host.blur()
            delete host.dataset['louvreText']
            if (was === null) {
                host.removeAttribute('contenteditable')
            } else {
                host.setAttribute('contenteditable', was)
            }
        },
    }
}

/** The place in the page's text nearest a point, or null when the browser knows none. */
function caretAt(doc: Document, { x, y }: Point): [Node, number] | null {
    if ('caretPositionFromPoint' in doc) {
        const at = doc.caretPositionFromPoint(x, y)
        return at ? [at.offsetNode, at.offset] : null
    }
    // Safari before 26 has only the older name.
    const older = doc as { caretRangeFromPoint?: (x: number, y: number) => Range | null }
    const range = older.caretRangeFromPoint?.(x, y)
    return range ? [range.startContainer, range.startOffset] : null
}

/** The place in an element just after some words, by how many characters they have but for spaces. */
function caretAfter(host: Element, words: string): [Node, number] | null {
    let most = words.replaceAll(/\s/gu, '').length
    const texts = host.ownerDocument.createTreeWalker(host, NodeFilter.SHOW_TEXT)
    while (texts.nextNode()) {
        const text = texts.currentNode as Text
        let at = 0
        while (most > 0 && at < text.length) {
            most -= /\s/u.test(text.data.charAt(at)) ? 0 : 1
            at++
        }
        if (most === 0) {
            if (/\s$/u.test(words)) {
                // The space just typed is on no page drawn from the words.
                if (!/\s/u.test(text.data.charAt(at))) {
                    text.insertData(at, '\u{A0}')
                }
                at++
            }
            return [text, at]
        }
    }
    return null
}
