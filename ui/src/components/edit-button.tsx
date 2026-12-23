import type { ReactNode } from 'react'

/** What a button of the tray or the inspector does. */
export interface EditButtonProps {
    /** Its words, or its sign. */
    children: ReactNode
    /** Its name, when its sign alone does not say it. */
    label?: string
    /** Whether what it turns on is on, for one that turns something on and off. */
    pressed?: boolean
    /** Whether there is nothing for it to do now. */
    off?: boolean
    /** Its look: a text link, muted unless `action-primary`, or a `pill`. */
    className?: string
    /** Whether it acts on its row, and so takes the focus when the row above it goes (`useKeptFocus`). */
    row?: boolean
    /** Do it. Never called while it is off. */
    onClick: () => void
}

/**
 * A control for editing the page. One with nothing to do is said to be disabled but keeps the focus, so moving an
 * element to the top of its list does not drop the reader who is pressing "Move up" out of the inspector.
 */
export function EditButton({ children, label, pressed, off = false, className, row, onClick }: EditButtonProps) {
    return (
        <button
            type="button"
            className={className ?? 'action'}
            aria-label={label}
            aria-pressed={pressed}
            aria-disabled={off || undefined}
            data-row-action={row === true ? '' : undefined}
            onClick={off ? undefined : onClick}
        >
            {children}
        </button>
    )
}
