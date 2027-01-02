# Security

This is a personal fork of calibre-web. Please do not send reports about it to
the calibre-web maintainers.

## Read this first

**There is no login, by design.** Anyone who can reach the server can read and
download the whole library and open the admin pages. Run it only on a network you
trust, or put an authenticating reverse proxy in front of it. That exposure is a
recorded decision, not a vulnerability: see section 11.3 of the
[specification](https://github.com/VirInvictus/Carrel/blob/main/spec.md).

What the fork does promise is that it cannot write to the Calibre library.
`metadata.db` is opened read-only, and the tests check it. A way around that is a
security bug.

## Reporting

- **A problem in this fork:** open an issue on
  [Carrel](https://github.com/VirInvictus/Carrel/issues), which tracks both repos.
  Say that you have found a security problem and leave the details out until you
  are asked for them, because issues are public.
- **A problem that is also in calibre-web:** follow
  [calibre-web's security policy](https://github.com/janeczku/calibre-web/security/policy).

## Supported versions

Only the newest release on the `smallscope` branch gets fixes. Upstream fixes are
reviewed and ported by hand; `patchnotes.md` names the upstream commit for each.
