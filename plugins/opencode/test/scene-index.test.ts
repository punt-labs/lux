import assert from 'node:assert/strict'
import test from 'node:test'
import { SceneIndex } from '../src/scene-index.ts'

test('only owned scenes survive listing; a delayed roster cannot resurrect a removed frame', () => {
  const index = new SceneIndex()
  const listing = {content:[],structuredContent:{scenes:['owner','peer'].map(connection_id => ({
    owners:[{connection_id}], frame_id:connection_id+'\x1freview', local_id:connection_id+'-scene',
  }))}}
  index.apply('scene_ls',{},listing,'owner',0)
  assert.deepEqual(index.titles,['owner-scene'])
  const before = index.version
  index.apply('frame_remove',{frame_id:'review'},{content:[]},'owner',before)
  index.apply('scene_ls',{},listing,'owner',before)
  assert.deepEqual(index.titles,[])
})
