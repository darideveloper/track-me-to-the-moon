# Break screen as a disposable process

Decided: 2026-12-09

Because: a single-window overlay redecorated the tracker's own window; GTK
invalidated the widget, the restore ran against it (`gtk_window_get_position:
assertion 'GTK_IS_WINDOW (window)' failed`), and the tracker died with the window
oversized. A child process owns its own window, so nothing of the tracker's is
touched and a failure costs one screen.

Alternatives: full_screen (one monitor), frameless (kills the Flutter view),
title_bar_hidden (ignored by GTK), a pointer grab (starved End break), snack only.

Consequence: ~1 s later to appear, a second Flutter client per break, and only the
keyboard held — a WM popup above the screen stays clickable.
