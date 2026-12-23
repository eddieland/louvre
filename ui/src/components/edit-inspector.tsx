import type { ReactNode } from 'react'

import type { Action, Picked, StyleProperty } from '@/bridge/edits'
import { EditButton } from '@/components/edit-button'
import { nameOf } from '@/lib/edits'
import { useKeptFocus } from '@/lib/focus'
import { alignmentOf, hexOf, isBold, isClear, isItalic, isSolid, padded, sized, valueWord } from '@/lib/restyle'
import type { Alignment, Styles } from '@/lib/restyle'

/** What is selected on the page, and what the reader can do to it. */
export interface EditInspectorProps {
    /** The element selected, as the bridge last told of it, or null. */
    picked: Picked | null
    /** Whether the tray holds a restyling of it, which "Reset" puts back. */
    restyled: boolean
    /** Do something to it. */
    onAction: (action: Action) => void
    /** Put its style back as published. */
    onReset: () => void
}

const ALIGNMENTS: readonly [Alignment, string][] = [
    ['left', 'Left'],
    ['center', 'Center'],
    ['right', 'Right'],
]

/** The element selected on the page, by what it is and its own words, and the controls that change it at once. */
export function EditInspector({ picked, restyled, onAction, onReset }: EditInspectorProps) {
    const { ref, onFocus, onBlur } = useKeptFocus()
    return (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- only to know where the focus is
        <section
            ref={ref}
            className="edits edit-inspector"
            aria-label="Selected element"
            tabIndex={-1}
            onFocus={onFocus}
            onBlur={onBlur}
        >
            <output className="edit-picked">
                <span className="change-kind">{picked ? `Selected ${nameOf(picked.target)}` : 'Nothing selected'}</span>
                {picked?.words ? <span className="edit-words">{picked.words}</span> : null}
            </output>
            {picked ? (
                <Controls picked={picked} restyled={restyled} onAction={onAction} onReset={onReset} />
            ) : (
                <p className="edit-hint">
                    Select something on the page to change it: click or tap it, or press an arrow key.
                </p>
            )}
        </section>
    )
}

function Controls({ picked, restyled, onAction, onReset }: EditInspectorProps & { picked: Picked }) {
    const { can, styles } = picked
    const restyle = (set: Styles | null) => {
        if (set) {
            onAction({ kind: 'style', set })
        }
    }
    const aligned = alignmentOf(styles['text-align'])
    return (
        <>
            <div className="actions">
                <EditButton
                    className="action action-primary"
                    off={!can.text}
                    onClick={() => onAction({ kind: 'text' })}
                >
                    Edit words
                </EditButton>
                <EditButton onClick={() => onAction({ kind: 'hide' })}>Hide</EditButton>
                <EditButton off={!can.up} onClick={() => onAction({ kind: 'reorder', by: -1 })}>
                    Move up
                </EditButton>
                <EditButton off={!can.down} onClick={() => onAction({ kind: 'reorder', by: 1 })}>
                    Move down
                </EditButton>
            </div>
            <Row name="Type">
                <Stepper
                    value={styles['font-size']}
                    less={['Smaller', sized(styles, -1)]}
                    more={['Bigger', sized(styles, 1)]}
                    onStep={restyle}
                />
                <EditButton
                    className="pill font-bold"
                    pressed={isBold(styles)}
                    onClick={() => restyle({ 'font-weight': isBold(styles) ? '400' : '700' })}
                >
                    Bold
                </EditButton>
                <EditButton
                    className="pill italic"
                    pressed={isItalic(styles)}
                    onClick={() => restyle({ 'font-style': isItalic(styles) ? 'normal' : 'italic' })}
                >
                    Italic
                </EditButton>
            </Row>
            <Row name="Align">
                {ALIGNMENTS.map(([to, label]) => (
                    <EditButton
                        key={to}
                        className="pill"
                        pressed={aligned === to}
                        onClick={() => restyle({ 'text-align': to })}
                    >
                        {label}
                    </EditButton>
                ))}
            </Row>
            <Row name="Color">
                <Swatch name="Text" property="color" styles={styles} onPick={restyle} />
                <Swatch name="Background" property="background-color" styles={styles} onPick={restyle} />
            </Row>
            <Row name="Padding">
                <Stepper
                    value={styles.padding}
                    less={['Less padding', padded(styles, -1)]}
                    more={['More padding', padded(styles, 1)]}
                    onStep={restyle}
                />
                <EditButton className="action edit-reset" label="Reset its style" off={!restyled} onClick={onReset}>
                    Reset
                </EditButton>
            </Row>
        </>
    )
}

function Row({ name, children }: { name: string; children: ReactNode }) {
    return (
        <fieldset className="edit-row" aria-label={name}>
            <span className="edit-name" aria-hidden="true">
                {name}
            </span>
            {children}
        </fieldset>
    )
}

/** A value with a step down and a step up: each button's name, and what it sets, or null where there is no step. */
function Stepper(props: {
    value: string | undefined
    less: readonly [string, Styles | null]
    more: readonly [string, Styles | null]
    onStep: (set: Styles | null) => void
}) {
    const { value, less, more, onStep } = props
    return (
        <>
            <EditButton
                className="pill edit-step"
                label={less[0]}
                off={less[1] === null}
                onClick={() => onStep(less[1])}
            >
                &minus;
            </EditButton>
            <span className="edit-size">{value ?? '–'}</span>
            <EditButton
                className="pill edit-step"
                label={more[0]}
                off={more[1] === null}
                onClick={() => onStep(more[1])}
            >
                +
            </EditButton>
        </>
    )
}

/** A color, as a swatch that opens the reader's own color picker. */
function Swatch(props: {
    name: string
    property: Extract<StyleProperty, 'color' | 'background-color'>
    styles: Styles
    onPick: (set: Styles) => void
}) {
    const { name, property, styles, onPick } = props
    const value = styles[property] ?? ''
    const clear = isClear(value)
    // One that six digits cannot say, such as a tint or an oklch color, is drawn as the page computed it. The property
    // takes a color and nothing else, so what the page says here can load nothing.
    const drawn = !clear && !isSolid(value)
    return (
        <label className="swatch" title={valueWord(property, value)}>
            <input
                type="color"
                // A color input takes nothing but six hex digits; one CSS writes another way starts from black.
                value={hexOf(value) ?? `#${'0'.repeat(6)}`}
                data-clear={clear ? '' : undefined}
                data-drawn={drawn ? '' : undefined}
                style={drawn ? { backgroundColor: value } : undefined}
                aria-label={property === 'color' ? 'Text color' : 'Background color'}
                onChange={(event) => onPick({ [property]: event.target.value })}
            />
            {name}
        </label>
    )
}
