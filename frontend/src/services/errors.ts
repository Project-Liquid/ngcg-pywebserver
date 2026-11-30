import { ApiError } from './api'

/** Turn anything thrown by a fetch or API call into a readable message. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return String(error)
}
