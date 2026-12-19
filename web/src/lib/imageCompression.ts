import { IMAGE_CONTENT_TYPES } from '../../../contracts/ts/constants'

export const MAX_PHOTO_BYTES = 2_000_000
const MAX_EDGE = 1600

export class PhotoError extends Error {
  constructor(readonly reason: 'unsupported' | 'invalid' | 'compression') {
    super(reason)
  }
}

export function photoDimensions(width: number, height: number) {
  if (!(width > 0 && height > 0)) throw new PhotoError('invalid')
  const scale = Math.min(1, MAX_EDGE / Math.max(width, height))
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  }
}

// A browser may decode other image formats even when the picker filters by MIME.
export async function validatePhoto(file: File) {
  if (!IMAGE_CONTENT_TYPES.some(type => type === file.type)) throw new PhotoError('unsupported')
  const bytes = new Uint8Array(await file.slice(0, 12).arrayBuffer())
  const header = String.fromCharCode(...bytes)
  const matches = file.type === 'image/jpeg' ? header.startsWith('\xff\xd8\xff')
    : file.type === 'image/png' ? header.startsWith('\x89PNG\r\n\x1a\n')
    : header.startsWith('RIFF') && header.slice(8) === 'WEBP'
  if (!matches) throw new PhotoError('invalid')
}

async function encode(image: HTMLImageElement): Promise<File> {
  const canvas = document.createElement('canvas')
  const { width, height } = photoDimensions(image.naturalWidth, image.naturalHeight)
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new PhotoError('compression')

  // Flatten transparent pixels and strip source metadata, including GPS and filename.
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, width, height)
  ctx.drawImage(image, 0, 0, width, height)
  for (const quality of [0.9, 0.8, 0.68, 0.5]) {
    const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', quality))
    if (!blob?.size || blob.type !== 'image/jpeg') throw new PhotoError('compression')
    if (blob.size <= MAX_PHOTO_BYTES) return new File([blob], 'item.jpg', { type: blob.type })
  }
  throw new PhotoError('compression')
}

export async function compressPhoto(file: File): Promise<File> {
  const image = new Image()
  let url: string | undefined
  try {
    await validatePhoto(file)
    url = URL.createObjectURL(file)
    image.src = url
    await image.decode()
  } catch (error) {
    throw error instanceof PhotoError ? error : new PhotoError('invalid')
  } finally {
    if (url) URL.revokeObjectURL(url)
  }

  try {
    return await encode(image)
  } catch {
    throw new PhotoError('compression')
  }
}
