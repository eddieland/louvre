import { describe, expect, it } from 'vitest'

import { answerBody } from './answers'

describe('answerBody', () => {
    it('puts the question before the answer, as the person would write it', () => {
        expect(answerBody({ question: 'Which first?', answer: 'Batch', anchor: null })).toBe('Which first? Batch')
        expect(answerBody({ question: 'Budget', answer: '$40k', anchor: null })).toBe('Budget: $40k')
        expect(answerBody({ question: '', answer: 'Ship it', anchor: null })).toBe('Ship it')
    })
})
