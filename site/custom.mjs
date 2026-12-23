import { validateProfile, parseProfile, serializeProfile, fromEvidence } from './profiles.mjs'

const SMALL_LIMIT = 64 * 1024
const TOKENIZER_LIMIT = 32 * 1024 * 1024
const TIMEOUT_MS = 60_000

function failure() {
  return new Error('Local import failed.')
}

function requireValid(condition) {
  if (!condition) throw failure()
}

function validName(value) {
  return typeof value === 'string' &&
    value.length >= 1 && value.length <= 80 &&
    value === value.trim() &&
    !/[\p{Cc}\p{Bidi_Control}\p{Cs}]/u.test(value)
}

function validOrigin(repo, revision) {
  return typeof repo === 'string' && repo.length <= 193 && typeof revision === 'string' &&
    /^[A-Za-z0-9_-][A-Za-z0-9._-]*\/[A-Za-z0-9_-][A-Za-z0-9._-]*$/.test(repo) &&
    /^[0-9a-f]{40}$/.test(revision)
}

export function createRegistry(getRef) {
  const entries = new Map()
  const listeners = new Set()
  let pending = null
  let idle = null

  function prepareWorker() {
    if (idle || pending?.worker) return
    try {
      const worker = new Worker(new URL('./profile-worker.mjs', import.meta.url), {type: 'module'})
      idle = worker
      worker.onerror = () => {
        worker.terminate()
        if (idle === worker) idle = null
      }
    } catch {
      // Other imports still work when module workers are unavailable.
    }
  }

  function processBytes(job, bytes, name, repo, revision, ref) {
    prepareWorker()
    const worker = idle
    requireValid(worker)
    idle = null
    job.worker = worker
    return new Promise((resolve, reject) => {
      worker.onmessage = ({data}) => {
        if (pending !== job) return
        worker.onmessage = worker.onmessageerror = worker.onerror = null
        job.worker = null
        idle = worker
        if (data?.ok === true) resolve(data.profile)
        else reject(failure())
      }
      worker.onerror = worker.onmessageerror = () => reject(failure())
      worker.postMessage({bytes, name, repo, revision, ref}, [bytes.buffer])
    })
  }

  function list() {
    return Object.freeze(Array.from(entries.values(), entry => entry.profile))
  }

  function notify() {
    const snapshot = list()
    for (const listener of Array.from(listeners)) {
      try {
        listener(snapshot)
      } catch {
        // An observer cannot roll back a registry change.
      }
    }
  }

  function release(job) {
    clearTimeout(job.timer)
    if (job.worker) {
      job.worker.terminate()
      job.worker = null
    }
    if (pending === job) pending = null
  }

  async function add(kind, file, metadata = {}) {
    if (pending) throw failure()
    const job = {}
    pending = job
    const cancelled = new Promise((_, reject) => {
      job.cancel = () => {
        release(job)
        reject(failure())
      }
    })
    const checkActive = () => requireValid(pending === job)

    async function load() {
      const heavy = kind === 'tokenizer' || kind === 'hub'
      requireValid(heavy || kind === 'profile' || kind === 'cli')
      const limit = heavy ? TOKENIZER_LIMIT : SMALL_LIMIT
      const size = file.size
      requireValid(Number.isSafeInteger(size) && size > 0 && size <= limit)

      let name
      let repo = null
      let revision = null
      if (kind !== 'profile') {
        const { name: label = '', repo: repository = '', revision: commit = '' } = metadata
        requireValid(typeof label === 'string' && !/[\p{Cc}\p{Bidi_Control}\p{Cs}]/u.test(label))
        name = label.trim()
        requireValid(validName(name))
        if (kind === 'hub') {
          requireValid(validOrigin(repository, commit))
          repo = repository
          revision = commit
        } else {
          requireValid(repository === '' && commit === '')
        }
      }

      const ref = await getRef()
      checkActive()
      const buffer = await file.arrayBuffer()
      checkActive()
      requireValid(buffer instanceof ArrayBuffer && buffer.byteLength === size)
      const bytes = new Uint8Array(buffer)
      let candidate
      if (heavy) {
        candidate = await processBytes(job, bytes, name, repo, revision, ref)
      } else {
        const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
        candidate = kind === 'profile'
          ? await parseProfile(text, ref)
          : await fromEvidence(name, text, ref)
      }
      checkActive()
      const profile = validateProfile(candidate, ref)
      if (kind !== 'profile') {
        requireValid(profile.name === name && profile.repo === repo &&
          profile.revision === revision && profile.source === (heavy ? 'tokenizer' : 'cli'))
      }
      return { profile, ref }
    }

    try {
      job.timer = setTimeout(job.cancel, TIMEOUT_MS)
      const entry = await Promise.race([load(), cancelled])
      checkActive()
      requireValid(entries.has(entry.profile.name) || entries.size < 16)
      entries.set(entry.profile.name, entry)
      release(job)
      notify()
      return entry.profile
    } catch {
      throw failure()
    } finally {
      release(job)
    }
  }

  function remove(name) {
    if (entries.delete(name)) notify()
  }

  function clear() {
    if (pending) pending.cancel()
    if (entries.size) {
      entries.clear()
      notify()
    }
  }

  function download(name) {
    try {
      const { profile, ref } = entries.get(name)
      return serializeProfile(profile, ref)
    } catch {
      throw new Error('Local profile unavailable.')
    }
  }

  function subscribe(listener) {
    if (typeof listener !== 'function') throw new TypeError('Invalid listener.')
    listeners.add(listener)
    return () => listeners.delete(listener)
  }

  return Object.freeze({ add, list, remove, clear, download, subscribe, prepareWorker })
}
