import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import type { ArchivedArtifact, ArchivedBoard, ArchivedEntry } from './api'
import { restoring, selectedCount, selection, useSelection } from './archive'

const common = {
    title: 'Spring launch',
    namespace: 'catalogue',
    archived_at: '2026-02-18T09:15:03.043001Z',
    archived_by: { id: 'a', display_name: 'Ari', kind: 'person', on_behalf_of: null },
    origin: {},
} as const
const page: ArchivedArtifact = { ...common, id: 'a_1', latest_version: 2 }
const board: ArchivedBoard = { ...common, id: 'b_1', frames: 3, archived_at: '2026-02-18T09:15:03.043005Z' }

afterEach(cleanup)

describe('putting away and bringing back', () => {
    it('names both parts of a selection by id even when they have the same title', () => {
        expect(restoring([page, board])).toEqual({
            artifact_ids: [page.id],
            board_ids: [board.id],
            archived_times: { a_1: page.archived_at, b_1: board.archived_at },
        })
        expect(selectedCount(selection([page]))).toBe('1 artifact')
        expect(selectedCount(selection([page, board]))).toBe('2 items')
        expect(selectedCount(selection([board]))).toBe('1 board')
    })

    it('drops entries hidden or archived again while selected, without rounding times to milliseconds', () => {
        const shown: ArchivedEntry[] = [page, board]
        const { result, rerender } = renderHook((entries) => useSelection(entries), { initialProps: shown })
        act(() => result.current.selectAll())
        expect(result.current.selected).toEqual(shown)
        const later = { ...page, archived_at: board.archived_at }
        rerender([later, board])
        expect(result.current.selected).toEqual([board])
        rerender([later])
        expect(result.current.selected).toEqual([])
        act(() => result.current.change(later))
        expect(result.current.selected).toEqual([later])
        act(() => result.current.clear())
        expect(result.current.selected).toEqual([])
    })
})
