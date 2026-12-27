type Mark = 'X' | 'O'
type Cell = Mark | '-'

const lines = [
  [0, 1, 2],
  [3, 4, 5],
  [6, 7, 8],
  [0, 3, 6],
  [1, 4, 7],
  [2, 5, 8],
  [0, 4, 8],
  [2, 4, 6],
] as const

/** Immutable game state. Only a legal move can construct a nonempty board. */
export class Position {
  readonly #cells: Cell[] = Array<Cell>(9).fill('-')

  get cells(): readonly Cell[] {
    return [...this.#cells]
  }

  get revision(): number {
    return this.#cells.filter((cell: Cell): boolean => cell !== '-').length
  }

  get outcome(): Mark | 'draw' | undefined {
    for (const [a, b, c] of lines) {
      const mark = this.#cells[a]
      if (mark !== '-' && mark === this.#cells[b] && mark === this.#cells[c]) return mark
    }
    return this.revision === 9 ? 'draw' : undefined
  }

  get moves(): number[] {
    if (this.outcome) return []
    return this.#cells.flatMap((cell: Cell, index: number): number[] => (cell === '-' ? [index + 1] : []))
  }

  play(cell: number, revision: number): Position {
    if (revision !== this.revision) throw Error('stale move')
    if (this.outcome) throw Error('game over')
    if (!Number.isInteger(cell) || cell < 1 || cell > 9) throw Error('invalid cell')
    if (this.#cells[cell - 1] !== '-') throw Error('occupied cell')
    const next = new Position()
    next.#cells.splice(0, 9, ...this.#cells)
    next.#cells[cell - 1] = revision % 2 === 0 ? 'X' : 'O'
    return next
  }
}
