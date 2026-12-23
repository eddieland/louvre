import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { opOf } from '@/bridge/edits'
import type { Op, Target } from '@/bridge/edits'
import { discard, EMPTY, putBack, record, redo, undo } from '@/lib/edits'
import type { Tray } from '@/lib/edits'

import { EditTray } from './edit-tray'
import type { EditTrayProps } from './edit-tray'

const target = (tag: string, words: string): Target => ({
    tag,
    index: 0,
    id: '',
    classes: [],
    quote: { exact: words, prefix: '', suffix: '' },
    label: null,
})
const REWRITE: Op = {
    op: 'text',
    target: target('h1', 'Cache report'),
    quote: { exact: 'slow', prefix: '', suffix: '' },
    after: 'fast',
}
const HIDE: Op = { op: 'hide', target: target('p', 'Out of date') }
const LAST: Op = { op: 'reorder', target: target('li', 'Warm the cache'), before: null }

function trayOf(...ops: Op[]): Tray {
    let tray = EMPTY
    for (const [i, op] of ops.entries()) {
        ;({ tray } = record(tray, `c${String(i)}`, op, i * 60_000))
    }
    return tray
}

const ignore = () => {}
const PROPS: EditTrayProps = {
    tray: trayOf(REWRITE, HIDE, LAST),
    note: '',
    waiting: [],
    sending: { state: 'idle' },
    said: '',
    onNote: ignore,
    onPutBack: ignore,
    onUndo: ignore,
    onRedo: ignore,
    onDiscard: ignore,
    onSend: ignore,
}

/** The tray as a page holds it: what is done to it changes it. */
function Live({ start }: { start: Tray }) {
    const [tray, setTray] = useState(start)
    return (
        <EditTray
            {...PROPS}
            tray={tray}
            onPutBack={(id) => setTray(putBack(tray, id).tray)}
            onUndo={() => setTray(undo(tray).tray)}
            onRedo={() => setTray(redo(tray).tray)}
            onDiscard={() => setTray(discard(tray).tray)}
        />
    )
}

const rows = () => screen.queryAllByRole('listitem').map((row) => row.textContent)
const button = (name: string | RegExp) => screen.getByRole('button', { name })
const off = (name: string) => button(name).getAttribute('aria-disabled') === 'true'

describe('the tray', () => {
    afterEach(cleanup)

    it('lists each change by what was done, the words taken away struck and those put in underlined', () => {
        const { container } = render(<EditTray {...PROPS} />)

        expect(rows()).toHaveLength(3)
        expect(rows()[0]).toContain('Rewrote a heading')
        expect(container.querySelector('del')?.textContent).toBe('Was slow')
        expect(container.querySelector('ins')?.textContent).toBe('Now fast')
    })

    it('draws what the page said as text, never as elements', () => {
        const markup = '<img src=x onerror=alert(1)>'
        const { container } = render(<EditTray {...PROPS} tray={trayOf({ ...REWRITE, after: markup })} />)

        expect(container.querySelector('img')).toBeNull()
        expect(container.querySelector('ins')?.textContent).toContain(markup)
    })

    it('shows a long passage whole when asked, and the words that say which element it is', () => {
        const { container } = render(<EditTray {...PROPS} tray={trayOf({ ...REWRITE, after: 'word '.repeat(200) })} />)
        expect(container.querySelector('.clamp')).not.toBeNull()

        fireEvent.click(button('Show all'))
        expect(container.querySelector('.clamp')).toBeNull()
        expect(button('Show less').getAttribute('aria-expanded')).toBe('true')
        cleanup()

        const words = 'Every deploy empties the cache, and the first shoppers of the day pay for it.'
        const { container: moved } = render(
            <EditTray {...PROPS} tray={trayOf({ ...LAST, target: target('li', words) })} />,
        )
        fireEvent.click(button('Show all'))
        expect(moved.querySelector('.edit-words[data-whole]')?.textContent).toBe(words)
    })

    it('draws a style whose value is the name of something every object has', () => {
        for (const value of ['__proto__', 'constructor', 'toString']) {
            const set = { 'font-weight': value, 'font-style': value, 'text-align': value }
            const op = opOf({ op: 'style', target: HIDE.target, set, was: {} })
            const { container } = render(<EditTray {...PROPS} tray={op ? trayOf(op) : EMPTY} />)

            expect([...container.querySelectorAll('ins')].map((now) => now.textContent)).toEqual([value, value, value])
            cleanup()
        }
    })

    it('shows which element a change of words is in, so the same words changed in another look different', () => {
        const other: Op = { ...REWRITE, target: target('h1', 'Lock report') }
        const { container } = render(<EditTray {...PROPS} tray={trayOf(REWRITE, other)} />)

        const words = [...container.querySelectorAll('.edit-words')].map((one) => one.textContent)
        expect(words).toEqual(['Cache report', 'Lock report'])
        expect(button('Put back: Rewrote a heading, “Lock report”: “slow” to “fast”.')).toBeDefined()
    })

    it('names each Put back by its change, so two of a kind are told apart', () => {
        const other: Op = { ...REWRITE, after: 'quick' }
        render(<EditTray {...PROPS} tray={trayOf(REWRITE, other)} />)

        expect(button('Put back: Rewrote a heading, “Cache report”: “slow” to “fast”.')).toBeDefined()
        expect(button('Put back: Rewrote a heading, “Cache report”: “slow” to “quick”.')).toBeDefined()
    })

    it('puts one change back, undoes, redoes, and discards', () => {
        render(<Live start={PROPS.tray} />)

        fireEvent.click(button(/^Put back: Hid/u))
        expect(rows()).toHaveLength(2)
        expect(off('Redo')).toBe(true)
        fireEvent.click(button('Undo'))
        expect(rows()).toHaveLength(3)
        fireEvent.click(button('Redo'))
        expect(rows()).toHaveLength(2)
        fireEvent.click(button('Discard all'))
        expect(rows()).toHaveLength(0)
        expect(off('Discard all')).toBe(true)
        expect(screen.queryByRole('button', { name: 'Send to the agent' })).toBeNull()
        fireEvent.click(button('Undo'))
        expect(rows()).toHaveLength(2)
    })

    it('moves the focus to the row that takes the place of one put back, then to the last, then to the tray', () => {
        render(<Live start={PROPS.tray} />)

        for (const next of [/^Put back: Hid/u, /^Put back: Moved/u]) {
            const first = screen.getAllByRole('button', { name: /^Put back/u })[0]
            first?.focus()
            fireEvent.click(first ?? document.body)
            expect(document.activeElement).toBe(button(next))
        }
        fireEvent.click(button(/^Put back/u))
        expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Your changes' }))
    })

    it('leaves the focus alone when the reader is elsewhere', () => {
        const { rerender } = render(<EditTray {...PROPS} />)
        rerender(<EditTray {...PROPS} tray={EMPTY} />)

        expect(document.activeElement).toBe(document.body)
    })

    it('says who it goes to', () => {
        const { rerender } = render(<EditTray {...PROPS} waiting={['reviewer']} />)
        expect(screen.getByRole('region').textContent).toContain('reviewer is waiting for this.')

        rerender(<EditTray {...PROPS} waiting={['reviewer', 'writer']} />)
        expect(screen.getByRole('region').textContent).toContain('reviewer and writer are waiting for this.')

        rerender(<EditTray {...PROPS} />)
        expect(screen.getByRole('region').textContent).toContain('No agent is waiting now.')
    })

    it('sends from its button and from the note with Ctrl or Cmd Enter, and takes the note as written', () => {
        const onSend = vi.fn<() => void>()
        const onNote = vi.fn<(note: string) => void>()
        render(<EditTray {...PROPS} onSend={onSend} onNote={onNote} />)
        const note = screen.getByRole('textbox', { name: 'A note to send with your changes' })

        fireEvent.change(note, { target: { value: 'Shorter' } })
        expect(onNote).toHaveBeenCalledWith('Shorter')
        fireEvent.click(button('Send to the agent'))
        fireEvent.keyDown(note, { key: 'Enter', ctrlKey: true })
        fireEvent.keyDown(note, { key: 'Enter' })
        expect(onSend).toHaveBeenCalledTimes(2)
    })

    it('holds everything while it is being sent, the focus too', () => {
        const calls = vi.fn<() => void>()
        const held = { onSend: calls, onPutBack: calls, onUndo: calls, onDiscard: calls }
        const { rerender } = render(<EditTray {...PROPS} />)
        button('Send to the agent').focus()
        rerender(<EditTray {...PROPS} {...held} sending={{ state: 'sending' }} />)

        expect(document.activeElement).toBe(button('Sending…'))
        for (const name of ['Sending…', 'Undo', 'Discard all', /^Put back: Hid/u]) {
            fireEvent.click(button(name))
        }
        expect(calls).not.toHaveBeenCalled()
        expect(rows()).toHaveLength(3)
    })

    it('keeps every change and the note when it was not sent, and says why', () => {
        const failed = { state: 'failed', why: 'Louvre did not answer.' } as const
        render(<EditTray {...PROPS} note="Shorter" sending={failed} />)

        expect(screen.getByRole('alert').textContent).toContain('Not sent: Louvre did not answer.')
        expect(rows()).toHaveLength(3)
        expect(screen.getByRole('textbox')).toHaveProperty('value', 'Shorter')
        expect(button('Send to the agent').getAttribute('aria-disabled')).toBeNull()
    })

    it('says once it is sent, in a live region that was already there', () => {
        const { container, rerender } = render(<EditTray {...PROPS} />)
        const live = container.querySelector('output.edit-sent')
        expect(live?.textContent).toBe('')
        button('Send to the agent').focus()
        rerender(<EditTray {...PROPS} tray={EMPTY} sending={{ state: 'sent', changes: 3 }} />)

        expect(live?.textContent).toBe('3 changes sent to the agent.')
        expect(document.activeElement).toBe(screen.getByRole('region'))
    })

    it('says of what was sent that the agent has it, whatever was put back on the page since', () => {
        const { container, rerender } = render(
            <EditTray {...PROPS} tray={EMPTY} sending={{ state: 'sent', changes: 2 }} />,
        )
        const live = container.querySelector('output.edit-withdrawn')
        expect(live?.textContent).toBe('To take one back, reply on the thread.')
        rerender(<EditTray {...PROPS} tray={EMPTY} withdrawn={1} />)

        expect(live?.textContent).toBe('You put back 1 change the agent still has. Say so in a reply on the thread.')
    })

    it('says of what was sent with no answer that it may have arrived', () => {
        render(<EditTray {...PROPS} sending={{ state: 'failed', why: 'Louvre did not answer.', unsure: true }} />)

        expect(screen.getByRole('alert').textContent).toBe(
            'They may not have arrived: Louvre did not answer. It is safe to send again: the agent gets them once. ' +
                'Your changes are still here.',
        )
    })

    it('says of a note written since the changes were sent that it did not go, and what it was', () => {
        const sent = { state: 'sent', changes: 1 } as const
        const { container, rerender } = render(<EditTray {...PROPS} tray={EMPTY} note="Shorter" sending={sent} />)
        expect(container.querySelector('.edit-note-left')?.textContent).toContain('“Shorter”')

        rerender(<EditTray {...PROPS} tray={EMPTY} sending={sent} />)
        expect(container.querySelector('.edit-note-left')).toBeNull()
    })

    it('says of a change that its element is not on the page', () => {
        render(<EditTray {...PROPS} tray={{ ...PROPS.tray, missed: ['c1'] }} />)

        expect(rows()[1]).toContain('Not found on the page')
        expect(rows()[0]).not.toContain('Not found on the page')
    })

    it('tells a screen reader what just changed', () => {
        const { container } = render(<EditTray {...PROPS} said="Undid: hid a paragraph." />)

        expect(container.querySelector('output.sr-only')?.textContent).toBe('Undid: hid a paragraph.')
    })
})
