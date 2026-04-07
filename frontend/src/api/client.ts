/**
 * API client for the Research Agent backend.
 *
 * Provides `startRun()` which POSTs a question to `/api/run` and returns
 * the raw `Response` so the caller (useRunStream hook) can read the
 * SSE text/event-stream body incrementally.
 */

/** Structured error returned by the backend for 400/500 responses. */
export interface ApiError {
  error_type: string;
  error_message: string;
}

/** Error class carrying the typed backend error payload. */
export class RunRequestError extends Error {
  public readonly status: number;
  public readonly apiError: ApiError;

  constructor(status: number, apiError: ApiError) {
    super(apiError.error_message);
    this.name = "RunRequestError";
    this.status = status;
    this.apiError = apiError;
  }
}

/**
 * POST a research question to the backend and return the streaming Response.
 *
 * The returned `Response` has `Content-Type: text/event-stream` and its body
 * should be consumed as a `ReadableStream` by the caller.
 *
 * @throws {RunRequestError} for non-200 responses with a structured error body
 * @throws {Error} for network failures or unexpected errors
 */
export async function startRun(question: string): Promise<Response> {
  let response: Response;

  try {
    response = await fetch("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
  } catch (error: unknown) {
    throw new Error(
      `Network error: ${error instanceof Error ? error.message : String(error)}`,
    );
  }

  if (!response.ok) {
    let apiError: ApiError;
    try {
      apiError = (await response.json()) as ApiError;
    } catch {
      throw new Error(`HTTP ${String(response.status)}: ${response.statusText}`);
    }
    throw new RunRequestError(response.status, apiError);
  }

  return response;
}
