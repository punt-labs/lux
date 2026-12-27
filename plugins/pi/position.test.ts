import assert from 'node:assert/strict'
import test from 'node:test'
import { Game } from './acceptance/board.ts'
import { Position } from './acceptance/position.ts'

await test('all 5,478 legal positions stop at the first win or draw', (): void => {
  const seen = new Set<string>()
  const totals = { X: 0, O: 0, draw: 0 }
  function visit(position: Position): void {
    const key = position.cells.join('')
    if (seen.has(key)) return
    seen.add(key)
    const outcome = position.outcome
    if (outcome) {
      totals[outcome]++
      assert.deepEqual(position.moves, [])
      assert.throws(() => position.play(1, position.revision), /game over/)
      return
    }
    for (const cell of position.moves) visit(position.play(cell, position.revision))
  }
  visit(new Position())
  assert.equal(seen.size, 5478)
  assert.deepEqual(totals, { X: 626, O: 316, draw: 16 })
})

await test('play to a win and reject stale, malformed and post-game events', (): void => {
  const game = new Game()
  const play = (cell: number, revision: number): string =>
    `event:game.move:${JSON.stringify({ cell, revision })}`
  assert.throws(() => game.receive('event:other:{}'), /unexpected/)
  assert.throws(() => game.receive('event:game.move:{"cell":"1"}'), /invalid/)
  const first = game.receive(play(1, 0))
  assert.equal(first.patches[1]?.set.publish.payload.revision, 2)
  assert.throws(() => game.receive(play(2, 0)), /stale/)
  game.receive(play(2, 2))
  const last = game.receive(play(3, 4))
  assert.equal(
    last.patches.every((patch: (typeof last.patches)[number]): boolean => patch.set.disabled),
    true,
  )
  assert.equal(game.outcome, 'X')
  assert.throws(() => game.receive(play(4, 5)), /game over/)
})

await test('delayed and duplicated clicks cannot change a later board', (): void => {
  const empty = new Position()
  const first = empty.play(1, 0)
  assert.throws(() => first.play(1, 1), /occupied/)
  assert.throws(() => first.play(2, 0), /stale/)
  for (const cell of [0, 10, NaN, 3.5]) assert.throws(() => empty.play(cell, 0), /invalid/)
  assert.equal(empty.revision, 0)
  assert.equal(first.cells.join(''), 'X--------')
})
