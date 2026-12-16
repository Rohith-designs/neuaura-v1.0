# NEUAURA • Telugu waiter order correction

Apply and verify this update in my current NEUAURA project. The patch beside this file targets the version with the earlier waiter fixes and the editable “Customization message” field. Keep all my local edits and existing providers. Only update the waiter order parser and its tests. No database migration, new service, Docker setup, commit, push or deployment is needed.

## 1. Apply locally

From the project root, inspect the current changes and locate the sibling file `telugu-readback.patch`. Adjust the folder path if necessary. First run only this check.

```sh
git apply --check telugu-fix/telugu-readback.patch
```

If the check succeeds, run the following command once.

```sh
git apply telugu-fix/telugu-readback.patch
```

If the initial check fails, use `git apply --reverse --check telugu-fix/telugu-readback.patch` to detect an already applied patch. Never run the reverse operation itself. If neither check passes, inspect the local implementation and port the relevant changes and test cases into the existing files by hand. Preserve unrelated edits. Do not force the patch or reset Git.

The two target files are `backend/app/ai/extraction/engine.py` and `backend/tests/test_telugu_readback.py`. If the project has diverged, use its equivalent code. Preserve the original transcript for display. Parse the original utterance once, even if a translated copy is available. Keep recap handling consistent between local and connected modes. Recognize the Telugu read-back, reconcile quantities, attach references to the correct menu item, deduplicate repeated notes and preserve explicit additions. Keep menu IDs and prices authoritative. If two different dosas are plausible targets, ask the waiter to choose. Preserve editable notes, waiter review and explicit confirmation before kitchen submission. Do not hard-code this transcript, its price or a maximum quantity of one.

## 2. Verify the behavior

Use the project's existing Python environment. Run the following from the backend directory. If the previous test file is absent, run the new file on its own and the equivalent local tests.

```sh
python -m pytest -q tests/test_telugu_readback.py tests/test_waiter_recap_and_feedback.py
```

Restart the local backend using its existing startup command. Use a fresh demo session and a test database. Do not send an order to a real kitchen. Replay this exact transcript in the waiter assistant.

> చెప్పండి సార్ మీకు ఏం కావాలి? మాకు ఒక ప్లేట్ ఇడ్లీ తీసుకోండి మరియు ఒక మసాలా దోస. ఆ మసాలా దోసలో ఆనియన్స్ కొంచెం తక్కువ వేయండి అండ్ ఒక లస్సీ. ఓకే సార్ ఫైనల్గా ఒక మసాలా దోస, ఒక ప్లేట్ ఇడ్లీ, ఒక లస్సీ. మసాలా దోసలో కొంచెం ఆనియన్స్ తక్కువ. ఓకే అంతే కదా సార్? యా అంతే థ్యాంక్ యూ సార్.

| Item | Quantity | Customization message | Line price |
| --- | ---: | --- | ---: |
| Masala Dosa | 1 | Less onions | ₹110 |
| Idli (2 pcs) | 1 plate | Empty | ₹60 |
| Sweet Lassi | 1 | Empty | ₹90 |

The seeded menu maps లస్సీ to Sweet Lassi. Expect ₹260 in the draft. The “No onions” chip must be off. Verify “Less onions” is the editable input value, not placeholder text. Confirm after review and check the kitchen receives exactly one ticket with the same three quantities and only the dosa note.

## 3. Check real speech separately

Repeat with a team member using the local microphone and configured provider when available. Test “ఒక ఇడ్లీ, ఇంకో ఇడ్లీ” for two plates at ₹120. Test “ఒక మసాలా దోస, ఒక లస్సీ. ఆ దోసలో ఆనియన్స్ తక్కువ” for one dosa with the note and a plain, unmodified drink. Also try a read-back followed by an edited quantity and a second capture. Verify edited values survive confirmation. If any result differs, compare the recorded test transcript, extraction response, rendered input value and test kitchen ticket to locate the failure. Do not store customer audio or expose keys.

Finish with a short report listing the actual files changed, checks run, any failures, and whether speech was verified with a live microphone or a replay.
