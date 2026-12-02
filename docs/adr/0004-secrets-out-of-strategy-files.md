# 0004. Secrets out of strategy files

- **Status:** Accepted — the owner approved the design on 2 Dec 2026. Nothing is cut over: each cutover step in this record still needs the owner's go-ahead when it comes up.
- **Date:** 2026-12-02
- **Owner decision:** D5 (store, rotation cadence; needs a new program version)
- **Prototype:** none. This record contains no credential, host or account detail.

## Context

The broker credentials (API key, client code, PIN, TOTP seed) live in the VM's environment
file, readable by the service, and are handed to trading programs in their environment
(`app/child_env.py` strips the API's own secrets but keeps the broker's). The control plane
treats uploaded program sources as credential-bearing (they are encrypted at rest,
`app/crypto_store.py`, and redacted for display, `app/code_redact.py`), because a program
may carry credentials inline or print them. Rotating a credential today means editing the
environment file (`scripts/set_angel_credentials.py`) and restarting what uses it; anything
copied into a program source has to be found and changed by hand.

## Decision drivers

1. No credential in a program source, a log, a backup of the code, or a test copy.
2. A program that is compromised or buggy can use the credential only for what it must do.
3. Rotation is a short, rehearsed runbook outside market hours, with an audit entry.
4. One VM, Always Free; recovery possible when the VM is replaced (`migrate.sh`).

## Options

| | Option | For | Against |
|---|---|---|---|
| A | **Environment file only, enforced** — uploads containing credential-shaped values are refused; programs read only their environment | No new service; small change | The credential is still in every program's process environment and in the env file on disk |
| B | **systemd encrypted credentials** (`systemd-creds encrypt`, `LoadCredentialEncrypted=`): files under `$CREDENTIALS_DIRECTORY`, visible only to that unit while it runs, encrypted at rest with a host key | Free, on the VM already; nothing in the environment; per-unit | Host-bound key: migration needs re-encryption; programs started by the API need the credential passed to them (or a gateway, option E) |
| C | **Oracle Cloud Vault** (OCI secrets, instance-principal auth) | Managed, audited access, versioned secrets, rotation built in | A cloud dependency at login time; free-tier terms to confirm; network path during a login |
| D | **Self-hosted HashiCorp Vault / OpenBao** | Full features (leases, audit) | Heavy to run and unseal on one small VM; a new critical service |
| E | **The gateway holds the credential** (with 0001): programs never log in | The program has nothing to leak; one session per key held in one place; rotation touches one unit | Depends on the gateway reaching its live step |

## Recommendation

**Now: A + B for the control plane's own after-close jobs. Target: E, with the gateway's
credential stored as in B (or C if the owner prefers managed).** Under E the program no
longer logs in; until then a program reads credentials only from what the desk hands it,
never from its own source.

### How the program would log in

| Stage | Program does | Program version |
|---|---|---|
| Today | logs in itself with credentials from its environment (or inline) | current |
| A | logs in itself, environment only; an upload with inline credentials is refused | new version if any credential is inline |
| B for programs | reads credential files from a directory the supervisor passes, deleted when it exits | new version |
| E | does not log in; submits intents to the gateway, which holds the session | new version (the 0001 version) |

Every new version follows the full process: delivered as a file, self-test, money harness,
backtest equivalence with the version it replaces, the owner's explicit go-ahead.

### Rotation runbook (outline; the private hand-off holds the specifics)

1. Outside market hours, no program running (`market-hours.sh` refuses otherwise).
2. Generate the new value at the broker (API key, PIN or TOTP enrolment).
3. Write it to the store (B: `systemd-creds encrypt` to the unit's credential file; C: new
   secret version) — never into a file in the repository, a chat or a ticket.
4. Restart the one unit that uses it (the gateway under E); confirm a login in the journal.
5. Revoke the old value at the broker; confirm the old one fails.
6. Audit entry: who, what kind of credential, when (never the value).
7. Update the private hand-off with the date; schedule the next rotation (cadence: D5).

On a suspected leak: steps 2–5 immediately, then review the journal and the broker's order
history for the exposure window.

## Cutover plan (each step needs the owner's written go-ahead)

0. **This record.**
1. **Owner decides D5**: store (A/B/C/D, target E) and rotation cadence.
2. **Upload check, report-only**: the desk reports when an uploaded version contains
   credential-shaped values (the redaction patterns exist); nothing refused yet.
3. **Store**: move the after-close jobs' credentials (`angel_after_close.py`) to the chosen
   store; programs unchanged.
4. **Program version** that reads credentials only from the environment / credential
   directory; then enforce the upload check.
5. **E** with the gateway's live step (0001).

**Rollback:** the environment file stays valid until step 5 is complete; restoring a value
there and activating the previous program version returns to today's behaviour.
