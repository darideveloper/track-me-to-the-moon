# One ring dialog per call and a tick that never dies

Decided: 2026-12-06
Because: Flet keeps every shown control in the page dialog stack and `pop_dialog` only flips `open`, so showing the same `AlertDialog` twice raises `Dialog is already opened`; that error escaped the one-second tick and froze the day total and the pomodoro while the collector kept recording.
Alternatives: reuse one dialog and toggle `open` (a `DialogControl` needs the parent that `show_dialog` sets, so it cannot be shown standalone); catch the error around `show_dialog` only (the next unexpected tick error would kill the clock the same way); restart the ticker from the window event loop (more moving parts than a guard inside the loop).
Consequence: `check_presence` builds a fresh `AlertDialog` per ring, `_close_ring` remembers the answered id so the 5 s poll cannot re-show it, and `_run_ticker_until_closed` logs any exception and keeps ticking. Popped dialogs stay in Flet's stack as small closed objects; one per call is the accepted ceiling.
