/**
 * The password step-up. Viewing or changing an algorithm's code, real money and the
 * risk settings are the owner's, and the control plane asks for the password again
 * when it was last entered more than five minutes ago. It answers 403 "verify password"
 * (never 401, which would end the session); the desk then asks for the password,
 * checks it with /auth/verify, and repeats the call once.
 */

export const STEP_UP_DETAIL = "verify password";

/** Shows the prompt; resolves true once the password was accepted, false if cancelled. */
export type StepUpHandler = () => Promise<boolean>;

let handler: StepUpHandler | null = null;
let pending: Promise<boolean> | null = null;

export function setStepUpHandler(next: StepUpHandler | null): void {
  handler = next;
}

export function isStepUp(status: number, detail: string | undefined): boolean {
  return status === 403 && detail === STEP_UP_DETAIL;
}

/** One prompt at a time: calls that need the step-up together share its answer. */
export function requestStepUp(): Promise<boolean> {
  if (!handler) return Promise.resolve(false);
  if (!pending) {
    pending = handler().finally(() => {
      pending = null;
    });
  }
  return pending;
}

/**
 * Runs ``call``; when it is refused for want of a fresh password, asks for it and runs
 * ``call`` once more. ``refusal`` reads the status and detail of a failed attempt.
 */
export async function withStepUp<T>(
  call: () => Promise<T>,
  refusal: (error: unknown) => { status: number; detail?: string } | null,
): Promise<T> {
  try {
    return await call();
  } catch (error) {
    const r = refusal(error);
    if (!r || !isStepUp(r.status, r.detail)) throw error;
    if (!(await requestStepUp())) throw error;
    return call();
  }
}
