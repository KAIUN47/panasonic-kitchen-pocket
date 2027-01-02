# Changelog

## 3.6.1

**Fixes**

- Nothing is sent to the rice cooker when the preset it would write to cannot be
  read. The start button, `cook_now` and `cook_reservation` now read the preset
  from the cloud right before sending, and show an error if that fails. Before,
  fixed values (such as preset 3 and 0.5 go) were sent instead, which cooked
  something you did not choose and overwrote the saved preset.
- While the presets cannot be read, the preset, course, amount, firmness and time
  show as unknown instead of made-up values.
- The reservation time shows the time that will be sent. It used to show 08:30
  even when the selected preset had another time.
- `cook_reservation` refuses an empty or invalid time. An empty time used to start
  cooking immediately.
- An amount that the course does not allow is refused even when it comes from the
  preset, and a preset keeps its firmness when the course list cannot be read.

**Changed**

- `cook_now` and `cook_reservation` now require `favorite_no`. Panasonic's cloud
  already rejected requests without it.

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
