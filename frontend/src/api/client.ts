import { ApiClient } from './ApiClient'

export { ApiError, apiRequest, apiUpload, newClientId } from './http'
export type { RequestOptions } from './http'

export const api = new ApiClient()
