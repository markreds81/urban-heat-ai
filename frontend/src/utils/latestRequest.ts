/**
 * Guards against a slower, older request overwriting a newer one's result
 * (e.g. two layer loads fired in quick succession). `start()` is called
 * synchronously before an async call begins; `isCurrent(token)` is checked
 * after it resolves, before applying its result.
 */
export interface LatestRequestGuard {
  start: () => number
  isCurrent: (token: number) => boolean
}

export function createLatestRequestGuard(): LatestRequestGuard {
  let currentToken = 0
  return {
    start(): number {
      currentToken += 1
      return currentToken
    },
    isCurrent(token: number): boolean {
      return token === currentToken
    },
  }
}
