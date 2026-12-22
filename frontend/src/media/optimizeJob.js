import api from '../api'

// Runs one job at a time on the server and resolves with the finished job.
// `onUpdate` gets every state it passes through.
export function createOptimizeJobRunner(onUpdate) {
  let timer = null

  function stop() {
    clearInterval(timer)
    timer = null
  }

  async function run(request) {
    stop()
    const { id, ...queued } = await api.createOptimizeJob(request)
    onUpdate({ id, ...queued })
    return new Promise((resolve, reject) => {
      timer = setInterval(async () => {
        try {
          const job = await api.getOptimizeJob(id)
          onUpdate(job)
          if (job.status === 'completed') {
            stop()
            resolve(job)
          } else if (job.status === 'failed') {
            stop()
            reject(new Error(job.error || job.message || 'Optimization failed'))
          }
        } catch (error) {
          stop()
          reject(error)
        }
      }, 750)
    })
  }

  return { run, stop }
}
