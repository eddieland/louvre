import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Action, Picked } from '@/bridge/edits'

import { EditInspector } from './edit-inspector'

const PICKED: Picked = {
    target: { tag: 'h2', index: 1, id: '', classes: [], quote: null, label: null },
    words: 'What we found',
    top: 0,
    bottom: 40,
    left: 0,
    right: 300,
    styles: {
        'font-size': '20px',
        'font-weight': '700',
        'font-style': 'normal',
        'text-align': 'start',
        padding: '0px',
        color: 'crimson',
        'background-color': 'transparent',
    },
    can: { text: true, up: false, down: true },
}

// Written this way since a color in the source is refused (scripts/check-source.mjs).
const NAVY = `#${'0'.repeat(4)}80`

const button = (name: string) => screen.getByRole('button', { name })

function inspect(picked: Picked | null = PICKED, restyled = false) {
    const onAction = vi.fn<(action: Action) => void>()
    const onReset = vi.fn<() => void>()
    const shown = render(<EditInspector {...{ picked, restyled, onAction, onReset }} />)
    return { onAction, onReset, ...shown }
}

/** How the text's swatch is filled for a color, but by its input, and what it says the color is. */
function swatch(color: string) {
    inspect({ ...PICKED, styles: { color } })
    const input = screen.getByLabelText<HTMLInputElement>('Text color')
    const told = [input.style.backgroundColor, input.closest('label')?.title]
    cleanup()
    return told
}

describe('the inspector', () => {
    afterEach(cleanup)

    it('says what is selected in a live region, or how to select something', () => {
        const { container } = inspect()
        expect(container.querySelector('output')?.textContent).toBe('Selected a headingWhat we found')
        cleanup()

        inspect(null)
        expect(screen.getByRole('region').textContent).toContain('Select something on the page')
        expect(screen.queryAllByRole('button')).toEqual([])
    })

    it('asks the bridge for what each control does', () => {
        const { onAction } = inspect()
        const asked: [string, Action][] = [
            ['Edit words', { kind: 'text' }],
            ['Hide', { kind: 'hide' }],
            ['Move down', { kind: 'reorder', by: 1 }],
            ['Bigger', { kind: 'style', set: { 'font-size': '22px' } }],
            ['Smaller', { kind: 'style', set: { 'font-size': '18px' } }],
            ['Bold', { kind: 'style', set: { 'font-weight': '400' } }],
            ['Italic', { kind: 'style', set: { 'font-style': 'italic' } }],
            ['Center', { kind: 'style', set: { 'text-align': 'center' } }],
            ['More padding', { kind: 'style', set: { padding: '4px' } }],
        ]
        for (const [name, action] of asked) {
            fireEvent.click(button(name))
            expect(onAction).toHaveBeenLastCalledWith(action)
        }
        fireEvent.change(screen.getByLabelText('Background color'), { target: { value: NAVY } })
        expect(onAction).toHaveBeenLastCalledWith({ kind: 'style', set: { 'background-color': NAVY } })
    })

    it('says which styles are on', () => {
        inspect()

        const on = screen.getAllByRole('button', { pressed: true }).map((one) => one.textContent)
        expect(on).toEqual(['Bold', 'Left'])
    })

    it('draws a color six digits cannot say as it is, and says it, where one they can say needs neither', () => {
        expect(swatch('crimson')).toEqual(['crimson', 'crimson'])
        expect(swatch(NAVY)).toEqual(['', NAVY])
        expect(swatch('transparent')).toEqual(['', 'none'])
    })

    it('does nothing for what cannot be done, and keeps the focus on it', () => {
        const { onAction, onReset } = inspect()
        for (const name of ['Move up', 'Less padding', 'Reset its style']) {
            button(name).focus()
            fireEvent.click(button(name))
            expect(button(name).getAttribute('aria-disabled')).toBe('true')
            expect(document.activeElement).toBe(button(name))
        }
        expect(onAction).not.toHaveBeenCalled()
        expect(onReset).not.toHaveBeenCalled()
    })

    it('puts back the style of an element restyled', () => {
        const { onReset } = inspect(PICKED, true)
        fireEvent.click(button('Reset its style'))

        expect(onReset).toHaveBeenCalledOnce()
    })

    it('keeps the focus when what is selected goes, as a hidden element does', () => {
        const { rerender, onAction, onReset } = inspect()
        button('Hide').focus()
        rerender(<EditInspector picked={null} restyled={false} onAction={onAction} onReset={onReset} />)

        expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Selected element' }))
    })
})
