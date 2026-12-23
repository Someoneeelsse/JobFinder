
let watched: string[] = []
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((listener) => listener())

export function watchTask(id: string) {
  if (!watched.includes(id)) {
    watched = [...watched, id]
    emit()
  }
}

export function unwatchTask(id: string) {
  if (watched.includes(id)) {
    watched = watched.filter((w) => w !== id)
    emit()
  }
}

export function subscribeWatched(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export const getWatched = () => watched
