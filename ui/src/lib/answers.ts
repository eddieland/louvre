// An answer an artifact's own controls give, as the draft comment it becomes (ui/DESIGN.md, "Answers").

import type { Answer } from '@/bridge/protocol'

/** The words a draft starts with for an answer: the question, then the answer, as the person would write it. */
export function answerBody({ question, answer }: Answer): string {
    if (!question) {
        return answer
    }
    return /[?:.!]$/u.test(question) ? `${question} ${answer}` : `${question}: ${answer}`
}
