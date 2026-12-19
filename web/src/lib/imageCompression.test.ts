import { expect, it } from 'vitest'
import { photoDimensions, validatePhoto } from './imageCompression'

it.each([
  ['image/jpeg', [255, 216, 255]],
  ['image/png', [137, 80, 78, 71, 13, 10, 26, 10]],
  ['image/webp', [82, 73, 70, 70, 0, 0, 0, 0, 87, 69, 66, 80]],
] as const)('recognizes the %s signature before decoding', async (type, bytes) => {
  await expect(validatePhoto(new File([new Uint8Array(bytes)], 'photo', { type }))).resolves.toBeUndefined()
})

it.each([
  ['text/plain', 'hello', 'unsupported'],
  ['image/gif', 'GIF89a', 'unsupported'],
  ['image/webp', 'RIFF1234WAVE', 'invalid'],
  ['image/png', '', 'invalid'],
  ['image/jpeg', 'GIF89a', 'invalid'],
])('rejects unsupported or mismatched %s input', async (type, data, reason) => {
  await expect(validatePhoto(new File([data], 'item.jpg', { type }))).rejects.toMatchObject({ reason })
})

it.each([
  [4000, 3000, 1600, 1200],
  [2700, 4800, 900, 1600],
  [640, 480, 640, 480],
  [2000, 2000, 1600, 1600],
  [4032, 3023, 1600, 1200],
  [1, 4000, 1, 1600],
])('scales %i × %i with pixel rounding and no upscaling', (width, height, w, h) => {
  expect(photoDimensions(width, height)).toEqual({ width: w, height: h })
})

it('rejects zero dimensions', () => {
  expect(() => photoDimensions(0, 800)).toThrow('invalid')
})
