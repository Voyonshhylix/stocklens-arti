import { execFile } from 'node:child_process'
import { mkdir, writeFile } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { promisify } from 'node:util'

export class BrowserRecording {
  constructor(output, profile) {
    this.output = output
    this.directory = join(profile, 'recording')
    this.frames = []
  }

  add(frame) {
    if (!this.output) return
    const time = frame.metadata.timestamp
    if (!Number.isFinite(time)) return
    if (!this.frames.length || time - this.frames.at(-1).time >= 0.09) {
      this.frames.push({ data: frame.data, time })
    }
  }

  async save() {
    if (!this.output) return
    if (this.frames.length < 2) throw Error('Chromium did not supply enough recording frames')
    await mkdir(this.directory, { recursive: true })
    await mkdir(dirname(resolve(this.output)), { recursive: true })
    const manifest = ['ffconcat version 1.0']
    for (const [i, frame] of this.frames.entries()) {
      const filename = `frame-${i}.jpg`
      await writeFile(join(this.directory, filename), Buffer.from(frame.data, 'base64'))
      const duration = this.frames[i + 1] ? this.frames[i + 1].time - frame.time : 1.2
      manifest.push(`file '${filename}'`, `duration ${Math.max(0.16, Math.min(3.5, duration * 2.6)).toFixed(3)}`)
    }
    manifest.push(`file 'frame-${this.frames.length - 1}.jpg'`)
    const index = join(this.directory, 'frames.txt')
    await writeFile(index, manifest.join('\n') + '\n')
    await promisify(execFile)(process.env.FFMPEG_EXECUTABLE || 'ffmpeg', [
      '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '1', '-i', index,
      '-vf', 'scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1',
      '-r', '24', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', resolve(this.output),
    ], { windowsHide: true })
  }
}
