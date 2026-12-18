import { useQuery } from '@tanstack/react-query'

import { ApiError, archivedQuery, useRestore } from '@/lib/api'
import type { ArchivedArtifact } from '@/lib/api'
import { ago, count } from '@/lib/format'

/** The artifacts the reader archived, each with Restore, under the catalogue; nothing while there are none. */
export function Archived() {
    const archived = useQuery(archivedQuery).data?.artifacts ?? []
    if (archived.length === 0) {
        return null
    }
    return (
        <section className="catalogue pt-0" aria-labelledby="archived-title">
            <h2 id="archived-title" className="title">
                Archived
            </h2>
            <p className="mt-2 max-w-prose font-ui text-sm text-muted">
                Gone from every list, for you and for everyone, until you restore them: their versions, threads, and
                decisions are kept.
            </p>
            <ol className="mt-6 border-t border-rule">
                {archived.map((artifact) => (
                    <Row key={artifact.id} artifact={artifact} />
                ))}
            </ol>
        </section>
    )
}

function Row({ artifact }: { artifact: ArchivedArtifact }) {
    const restore = useRestore()
    return (
        <li className="entry-row">
            <div className="min-w-0">
                <p className="text-muted">{artifact.title}</p>
                <p className="font-ui text-xs text-muted">
                    {artifact.namespace}
                    {artifact.latest_version > 1 ? ` · ${count(artifact.latest_version, 'version')}` : ''} &middot;
                    archived {ago(artifact.archived_at)}
                </p>
                {restore.error ? (
                    <p className="font-ui text-xs text-accent">
                        Not restored:{' '}
                        {restore.error instanceof ApiError ? restore.error.message : 'try again in a moment.'}
                    </p>
                ) : null}
            </div>
            <button
                type="button"
                className="action"
                onClick={() => restore.mutate(artifact.id)}
                disabled={restore.isPending}
            >
                Restore
            </button>
        </li>
    )
}
