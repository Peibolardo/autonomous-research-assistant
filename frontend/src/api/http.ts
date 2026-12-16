const baseUrl = (import.meta.env.VITE_BACKEND_URL || '/api').replace(/\/+$/, '')

interface HttpErrorBody {
    error?: string | null
    detail?: string | { msg: string }[] | null
}

/**
 * Resolve an API path for both fetch requests and downloadable reports.
 */
export function apiUrl(path: string): string {
    return `${baseUrl}${path}`
}

/**
 * Surface FastAPI's public error details for an unsuccessful response.
 */
export async function checkResponse(response: Response): Promise<void> {
    if (!response.ok) {
        const payload: HttpErrorBody | null = await response.json().catch(() => null)
        const detail = payload?.error ?? payload?.detail
        const message = Array.isArray(detail) ? detail.map(issue => issue?.msg).join('. ') : detail
        throw new Error(typeof message === 'string' ? message : `Request failed (HTTP ${response.status}).`)
    }
}

/**
 * Fetch a response and check its HTTP status.
 */
export async function request(path: string, options?: RequestInit): Promise<Response> {
    const response = await fetch(apiUrl(path), options)
    await checkResponse(response)
    return response
}

/**
 * Read a JSON result using the calling store's API contract.
 */
export async function requestJson<T>(path: string): Promise<T> {
    return (await request(path)).json() as Promise<T>
}
