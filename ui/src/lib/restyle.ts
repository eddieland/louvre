// Restyling by hand: what each control in the edit inspector sets, from the element's computed styles, and each
// property and value in a reader's words (ui/DESIGN.md: numbers keep their unit, and no CSS where a word will do).

import { STYLE_PROPERTIES } from '@/bridge/edits'
import type { StyleProperty } from '@/bridge/edits'

/** Styles by property, as a `style` op holds them and a selected element's computed ones are told. */
export type Styles = Partial<Record<StyleProperty, string>>

/** What the inspector aligns words to. */
export type Alignment = 'left' | 'center' | 'right'

/** The properties that are a color, which a picker changes many times over as the reader drags through it. */
export const COLORS: readonly StyleProperty[] = ['color', 'background-color', 'border-color']

/** How each property is named in the tray. */
const NAMES: Record<StyleProperty, string> = {
    color: 'Text color',
    'background-color': 'Background',
    'font-size': 'Size',
    'font-weight': 'Weight',
    'font-style': 'Slant',
    'text-align': 'Align',
    'line-height': 'Line height',
    'letter-spacing': 'Letter spacing',
    padding: 'Padding',
    margin: 'Margin',
    'border-radius': 'Corners',
    'border-color': 'Border color',
    'border-width': 'Border width',
    opacity: 'Opacity',
    gap: 'Gap',
}
/** The values that have a word of their own. */
const WORDS: Partial<Record<StyleProperty, Record<string, string | undefined>>> = {
    'font-weight': { '400': 'regular', '700': 'bold' },
    'font-style': { normal: 'upright' },
}
/** What each computed `text-align` aligns to; `justify` is none of the inspector's. */
const ALIGNED: Record<string, Alignment | undefined> = {
    left: 'left',
    start: 'left',
    center: 'center',
    '-webkit-center': 'center',
    right: 'right',
    end: 'right',
}
/** The least and most a size steps to, in pixels: what can still be read, and what still fits a page. */
const SIZES = [8, 160] as const
/** The most padding steps to, and by how much, in pixels. */
const MOST_PADDING = 160
const PADDING_STEP = 4
/** The least weight that reads as bold. */
const BOLD = 600
const PIXELS = /^(\d+(?:\.\d+)?)px$/u
/** A color's channels and, when it has one, its alpha, as a page computes them. */
const RGB = /^rgba?\(([^)]*)\)$/u
const HEX = /^#(?:[\da-f]{3}|[\da-f]{6})$/iu

/** Name a property as the tray does, such as "Size". */
export function propertyWord(property: StyleProperty): string {
    return NAMES[property]
}

/** Say a property's value in a reader's words where it has some ("bold", "left", "none"), else as CSS writes it. */
export function valueWord(property: StyleProperty, value: string): string {
    if (COLORS.includes(property)) {
        return isClear(value) ? 'none' : ((isSolid(value) ? hexOf(value) : null) ?? value)
    }
    if (property === 'text-align') {
        return alignmentOf(value) ?? value
    }
    return own(WORDS[property] ?? {}, value) ?? value
}

/** The properties whose values differ between two sets of styles, in `STYLE_PROPERTIES`' order. */
export function differing(a: Styles, b: Styles): StyleProperty[] {
    return STYLE_PROPERTIES.filter((property) => a[property] !== b[property])
}

/** A color as six hex digits, as a color input takes it, its alpha left out; null for one CSS writes another way. */
export function hexOf(value: string): string | null {
    const color = value.trim().toLowerCase()
    if (HEX.test(color)) {
        const digits = color.slice(1)
        return digits.length === 3 ? `#${digits.replaceAll(/./gu, '$&$&')}` : color
    }
    const channels = RGB.exec(color)?.[1]
        ?.split(/[\s,/]+/u)
        .filter(Boolean)
        .slice(0, 3)
        .map(Number)
    if (channels?.length !== 3 || channels.some((channel) => !(channel >= 0 && channel <= 255))) {
        return null
    }
    return `#${channels.map((channel) => Math.round(channel).toString(16).padStart(2, '0')).join('')}`
}

/** Whether a color is no color at all: wholly transparent, as an element with no background of its own has. */
export function isClear(value: string): boolean {
    return value === 'transparent' || alphaOf(value) === 0
}

/** Whether six hex digits say the whole of a color: one they can write, that nothing behind it shows through. */
export function isSolid(value: string): boolean {
    return hexOf(value) !== null && alphaOf(value) === 1
}

/** The text's size a step bigger (1) or smaller (-1): a tenth of it, a whole pixel at least; null at either end. */
export function sized(styles: Styles, by: -1 | 1): Styles | null {
    const size = pixels(styles['font-size'])
    if (size === null) {
        return null
    }
    const [least, most] = SIZES
    const to = Math.min(most, Math.max(least, Math.round(size) + by * Math.max(1, Math.round(size / 10))))
    // At an end, and past one already (a 200px numeral made bigger), there is no such step.
    return (to - size) * by > 0 ? { 'font-size': `${String(to)}px` } : null
}

/** The padding a step more (1) or less (-1) on every side, never below none; null when no side would change. */
export function padded(styles: Styles, by: -1 | 1): Styles | null {
    const sides = (styles.padding ?? '').split(/\s+/u).map((side) => pixels(side))
    const to: number[] = []
    for (const side of sides) {
        if (side === null) {
            return null
        }
        const stepped = Math.max(0, side + by * PADDING_STEP)
        to.push(by > 0 && stepped > MOST_PADDING ? side : stepped)
    }
    return to.every((side, i) => side === sides[i])
        ? null
        : { padding: to.map((side) => `${String(side)}px`).join(' ') }
}

/** Whether an element's words read as bold. */
export function isBold(styles: Styles): boolean {
    const weight = styles['font-weight'] ?? ''
    return weight === 'bold' || Number(weight) >= BOLD
}

/** Whether an element's words slant. */
export function isItalic(styles: Styles): boolean {
    return /^(?:italic|oblique)/u.test(styles['font-style'] ?? '')
}

/** What a `text-align` aligns to, in a page read left to right, or null for one the inspector has no button for. */
export function alignmentOf(value: string | undefined): Alignment | null {
    return value === undefined ? null : (own(ALIGNED, value) ?? null)
}

/** Look up a word the page chose: its own entry alone, since `constructor` is in every object. */
function own<Value>(table: Record<string, Value>, key: string): Value | undefined {
    return Object.hasOwn(table, key) ? table[key] : undefined
}

function alphaOf(value: string): number {
    const channels = RGB.exec(value.trim().toLowerCase())?.[1]?.split(/[\s,/]+/u)
    return channels?.length === 4 ? Number.parseFloat(channels[3] ?? '') : 1
}

function pixels(value: string | undefined): number | null {
    const read = PIXELS.exec(value ?? '')?.[1]
    return read === undefined ? null : Number(read)
}
