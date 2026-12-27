import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'

/** What a composer does, and says. */
export interface ComposerProps {
    /** The field's placeholder, and its label. */
    placeholder: string
    /** The primary action's label: Comment, Reply, or Save. */
    submitLabel: string
    /** The text it starts with, when editing. */
    initial?: string
    /** Whether the field takes the focus when it appears: when the reader opened it themselves. `still` takes it
     *  without scrolling to the field, for a note the margin has yet to place. */
    focused?: boolean | 'still'
    /** A reply may still be on its way when the composer opens again. */
    sending?: boolean
    /** When the page owns the reply, it supplies the current text and hears every change. */
    onType?: (body: string) => void
    /** Send the text: resolves once it is saved, and rejects with why it was not. */
    onSubmit: (body: string) => Promise<unknown>
    /** Leave without sending. */
    onCancel: () => void
}

/**
 * A single line that grows, with a faint underline that turns accent on focus; Ctrl or Cmd Enter sends, Escape
 * cancels (ui/DESIGN.md, "Threads").
 */
export function Composer({
    placeholder,
    submitLabel,
    initial = '',
    focused = false,
    sending = false,
    onType,
    onSubmit,
    onCancel,
}: ComposerProps) {
    const [local, setLocal] = useState(initial)
    const body = onType ? initial : local
    const [error, setError] = useState<string | null>(null)
    const [pending, setPending] = useState(false)
    const fieldRef = useRef<HTMLTextAreaElement>(null)

    // Not `autoFocus`, which scrolls the page to the field: a new note's is not level with its passage until the
    // margin has placed it, so the page would go to its top, and the reader lose the words they comment on.
    useEffect(() => {
        if (focused !== false) {
            fieldRef.current?.focus({ preventScroll: focused === 'still' })
        }
    }, [focused])

    const type = onType ?? setLocal

    const send = async () => {
        const text = body.trim()
        if (!text || pending) {
            return
        }
        setPending(true)
        setError(null)
        try {
            await onSubmit(text)
            setLocal('')
        } catch (error_) {
            setError(error_ instanceof Error ? error_.message : 'It did not save. Try again.')
        } finally {
            setPending(false)
        }
    }

    const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
        if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
            event.preventDefault()
            void send()
        } else if (event.key === 'Escape' && !sending) {
            event.preventDefault()
            event.stopPropagation()
            onCancel()
        }
    }

    return (
        <form
            className="composer"
            onSubmit={(event) => {
                event.preventDefault()
                void send()
            }}
        >
            <textarea
                ref={fieldRef}
                rows={1}
                value={body}
                readOnly={sending}
                placeholder={placeholder}
                aria-label={placeholder}
                maxLength={4000}
                onChange={(event) => {
                    type(event.target.value)
                    const field = event.target
                    field.style.height = 'auto'
                    field.style.height = `${field.scrollHeight}px`
                }}
                onKeyDown={onKeyDown}
            />
            {error ? (
                <p role="alert" className="mt-1 font-ui text-xs text-accent">
                    {error}
                </p>
            ) : null}
            <div className="actions">
                <button type="submit" className="action action-primary" disabled={pending || !body.trim()}>
                    {sending && !pending ? 'Check reply' : submitLabel}
                </button>
                <button type="button" className="action" disabled={sending} onClick={onCancel}>
                    Cancel
                </button>
                <span className="kbd-hint">Ctrl Enter</span>
            </div>
        </form>
    )
}
