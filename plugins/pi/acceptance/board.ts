import { Type } from 'typebox'
import { Value } from 'typebox/value'
import { Position } from './position.ts'

export const sceneId = 'pi-crosses'
export const moveTopic = 'game.move'
const move = Type.Object({ cell: Type.Integer(), revision: Type.Integer() })
const order = [5, 9, 1, 3, 7, 2, 4, 6, 8]

type Square = {
  label: string
  disabled: boolean
  publish: { topic: string; payload: { cell: number; revision: number } }
}

/** One deterministic opponent for the packaged Pi test. No game rules live in the plugin. */
export class Game {
  #position = new Position()

  get outcome(): Position['outcome'] {
    return this.#position.outcome
  }

  #squares(): { id: string; set: Square }[] {
    const revision = this.#position.revision
    return this.#position.cells.map((mark: string, index: number) => {
      const cell = index + 1
      return {
        id: `cell-${cell}`,
        set: {
          label: mark === '-' ? String(cell) : mark,
          disabled: mark !== '-' || !!this.outcome,
          publish: { topic: moveTopic, payload: { cell, revision } },
        },
      }
    })
  }

  board(): object {
    const squares = this.#squares().map(({ id, set }: { id: string; set: Square }) => ({
      kind: 'button',
      id,
      ...set,
    }))
    const rows = [0, 1, 2].map((row: number) => ({
      kind: 'group',
      id: `row-${row}`,
      layout: 'columns',
      children: squares.slice(row * 3, row * 3 + 3),
    }))
    return { scene_id: sceneId, title: 'Tic-tac-toe', frame_flags: { floating: true }, elements: rows }
  }

  /** Validate the actual event retrieved by Pi, then advance both players atomically. */
  receive(event: string): { scene_id: string; patches: { id: string; set: Square }[] } {
    const prefix = `event:${moveTopic}:`
    if (!event.startsWith(prefix)) throw Error('unexpected topic')
    const input: unknown = JSON.parse(event.slice(prefix.length))
    if (!Value.Check(move, input)) throw Error('invalid move')
    const after = this.#position.play(input.cell, input.revision)
    const legal = after.moves
    const response = order.find((cell: number): boolean => legal.includes(cell))
    this.#position = response === undefined ? after : after.play(response, after.revision)
    return { scene_id: sceneId, patches: this.#squares() }
  }
}
