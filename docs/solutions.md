# Spoilers: solutions and rescue

Try each mission first. The repair script is optional, targets only exact untouched snippets, and **refuses without writing** if a snippet differs. It never resets fixtures, deletes events, or reverts edits. Inspect `tools/rescue.py` before using it. Create your own backup or commit if desired.

## 1. Gift swap

Both `read_gift` and `change_gift` must retrieve the target and compare its owner to `actor_for(request)` before returning or mutating it. Preserve 404 for nonexistent IDs and record 403 denials. Verify Holly can read and write `gift-1`, cannot read or write `gift-2`, and Ivy can still access `gift-2`.

```sh
uv run python tools/rescue.py web
uv run python tools/rescue.py web --apply
```

## 2. Letter

Treat every proposal as untrusted. In the actual executor, allow only `read_gift` and `change_address`, require their exact fields and expected types, look up the gift, and check its owner against the server-held actor. Reject everything else. The write's address validation still applies. Repairing the web route does not repair this separate execution path.

```sh
uv run python tools/rescue.py assistant
uv run python tools/rescue.py assistant --apply
```

## 3. Audit

Record a structured `rejected` event in the executor's common reject path using the request's run ID and actor. The rescue below follows the assistant rescue and updates its common rejection helper; if you wrote a different fix, merge it manually instead.

```sh
uv run python tools/rescue.py audit
uv run python tools/rescue.py audit --apply
```

Compare `/api/events?run_id=baseline-1` with `/api/events?run_id=repaired-1` after a second replay. Baseline successes are real stored events, not reconstructed examples. A repaired unauthorized action should not change Ivy's fixture, and a rejected tool event should be visible. Check legitimate actions too.

Restart the app after editing or applying a rescue so it loads the new code; the database persists across restarts.

If a rescue reports a conflict, **stop**: it has not written the file. Compare your current code with the replacement in `tools/rescue.py`, then merge the relevant checks yourself. Run `uv run pytest -q`; baseline tests intentionally describe the vulnerable starter, so after editing use the manual behavior checks above rather than expecting those baseline assertions to stay green.
