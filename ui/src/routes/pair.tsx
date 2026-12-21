import { createFileRoute, useNavigate } from '@tanstack/react-router'

import { Header } from '@/components/header'
import { Notice } from '@/components/notice'
import { Footer } from '@/components/site'
import { useSignIn } from '@/lib/api'
import { usePageTitle } from '@/lib/title'

/** What a pairing link carries: the code `louvre pair` printed. */
interface PairSearch {
    /** The one-time code. */
    code?: string
}

/**
 * Pairing a browser with a personal instance away from its machine, from the link `louvre pair` prints
 * (ui/DESIGN.md, "Pairing"). The code is used only on the reader's press, so a link a chat app opens to preview
 * pairs nothing.
 */
export const Route = createFileRoute('/pair')({
    validateSearch: (search: Record<string, unknown>): PairSearch =>
        typeof search['code'] === 'string' && search['code'] !== '' ? { code: search['code'] } : {},
    component: Pair,
})

function Pair() {
    const { code } = Route.useSearch()
    const { pair } = useSignIn()
    const navigate = useNavigate()
    usePageTitle('Pair this browser')
    return (
        <>
            <Header />
            <main>
                <Notice title="Pair this browser">
                    {code === undefined ? (
                        <p>
                            This link carries no code. Run <code>louvre pair</code> on the machine Louvre runs on, and
                            open the link it prints.
                        </p>
                    ) : (
                        <>
                            <p>
                                This browser becomes yours here, as on Louvre&rsquo;s own machine, until you run{' '}
                                <code>louvre pair --revoke</code> there.
                            </p>
                            <div>
                                <button
                                    type="button"
                                    className="button"
                                    disabled={pair.isPending}
                                    onClick={() =>
                                        pair.mutate(code, {
                                            onSuccess: () => void navigate({ to: '/', replace: true }),
                                        })
                                    }
                                >
                                    Pair this browser
                                </button>
                            </div>
                            {pair.error ? (
                                <p role="alert" className="font-ui text-sm text-accent">
                                    {pair.error.message}
                                </p>
                            ) : null}
                        </>
                    )}
                </Notice>
            </main>
            <Footer />
        </>
    )
}
