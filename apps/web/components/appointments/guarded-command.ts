"use client";

import { useEffect, useRef, useState } from "react";
import { ApiError, isUnknownOutcome, type ApiEnvelope, type Command } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";

export type GuardedCommand = Command & { method: "POST" };
export type GuardedOptions<T> = {
  validate: (data: T) => T;
  verify: (receipt: T, signal: AbortSignal) => Promise<void>;
  reconcile?: (signal: AbortSignal) => Promise<void>;
  onConfirmed: (receipt: T) => void;
  onConflict?: () => void;
  onDefinitiveError: (error: unknown) => void;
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

  useEffect(() => () => {
    requestRef.current?.abort();
    if (activeRef.current) detach(activeRef.current);
  }, [detach]);

  async function send(command: GuardedCommand, options: GuardedOptions<T>, retry?: Unknown<T>) {
    if (requestRef.current || signal.aborted) return;
    const attempt = begin(command);
    if (!attempt) return;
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
      if (retry && confirmed === undefined && options.reconcile) {
        await options.reconcile(requestSignal);
      }
      if (!confirmed) {
        const { data } = await request<ApiEnvelope<T>>(command.path, {
          method: "POST", body: command.body, idempotencyKey: command.key, signal: requestSignal,
        });
        retainLock = true;
        confirmed = options.validate(data);
      }
      await options.verify(confirmed, requestSignal);
      options.onConfirmed(confirmed);
      retainLock = false;
      setUnknown(null);
    } catch (error) {
      if (controller.signal.aborted || signal.aborted || attempt.aborted) return;
      if (retainLock || timeout.aborted || isUnknownOutcome(error) ||
          (error instanceof ApiError && error.code === "IDEMPOTENCY_CONFLICT")) {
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
        if (!retainLock) { finish(command); activeRef.current = null; }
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
