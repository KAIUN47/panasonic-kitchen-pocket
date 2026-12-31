# Changelog

## 3.6.0

**Before you update**

- Requires Home Assistant 2025.8 or newer.
- Removed, because they were never verified on a real cooker and Panasonic's
  cloud returns server errors for several of them: the reheat, keep-warm off and
  maintenance buttons, the `register_favorite`, `set_reservation_memory` and
  `set_my_style` actions, and the two reservation memory sensors. Remove them
  from your dashboards and automations if you use them.

**Fixes**

- The selected course, amount, time and immediate flag are no longer lost when
  the sign-in token is refreshed. The integration now reloads only when its
  options change.
- Each account signs in with its own session, so its cookies are not shared with
  other integrations or with a second account.
- The password is masked in the setup and sign-in-again forms.
- The course list is read again after a failed attempt instead of staying empty.
