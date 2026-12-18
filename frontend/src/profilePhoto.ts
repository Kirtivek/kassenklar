export const photoTypes = ['image/jpeg', 'image/png', 'image/webp']
export const maxPhotoMB = 5

export async function preparePhoto(file: File): Promise<string> {
  if (!photoTypes.includes(file.type)) throw new Error('Choose a JPEG, PNG or WebP image.')
  if (file.size > maxPhotoMB * 1024 * 1024) throw new Error(`Choose a photo up to ${maxPhotoMB} MB.`)

  const bytes = new Uint8Array(await file.slice(0, 12).arrayBuffer())
  const header = String.fromCharCode(...bytes)
  const matchesType =
    (file.type === 'image/jpeg' && header.startsWith('\xff\xd8\xff')) ||
    (file.type === 'image/png' && header.startsWith('\x89PNG\r\n\x1a\n')) ||
    (file.type === 'image/webp' && header.startsWith('RIFF') && header.slice(8) === 'WEBP')
  if (!matchesType) throw new Error('The image does not match its file type.')

  // Keep only a small, square avatar in browser storage, without the original metadata.
  const image = await createImageBitmap(file)
  try {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 256
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Photo processing is unavailable in this browser.')
    const side = Math.min(image.width, image.height)
    context.fillStyle = '#fff'
    context.fillRect(0, 0, 256, 256)
    context.drawImage(image, (image.width - side) / 2, (image.height - side) / 2, side, side, 0, 0, 256, 256)
    return canvas.toDataURL('image/jpeg', 0.9)
  } finally {
    image.close()
  }
}
