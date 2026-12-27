import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'

import { ArchivedBy, ArchiveError } from '@/components/archived'
import { Header } from '@/components/header'
import { Notice } from '@/components/notice'
import { SignIn } from '@/components/sign-in'
import { Footer } from '@/components/site'
import { archivedQuery, sessionQuery, useRestore } from '@/lib/api'
import { count, provenance } from '@/lib/format'
import { usePageTitle } from '@/lib/title'

/** The owner's archived artifacts, latest archived first, each with its way back. */
export const Route = createFileRoute('/archived')({ component: Archived })

function Archived() {
    const session = useQuery(sessionQuery)
    const account = session.data?.account
    const list = useQuery({ ...archivedQuery, enabled: Boolean(account) })
    const restore = useRestore()
    const [back, setBack] = useState<{ id: string; title: string }>()
    const restored = useRef<HTMLAnchorElement>(null)
    // The focused Restore button leaves with its row. Give the next press to the page just restored.
    useEffect(() => {
        if (back) {
            restored.current?.focus()
        }
    }, [back])
    usePageTitle('Archived')
    return (
        <>
            <Header />
            <main>{body()}</main>
            <Footer />
        </>
    )

    function body() {
        if (session.isPending) {
            return null
        }
        if (!account) {
            return (
                <Notice title="Sign in to see archived artifacts">
                    <SignIn />
                </Notice>
            )
        }
        return (
            <section className="catalogue" aria-labelledby="archived-title">
                <div className="inbox-head">
                    <h1 id="archived-title" className="title">
                        Archived
                    </h1>
                    <Link to="/" className="link font-ui text-sm">
                        Every artifact
                    </Link>
                </div>
                <p className="mt-3 max-w-prose font-ui text-sm text-muted">
                    Restore a page to put it back on its boards and lists, with every version, comment and decision.
                </p>
                {back ? (
                    <output className="mt-4 block font-ui text-sm">
                        Restored{' '}
                        <Link ref={restored} className="link" to="/a/$artifactId" params={{ artifactId: back.id }}>
                            {back.title}
                        </Link>
                        .
                    </output>
                ) : null}
                {restore.error ? <ArchiveError error={restore.error} /> : null}
                {list.error ? <p role="alert">Archived artifacts did not load. Try again.</p> : null}
                {list.data?.artifacts.length === 0 ? <p className="mt-6 text-muted">Nothing archived.</p> : null}
                {list.data && list.data.artifacts.length > 0 ? (
                    <ol className="mt-6 border-t border-rule">
                        {list.data.artifacts.map((artifact) => (
                            <li key={artifact.id} className="entry-row">
                                <div className="min-w-0">
                                    <Link
                                        to="/a/$artifactId"
                                        params={{ artifactId: artifact.id }}
                                        className="entry-title hover:text-accent"
                                    >
                                        {artifact.title}
                                    </Link>
                                    <p className="entry-meta mt-1">
                                        <span>{artifact.namespace}</span>
                                        <span>{provenance(artifact.origin)}</span>
                                        <span>{count(artifact.latest_version, 'version')}</span>
                                    </p>
                                    <p className="mt-1 font-ui text-xs text-muted">
                                        <ArchivedBy artifact={artifact} />
                                    </p>
                                </div>
                                <button
                                    type="button"
                                    className="action action-primary min-h-11"
                                    aria-label={`Restore ${artifact.title}`}
                                    onClick={() => restore.mutate(artifact.id, { onSuccess: () => setBack(artifact) })}
                                    disabled={restore.isPending}
                                >
                                    Restore
                                </button>
                            </li>
                        ))}
                    </ol>
                ) : null}
            </section>
        )
    }
}
