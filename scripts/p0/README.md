# Final P0 administrative file

`admin-prepare.sh` is self-contained. Verify its transfer SHA-256, then run:

```sh
sudo bash /absolute/path/admin-prepare.sh
```

Success ends with `READY_FOR_P0_REHEARSAL`. This is preparation evidence, not
proof of a completed product rehearsal. The helper permits only status, the two
fixed existence checks, the exact approved Bash payload, and revocation. The
payload SHA-256 remains
`a013624bf480d1a8193865a24923bd8b80386b5cf700982293317eb965f01a26`
(including its trailing newline).

Preparation accepts an identical root-owned helper/sudoers file on retry, and
the known partial-preparation CA. Unknown content, modes, owners, hard links,
symlink destinations, and unsafe destination ancestors fail closed. The source
home CA is copied to a root-private snapshot and hash-verified before use.
Bounded certificate-verified health checks precede persistent changes; the
sudoers candidate is validated before activation. Failure leaves already
completed steps inspectable; it does not silently roll back global trust.

## Independent cleanup commands

Revoke authorization immediately, independently of demo resource removal:

```sh
sudo bash /absolute/path/admin-prepare.sh revoke
# While the installed narrow authorization is still present, alternatively:
sudo -n /usr/local/sbin/nimbusops-p0 revoke
```

After the dashboard trial, obtain the **demo deployment UUID** from its
deployment record, then:

```sh
sudo bash /absolute/path/admin-prepare.sh teardown DEMO_DEPLOYMENT_UUID
```

Teardown requires the saved demo identity (distinct from the historical host
identity when that historical identity file exists),
the exact generated demo unit, and the known CA. It derives the sole permitted
container name from that identity and checks both management and exact
deployment labels. It stops the demo executor before removing that immutable
container ID. No image, volume, network, historical-service, or historical
install removal is performed. It records root-only evidence under
`/var/log/nimbusops-p0-teardown.*`, removes the demo unit/account/install/state
and rehearsal trust certificate, and leaves authorization revocation separate.

Partial installations, missing identities, changed units, and collisions require
manual review. Teardown deliberately retains the home CA input, installer lock
inode, and any leftover bootstrap tmpfs directories; it never sweeps shared
paths. The old broad teardown from the earlier runbook must not be used.
Preparation rejects existing legacy `nimbusops-p0-cleanup` and
`nimbusops-p0-teardown` companions pending manual review, including symlinks.

## Local validation

```sh
python scripts/p0/validate_admin.py
```

The validator checks Bash syntax, the pinned release artifact, the unit generated
by the actual product adapter, exact-container ownership rejection cases, and
TLS/sudoers activation ordering. Optional `PINNED_SCRIPT` and
`EFFECTIVE_INSTALL` environment variables add byte/hash comparison with the
independently reviewed evidence files. It does not execute privileged operations
or contact the VM. Root-only runtime behavior still requires operator validation
on the pinned target.
