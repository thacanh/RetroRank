import { describe, expect, it } from 'vitest'
import { rankRows } from './analysis'

const rows = [
  { prior_rank: 1, rank: 2, rank_change: -1, prior: 0.6, score: 1, reactants_smiles: 'C' },
  { prior_rank: 2, rank: 1, rank_change: 1, prior: 0.3, score: 2, reactants_smiles: 'CC' },
  { prior_rank: 3, rank: 3, rank_change: 0, prior: 0.1, score: -1, reactants_smiles: 'CCC' },
]

describe('ranked candidate filtering', () => {
  it('keeps prior rank as the candidate key and sorts on the requested fields', () => {
    expect(rankRows(rows, 'all', 'rank').map(row => row.prior_rank)).toEqual([2, 1, 3])
    expect(rankRows(rows, 'all', 'rank_change').map(row => row.prior_rank)).toEqual([2, 3, 1])
    expect(rankRows(rows, 'all', 'score').map(row => row.prior_rank)).toEqual([2, 1, 3])
    expect(rows[0].prior_rank).toBe(1)
  })

  it('distinguishes up, down, unchanged and an exact frozen reference', () => {
    expect(rankRows(rows, 'up', 'rank')).toEqual([rows[1]])
    expect(rankRows(rows, 'down', 'rank')).toEqual([rows[0]])
    expect(rankRows(rows, 'same', 'rank')).toEqual([rows[2]])
    expect(rankRows(rows, 'reference', 'rank', 3)).toEqual([rows[2]])
    expect(rankRows(rows, 'reference', 'rank')).toEqual([])
  })
})
