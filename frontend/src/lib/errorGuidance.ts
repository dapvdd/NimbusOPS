import { ApiFailure } from "../api/client";

export type GuidanceActionKind = "reenroll" | "refetch" | "fleet" | "reissue";

export interface GuidanceAction {
  label: string;
  to?: string;
  kind: GuidanceActionKind;
}

export interface ErrorGuidance {
  title: string;
  detail: string;
  code?: string;
  action?: GuidanceAction;
  surface: "browser" | "operation" | "agent";
  retryable: boolean;
}

function sanitizeMessage(msg: string): string {
  // Strip token-shaped or secret strings
  return msg.replace(/(?:bstrp|agt|bearer|session)[-_a-zA-Z0-9]{8,}/gi, "[REDACTED]");
}

export function guidanceFor(failure: unknown): ErrorGuidance {
  let kind: "http" | "network" | undefined;
  let status: number | undefined;
  let code: string | undefined;
  let rawMessage = "An unexpected error occurred.";

  if (failure instanceof ApiFailure) {
    kind = failure.kind;
    status = failure.status;
    code = failure.code;
    rawMessage = failure.message;
  } else if (failure instanceof Error) {
    rawMessage = failure.message;
  } else if (typeof failure === "string") {
    rawMessage = failure;
  }

  const safeMessage = sanitizeMessage(rawMessage);

  if (kind === "network") {
    return {
      title: "Cannot reach NimbusOps server",
      detail: "Cannot reach the API at this origin. The console and API must be served same-origin (or proxied as one); check the API service, reverse proxy, and session-cookie settings, then retry.",
      surface: "browser",
      retryable: true,
      action: {
        label: "Retry connection",
        kind: "refetch",
      },
    };
  }

  switch (code) {
    case "HOST_REVOKED":
      return {
        title: "Host credential revoked",
        detail: "This host's credential is revoked. Re-enroll to reconnect.",
        code: "HOST_REVOKED",
        surface: "browser",
        retryable: false,
        action: {
          label: "Re-enroll host",
          kind: "reenroll",
        },
      };

    case "HOST_NOT_FOUND":
      return {
        title: "Host not found",
        detail: "This host no longer exists.",
        code: "HOST_NOT_FOUND",
        surface: "browser",
        retryable: false,
        action: {
          label: "Return to fleet",
          to: "/servers",
          kind: "fleet",
        },
      };

    case "BOOTSTRAP_TOKEN_EXPIRED":
    case "BOOTSTRAP_TOKEN_CONSUMED":
    case "BOOTSTRAP_TOKEN_INVALID":
      return {
        title: "Bootstrap token unusable",
        detail: "This enrollment token is no longer usable.",
        code,
        surface: "browser",
        retryable: false,
        action: {
          label: "Issue a new token",
          kind: "reissue",
        },
      };

    case "BOOTSTRAP_TOKEN_ACTIVE":
      return {
        title: "Active token already exists",
        detail: "Another enrollment token is still active.",
        code: "BOOTSTRAP_TOKEN_ACTIVE",
        surface: "browser",
        retryable: false,
        action: {
          label: "Revoke and reissue",
          kind: "reissue",
        },
      };

    case "BOOTSTRAP_TOKEN_HOSTNAME_MISMATCH":
      return {
        title: "Hostname mismatch",
        detail: "The token was issued for a different hostname.",
        code: "BOOTSTRAP_TOKEN_HOSTNAME_MISMATCH",
        surface: "browser",
        retryable: false,
        action: {
          label: "Reissue for correct hostname",
          kind: "reissue",
        },
      };

    case "HOSTNAME_TAKEN":
      return {
        title: "Hostname already registered",
        detail: "That hostname is already enrolled.",
        code: "HOSTNAME_TAKEN",
        surface: "browser",
        retryable: false,
        action: {
          label: "Re-enroll host",
          kind: "reenroll",
        },
      };

    case "OPERATOR_AUTH_REQUIRED":
      return {
        title: "Authentication required",
        detail: "Your session expired.",
        code: "OPERATOR_AUTH_REQUIRED",
        surface: "browser",
        retryable: false,
        action: {
          label: "Sign in",
          to: "/login",
          kind: "fleet",
        },
      };

    case "OPERATOR_FORBIDDEN":
      return {
        title: "Permission denied",
        detail: "Your role cannot perform this action.",
        code: "OPERATOR_FORBIDDEN",
        surface: "browser",
        retryable: false,
      };

    case "RATE_LIMITED":
      return {
        title: "Too many requests",
        detail: "Too many requests. Retry shortly.",
        code: "RATE_LIMITED",
        surface: "browser",
        retryable: true,
        action: {
          label: "Retry",
          kind: "refetch",
        },
      };

    case "DOCKER_NOT_AUTHORIZED":
      return {
        title: "Docker execution not authorized",
        detail: "Docker execution is disabled for this host.",
        code: "DOCKER_NOT_AUTHORIZED",
        surface: "operation",
        retryable: false,
      };

    case "DOCKER_UNAVAILABLE":
    case "DOCKER_FAILURE":
      return {
        title: "Docker unavailable",
        detail: "The host could not reach Docker.",
        code,
        surface: "operation",
        retryable: true,
        action: {
          label: "Retry",
          kind: "refetch",
        },
      };

    case "AGENT_UNREACHABLE":
    case "TIMEOUT":
      return {
        title: "Agent unreachable",
        detail: "The agent did not respond in time.",
        code,
        surface: "operation",
        retryable: true,
        action: {
          label: "Retry",
          kind: "refetch",
        },
      };

    case "FORBIDDEN_HOST":
    case "SIMULATED_HOST_REJECTED":
      return {
        title: "Invalid host identifier",
        detail: "This identifier is not a real host.",
        code,
        surface: "browser",
        retryable: false,
      };

    case "TARGET_ALREADY_REGISTERED":
    case "EXISTING_IDENTITY_OR_BINDING":
      return {
        title: "Hostname, address, or machine ID already registered",
        detail: "This target identity is already owned. Do not re-register or enroll again. Inspect the existing target in Setup History or Servers; use a new instance only for a separate installation on the same machine.",
        code,
        surface: "browser",
        retryable: false,
      };

    case "SSH_PROFILE_NOT_CONFIGURED":
    case "SSH_PROFILES_INVALID":
      return {
        title: "SSH key profile unavailable",
        detail: "The controller has no valid key-based SSH profile. The operator must add an Ed25519 identity_file and pinned known_hosts to the server-side profiles file; passwords and browser-supplied keys are not accepted.",
        code,
        surface: "browser",
        retryable: false,
      };

    case "HOST_KEY_NOT_PINNED":
    case "SSH_PREFLIGHT_UNAVAILABLE":
    case "SSH_PREFLIGHT_REJECTED":
    case "PREFLIGHT_REJECTED":
      return {
        title: "SSH host identity or preflight rejected",
        detail: "Preflight requires a pinned host key in controller known_hosts, the exact machine ID and hostname, Ubuntu 24.04 amd64, and no existing default identity. Verify the fingerprint out of band; do not accept a new fingerprint automatically.",
        code,
        surface: "browser",
        retryable: false,
      };

    case "TARGET_REGISTRATION_NOT_CONFIGURED":
    case "TARGET_POLICY_INVALID":
    case "TARGET_POLICY_NOT_WRITABLE":
      return {
        title: "Target authorization policy unavailable",
        detail: "The controller cannot persist a target. The operator must configure NIMBUSOPS_SSH_TARGETS_FILE and the worker's SSH profile file, then reload. No database edit is involved.",
        code,
        surface: "browser",
        retryable: false,
      };

    case "UNSAFE_RETRY_REQUIRES_RECONCILIATION":
    case "UNSAFE_RECONCILIATION":
    case "INSTALLER_EXIT_NOT_PROVEN":
    case "VERIFIED_CLEANUP_REQUIRED":
    case "CANCELLATION_APPROVAL_REQUIRED":
    case "INSTALLER_OR_WORKER_ACTIVE":
      return {
        title: "Installation outcome is not proven",
        detail: "An interrupted installer has no authoritative exit record. Do not reinstall or re-enroll. Use the product's Reconcile action only when the product marks reconciliation_allowed=true; otherwise wait for the worker or investigate the target read-only.",
        code,
        surface: "operation",
        retryable: false,
      };

    default: {
      const is5xx = status !== undefined && status >= 500 && status < 600;
      return {
        title: "Operation failed",
        detail: safeMessage,
        code,
        surface: "operation",
        retryable: is5xx,
        action: is5xx
          ? {
              label: "Retry",
              kind: "refetch",
            }
          : undefined,
      };
    }
  }
}
