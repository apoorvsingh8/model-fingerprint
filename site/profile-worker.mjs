import {fromTokenizer} from './profiles.mjs'

self.onmessage = async ({data}) => {
  let response
  try {
    const {bytes, name, repo, revision, ref} = data
    if (!(bytes instanceof Uint8Array) || typeof name !== 'string') {
      throw new TypeError()
    }

    const profile = await fromTokenizer(
      name,
      bytes,
      ref,
      repo === '' || repo === undefined ? null : repo,
      revision === '' || revision === undefined ? null : revision
    )
    response = {ok: true, profile}
  } catch {
    response = {ok: false}
  }
  self.postMessage(response)
}
