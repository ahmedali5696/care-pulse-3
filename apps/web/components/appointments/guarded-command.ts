"use client";

import { useEffect, useRef, useState } from "react";
import { ApiError, isUnknownOutcome, type ApiEnvelope, type Command } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import { createGuardedRecovery, type GuardedEvidence, type GuardedReadback } from "./guarded-recovery";
import { isDeniedTargetError } from "../visits/visit-model";

export type GuardedCommand = Command & { method: "POST" | "PATCH" };
export type GuardedOptions<T> = GuardedReadback<T> & {
  onConfirmed: (receipt: T, evidence: GuardedEvidence) => void;
  onConflict?: () => void;
  onDefinitiveError: (error: unknown) => void;
  /** Errors that finish the command instead of retaining unknown recovery. */
  classifyDefinitive?: (error: unknown) => boolean;
};
type Unknown<T> = { command: GuardedCommand; receipt?: T };

export function useGuardedCommand<T>() {
  const { signal, request, recovery } = useProtectedSession();
  const { begin, finish, detach } = recovery;
  const [pending, setPending] = useState(false);
  const [unknown, setUnknown] = useState<Unknown<T> | null>(null);
  const requestRef = useRef<AbortController | null>(null);
  const activeRef = useRef<GuardedCommand | null>(null);
  const optionsRef = useRef<GuardedOptions<T> | null>(null);
  const detachedRef = useRef<ReturnType<typeof createGuardedRecovery<T>> | null>(null);

  useEffect(() => () => {
    requestRef.current?.abort();
    if (activeRef.current) detach(activeRef.current);
  }, [detach]);

  async function send(command: GuardedCommand, options: GuardedOptions<T>, retry?: Unknown<T>) {
    if (requestRef.current || signal.aborted) return;
    const detached = retry ? detachedRef.current : createGuardedRecovery(command, options);
    if (!detached) return;
    const attempt = begin(command, detached.recover);
    if (!attempt) return;
    detachedRef.current = detached;
    optionsRef.current = options;
    activeRef.current = command;
    const controller = new AbortController();
    requestRef.current = controller;
    setPending(true);
    const timeout = AbortSignal.timeout(20_000);
    const commandScope = AbortSignal.any([controller.signal, signal, attempt]);
    const requestSignal = AbortSignal.any([commandScope, timeout]);
    let retainLock = !!retry;
    let confirmed = retry?.receipt;
    try {
      if (retry && confirmed === undefined) {
        await options.reconcile(requestSignal, request);
        requestSignal.throwIfAborted();
        options.beforeReplay?.();
        requestSignal.throwIfAborted();
      }
      if (confirmed === undefined) {
        const { data } = await request<ApiEnvelope<T>>(command.path, {
          method: command.method, body: command.body, idempotencyKey: command.key, signal: requestSignal,
        });
        retainLock = true;
        requestSignal.throwIfAborted();
        confirmed = options.validate(data);
        detached.remember(confirmed);
      }
      const evidence = await options.verify(confirmed, requestSignal, request);
      requestSignal.throwIfAborted();
      options.onConfirmed(confirmed, evidence);
      retainLock = false;
      setUnknown(null);
    } catch (error) {
      if (controller.signal.aborted || signal.aborted || attempt.aborted) return;
      const definitiveIdentity = options.classifyDefinitive
        ? options.classifyDefinitive(error)
        : isDeniedTargetError(error);
      // A recovery denial for an unresolved original write does not establish
      // that the write failed: clear protected state through the callback but
      // preserve the unresolved obligation for same-session recovery.
      if (definitiveIdentity && retry && confirmed === undefined) {
        retainLock = true;
        setUnknown({ command });
        options.onDefinitiveError(error);
      } else if (!definitiveIdentity && (retainLock || timeout.aborted || isUnknownOutcome(error) ||
          (error instanceof ApiError && error.code === "IDEMPOTENCY_CONFLICT"))) {
        retainLock = true;
        setUnknown({ command, receipt: confirmed });
      } else {
        finish(command);
        activeRef.current = null;
        setUnknown(null);
        if (error instanceof ApiError && error.status === 409) options.onConflict?.();
        options.onDefinitiveError(error);
      }
    } finally {
      if (requestRef.current === controller) requestRef.current = null;
      if (!controller.signal.aborted && !signal.aborted && !attempt.aborted) {
        if (!retainLock) {
          finish(command); activeRef.current = null;
          optionsRef.current = null; detachedRef.current = null;
        }
        setPending(false);
      }
    }
  }

  function reconcile(unknownCommand: Unknown<T>) {
    const options = optionsRef.current;
    if (options) void send(unknownCommand.command, options, unknownCommand);
  }

  return { pending, unknown, send, reconcile };
}
